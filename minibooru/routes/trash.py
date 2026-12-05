"""The bin: deleted posts stay restorable for 30 days."""
import json
import re
from urllib.parse import urlencode

from fastapi import HTTPException, Request
from fastapi.responses import FileResponse, RedirectResponse

from .. import core


def register(app, ctx):
    tpl, disk_cache = ctx.tpl, ctx.disk_cache

    @app.get("/bin")
    def bin_page(request: Request, page: int = 1, msg: str = ""):
        """Deleted posts, newest first, restorable for core.TRASH_DAYS."""
        page = max(1, page)
        with core.connect() as c:
            total = c.execute("SELECT COUNT(*) FROM trash").fetchone()[0]
            rows = c.execute("SELECT id, post_id, deleted, data FROM trash ORDER BY id DESC LIMIT ? OFFSET ?",
                             (core.PER_PAGE, (page - 1) * core.PER_PAGE)).fetchall()
        items = []
        for r in rows:
            snap = json.loads(r["data"])
            p = snap["post"]
            items.append({"id": r["id"], "post_id": r["post_id"], "deleted": r["deleted"], "title": p.get("title") or "",
                          "sha": p["sha256"], "video": p["mime"].startswith("video/"), "nfiles": 1 + len(snap["media"]),
                          "tags": [t[0] for t in snap["tags"]][:6]})
        pages = max(1, -(-total // core.PER_PAGE))
        return tpl.TemplateResponse(request, "bin.html", {"items": items, "total": total, "page": page, "pages": pages,
                                                          "days": core.TRASH_DAYS, "msg": msg})

    @app.get("/bin/thumbs/{name}")
    def bin_thumb(name: str):
        if not re.fullmatch(r"[0-9a-f]{64}\.jpg", name):
            raise HTTPException(404)
        f = core.DATA / "trash" / "thumbs" / name
        if not f.exists():
            raise HTTPException(404)
        return FileResponse(f, media_type="image/jpeg")

    @app.post("/bin/{tid}/restore")
    def bin_restore(tid: int):
        try:
            with core.connect() as c:
                pid = core.restore_post(c, tid)
        except ValueError as e:
            return RedirectResponse("/bin?" + urlencode({"msg": f"Couldn't restore it: {e}."}), 303)
        return RedirectResponse(f"/post/{pid}", 303)

    @app.post("/bin/{tid}/delete")
    def bin_delete(tid: int):
        with core.connect() as c:
            core.purge_trash(c, ids=[tid])
        return RedirectResponse("/bin?" + urlencode({"msg": "Deleted for good."}), 303)

    @app.post("/bin/empty")
    def bin_empty():
        with core.connect() as c:
            n = core.purge_trash(c, days=None)
        disk_cache.clear()
        return RedirectResponse("/bin?" + urlencode({"msg": f"Emptied the Bin: {n:,} post{'' if n == 1 else 's'} deleted for good."}), 303)
