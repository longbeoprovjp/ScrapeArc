"""The "Save to ..." bookmark and toolbar button: saving a post from a page open in your own browser."""
import io
import json
import os
import re
import tempfile
import zipfile
from pathlib import Path

from fastapi import HTTPException, Query, Request, Response
from PIL import Image

from .. import clip, core, scraper


def register(app, ctx):
    tpl, brand, icon_file = ctx.tpl, ctx.brand, ctx.icon_file

    # ---------- save a post from a site you are logged in to (bookmarklet + popup) ----------
    @app.get("/clip/bookmarklet")
    def clip_bookmarklet(request: Request):
        return tpl.TemplateResponse(request, "clip_bookmarklet.html", {})

    @app.get("/clip/extension.zip")
    def clip_extension(request: Request, app_url: str = Query("", alias="app")):
        """The "Save to ..." toolbar button for Brave/Chrome/Edge: runs the same code as the bookmark, with this
        install's name and icon. It may only touch the tab it is clicked on (activeTab), nothing else."""
        origin = app_url.rstrip("/") or f"{request.url.scheme}://{request.url.netloc}"
        if not re.fullmatch(r"https?://[A-Za-z0-9.\-\[\]:]+", origin):
            raise HTTPException(400, "app must be this app's address, like http://host:8090")
        name = brand["name"]
        runner = (Path(__file__).parent.parent / "templates" / "_clip_runner.js").read_text()
        manifest = {"manifest_version": 3, "name": f"Save to {name}", "version": "1.0",
                    "description": f"Saves the post you are looking at to {name} ({origin}), with your own login.",
                    "permissions": ["activeTab", "scripting"],
                    "icons": {str(n): f"icon-{n}.png" for n in (16, 32, 48, 128)},
                    "action": {"default_title": f"Save to {name}", "default_icon": {str(n): f"icon-{n}.png" for n in (16, 32, 48)}},
                    "background": {"service_worker": "background.js"}}
        background = (runner + "\nconst APP = " + json.dumps(origin) + ";\n"
                      "chrome.action.onClicked.addListener(tab => {\n"
                      "  if (!tab.id || !/^https?:/.test(tab.url || '')) return;   /* not on browser pages */\n"
                      "  chrome.scripting.executeScript({target: {tabId: tab.id}, world: 'MAIN', func: mbClipRun, args: [APP]});\n"
                      "});\n")
        buf = io.BytesIO()
        with Image.open(icon_file("icon-192.png")) as im, zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            im = im.convert("RGBA")
            for n in (16, 32, 48, 128):
                out = io.BytesIO()
                im.resize((n, n), Image.LANCZOS).save(out, "PNG")
                z.writestr(f"save-to-app/icon-{n}.png", out.getvalue())
            z.writestr("save-to-app/manifest.json", json.dumps(manifest, indent=2, ensure_ascii=False))
            z.writestr("save-to-app/background.js", background)
        fname = re.sub(r"[^A-Za-z0-9]+", "-", f"save-to-{name}").strip("-").lower() or "save-to-app"
        return Response(buf.getvalue(), media_type="application/zip",
                        headers={"Content-Disposition": f'attachment; filename="{fname}.zip"'})

    @app.get("/clip")
    def clip_page(request: Request):
        with core.connect() as c:
            types = core.tag_types(c)
        return tpl.TemplateResponse(request, "clip.html", {"types": types})

    @app.post("/clip/parse")
    async def clip_parse(request: Request):
        body = await request.body()
        if len(body) > clip.MAX_HTML + 4096:
            raise HTTPException(413, "page too large")
        try:
            data = json.loads(body)
            with core.connect() as c:
                return clip.parse(c, str(data.get("html", "")), str(data.get("url", "")))
        except (ValueError, AttributeError) as e:
            raise HTTPException(400, f"could not read that page: {e}")

    @app.post("/clip/save")
    async def clip_save(request: Request):
        form = await request.form(max_files=200, max_part_size=4 * 1024 * 1024)
        try:
            meta = json.loads(str(form.get("meta", "")))
            url = str(meta.get("url", ""))
            with core.connect() as c:
                tags = clip.clean_tags(meta.get("tags"), core.type_names(c))
            missing = [u for u in meta.get("missing", []) if isinstance(u, str) and u.startswith(("http://", "https://"))][:100]
        except (ValueError, AttributeError) as e:
            raise HTTPException(400, f"bad request: {e}")
        cap = int(os.environ.get("MINIBOORU_MAX_MB", 300)) * 1024 * 1024
        with tempfile.TemporaryDirectory() as tmp:
            files = []
            for i, part in enumerate(v for k, v in form.multi_items() if k == "files" and hasattr(v, "read")):
                d = Path(tmp) / f"b{i}"
                d.mkdir()
                raw = await part.read(cap + 1)
                if len(raw) > cap:
                    raise HTTPException(413, "a file is larger than the size limit")
                ext = Path(part.filename or "").suffix.lower()
                if ext not in scraper.MEDIA_EXT:
                    ext = {"image/jpeg": ".jpg", "image/png": ".png", "image/gif": ".gif", "image/webp": ".webp",
                           "video/mp4": ".mp4", "video/webm": ".webm", "video/quicktime": ".mov"}.get(
                               (part.content_type or "").split(";")[0].strip().lower(), "")
                if not ext:
                    continue   # not a picture or video
                (d / f"file{ext}").write_bytes(raw)
                files.append(d / f"file{ext}")
            try:
                with core.connect() as c:
                    return clip.save(c, url, str(meta.get("title", ""))[:300], meta.get("posted"), tags, files, Path(tmp), missing)
            except ValueError as e:
                raise HTTPException(400, str(e))
