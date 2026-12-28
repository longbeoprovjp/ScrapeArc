"""Searching the gallery: the query language, views, sorting and paging."""

import re

from .tags import lookup_tag, UPLOAD_TAG


# ---------- keyword matching (for filtering imports by title) ----------
def keyword_match(text: str, keywords) -> list[str]:
    """Case-insensitive. ASCII words need word boundaries; non-ASCII (e.g. Korean) match as substrings."""
    hits = []
    for kw in keywords:
        k = kw.strip().lower()
        if not k:
            continue
        if k.isascii():
            ok = re.search(rf"(?<!\w){re.escape(k)}(?!\w)", text.lower())
        else:
            ok = k in text.lower()
        if ok:
            hits.append(kw)
    return hits


# ---------- search ----------
# "view" filter on the post list: which kind of posts to show
VIEWS = {"all": "All posts", "videos": "Videos", "images": "Images", "fav": "Favorite",
         "fav_videos": "Favorite Videos", "fav_images": "Favorite Pics", "dups": "Possible duplicates",
         "bookmarked": "Bookmarked", "untagged": "Needs tags"}


BOOKMARK_SQL = "p.id IN (SELECT post_id FROM scraped WHERE status='bookmark')"   # saved with the Save bookmark


# second filter next to the view: everything / only things you uploaded / only scraped & imported (by the 'upload' tag)
SOURCES = {"all": "Everything", "upload": "Uploads", "scraped": "Not uploads"}


# both are worked out once per query (not once per post): with 30,000+ posts the per-post form took 14 s and 190 s a page
DUP_SQL = "p.id IN (SELECT a FROM dup_flags WHERE status='open' UNION ALL SELECT b FROM dup_flags WHERE status='open')"


# no tag except 'upload' (e.g. phone uploads still to sort); the tagged list is worked out once per query, like the two above
UNTAGGED_SQL = "p.id NOT IN (SELECT post_id FROM post_tags WHERE tag_id IS NOT (SELECT id FROM tags WHERE name='upload'))"


def parse_query(q: str):
    inc, exc, flt = [], [], {}
    for tok in q.split():
        if tok.startswith("-") and len(tok) > 1:
            exc.append(tok[1:])
        elif ":" in tok and tok.split(":", 1)[0] in ("type", "title", "res", "run", "new"):
            k, v = tok.split(":", 1)
            flt[k] = v
        else:
            inc.append(tok)
    return inc, exc, flt


# a post's size = all its files; each size is a primary-key lookup, so sorting 50,000+ posts stays quick
_POST_BYTES = ("(COALESCE((SELECT bytes FROM file_sizes WHERE sha256=p.sha256), 0) + COALESCE((SELECT SUM(fs.bytes) FROM"
               " post_media m JOIN file_sizes fs ON fs.sha256=m.sha256 WHERE m.post_id=p.id), 0))")


SORTS = {"new": "COALESCE(p.posted, p.created) DESC, p.id DESC",
         "old": "COALESCE(p.posted, p.created) ASC, p.id ASC",
         "big": f"{_POST_BYTES} DESC, p.id DESC",
         "small": f"{_POST_BYTES} ASC, p.id ASC"}


SORT_LABELS = {"new": "Newest first", "old": "Oldest first", "big": "Biggest files first", "small": "Smallest files first"}


# res:<band> in a search: by the shorter side of the post's first picture or video, the same bands as on Stats
RES_BANDS = {"480p": ("up to 480p", 1, 480), "720p": ("720p", 481, 720), "1080p": ("1080p", 721, 1080),
             "1440p": ("1440p", 1081, 1440), "4k": ("4K", 1441, 2160), "8k": ("above 4K", 2161, 10 ** 6)}


def new_since(q: str) -> str:
    """The moment in a new:<date>_<time> search, as the database writes it; '' if there is none or it isn't a time."""
    m = re.fullmatch(r"(\d{4}-\d\d-\d\d)_(\d\d:\d\d:\d\d)", parse_query(q)[2].get("new", ""))
    return f"{m[1]} {m[2]}" if m else ""


def _like(text: str) -> str:
    """Text for a LIKE pattern, with its wildcards taken literally."""
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def title_words(c, q: str) -> list[str]:
    """Words of a search that are not tags, so they were looked for in titles (shown above the results)."""
    inc, exc, _ = parse_query(q)
    return [w for w in inc if lookup_tag(c, w) is None] + ["-" + w for w in exc if lookup_tag(c, w) is None]


def _filters(c, q: str, view: str = "all", src: str = "all"):
    """WHERE clause + args for a search query and view (None only when the view can have no results)."""
    inc, exc, flt = parse_query(q)
    where, args = [], []
    # a word that is a tag searches that tag; any other word searches titles instead (see title_words)
    for name in inc:
        tid = lookup_tag(c, name)
        if tid is None:
            where.append("p.title LIKE ? ESCAPE '\\'")
            args.append(f"%{_like(name)}%")
            continue
        where.append("EXISTS(SELECT 1 FROM post_tags WHERE post_id=p.id AND tag_id=?)")
        args.append(tid)
    for name in exc:
        tid = lookup_tag(c, name)
        if tid is None:
            where.append("p.title NOT LIKE ? ESCAPE '\\'")
            args.append(f"%{_like(name)}%")
            continue
        where.append("NOT EXISTS(SELECT 1 FROM post_tags WHERE post_id=p.id AND tag_id=?)")
        args.append(tid)
    if flt.get("type") in ("image", "video"):
        where.append("p.mime LIKE ?")
        args.append(flt["type"] + "/%")
    if flt.get("res", "").lower() in RES_BANDS:
        _, lo, hi = RES_BANDS[flt["res"].lower()]
        where.append("MIN(p.width, p.height) BETWEEN ? AND ?")
        args += [lo, hi]
    if "run" in flt:          # what one scrape saved (the bell links here): posts made while it ran, not uploads or bookmarks
        r = c.execute("SELECT started, finished FROM scrape_runs WHERE id=?",
                      (int(flt["run"]) if flt["run"].isdecimal() and len(flt["run"]) < 16 else -1,)).fetchone()
        where.append("p.created BETWEEN ? AND ? AND p.id IN (SELECT post_id FROM scraped WHERE status<>'bookmark')" if r else "0")
        args += [r["started"], r["finished"]] if r else []
    if "new" in flt:          # what the scrapes saved since a moment (the New posts list): new:2026-12-28_13:05:22
        since = new_since(q)
        first = c.execute("SELECT MIN(started) FROM scrape_runs WHERE new > 0 AND finished > ?", (since,)).fetchone()[0] if since else None
        # CASE: only posts young enough are looked up among the runs, or 50,000+ posts would each be
        where.append("CASE WHEN p.created >= ? THEN EXISTS(SELECT 1 FROM scrape_runs r WHERE r.new > 0 AND r.finished > ? AND p.created"
                     " BETWEEN r.started AND r.finished) ELSE 0 END AND p.id IN (SELECT post_id FROM scraped WHERE status<>'bookmark')" if first else "0")
        args += [first, since] if first else []
    if flt.get("title"):
        where.append("p.title LIKE ? ESCAPE '\\'")
        args.append(f"%{_like(flt['title'])}%")
    if view in ("videos", "fav_videos"):
        where.append("p.mime LIKE 'video/%'")
    elif view in ("images", "fav_images"):
        where.append("p.mime LIKE 'image/%'")
    if view in ("fav", "fav_videos", "fav_images"):
        where.append("p.favorite=1")
    if view == "dups":
        where.append(DUP_SQL)
    if view == "bookmarked":
        where.append(BOOKMARK_SQL)
    if view == "untagged":
        where.append(UNTAGGED_SQL)
    if src in ("upload", "scraped"):
        tid = lookup_tag(c, UPLOAD_TAG)
        if tid is None:
            if src == "upload":
                return None           # nothing uploaded yet
        else:
            where.append(("" if src == "upload" else "NOT ") + "EXISTS(SELECT 1 FROM post_tags WHERE post_id=p.id AND tag_id=?)")
            args.append(tid)
    return where, args


PER_PAGE = 48   # posts per page: fills whole rows at 1, 2, 3, 4, 6 and 8 per row


def search(c, q: str, page: int = 1, per: int = PER_PAGE, sort: str = "new", view: str = "all", src: str = "all"):
    """sort: 'new' / 'old' by the time posted on the original site (import time when the site gave none)."""
    f = _filters(c, q, view, src)
    if f is None:
        return [], 0
    where, args = f
    clause = (" WHERE " + " AND ".join(where)) if where else ""
    total = c.execute(f"SELECT COUNT(*) FROM posts p{clause}", args).fetchone()[0]
    rows = c.execute(f"SELECT p.*, {DUP_SQL} AS dup, 1 + (SELECT COUNT(*) FROM post_media m WHERE m.post_id=p.id) AS nfiles FROM posts p{clause} ORDER BY {SORTS.get(sort, SORTS['new'])} LIMIT ? OFFSET ?",
                     args + [per, (max(page, 1) - 1) * per]).fetchall()
    return rows, total


def neighbors(c, pid: int, q: str = "", sort: str = "new", view: str = "all", src: str = "all"):
    """(previous id, next id) of a post within the same list (query + view + sort) the grid shows; None at either end."""
    value = _POST_BYTES if sort in ("big", "small") else "COALESCE(p.posted, p.created)"
    cur = c.execute(f"SELECT {value} AS k, p.id FROM posts p WHERE p.id=?", (pid,)).fetchone()
    f = _filters(c, q, view, src)
    if cur is None or f is None:
        return None, None
    where, args = f
    key = f"({value}, p.id)"

    def one(cmp, order):
        clause = " AND ".join(where + [f"{key} {cmp} (?, ?)"])
        r = c.execute(f"SELECT p.id FROM posts p WHERE {clause} ORDER BY {value} {order}, p.id {order} LIMIT 1",
                      args + [cur["k"], cur["id"]]).fetchone()
        return r["id"] if r else None
    higher, lower = one(">", "ASC"), one("<", "DESC")
    return (lower, higher) if sort in ("old", "small") else (higher, lower)
