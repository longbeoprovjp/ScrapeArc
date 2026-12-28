"""The bell (scrape runs that saved something since it was last opened) and New posts (what you haven't seen yet). Shared by every
device, like the archive."""
from datetime import datetime, timezone

from .settings import get_setting, set_setting

SHOWN = 20    # runs in the list


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")   # the way scrape_runs stores its times


def start_news(c) -> None:
    """The first start with a bell: what was saved before isn't news."""
    if get_setting(c, "news_seen") is None:
        set_setting(c, "news_seen", _now())
    if get_setting(c, "new_base") is None:      # New posts looks at the last week and later (new_from: an earlier version's list)
        set_setting(c, "new_base", get_setting(c, "new_from") or c.execute("SELECT datetime('now', '-7 days')").fetchone()[0])


# ---------- New posts: saved by a scrape and not seen yet ----------
# posts.seen_at is set once, when you scroll past a post or open it (static/news.js, GET /post/<id>), whatever page it was on.
SEEN_RULES = {"scroll": "scroll past it or open it", "open": "open it"}


def seen_rule(c) -> str:
    rule = get_setting(c, "seen_rule", "scroll")
    return rule if rule in SEEN_RULES else "scroll"


def _moment() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]   # to the millisecond: seen before or after a list opened


def from_scrapes(c, since: str, upto: str = "9999"):
    """(SQL, args): posts p saved by the scrapes that ended after `since` and by `upto`, not uploads or bookmarks."""
    first = c.execute("SELECT MIN(started) FROM scrape_runs WHERE new > 0 AND finished > ?", (since,)).fetchone()[0]
    if not first:
        return "0", []
    # one scrape runs at a time, so only the last one that began before the post was saved can have saved it (an index lookup;
    # comparing every post with every run takes seconds after some months)
    return ("p.created >= ? AND (SELECT r.finished >= p.created AND r.finished > ? AND r.finished <= ? FROM scrape_runs r"
            " WHERE r.new > 0 AND r.started <= p.created ORDER BY r.started DESC LIMIT 1)"
            " AND p.id IN (SELECT post_id FROM scraped WHERE status<>'bookmark')"), [first, since, upto]


def _unseen(c, since: str) -> int:
    where, args = from_scrapes(c, since)
    return c.execute(f"SELECT COUNT(*) FROM posts p WHERE p.seen_at IS NULL AND {where}", args).fetchone()[0]


def new_posts(c) -> int:
    """How many posts the scrapes saved that you haven't seen."""
    return _unseen(c, get_setting(c, "new_base", ""))


def new_among(c, ids) -> set[int]:
    """Which of these posts are still new (the dot in the gallery)."""
    ids = list(ids)
    where, args = from_scrapes(c, get_setting(c, "new_base", ""))
    return {r[0] for r in c.execute(f"SELECT p.id FROM posts p WHERE p.id IN ({','.join('?' * len(ids))}) AND p.seen_at IS NULL AND {where}",
                                    ids + args)} if ids else set()


def see_posts(c, ids) -> None:
    c.executemany("UPDATE posts SET seen_at=? WHERE id=? AND seen_at IS NULL", [(_moment(), int(i)) for i in ids])


def see_all_new(c, upto: str) -> None:
    """Every new post a list opened at `upto` could show; what was saved since stays new."""
    where, args = from_scrapes(c, get_setting(c, "new_base", ""), upto)
    c.execute(f"UPDATE posts AS p SET seen_at=? WHERE p.seen_at IS NULL AND {where}", [_moment()] + args)


def open_new_posts(c) -> str:
    """The search for a New posts list opened now. It holds what is new at this moment and stays the same while you scroll through it,
    open posts, reload or turn the page; the next one has what is still left. The bell's scrapes count as looked at."""
    at = _moment()
    mark_seen(c, at)
    return "new:" + at.replace(" ", "_")


def unread_posts(c) -> int:
    """The bell's number: posts saved since the bell was last opened that you haven't come across in the meantime."""
    return _unseen(c, get_setting(c, "news_seen", ""))


def news_runs(c) -> list[dict]:
    """The latest runs that saved something, newest first."""
    seen = get_setting(c, "news_seen", "")
    return [{**dict(r), "unread": r["finished"] > seen} for r in c.execute(
        "SELECT id, url, keywords, kind, new, finished FROM scrape_runs WHERE new > 0 AND finished IS NOT NULL"
        " ORDER BY finished DESC, id DESC LIMIT ?", (SHOWN,))]


def mark_seen(c, upto: str) -> None:
    """Everything up to this time has been on the screen (a run that ended since stays unread)."""
    upto = min(upto[:19], _now())
    if upto > get_setting(c, "news_seen", ""):
        set_setting(c, "news_seen", upto)
