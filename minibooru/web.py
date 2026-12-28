"""FastAPI web UI. Set MINIBOORU_PASSWORD to require HTTP Basic auth (user: admin)."""
import os
import secrets
import shutil
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlencode

from starlette.exceptions import HTTPException as StarletteHTTPException
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, PlainTextResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from . import core, scraper, similar, themes, watcher
from .routes import account, branding, clipping, dups, gallery, news, scrape, stats, tags, trash, upload
from .routes.helpers import PLACEHOLDER_PASSWORDS, _fails, load_password, password_on, tailscale_ok, valid_session


LOCKED_PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="refresh" content="30"><title>Archive locked</title><style>body{font:16px/1.5 system-ui,sans-serif;background:#14171d;
color:#e8eaed;max-width:34em;margin:12vh auto;padding:0 16px}code{background:#262b35;padding:2px 6px;border-radius:4px}</style></head>
<body><h1>🔒 The archive's data is locked</h1><p>The data folder is missing or empty: the server was probably restarted
and its encrypted drive isn't unlocked or mounted yet, so the archive can't be shown. Nothing was changed.</p>
<p>Unlock and mount the drive on the server. This page checks again by itself every 30 seconds.</p></body></html>"""


def locked_app(scheduler: bool = False) -> FastAPI:
    """The data folder isn't the real archive (see core.data_ready): answer every request with a clear page and write
    nothing. While serving, stop after a minute so Docker restarts the container: only a fresh start sees the folder
    once it's unlocked (a running container keeps the empty folder it started with)."""
    app = FastAPI(docs_url=None, redoc_url=None)
    print(f"data folder {core.DATA} is not unlocked (no {core.DATA_MARKER}): showing the 'locked' page, "
          "checking again in 60 s", flush=True)
    if scheduler:
        threading.Timer(60, lambda: os._exit(3)).start()

    @app.api_route("/{path:path}", methods=["GET", "POST", "HEAD"])
    def locked(path: str):
        return HTMLResponse(LOCKED_PAGE, 503, headers={"Retry-After": "30"})
    return app


LOW_SPACE = 15 * 1024 ** 3   # warn on the gallery and Stats below this much free space where the data lives


def low_space():
    """Free bytes on the data folder's drive when it's running low, else None."""
    try:
        free = shutil.disk_usage(core.DATA).free
    except OSError:
        return None
    return free if free < LOW_SPACE else None


def create_app(scheduler: bool = False) -> FastAPI:
    if not core.data_ready():
        return locked_app(scheduler)

    core.DATA.mkdir(parents=True, exist_ok=True)

    (core.DATA / "files").mkdir(exist_ok=True)

    (core.DATA / "thumbs").mkdir(exist_ok=True)

    app = FastAPI(docs_url=None, redoc_url=None)

    password = os.environ.get("MINIBOORU_PASSWORD")

    if password and password.strip() in PLACEHOLDER_PASSWORDS:
        raise SystemExit("MINIBOORU_PASSWORD is still the example value: set your own password (in docker-compose.yml, or .env.minibooru if you build from source)")

    load_password()                       # or one chosen on the first-run page (stored as a salted hash)

    jobs: dict[str, dict] = {}

    brand: dict = {}                      # this install's name and icon version (shown on every page)

    def refresh_brand():
        with core.connect() as c:
            brand.update(core.brand_info(c))

    refresh_brand()
    with core.connect() as c:
        core.start_news(c)

    skip_setup = bool(os.environ.get("MINIBOORU_SKIP_SETUP"))

    if scheduler:
        watcher.start()
        threading.Thread(target=similar.backfill, args=(core.connect, core.DATA, print), daemon=True).start()
        threading.Thread(target=core.fill_file_sizes, args=(core.connect, core.DATA, print), daemon=True).start()

        def empty_old_bin():   # at start, then daily: Bin entries older than core.TRASH_DAYS go for good
            while True:
                try:
                    with core.connect() as c:
                        n = core.purge_trash(c)
                    if n:
                        print(f"bin: removed {n} post(s) deleted over {core.TRASH_DAYS} days ago", flush=True)
                except Exception as e:
                    print(f"bin clean-up failed: {type(e).__name__}", flush=True)
                time.sleep(86400)
        threading.Thread(target=empty_old_bin, daemon=True).start()

    @app.middleware("http")
    async def first_run_setup(request: Request, call_next):
        # registered before login_required, so it runs after it: only logged-in visitors get here.
        # A new install asks for its name (and icon) once, before showing anything else.
        p = request.url.path
        if (not brand.get("configured") and not skip_setup and request.method == "GET" and p != "/setup"
                and not p.startswith(("/static/", "/brand/", "/files/", "/thumbs/", "/background/")) and p not in ("/login", "/favicon.ico", "/manifest.webmanifest")):
            dest = p + ("?" + request.url.query if request.url.query else "")
            return RedirectResponse("/setup?" + urlencode({"next": dest}), 303)
        return await call_next(request)

    @app.middleware("http")
    async def login_required(request: Request, call_next):
        # every page, file and thumbnail needs the session cookie that /login hands out
        # the app icon is public so the login page and the browser tab can show it
        public = (request.url.path in ("/login", "/favicon.ico", "/manifest.webmanifest")   # phones read the manifest before login
                  or request.url.path.startswith(("/static/", "/brand/")))
        key = request.headers.get("x-upload-key")
        if key is not None and request.method == "POST" and request.url.path == "/upload":
            # the iPhone Shortcut: a key instead of the login cookie, for this one route only
            now = time.time()
            _fails[:] = [t for t in _fails if now - t < 300]
            if len(_fails) >= 5:
                return PlainTextResponse("Too many wrong keys. Wait a few minutes.", status_code=429)
            with core.connect() as c:
                good = core.get_setting(c, "upload_key")
            if not good or not secrets.compare_digest(key.encode(), good.encode()):
                _fails.append(now)
                return PlainTextResponse("Wrong upload key: copy it again from the Shortcut page.", status_code=401)
            request.state.key_upload = True
            return await call_next(request)
        if password_on() and not public and not valid_session(request.cookies.get("mb_session")) \
                and not tailscale_ok(request.headers):   # signed in through Tailscale (MINIBOORU_TAILSCALE_USERS)
            if request.method == "GET":
                dest = request.url.path + ("?" + request.url.query if request.url.query else "")
                return RedirectResponse("/login?" + urlencode({"next": dest}), 303)
            return PlainTextResponse("login required", status_code=401)
        return await call_next(request)

    @app.middleware("http")
    async def same_origin_only(request: Request, call_next):
        # minimal CSRF guard: browsers send Origin on cross-site POSTs
        if request.method == "POST":
            origin = request.headers.get("origin")
            if origin and origin.split("://", 1)[-1] != request.headers.get("host"):
                return PlainTextResponse("cross-origin POST refused", status_code=403)
        return await call_next(request)

    @app.middleware("http")
    async def safety_headers(request: Request, call_next):
        resp = await call_next(request)
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")   # a file is only ever what its type says
        resp.headers.setdefault("X-Frame-Options", "DENY")             # no other site can show the app in a frame
        resp.headers.setdefault("Referrer-Policy", "same-origin")       # links out don't reveal the app's address
        if request.url.path.startswith(("/files/", "/thumbs/", "/background/", "/brand/", "/bin/thumbs/")):
            resp.headers["Content-Security-Policy"] = "sandbox"          # stored media can never run script
        return resp

    tpl = Jinja2Templates(directory=Path(__file__).parent / "templates")

    tpl.env.globals["auth_on"] = password_on

    tpl.env.filters["duration"] = scraper.fmt_duration

    tpl.env.globals["bg_versions"] = core.background_versions

    tpl.env.globals["brand"] = brand

    tpl.env.globals["theme_cfg"] = themes.config()

    tpl.env.globals["low_space"] = low_space
    tpl.env.globals["sort_labels"] = core.SORT_LABELS
    tpl.env.globals["res_bands"] = {k: v[0] for k, v in core.RES_BANDS.items()}

    def failing():
        with core.connect() as c:
            return core.failing_watches(c)

    tpl.env.globals["failing_watches"] = failing

    def saved_searches():
        with core.connect() as c:
            return core.saved_searches(c)

    def new_posts():
        with core.connect() as c:
            return core.new_posts(c)

    tpl.env.globals["new_posts"] = new_posts                # the count next to New posts
    tpl.env.globals["new_at"] = core.new_at

    def new_among(posts):
        with core.connect() as c:
            return core.new_among(c, [p["id"] for p in posts])

    def seen_rule():
        with core.connect() as c:
            return core.seen_rule(c)
    tpl.env.globals.update(new_among=new_among, seen_rule=seen_rule, seen_rules=core.SEEN_RULES)
    tpl.env.globals["saved_searches"] = saved_searches      # the sidebar (_side.html)
    tpl.env.globals["search_link"] = core.search_link
    tpl.env.globals["side_views"] = core.VIEWS

    @app.exception_handler(StarletteHTTPException)   # the wider class: also addresses that match no page at all
    async def friendly_errors(request: Request, exc: HTTPException):
        if request.method == "GET" and exc.status_code == 404 and request.url.path.startswith(("/files/", "/thumbs/")):
            return PlainTextResponse("not found", status_code=404)
        resp = tpl.TemplateResponse(request, "error.html", {"message": exc.detail, "missing": exc.detail == "Not Found"}, status_code=exc.status_code)
        for k, v in (exc.headers or {}).items():
            resp.headers[k] = v
        return resp

    # static mounts sit behind the same app-level auth dependency
    app.mount("/files", StaticFiles(directory=core.DATA / "files"), name="files")

    app.mount("/thumbs", StaticFiles(directory=core.DATA / "thumbs"), name="thumbs")

    app.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"), name="static")   # app icons

    ctx = SimpleNamespace(tpl=tpl, brand=brand, refresh_brand=refresh_brand, jobs=jobs,
                          scheduler=scheduler, disk_cache={}, low_space=low_space)
    for group in (account, branding, clipping, gallery, news, trash, upload, stats, tags, dups, scrape):
        group.register(app, ctx)
    return app




app = create_app() if os.environ.get("MINIBOORU_EAGER") else None
