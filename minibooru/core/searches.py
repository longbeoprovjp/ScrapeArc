"""Saved searches: named gallery searches shown in the sidebar, kept in the settings table (shared by every device)."""
import json
from urllib.parse import parse_qsl, urlencode, urlsplit

from .search import SORTS, SOURCES, VIEWS
from .settings import get_setting, set_setting

MAX_SAVED = 50


def search_link(params) -> str:
    """The gallery address of a search, always written the same way (defaults and page number left out), so a saved
    search can be recognised. '' when there is no search text."""
    q = " ".join(str(params.get("q", "")).split())[:300]
    if not q:
        return ""
    out = [("q", q)]
    for key, allowed, default in (("view", VIEWS, "all"), ("src", SOURCES, "all"), ("sort", SORTS, "new")):
        v = params.get(key, default)
        if v in allowed and v != default:
            out.append((key, v))
    return "/?" + urlencode(out)


def saved_searches(c) -> list[dict]:
    """[{"name", "url"}] in the order they were saved."""
    try:
        rows = json.loads(get_setting(c, "saved_searches", "[]"))
        return [{"name": str(r["name"]), "url": str(r["url"])} for r in rows]
    except (ValueError, TypeError, KeyError):
        return []


def save_search(c, name: str, url: str) -> None:
    """Add a search, or rename it when it is already saved."""
    link = search_link(dict(parse_qsl(urlsplit(url).query)))    # rebuilt from its parts: never a link to elsewhere
    name = " ".join(name.split())[:40]
    if not link or not name:
        raise ValueError("a saved search needs a name and something to search for")
    rows = saved_searches(c)
    for r in rows:
        if r["url"] == link:
            r["name"] = name
            break
    else:
        if len(rows) >= MAX_SAVED:
            raise ValueError(f"at most {MAX_SAVED} saved searches: remove one first")
        rows.append({"name": name, "url": link})
    set_setting(c, "saved_searches", json.dumps(rows, ensure_ascii=False))


def delete_search(c, url: str) -> None:
    set_setting(c, "saved_searches", json.dumps([r for r in saved_searches(c) if r["url"] != url], ensure_ascii=False))
