"""Duplicates: sure duplicates in bulk, and possible ones side by side."""
import re

from fastapi import Form, Request
from fastapi.responses import RedirectResponse

from .. import core


def register(app, ctx):
    tpl = ctx.tpl

    @app.get("/dups/sure")
    def dups_sure(request: Request, done: int = -1):
        """Pairs that are certainly the same picture, resolved all at once after a look at a sample."""
        with core.connect() as c:
            pairs = core.sure_duplicates(c, detail=True)
            open_total = c.execute("SELECT COUNT(*) FROM dup_flags WHERE status='open'").fetchone()[0]
            sample = []
            for keep, drop, sha in pairs[:30]:
                k, d = (dict(c.execute("SELECT id, sha256, width, height, source FROM posts WHERE id=?", (i,)).fetchone())
                        for i in (keep, drop))
                files = core.post_files(c, keep)
                f = next((x for x in files if x["sha"] == sha), files[0])
                k.update(sha256=f["sha"], width=f["w"], height=f["h"], nfiles=len(files))   # show the matching picture
                sample.append({"keep": k, "drop": d})
        return tpl.TemplateResponse(request, "dups_sure.html", {"count": len(pairs), "sample": sample,
                                                                 "digest": core.pairs_digest(pairs),
                                                                 "open_total": open_total, "done": done})

    @app.post("/dups/sure")
    def dups_sure_resolve(expect: int = Form(...), seen: str = Form("")):
        """Resolve every sure pair. `expect` is the count the page showed: if more appeared since, the person hasn't
        seen them, so nothing is done. Small transactions, so a running scrape isn't held up."""
        with core.connect() as c:
            pairs = core.sure_duplicates(c)
        if len(pairs) > expect or (seen and seen != core.pairs_digest(pairs)):
            return RedirectResponse("/dups/sure", 303)
        done = 0
        for i in range(0, len(pairs), 50):
            with core.connect() as c:
                c.execute("BEGIN IMMEDIATE")
                still = set(core.sure_duplicates(c))
                done += sum(core.resolve_duplicate(c, keep, drop) for keep, drop in pairs[i:i + 50]
                            if (keep, drop) in still)
        print(f"sure duplicates: resolved {done} of {len(pairs)} pairs", flush=True)
        return RedirectResponse(f"/dups/sure?done={done}", 303)

    @app.get("/dups/review")
    def dups_review(request: Request, skip: int = 0):
        """Possible duplicates one pair at a time, side by side, with one-key choices."""
        skip = max(0, skip)
        with core.connect() as c:
            total = c.execute("SELECT COUNT(*) FROM dup_flags WHERE status='open'").fetchone()[0]
            skip = min(skip, max(0, total - 1))
            row = c.execute("SELECT a, b, dist FROM dup_flags WHERE status='open' ORDER BY dist, a, b LIMIT 1 OFFSET ?",
                            (skip,)).fetchone()
            sides = []
            if row:
                for pid in (row["a"], row["b"]):
                    p = c.execute("SELECT * FROM posts WHERE id=?", (pid,)).fetchone()
                    files = core.post_files(c, pid)
                    host = re.sub(r"^https?://(www\.)?", "", p["source"] or "").split("/")[0]
                    sides.append({"p": p, "files": files, "tags": core.post_tags(c, pid), "host": host,
                                  "pixels": (p["width"] or 0) * (p["height"] or 0)})
        match = None
        if sides:   # open each side on its picture closest to the other side (a multi-file post's match may be its 5th)
            with core.connect() as c:
                match = core.closest_files(c, sides[0]["files"], sides[1]["files"])
            for i, s_ in enumerate(sides):
                s_["sel"] = match[i] if match else 0
        hint = None
        if sides:   # a nudge only: the bigger picture, then the one with more files, then more tags
            score = [(s["pixels"], len(s["files"]), len(s["tags"])) for s in sides]
            if score[0] != score[1]:
                hint = 0 if score[0] > score[1] else 1
        return tpl.TemplateResponse(request, "dups.html", {"sides": sides, "dist": row["dist"] if row else None,
                                                           "total": total, "skip": skip, "hint": hint,
                                                           "matched": bool(match)})
