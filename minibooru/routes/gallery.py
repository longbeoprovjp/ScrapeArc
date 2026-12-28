"""The gallery, single posts, tagging one by one, and actions on several posts at once."""

from fastapi import Form, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse

from .. import core
from .helpers import list_qs, page_url, safe_next, search_page


def register(app, ctx):
    tpl = ctx.tpl

    @app.get("/")
    def index(request: Request, q: str = "", page: int = 1, sort: str = "new", view: str = "all", src: str = "all"):
        sort = sort if sort in core.SORTS else "new"
        view = view if view in core.VIEWS else "all"
        src = src if src in core.SOURCES else "all"
        keep = dict(q=q, sort=None if sort == "new" else sort, view=None if view == "all" else view, src=None if src == "all" else src)
        with core.connect() as c:
            rows, total, page, pages = search_page(c, q, page, sort, view, src=src)
            ptags = core.tags_for_posts(c, [r["id"] for r in rows])
            twords = core.title_words(c, q) if q else []
        return tpl.TemplateResponse(request, "index.html", {
            "posts": rows, "ptags": ptags, "total": total, "q": q, "title_words": twords, "page": page, "pages": pages, "sort": sort, "view": view, "views": core.VIEWS,
            "src": src, "sources": core.SOURCES, "here": page_url("/", page, **keep),
            "post_qs": list_qs(q, sort, view, src), "jump_action": "/",
            "prev_url": page_url("/", page - 1, **keep) if page > 1 else None,
            "next_url": page_url("/", page + 1, **keep) if page < pages else None})

    @app.post("/searches/save")
    def search_save(name: str = Form(...), url: str = Form(...)):
        with core.connect() as c:
            try:
                core.save_search(c, name, url)
            except ValueError as e:
                raise HTTPException(400, str(e))
        return RedirectResponse(safe_next(url), 303)

    @app.post("/searches/delete")
    def search_delete(url: str = Form(...), next: str = Form("/")):
        with core.connect() as c:
            core.delete_search(c, url)
        return RedirectResponse(safe_next(next), 303)

    @app.get("/post/{pid}")
    def post(request: Request, pid: int, q: str = "", sort: str = "new", view: str = "all", src: str = "all"):
        sort = sort if sort in core.SORTS else "new"
        view = view if view in core.VIEWS else "all"
        src = src if src in core.SOURCES else "all"
        with core.connect() as c:
            prev_id, next_id = core.neighbors(c, pid, q, sort, view, src)
            p = c.execute("SELECT * FROM posts WHERE id=?", (pid,)).fetchone()
            if not p:
                raise HTTPException(404)
            if not p["seen_at"]:
                core.see_posts(c, [pid])
            tags = core.post_tags(c, pid)
            files = core.post_files(c, pid)
            dups = c.execute("""SELECT o.*, d.dist FROM dup_flags d JOIN posts o ON o.id = CASE WHEN d.a=? THEN d.b ELSE d.a END
                WHERE (d.a=? OR d.b=?) AND d.status='open' ORDER BY d.dist""", (pid, pid, pid)).fetchall()
        qs = list_qs(q, sort, view, src)
        return tpl.TemplateResponse(request, "post.html", {"p": p, "tags": tags, "files": files, "dups": dups,
            "prev_url": f"/post/{prev_id}{qs}" if prev_id else None, "next_url": f"/post/{next_id}{qs}" if next_id else None,
            "list_url": "/" + qs})

    @app.post("/post/{pid}/tags")
    def edit_tags(pid: int, tags: str = Form(""), title: str = Form("")):
        with core.connect() as c:
            if c.execute("UPDATE posts SET title=? WHERE id=?", (title, pid)).rowcount == 0:
                raise HTTPException(404, "that post is gone")
            core.set_tags(c, pid, tags.split())
        return RedirectResponse(f"/post/{pid}", 303)

    @app.post("/post/{pid}/favorite")
    def toggle_favorite(pid: int):
        with core.connect() as c:
            c.execute("UPDATE posts SET favorite=1-favorite WHERE id=?", (pid,))
        return RedirectResponse(f"/post/{pid}", 303)

    @app.post("/post/{pid}/file/{sha}/delete")
    def delete_one_file(pid: int, sha: str):
        with core.connect() as c:
            try:
                core.remove_file(c, pid, sha)
            except ValueError as e:
                raise HTTPException(400, str(e))
        return RedirectResponse(f"/post/{pid}", 303)

    @app.post("/post/{pid}/delete")
    def delete(pid: int, next: str = Form("/")):
        with core.connect() as c:
            core.delete_post(c, pid)
        return RedirectResponse(safe_next(next), 303)

    @app.post("/post/{pid}/dup/{other}/{action}")
    def dup_action(pid: int, other: int, action: str):
        a, b = sorted((pid, other))
        with core.connect() as c:
            if action == "dismiss":      # not a duplicate: keep both, stop flagging
                c.execute("UPDATE dup_flags SET status='dismissed' WHERE a=? AND b=?", (a, b))
            elif action == "merge":      # pid is the copy: its tags and favorite go to `other`, then pid is deleted
                if core.resolve_duplicate(c, other, pid):
                    return RedirectResponse(f"/post/{other}", 303)
            else:
                raise HTTPException(404)
        return RedirectResponse(f"/post/{pid}", 303)

    @app.get("/tagging")
    def tagging(request: Request, skip: int = 0, order: str = "new"):
        """Tag one by one: the posts of the "Needs tags" filter, one at a time, Enter saves and shows the next."""
        order = "old" if order == "old" else "new"
        with core.connect() as c:
            left = c.execute(f"SELECT COUNT(*) FROM posts p WHERE {core.UNTAGGED_SQL}").fetchone()[0]
            skip = max(0, min(skip, max(0, left - 1)))
            p = c.execute(f"""SELECT * FROM posts p WHERE {core.UNTAGGED_SQL}
                ORDER BY COALESCE(p.posted, p.created) {'ASC' if order == 'old' else 'DESC'}, p.id {'ASC' if order == 'old' else 'DESC'}
                LIMIT 1 OFFSET ?""", (skip,)).fetchone()
            files = core.post_files(c, p["id"]) if p else []
            ptags = core.post_tags(c, p["id"]) if p else []
        return tpl.TemplateResponse(request, "tagging.html", {"p": p, "files": files, "ptags": ptags, "left": left,
                                                              "skip": skip, "order": order})

    @app.post("/tagging/{pid}")
    def tagging_save(pid: int, add: str = Form("")):
        names = add.split()
        if not names:
            raise HTTPException(400, "type at least one tag")
        with core.connect() as c:
            found, _ = core.bulk_tags(c, [pid], names)
            if not found:
                raise HTTPException(404, "that post is gone")
            tags = [r["name"] for r in core.post_tags(c, pid)]
        return JSONResponse({"ok": True, "tags": tags})

    @app.post("/posts/bulk-merge")
    def post_bulk_merge(ids: list[int] = Form([]), next: str = Form("/")):
        with core.connect() as c:
            pid = core.merge_posts(c, ids) if len(ids) > 1 else None
        if pid is None:
            raise HTTPException(400, "pick at least two posts to merge")
        return RedirectResponse(f"/post/{pid}", 303)

    @app.post("/posts/bulk-tags")
    def post_bulk_tags(ids: list[int] = Form([]), add: str = Form(""), remove: str = Form(""), next: str = Form("/")):
        if not ids or not (add.split() or remove.split()):
            raise HTTPException(400, "pick posts and type at least one tag to add or remove")
        with core.connect() as c:
            core.bulk_tags(c, ids, add.split(), remove.split())
        return RedirectResponse(safe_next(next), 303)

    @app.post("/posts/bulk-delete")
    def post_bulk_delete(ids: list[int] = Form([]), next: str = Form("/")):
        for pid in ids:
            with core.connect() as c:
                core.delete_post(c, pid)
        return RedirectResponse(safe_next(next), 303)
