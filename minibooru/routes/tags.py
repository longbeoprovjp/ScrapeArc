"""Tags: the list, types, categories, aliases, implications and blocked tags."""
from urllib.parse import quote

from fastapi import Form, HTTPException, Request
from fastapi.responses import RedirectResponse

from .. import core
from .helpers import letter_groups, list_qs, page_url, safe_next, search_page


def register(app, ctx):
    tpl = ctx.tpl

    @app.get("/tags/suggest")
    def tags_suggest(q: str = ""):
        """Tags for the search box as you type: names starting with what you typed first, then ones containing it,
        most-used first."""
        word = core.normalize_tag(q.lstrip("-"))[:40]
        if not word:
            return []
        like = word.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        sql = """SELECT t.name, cat.color, (SELECT COUNT(*) FROM post_tags pt WHERE pt.tag_id=t.id) AS n
                 FROM tags t JOIN categories cat ON cat.name=t.category WHERE t.name LIKE ? ESCAPE '\\'
                 ORDER BY n DESC, t.name LIMIT 8"""
        with core.connect() as c:
            rows = c.execute(sql, (like + "%",)).fetchall()
            if len(rows) < 8:
                seen = {r["name"] for r in rows}
                rows += [r for r in c.execute(sql, ("%" + like + "%",)).fetchall() if r["name"] not in seen][:8 - len(rows)]
        return [{"name": r["name"], "color": r["color"], "n": r["n"]} for r in rows if r["n"]]

    @app.get("/tags")
    def tag_list(request: Request):
        with core.connect() as c:
            rows = c.execute("""SELECT t.id, t.name, t.category, cat.color, COUNT(pt.post_id) n
                FROM tags t JOIN categories cat ON cat.name=t.category
                LEFT JOIN post_tags pt ON pt.tag_id=t.id GROUP BY t.id ORDER BY t.name COLLATE NOCASE""").fetchall()
            aliases = c.execute("SELECT a.alias, t.name FROM aliases a JOIN tags t ON t.id=a.tag_id").fetchall()
            imps = c.execute("""SELECT a.name, b.name FROM implications i
                JOIN tags a ON a.id=i.tag_id JOIN tags b ON b.id=i.implies_id""").fetchall()
            blocked = [r[0] for r in c.execute("SELECT name FROM blocked_tags ORDER BY name")]
            types = core.tag_types(c)
            rule = core.tag_rule(c)
        sections = [(k, color, letter_groups([r for r in rows if r["category"] == k])) for k, color in types]
        return tpl.TemplateResponse(request, "tags.html", {
            "sections": sections, "cats": [k for k, _ in types], "types": types, "rule": rule,
            "other": core.OTHER, "blocked": blocked, "aliases": aliases, "imps": imps})

    def _type_action(fn):
        with core.connect() as c:
            try:
                fn(c)
            except ValueError as e:
                raise HTTPException(400, str(e))
        return RedirectResponse("/tags#types", 303)

    @app.post("/tags/types/add")
    def tag_type_add(name: str = Form(""), color: str = Form("")):
        return _type_action(lambda c: core.add_type(c, name, color or None))

    @app.post("/tags/types/edit")
    def tag_type_edit(name: str = Form(...), new_name: str = Form(""), color: str = Form("")):
        return _type_action(lambda c: core.edit_type(c, name, new_name or None, color or None))

    @app.post("/tags/types/delete")
    def tag_type_delete(name: str = Form(...)):
        return _type_action(lambda c: core.delete_type(c, name))

    @app.post("/tags/rule")
    def tag_rule_set(first: str = Form(core.OTHER), middle: str = Form(core.OTHER), last: str = Form(core.OTHER)):
        return _type_action(lambda c: core.set_tag_rule(c, first, middle, last))

    @app.post("/tags/bulk-category")
    def tag_bulk_category(names: list[str] = Form([]), category: str = Form(...)):
        cat = category.strip().lower()
        with core.connect() as c:
            if cat not in core.type_names(c):
                raise HTTPException(400, "no such tag type")
            for n in names:
                tid = core.lookup_tag(c, n)
                if tid is not None:
                    c.execute("UPDATE tags SET category=? WHERE id=?", (cat, tid))
        return RedirectResponse("/tags", 303)

    @app.post("/tags/category")
    def set_category(name: str = Form(...), category: str = Form(...), next: str = Form("")):
        with core.connect() as c:
            tid = core.lookup_tag(c, name)
            if category not in core.type_names(c):
                raise HTTPException(400, "no such tag type")
            if tid is not None:
                c.execute("UPDATE tags SET category=? WHERE id=?", (category, tid))
                name = c.execute("SELECT name FROM tags WHERE id=?", (tid,)).fetchone()[0]
                return RedirectResponse(safe_next(next, "/tag/" + quote(name)) if next else "/tag/" + quote(name), 303)
        return RedirectResponse("/tags", 303)

    @app.get("/tag/{name}")
    def tag_page(request: Request, name: str, page: int = 1, sort: str = "new", view: str = "all", src: str = "all", q: str = ""):
        sort = sort if sort in core.SORTS else "new"
        view = view if view in core.VIEWS else "all"
        src = src if src in core.SOURCES else "all"
        vp, srcp = (None if view == "all" else view), (None if src == "all" else src)
        with core.connect() as c:
            tid = core.lookup_tag(c, name)
            if tid is None:
                raise HTTPException(404, "no such tag")
            t = c.execute("SELECT t.*, cat.color FROM tags t JOIN categories cat ON cat.name=t.category WHERE t.id=?", (tid,)).fetchone()
            q = " ".join(w for w in q.split() if w.lower().startswith("res:"))   # only the resolution word applies here
            query = f"{t['name']} {q}".strip()
            rows, total, page, pages = search_page(c, query, page, sort, view, src=src)
            ptags = core.tags_for_posts(c, [r["id"] for r in rows])
            cats = core.type_names(c)
            aliases = [r[0] for r in c.execute("SELECT alias FROM aliases WHERE tag_id=?", (tid,))]
            implies = [r[0] for r in c.execute("SELECT b.name FROM implications i JOIN tags b ON b.id=i.implies_id WHERE i.tag_id=?", (tid,))]
        base, sp = "/tag/" + quote(t["name"]), (None if sort == "new" else sort)
        return tpl.TemplateResponse(request, "tag.html", {
            "t": t, "posts": rows, "ptags": ptags, "total": total, "page": page, "pages": pages, "cats": cats, "aliases": aliases,
            "implies": implies, "sort": sort, "view": view, "views": core.VIEWS, "src": src, "sources": core.SOURCES,
            "q": q, "here": page_url(base, page, q=q or None, sort=sp, view=vp, src=srcp),
            "post_qs": list_qs(query, sort, view, src), "jump_action": base,
            "prev_url": page_url(base, page - 1, q=q or None, sort=sp, view=vp, src=srcp) if page > 1 else None,
            "next_url": page_url(base, page + 1, q=q or None, sort=sp, view=vp, src=srcp) if page < pages else None})

    @app.post("/tag/{name}/delete")
    def tag_delete(name: str, block: str = Form(""), next: str = Form("")):
        with core.connect() as c:
            core.delete_tag(c, name, block=bool(block))
        return RedirectResponse(safe_next(next, "/tags") if next else "/tags", 303)

    @app.post("/tags/bulk-delete")
    def tag_bulk_delete(names: list[str] = Form([]), block: str = Form("")):
        with core.connect() as c:
            for n in names:
                core.delete_tag(c, n, block=bool(block))
        return RedirectResponse("/tags", 303)

    @app.post("/tags/unblock")
    def tag_unblock(name: str = Form(...)):
        with core.connect() as c:
            c.execute("DELETE FROM blocked_tags WHERE name=?", (name,))
        return RedirectResponse("/tags", 303)

    @app.post("/tags/alias")
    def alias(alias: str = Form(...), target: str = Form(...)):
        with core.connect() as c:
            try:
                core.add_alias(c, alias, target)
            except ValueError as e:
                raise HTTPException(400, str(e))
        return RedirectResponse("/tags", 303)

    @app.post("/tags/implication")
    def implication(tag: str = Form(...), implies: str = Form(...)):
        with core.connect() as c:
            try:
                core.add_implication(c, tag, implies)
            except ValueError as e:
                raise HTTPException(400, str(e))
        return RedirectResponse("/tags", 303)
