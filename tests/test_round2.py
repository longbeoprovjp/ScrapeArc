"""Regression tests for bulk deletion, duplicates, tags and watches."""
import re
import sqlite3
import time

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from minibooru import core, similar, watcher


@pytest.fixture
def data(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "DATA", tmp_path / "data")
    monkeypatch.delenv("MINIBOORU_PASSWORD", raising=False)
    return tmp_path


def make(c, tmp, name, color, tags=(), source=""):
    Image.new("RGB", (60, 40), color).save(tmp / f"{name}.png")
    return core.ingest(c, tmp / f"{name}.png", list(tags), title=name, source=source)[0]


def stored(sha, ext="png"):
    return core.DATA / "files" / sha[:2] / f"{sha}.{ext}"


def test_bulk_delete_keeps_earlier_deletions(data, monkeypatch):
    from minibooru.web import create_app
    with core.connect() as c:
        a = make(c, data, "a", "red")
        b = make(c, data, "b", "green")
        sha = core.post_files(c, a)[0]["sha"]
    delete_post = core.delete_post

    def fail_second(c, pid):
        if pid == b:
            raise OSError("disk full")
        return delete_post(c, pid)

    monkeypatch.setattr(core, "delete_post", fail_second)
    cl = TestClient(create_app(), raise_server_exceptions=False)
    assert cl.post("/posts/bulk-delete", data={"ids": [a, b]}).status_code == 500
    with core.connect() as c:
        assert [r[0] for r in c.execute("SELECT id FROM posts")] == [b]
        assert c.execute("SELECT 1 FROM trash WHERE post_id=?", (a,)).fetchone()
        assert not stored(sha).exists()


def test_sure_duplicates_rechecks_confirmed_pairs(data, monkeypatch):
    from minibooru.web import create_app
    with core.connect() as c:
        a = make(c, data, "a", "red")
        b = make(c, data, "b", "#fb0202")
        d = make(c, data, "d", "#fd0101")
        c.execute("INSERT OR REPLACE INTO dup_flags(a, b, dist) VALUES (?,?,0)", (a, b))
    cl = TestClient(create_app())
    page = cl.get("/dups/sure")
    seen = re.search(r'name="seen" value="([0-9a-f]{16})"', page.text).group(1)
    with core.connect() as c:
        assert seen == core.pairs_digest(core.sure_duplicates(c))
        c.execute("UPDATE dup_flags SET status='dismissed' WHERE a=? AND b=?", (a, b))
        c.execute("INSERT OR REPLACE INTO dup_flags(a, b, dist) VALUES (?,?,0)", (a, d))
    r = cl.post("/dups/sure", data={"expect": 1, "seen": seen}, follow_redirects=False)
    assert r.headers["location"] == "/dups/sure"
    with core.connect() as c:
        assert c.execute("SELECT COUNT(*) FROM posts").fetchone()[0] == 3
        seen = core.pairs_digest(core.sure_duplicates(c))
    sure_duplicates = core.sure_duplicates
    checks = []

    def recheck(c):
        checks.append(c.in_transaction)
        if len(checks) == 2:
            return []
        return sure_duplicates(c)

    monkeypatch.setattr(core, "sure_duplicates", recheck)
    r = cl.post("/dups/sure", data={"expect": 1, "seen": seen}, follow_redirects=False)
    assert r.headers["location"] == "/dups/sure?done=0"
    assert len(checks) == 2 and checks[1]
    with core.connect() as c:
        assert c.execute("SELECT COUNT(*) FROM posts").fetchone()[0] == 3


def test_animations_with_same_first_frame_are_kept(data):
    first = Image.new("RGB", (60, 40), "white")
    for x in range(0, 60, 12):
        first.paste("black", (x, 0, x + 6, 40))
    paths = [data / "a.gif", data / "b.gif"]
    for path, color in zip(paths, ("red", "blue")):
        first.save(path, save_all=True, append_images=[Image.new("RGB", first.size, color)], duration=100)
    assert similar.drop_copies(paths) == (paths, 0)
    assert all(similar._copy_info(path) is None for path in paths)
    with core.connect() as c:
        a, b = [core.ingest(c, path, [])[0] for path in paths]
        c.execute("INSERT OR REPLACE INTO dup_flags(a, b, dist) VALUES (?,?,0)", (a, b))
        assert core.sure_duplicates(c) == []
        assert c.execute("SELECT status FROM dup_flags WHERE a=? AND b=?", (a, b)).fetchone()[0] == "open"


def test_edit_tags_on_gone_post(data):
    from minibooru.web import create_app
    with core.connect() as c:
        pid = make(c, data, "a", "red")
        core.delete_post(c, pid)
    cl = TestClient(create_app(), raise_server_exceptions=False)
    r = cl.post(f"/post/{pid}/tags", data={"tags": "bird", "title": "gone"}, follow_redirects=False)
    assert r.status_code == 404
    assert "that post is gone" in r.text


def test_implication_applies_whole_chain_to_old_posts(data):
    with core.connect() as c:
        pid = make(c, data, "a", "red", ["robin"])
        core.add_implication(c, "bird", "animal")
        core.add_implication(c, "robin", "bird")
        assert {r["name"] for r in core.post_tags(c, pid)} == {"robin", "bird", "animal"}


def test_run_due_skips_paused_and_rescheduled_watches(data, monkeypatch):
    db = data / "watches.db"
    monkeypatch.setattr(core, "connect", lambda: sqlite3.connect(db))
    monkeypatch.setattr(watcher, "logs", {})
    with core.connect() as c:
        c.execute("CREATE TABLE watches(id INTEGER PRIMARY KEY, url TEXT, enabled INTEGER, next_run REAL)")
        c.executemany("INSERT INTO watches VALUES (?, ?, 1, ?)", [(1, "a", 1), (2, "b", 2), (3, "c", 3)])
    ran = []

    def run_watch(wid, log, cancel_event):
        ran.append(wid)
        if wid == 1:
            with core.connect() as c:
                c.execute("UPDATE watches SET enabled=0 WHERE id=2")
                c.execute("UPDATE watches SET next_run=? WHERE id=3", (time.time() + 3600,))

    monkeypatch.setattr(watcher, "run_watch", run_watch)
    assert watcher.run_due() == 1
    assert ran == [1]
