"""The database: schema, migrations, opening it, and whether the data folder is the real (unlocked) archive."""

import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from .base import base_dir
from .settings import get_setting, set_setting
from .tagtypes import _legacy_type, LEGACY_TYPES, OTHER, OTHER_COLOR, type_names
from .tags import add_tags, UPLOAD_TAG


SCHEMA = """
CREATE TABLE IF NOT EXISTS categories (name TEXT PRIMARY KEY, color TEXT NOT NULL, pos INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS tags (
  id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL,
  category TEXT NOT NULL DEFAULT 'other' REFERENCES categories(name));
CREATE TABLE IF NOT EXISTS aliases (alias TEXT PRIMARY KEY, tag_id INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE);
CREATE TABLE IF NOT EXISTS implications (
  tag_id INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
  implies_id INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
  PRIMARY KEY (tag_id, implies_id));
CREATE TABLE IF NOT EXISTS posts (
  id INTEGER PRIMARY KEY, sha256 TEXT UNIQUE NOT NULL, ext TEXT NOT NULL, mime TEXT NOT NULL,
  width INTEGER, height INTEGER, title TEXT NOT NULL DEFAULT '', source TEXT NOT NULL DEFAULT '',
  created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS post_tags (
  post_id INTEGER NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
  tag_id INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
  PRIMARY KEY (post_id, tag_id));
CREATE TABLE IF NOT EXISTS scraped (
  post_url TEXT PRIMARY KEY, post_id INTEGER, status TEXT NOT NULL, at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS scrape_runs (
  id INTEGER PRIMARY KEY, url TEXT NOT NULL, keywords TEXT NOT NULL, started TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  seen INTEGER, matched INTEGER, new INTEGER, duplicate INTEGER, already INTEGER, errors INTEGER);
CREATE TABLE IF NOT EXISTS watches (
  id INTEGER PRIMARY KEY, url TEXT NOT NULL, keywords TEXT NOT NULL, pages INTEGER NOT NULL DEFAULT 1,
  max_posts INTEGER NOT NULL DEFAULT 20, interval_min INTEGER NOT NULL DEFAULT 60, enabled INTEGER NOT NULL DEFAULT 1,
  card TEXT NOT NULL DEFAULT '', title TEXT NOT NULL DEFAULT '', tag TEXT NOT NULL DEFAULT '', media TEXT NOT NULL DEFAULT '',
  next_run REAL NOT NULL DEFAULT 0, last_run TEXT, last_result TEXT, roles TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS blocked_tags (name TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS fingerprints (sha256 TEXT PRIMARY KEY, kind TEXT NOT NULL, hashes TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS dup_flags (   -- pairs of posts that look like the same content (a < b)
  a INTEGER NOT NULL REFERENCES posts(id) ON DELETE CASCADE, b INTEGER NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
  dist INTEGER, status TEXT NOT NULL DEFAULT 'open', PRIMARY KEY (a, b));
CREATE TABLE IF NOT EXISTS post_media (   -- extra files of a multi-picture post (the first file lives in posts)
  post_id INTEGER NOT NULL REFERENCES posts(id) ON DELETE CASCADE, pos INTEGER NOT NULL,
  sha256 TEXT NOT NULL, ext TEXT NOT NULL, mime TEXT NOT NULL, width INTEGER, height INTEGER,
  PRIMARY KEY (post_id, sha256));
CREATE TABLE IF NOT EXISTS deleted_media (   -- single files you removed from a post: never saved again by a scrape
  sha256 TEXT PRIMARY KEY, post_id INTEGER, at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);   -- per-install: name, ...
CREATE TABLE IF NOT EXISTS file_sizes (sha256 TEXT PRIMARY KEY, bytes INTEGER NOT NULL);   -- for sorting by size
CREATE TABLE IF NOT EXISTS trash (   -- the Bin: deleted posts, restorable for TRASH_DAYS (their files sit in trash/)
  id INTEGER PRIMARY KEY, post_id INTEGER NOT NULL, deleted TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, data TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS idx_post_tags_tag ON post_tags(tag_id);
CREATE INDEX IF NOT EXISTS idx_dup_flags_b ON dup_flags(b);
CREATE INDEX IF NOT EXISTS idx_scraped_post ON scraped(post_id);
"""


LATEST_DB_VERSION = 4


def _migrate_tag_types(c):
    """Old databases only: fold every old category into idol / creator / other and drop the unused ones."""
    version = c.execute("PRAGMA user_version").fetchone()[0]
    if version >= 2:
        return
    names = [n for n, _ in LEGACY_TYPES]
    c.executemany("INSERT OR IGNORE INTO categories(name, color) VALUES (?, ?)", LEGACY_TYPES)
    c.executemany("UPDATE categories SET color=? WHERE name=?", [(col, n) for n, col in LEGACY_TYPES])
    for (cat,) in c.execute("SELECT DISTINCT category FROM tags").fetchall():
        if cat not in names:
            c.execute("UPDATE tags SET category=? WHERE category=?", (_legacy_type(cat), cat))
    c.execute(f"DELETE FROM categories WHERE name NOT IN ({','.join('?' * len(names))})", names)
    c.execute("PRAGMA user_version = 2")


def _migrate_type_order(c):
    """Databases from before types could be chosen keep their idol / creator / other types and the position rule
    they always used (first tag = creator, tags in between = idol, last = other)."""
    if c.execute("PRAGMA user_version").fetchone()[0] >= 4:
        return
    names = set(type_names(c))
    for i, n in enumerate(("idol", "creator")):
        c.execute("UPDATE categories SET pos=? WHERE name=?", (i + 1, n))
    if {"idol", "creator"} <= names and get_setting(c, "tag_rule") is None:
        set_setting(c, "tag_rule", "creator,idol,other")
    c.execute("PRAGMA user_version = 4")


def _migrate_upload_tag(c):
    """Once per database: posts uploaded through the web page before the 'upload' tag existed get that tag."""
    if c.execute("PRAGMA user_version").fetchone()[0] >= 3:
        return
    ids = [r[0] for r in c.execute("SELECT id FROM posts WHERE source='upload'")]
    for pid in ids:
        add_tags(c, pid, [UPLOAD_TAG])
    c.execute("PRAGMA user_version = 3")


FAIL_RUNS, FAIL_HOURS = 3, 24   # an auto rescan counts as broken after this many failed runs in a row over this long


def failing_watches(c) -> list:
    """Enabled auto rescans that have failed FAIL_RUNS times in a row for at least FAIL_HOURS (site down, or its
    layout changed so nothing is found any more): [{id, fail_since, last_result}]."""
    return [dict(r) for r in c.execute(
        """SELECT id, fail_since, last_result FROM watches WHERE enabled=1 AND fails >= ? AND fail_since <> ''
           AND fail_since <= strftime('%Y-%m-%d %H:%M', 'now', ?) ORDER BY fail_since""", (FAIL_RUNS, f"-{FAIL_HOURS} hours"))]


DATA_MARKER = ".scrapearc-data"   # says "this folder is the real archive" (it's missing when the encrypted store is locked)


def _has_posts(db: Path) -> bool:
    """Read-only look: does this database hold at least one post? (Never creates the file.)"""
    if not db.is_file():
        return False
    try:
        c = sqlite3.connect(db.as_uri() + "?mode=ro", uri=True, timeout=5)
        try:
            return c.execute("SELECT 1 FROM posts LIMIT 1").fetchone() is not None
        finally:
            c.close()
    except sqlite3.Error:
        return False


def data_ready(data=None) -> bool:
    """False when MINIBOORU_DATA_REQUIRED is set and the data folder isn't the real archive (e.g. the server rebooted and
    the encrypted store isn't unlocked yet, so the folder is missing or empty). Then nothing may be written there.
    A folder that already holds posts gets the marker the first time; without the setting, a new install gets it too."""
    base = base_dir(data)
    if (base / DATA_MARKER).is_file():
        return True
    if not _has_posts(base / "db.sqlite") and os.environ.get("MINIBOORU_DATA_REQUIRED"):
        return False
    base.mkdir(parents=True, exist_ok=True)
    (base / DATA_MARKER).write_text("This folder is the archive's data. The app refuses to start where this file is missing "
                                    "(when MINIBOORU_DATA_REQUIRED is set). Don't delete it.\n")
    return True


@contextmanager
def connect(data=None):
    base = base_dir(data)
    base.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(base / "db.sqlite", timeout=30)   # wait for another writer instead of failing
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys = ON")
    fresh = c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='posts'").fetchone() is None
    c.executescript(SCHEMA)
    have = {t: {r[1] for r in c.execute(f"PRAGMA table_info({t})")} for t in ("watches", "posts", "scrape_runs", "categories")}
    for table, col, ddl in (("watches", "roles", "TEXT NOT NULL DEFAULT ''"),     # migrate older databases
                            ("watches", "date", "TEXT NOT NULL DEFAULT ''"),
                            ("watches", "until", "TEXT NOT NULL DEFAULT ''"),     # stop at this date (YYYY-MM-DD), '' = use post count
                            ("watches", "fails", "INTEGER NOT NULL DEFAULT 0"),    # failing auto rescans in a row
                            ("watches", "gap_since", "TEXT NOT NULL DEFAULT ''"),  # set while posts are still missing after a rescan that was cut short
                            ("watches", "fail_since", "TEXT NOT NULL DEFAULT ''"), # UTC time of the first of those
                            ("scrape_runs", "kind", "TEXT NOT NULL DEFAULT 'manual'"),
                            ("posts", "seen_at", "TEXT"),                          # when you first scrolled past it or opened it (UTC), see New posts
                            ("posts", "posted", "TEXT"),                           # upload time on the source site (UTC)
                            ("posts", "favorite", "INTEGER NOT NULL DEFAULT 0"),
                            ("categories", "pos", "INTEGER NOT NULL DEFAULT 0")):        # order of tag types
        if col not in have[table]:
            c.execute(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}")
    if "finished" not in have["scrape_runs"]:
        # runs used to be saved only at the end, so their 'started' value is really the finish time; start unknown
        c.execute("ALTER TABLE scrape_runs ADD COLUMN finished TEXT")
        c.execute("ALTER TABLE scrape_runs ADD COLUMN duration_s INTEGER")   # NULL = not recorded (older runs)
        c.execute("UPDATE scrape_runs SET finished=started")
    # list order (upload date): made after the columns above exist; an existing index costs nothing here
    c.execute("CREATE INDEX IF NOT EXISTS idx_posts_when ON posts(COALESCE(posted, created), id)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_posts_created ON posts(created)")   # what a scrape saved, New posts
    c.execute("CREATE INDEX IF NOT EXISTS idx_runs_new ON scrape_runs(started, finished) WHERE new > 0")
    if fresh:   # a new install starts with only 'other'; its owner picks the rest
        c.execute("INSERT OR IGNORE INTO categories(name, color) VALUES (?, ?)", (OTHER, OTHER_COLOR))
        c.execute(f"PRAGMA user_version = {LATEST_DB_VERSION}")
        # colours chosen in Customize are kept per browser under this id, so a new install never inherits another's
        c.execute("INSERT OR IGNORE INTO settings(key, value) VALUES ('install_id', ?)", (os.urandom(4).hex(),))
    elif not c.execute("SELECT 1 FROM categories WHERE name=?", (OTHER,)).fetchone():   # only write when missing
        c.execute("INSERT OR IGNORE INTO categories(name, color) VALUES (?, ?)", (OTHER, OTHER_COLOR))
    _migrate_tag_types(c)
    _migrate_upload_tag(c)
    _migrate_type_order(c)
    try:
        yield c
        c.commit()
    finally:
        c.close()
