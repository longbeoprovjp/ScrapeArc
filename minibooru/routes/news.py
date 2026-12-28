"""What the bell in the header shows (static/news.js)."""
from urllib.parse import urlencode, urlsplit

from fastapi import Form
from fastapi.responses import RedirectResponse

from .. import core


def register(app, ctx):
    @app.get("/new")
    def new_list():
        """The posts the scrapes saved since this list was last opened."""
        with core.connect() as c:
            q = core.open_new_posts(c)
        return RedirectResponse("/?" + urlencode({"q": q}), 303)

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
