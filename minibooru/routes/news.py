"""What the bell in the header shows (static/news.js)."""
from urllib.parse import urlencode, urlsplit

from fastapi import Form
from fastapi.responses import RedirectResponse

from .. import core


def register(app, ctx):
    @app.get("/new")
    def new_list():
        """The posts the scrapes saved that you haven't seen yet."""
        with core.connect() as c:
            q = core.open_new_posts(c)
        return RedirectResponse("/?" + urlencode({"q": q}), 303)

    @app.post("/new/seen")
    def new_seen(ids: list[int] = Form([])):
        """Posts you scrolled past (static/news.js); answers with how many are left."""
        with core.connect() as c:
            core.see_posts(c, ids[:500])
            return {"list": core.new_posts(c), "unread": core.unread_posts(c)}

    @app.post("/new/all")
    def new_all(upto: str = Form(...)):
        with core.connect() as c:
            core.see_all_new(c, upto)
        return RedirectResponse("/new", 303)

    @app.post("/new/rule")
    def new_rule(rule: str = Form(...)):
        if rule in core.SEEN_RULES:
            with core.connect() as c:
                core.set_setting(c, "seen_rule", rule)
        return RedirectResponse("/new", 303)

    @app.get("/news")
    def news():
        with core.connect() as c:
            return {"unread": core.unread_posts(c), "list": core.new_posts(c), "runs": [
                {"id": r["id"], "new": r["new"], "finished": r["finished"], "unread": r["unread"], "auto": r["kind"] == "auto",
                 "site": (urlsplit(r["url"]).hostname or "").removeprefix("www."),
                 "words": "" if r["keywords"] == "(single post)" else r["keywords"][:80]} for r in core.news_runs(c)]}

    @app.post("/news/seen")
    def news_seen(upto: str = Form(...)):
        with core.connect() as c:
            core.mark_seen(c, upto)
        return {"ok": True}
