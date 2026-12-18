"""Signing in and out, and the first-run setup page."""
import html
import time

from fastapi import File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse

from .. import core
from .helpers import (BG_MAX_BYTES, LOGIN_PAGE, MIN_PASSWORD, SESSION_DAYS, _fails, check_password, make_session,
                      password_from_env, password_on, password_problem, safe_next, set_password)


def register(app, ctx):
    tpl, brand, refresh_brand = ctx.tpl, ctx.brand, ctx.refresh_brand

    def logged_in(resp):
        resp.set_cookie("mb_session", make_session(), max_age=SESSION_DAYS * 86400, httponly=True, samesite="lax")
        return resp

    def login_page(nxt: str, error: str = "", status: int = 200):
        err = f'<p class="err">{html.escape(error)}</p>' if error else ""
        page = LOGIN_PAGE.replace("{name}", html.escape(brand["name"])).replace("{iv}", str(brand["icon_v"]))
        return HTMLResponse(page.replace("{error}", err).replace("{next}", html.escape(safe_next(nxt), quote=True)), status)

    @app.get("/login")
    def login_form(next: str = "/"):
        if not password_on():                 # nothing to log in with yet: the first-run page picks the password
            return RedirectResponse(safe_next(next), 303)
        return login_page(next)

    @app.post("/login")
    def login(password_in: str = Form("", alias="password"), next: str = Form("/")):
        now = time.time()
        _fails[:] = [t for t in _fails if now - t < 300]
        if len(_fails) >= 5:
            return login_page(next, "Too many wrong attempts. Wait a few minutes.", 429)
        if not check_password(password_in):
            _fails.append(now)
            time.sleep(1)
            return login_page(next, "Wrong password.", 401)
        return logged_in(RedirectResponse(safe_next(next), 303))

    @app.post("/logout")
    def logout():
        resp = RedirectResponse("/login", 303)
        resp.delete_cookie("mb_session")
        return resp

    @app.get("/setup")
    def setup_form(request: Request, next: str = "/", error: str = "", status: int = 200):
        return tpl.TemplateResponse(request, "setup.html", {
            "next": safe_next(next), "default_name": core.DEFAULT_NAME, "error": error,
            "ask_password": not password_on(), "min_password": MIN_PASSWORD}, status_code=status)

    @app.post("/setup")
    async def setup_save(request: Request, name: str = Form(""), next: str = Form("/"),
                         icon: UploadFile | None = File(None), types: str = Form(""),
                         new_password: str = Form(""), again: str = Form("")):
        choose = not password_on()            # only ever once: after this, changing it needs the old one (/password)
        if choose:
            problem = password_problem(new_password, again)
            if problem:
                return setup_form(request, next, problem, 400)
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
        resp = RedirectResponse(safe_next(next), 303)
        if choose:
            set_password(new_password)
            logged_in(resp)                   # whoever chose it stays logged in
        return resp

    @app.get("/password")
    def password_form(request: Request, error: str = "", done: bool = False, status: int = 200):
        return tpl.TemplateResponse(request, "password.html", {
            "error": error, "done": done, "has_password": password_on(), "from_env": password_from_env(),
            "min_password": MIN_PASSWORD}, status_code=status)

    @app.post("/password")
    def password_save(request: Request, current: str = Form(""), new_password: str = Form(""), again: str = Form("")):
        if password_from_env():
            return password_form(request, "This password is set in the settings file (MINIBOORU_PASSWORD).", status=400)
        now = time.time()
        _fails[:] = [t for t in _fails if now - t < 300]
        if len(_fails) >= 5:
            return password_form(request, "Too many wrong attempts. Wait a few minutes.", status=429)
        if password_on() and not check_password(current):
            _fails.append(now)
            time.sleep(1)
            return password_form(request, "The current password is wrong.", status=401)
        problem = password_problem(new_password, again)
        if problem:
            return password_form(request, problem, status=400)
        set_password(new_password)            # every other device is logged out
        return logged_in(RedirectResponse("/password?done=1", 303))
