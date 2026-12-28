"""The bell: scrape runs that saved new posts since it was last opened. Shared by every device, like the archive."""
from datetime import datetime, timezone

from .settings import get_setting, set_setting

SHOWN = 20    # runs in the list


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")   # the way scrape_runs stores its times


def start_news(c) -> None:
    """The first start with a bell: what was saved before isn't news."""
    if get_setting(c, "news_seen") is None:
        set_setting(c, "news_seen", _now())
    if get_setting(c, "new_upto") is None:      # the New posts list starts with the last week
        week = c.execute("SELECT datetime('now', '-7 days')").fetchone()[0]
        set_setting(c, "new_from", week)
        set_setting(c, "new_upto", week)


def new_posts(c) -> int:
    """How many posts the scrapes saved since the New posts list was last opened. The bell's number is its own: a look at
    the bell doesn't empty this list."""
    return c.execute("SELECT COALESCE(SUM(new), 0) FROM scrape_runs WHERE new > 0 AND finished > ?",
                     (get_setting(c, "new_upto", ""),)).fetchone()[0]


def open_new_posts(c) -> str:
    """The search for the New posts list. Opening it with something new starts a new list from where the last one ended;
    with nothing new it's the same list again, so a reload or a second device doesn't lose it."""
    last = c.execute("SELECT MAX(finished) FROM scrape_runs WHERE new > 0").fetchone()[0] or ""
    upto = get_setting(c, "new_upto", "")
    if last > upto:
        set_setting(c, "new_from", upto)
        set_setting(c, "new_upto", last)
        mark_seen(c, last)
    return "new:" + get_setting(c, "new_from", "").replace(" ", "_")

def unread_posts(c) -> int:
    return c.execute("SELECT COALESCE(SUM(new), 0) FROM scrape_runs WHERE new > 0 AND finished > ?",
                     (get_setting(c, "news_seen", ""),)).fetchone()[0]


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
