"""Signing in and out, and the first-run setup page."""
import html
import secrets
import time

from fastapi import File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse

from .. import core
from .helpers import BG_MAX_BYTES, LOGIN_PAGE, SESSION_DAYS, _fails, make_session, safe_next


def register(app, ctx):
    tpl, brand, refresh_brand, password = ctx.tpl, ctx.brand, ctx.refresh_brand, ctx.password

    def login_page(nxt: str, error: str = "", status: int = 200):
        err = f'<p class="err">{html.escape(error)}</p>' if error else ""
        page = LOGIN_PAGE.replace("{name}", html.escape(brand["name"])).replace("{iv}", str(brand["icon_v"]))
        return HTMLResponse(page.replace("{error}", err).replace("{next}", html.escape(safe_next(nxt), quote=True)), status)

    @app.get("/login")
    def login_form(next: str = "/"):
        return login_page(next)

    @app.post("/login")
    def login(password_in: str = Form("", alias="password"), next: str = Form("/")):
        now = time.time()
        _fails[:] = [t for t in _fails if now - t < 300]
        if len(_fails) >= 5:
            return login_page(next, "Too many wrong attempts. Wait a few minutes.", 429)
        if not password or not secrets.compare_digest(password_in.encode(), password.encode()):
            _fails.append(now)
            time.sleep(1)
            return login_page(next, "Wrong password.", 401)
        resp = RedirectResponse(safe_next(next), 303)
        resp.set_cookie("mb_session", make_session(), max_age=SESSION_DAYS * 86400, httponly=True, samesite="lax")
        return resp

    @app.post("/logout")
    def logout():
        resp = RedirectResponse("/login", 303)
        resp.delete_cookie("mb_session")
        return resp

    @app.get("/setup")
    def setup_form(request: Request, next: str = "/"):
        return tpl.TemplateResponse(request, "setup.html", {"next": safe_next(next), "default_name": core.DEFAULT_NAME})

    @app.post("/setup")
    async def setup_save(name: str = Form(""), next: str = Form("/"), icon: UploadFile | None = File(None),
                         types: str = Form("")):
        try:
            clean = core.clean_site_name(name or core.DEFAULT_NAME)
            type_list = [t for t in (x.strip() for x in types.replace("\n", ",").split(",")) if t]
            type_list = list(dict.fromkeys(core.clean_type_name(t) for t in type_list if t.lower() != core.OTHER))
            raw = await icon.read(BG_MAX_BYTES + 1) if icon is not None and icon.filename else b""
            if len(raw) > BG_MAX_BYTES:
                raise ValueError("picture too large (20 MB max)")
            if raw:
                core.set_icon(raw)
        except ValueError as e:
            raise HTTPException(400, str(e))
        with core.connect() as c:
            core.set_setting(c, "site_name", clean)
            core.set_tag_types(c, type_list)
            if core.get_setting(c, "bg_dim") is None:
                core.set_setting(c, "bg_dim", core.NEW_INSTALL_DIM)
        refresh_brand()
        return RedirectResponse(safe_next(next), 303)
