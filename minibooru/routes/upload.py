"""Uploading files, and the phone shortcut that uploads with its own key."""
import shutil
import tempfile
from pathlib import Path

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse, PlainTextResponse, RedirectResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from .. import core


def register(app, ctx):
    tpl = ctx.tpl

    @app.get("/upload/shortcut")
    def shortcut_page(request: Request):
        with core.connect() as c:
            key = core.upload_key(c)
        return tpl.TemplateResponse(request, "shortcut.html", {"key": key})

    @app.post("/upload/shortcut/new-key")
    def shortcut_new_key():
        with core.connect() as c:
            core.upload_key(c, new=True)
        return RedirectResponse("/upload/shortcut", 303)

    @app.post("/upload")
    async def upload(request: Request):
        """One post per file, or (together) one post holding all the files in the order picked.

        The upload window sends big selections in small chunks (ajax=1, JSON answer); for "one post" the later chunks
        name the post the first one made (into=<id>). Empty files (iPhone Safari sends those when it can't get a photo,
        e.g. one still in iCloud) are skipped and reported instead of failing the whole batch."""
        try:
            form = await request.form(max_files=1000)
        except StarletteHTTPException as e:   # body the server can't read: log why (no names), for debugging phones
            print(f"upload refused: {e.detail} (body {request.headers.get('content-length', '?')} bytes, "
                  f"{request.headers.get('user-agent', '?')[:80]})", flush=True)
            raise
        if not any(k == "files" for k, _ in form.multi_items()):
            print(f"upload without files (body {request.headers.get('content-length', '?')} bytes, "
                  f"{request.headers.get('user-agent', '?')[:80]})", flush=True)
        tags, title, together = (str(form.get(k, "")) for k in ("tags", "title", "together"))
        ajax = form.get("ajax") == "1"
        keyed = getattr(request.state, "key_upload", False)   # from the iPhone Shortcut: answer in plain text
        parts = [v for k, v in form.multi_items() if k == "files" and hasattr(v, "read")]
        pid, added, dup, bad = None, 0, 0, []   # dup: files already in the archive (same contents)
        empty = ["(no name)" for k, v in form.multi_items() if k == "files" and not hasattr(v, "read")]  # nameless empty slot
        with core.connect() as c, tempfile.TemporaryDirectory() as tmp:
            into = str(form.get("into", ""))
            if together and into:
                row = c.execute("SELECT id FROM posts WHERE id=?", (into,)).fetchone() if into.isdigit() else None
                if not row:
                    raise HTTPException(404, "The post these files belong to is gone (deleted meanwhile?). Nothing from this part was added.")
                pid = row[0]
            for i, f in enumerate(parts):
                dest = Path(tmp) / str(i) / (Path(f.filename or "").name or "upload")
                dest.parent.mkdir()
                with open(dest, "wb") as out:
                    shutil.copyfileobj(f.file, out, 1 << 20)
                if not dest.stat().st_size:
                    empty.append(f.filename or "(no name)")
                    continue
                dest = core.heic_to_jpeg(dest)
                sha = core.file_sha(dest)
                known = c.execute("SELECT 1 FROM posts WHERE sha256=? UNION ALL SELECT 1 FROM post_media WHERE sha256=? LIMIT 1",
                                  (sha, sha)).fetchone()
                try:
                    if together and pid is not None:
                        core.add_media(c, pid, dest)
                    else:
                        pid, _ = core.ingest(c, dest, tags.split() + [core.UPLOAD_TAG], title=title or dest.stem, source="upload")
                    added += 1
                    dup += bool(known)
                except ValueError as e:
                    if not (ajax or keyed):
                        raise HTTPException(400, str(e))
                    bad.append(f.filename or "(no name)")
        if ajax:
            return JSONResponse({"post": pid, "added": added, "dup": dup, "empty": empty, "bad": bad})
        if keyed:   # the Shortcut shows this text as its notification
            bits = ([f"{added - dup} new"] if added - dup else []) + ([f"{dup} already in the archive"] if dup else []) \
                + ([f"{len(empty)} didn't arrive (still in iCloud?)"] if empty else []) \
                + ([f"{len(bad)} not a picture or video"] if bad else [])
            return PlainTextResponse(", ".join(bits) or "Nothing arrived", status_code=200 if added else 400)
        if not added:
            raise HTTPException(400, "No files arrived: the browser sent the form without them. On an iPhone this "
                                     "happens when photos are still in iCloud or the selection is too big. Try fewer at once.")
        return RedirectResponse(f"/post/{pid}" if together and pid else "/", 303)
