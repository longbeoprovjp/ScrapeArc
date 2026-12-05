"""The app's name and icon, the home-screen manifest, and the desktop/phone backgrounds."""
from pathlib import Path

from fastapi import File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse

from .. import core
from .helpers import BG_MAX_BYTES


def register(app, ctx):
    tpl, brand, refresh_brand = ctx.tpl, ctx.brand, ctx.refresh_brand

    def icon_file(name: str) -> Path:
        custom = core.branding_dir() / name
        return custom if custom.exists() else Path(__file__).parent.parent / "static" / name

    @app.get("/manifest.webmanifest", include_in_schema=False)
    def manifest():
        """Lets phones install the app on the home screen (full screen, this install's name and icon)."""
        v = brand["icon_v"]
        return JSONResponse({
            "name": brand["name"], "short_name": brand["name"][:12], "start_url": "/", "scope": "/", "id": "/",
            "display": "standalone", "background_color": "#0a1224", "theme_color": "#1e3a8a",
            "icons": [{"src": f"/brand/icon-192.png?v={v}", "sizes": "192x192", "type": "image/png", "purpose": "any"},
                      {"src": f"/brand/apple-touch-icon.png?v={v}", "sizes": "180x180", "type": "image/png"}]},
            media_type="application/manifest+json")

    @app.get("/favicon.ico", include_in_schema=False)
    def favicon():
        return FileResponse(icon_file("favicon.ico"), media_type="image/x-icon")

    @app.get("/brand/{name}", include_in_schema=False)
    def brand_icon(name: str):
        if name not in core.ICON_FILES:
            raise HTTPException(404)
        return FileResponse(icon_file(name), media_type="image/x-icon" if name.endswith(".ico") else "image/png")

    @app.get("/customize")
    def customize_screen(request: Request):
        with core.connect() as c:
            sample, _ = core.search(c, "", per=3)       # a few of your own posts for the preview
        return tpl.TemplateResponse(request, "customize.html", {"sample": sample})

    @app.post("/settings/name")
    def settings_name(name: str = Form("")):
        try:
            clean = core.clean_site_name(name)
        except ValueError as e:
            raise HTTPException(400, str(e))
        with core.connect() as c:
            core.set_setting(c, "site_name", clean)
        refresh_brand()
        return {"ok": True, "name": clean}

    @app.post("/settings/icon")
    async def settings_icon(file: UploadFile = File(...)):
        raw = await file.read(BG_MAX_BYTES + 1)
        if len(raw) > BG_MAX_BYTES:
            raise HTTPException(413, "picture too large (20 MB max)")
        try:
            core.set_icon(raw)
        except ValueError as e:
            raise HTTPException(400, str(e))
        refresh_brand()
        return {"ok": True, "icon_v": brand["icon_v"]}

    @app.post("/settings/icon/reset")
    def settings_icon_reset():
        core.reset_icon()
        refresh_brand()
        return {"ok": True, "icon_v": brand["icon_v"]}

    @app.get("/background/{slot}")
    def background(slot: str):
        try:
            p = core.background_path(slot)
        except ValueError:
            raise HTTPException(404)
        if not p.exists():
            raise HTTPException(404)
        return FileResponse(p, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=31536000"})  # URL carries ?v=

    @app.post("/background/{slot}")
    async def background_set(slot: str, file: UploadFile = File(...)):
        raw = await file.read(BG_MAX_BYTES + 1)
        if len(raw) > BG_MAX_BYTES:
            raise HTTPException(413, "picture too large (20 MB max)")
        try:
            core.set_background(slot, raw)
        except ValueError as e:
            raise HTTPException(400, str(e))
        return {"ok": True, "versions": core.background_versions()}

    @app.post("/background/{slot}/clear")
    def background_clear(slot: str):
        try:
            core.background_path(slot).unlink(missing_ok=True)
        except ValueError:
            raise HTTPException(404)
        return {"ok": True, "versions": core.background_versions()}

    ctx.icon_file = icon_file
