"""Helpers for the web routes: login sessions, page links and search URLs, sizes, watch rows."""
import hashlib
import hmac
import os
import secrets
import time
from datetime import date
from urllib.parse import urlencode

from fastapi import HTTPException

from .. import core, scraper, watcher

SESSION_DAYS = 30
PLACEHOLDER_PASSWORDS = ("change-me-to-something-long", "change-me")
_fails: list[float] = []     # recent failed logins (global: behind Docker every client looks like the same IP)


MIN_PASSWORD = 8
_HASH_ROUNDS = 600_000
_auth: dict = {"hash": None}   # the password chosen in the app (a salted hash), loaded by load_password()


def env_password() -> str | None:
    """A password from MINIBOORU_PASSWORD (the settings file) always wins over one chosen in the app."""
    return os.environ.get("MINIBOORU_PASSWORD") or None


def load_password() -> None:
    with core.connect() as c:
        _auth["hash"] = core.get_setting(c, "password_hash")


def tailscale_users() -> set[str]:
    """MINIBOORU_TAILSCALE_USERS: Tailscale logins (comma-separated) that count as signed in when the request comes
    through `tailscale serve`, which adds a Tailscale-User-Login header. Only set it when the app's port can be reached
    by nothing but tailscale serve (e.g. "127.0.0.1:8090:8090" in docker-compose.yml): anything that can reach the
    port directly could write that header itself."""
    return {u.strip().lower() for u in os.environ.get("MINIBOORU_TAILSCALE_USERS", "").split(",") if u.strip()}


def tailscale_ok(headers) -> bool:
    users = tailscale_users()
    return bool(users) and headers.get("tailscale-user-login", "").strip().lower() in users


def password_on() -> bool:
    return bool(env_password() or _auth["hash"])


def password_from_env() -> bool:
    return bool(env_password())


def _hash(pw: str, salt: bytes, rounds: int = _HASH_ROUNDS) -> str:
    return hashlib.pbkdf2_hmac("sha256", pw.encode(), salt, rounds).hex()


def check_password(pw: str) -> bool:
    env = env_password()
    if env:
        return secrets.compare_digest(pw.encode(), env.encode())
    stored = _auth["hash"]
    if not stored:
        return False
    try:
        _, rounds, salt, digest = stored.split("$")
        return hmac.compare_digest(_hash(pw, bytes.fromhex(salt), int(rounds)), digest)
    except ValueError:
        return False


def password_problem(pw: str, again: str) -> str:
    """Why this new password can't be used, or "" when it's fine."""
    if len(pw) < MIN_PASSWORD:
        return f"Use at least {MIN_PASSWORD} characters."
    if pw != again:
        return "The two passwords differ."
    if pw.strip() in PLACEHOLDER_PASSWORDS:
        return "Pick your own password, not the example one."
    return ""


def set_password(pw: str) -> None:
    """Store a salted hash of the password; everyone else is logged out (the session key depends on it)."""
    salt = secrets.token_bytes(16)
    value = f"pbkdf2_sha256${_HASH_ROUNDS}${salt.hex()}${_hash(pw, salt)}"
    with core.connect() as c:
        core.set_setting(c, "password_hash", value)
    _auth["hash"] = value


def _session_key() -> bytes:
    """Random secret kept in the data folder, mixed with the password so changing the password logs everyone out."""
    f = core.DATA / ".session_key"
    if not f.exists():
        f.write_bytes(secrets.token_bytes(32))
        f.chmod(0o600)
    return hmac.new(f.read_bytes(), (env_password() or _auth["hash"] or "").encode(), "sha256").digest()


def make_session() -> str:
    exp = str(int(time.time()) + SESSION_DAYS * 86400)
    return exp + "." + hmac.new(_session_key(), exp.encode(), "sha256").hexdigest()


def valid_session(token: str | None) -> bool:
    try:
        exp, sig = (token or "").split(".", 1)
        good = hmac.new(_session_key(), exp.encode(), "sha256").hexdigest()
        return hmac.compare_digest(sig, good) and int(exp) > time.time()
    except ValueError:
        return False


LOGIN_PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover"><link rel="manifest" href="/manifest.webmanifest"><meta name="apple-mobile-web-app-capable" content="yes"><meta name="mobile-web-app-capable" content="yes"><meta name="apple-mobile-web-app-status-bar-style" content="black-translucent"><meta name="theme-color" content="#1e3a8a"><meta name="apple-mobile-web-app-title" content="{name}"><link rel="icon" href="/favicon.ico?v={iv}" sizes="any"><link rel="icon" type="image/png" href="/brand/favicon-64.png?v={iv}"><link rel="apple-touch-icon" href="/brand/apple-touch-icon.png?v={iv}">
<title>{name} login</title><style>
:root{color-scheme:light dark}body{margin:0;min-height:100vh;display:grid;place-items:center;font:16px system-ui,sans-serif;background:#f6f6f9;color:#1c1c1e}
@media(prefers-color-scheme:dark){body{background:#141416;color:#e8e8ea}}
form{width:min(340px,90vw);padding:24px;border-radius:14px;background:#8881;border:1px solid #8884;display:flex;flex-direction:column;gap:12px}
h1{margin:0;font-size:20px}input,button{font:inherit;padding:10px 12px;border-radius:8px;border:1px solid #8886}
button{background:#2f6fed;color:#fff;border:0;cursor:pointer}.err{color:#e5484d;margin:0}</style></head><body>
<form method="post" action="/login"><h1>{name}</h1>{error}
<input type="hidden" name="next" value="{next}"><input type="password" name="password" placeholder="Password" autofocus required>
<button>Log in</button></form></body></html>"""


def safe_next(url: str, default: str = "/") -> str:
    """Only allow redirects to paths on this site."""
    return url if url.startswith("/") and not url.startswith("//") else default


LETTERS = "abcdefghijklmnopqrstuvwxyz0123456789"
BG_MAX_BYTES = 20 * 1024 * 1024


def letter_groups(rows):
    """Tags -> [(section id, label, [tags])] in the order a-z, 0-9, then '#' (id 'etc') for anything else
    (symbols, other scripts). Empty sections are left out."""
    groups: dict[str, list] = {}
    for r in rows:
        first = (r["name"][:1] or "#").lower()
        groups.setdefault(first if first in LETTERS else "#", []).append(r)
    return [("etc" if k == "#" else k, k.upper(), groups[k]) for k in [*LETTERS, "#"] if k in groups]


def page_url(base: str, page: int, **params) -> str:
    params = {k: v for k, v in params.items() if v}
    if page > 1:
        params["page"] = page
    return base + ("?" + urlencode(params) if params else "")


def list_qs(q: str, sort: str, view: str, src: str = "all") -> str:
    """Query string that tells a post page which list it was opened from, so Prev/Next follow that list."""
    params = {k: v for k, v in (("q", q), ("sort", None if sort == "new" else sort), ("view", None if view == "all" else view),
                                ("src", None if src == "all" else src)) if v}
    return "?" + urlencode(params) if params else ""


def search_page(c, q: str, page: int, sort: str, view: str, per: int = core.PER_PAGE, src: str = "all"):
    """core.search with the page number clamped to 1..last page (a typed page past the end shows the last page)."""
    rows, total = core.search(c, q, max(page, 1), per=per, sort=sort, view=view, src=src)
    pages = max(1, -(-total // per))
    if page > pages or page < 1:
        page = min(max(page, 1), pages)
        rows, total = core.search(c, q, page, per=per, sort=sort, view=view, src=src)
    return rows, total, page, pages


def human_size(n: float) -> str:
    """1536 -> '1.5 KB', 3.2e9 -> '3.2 GB'."""
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024


def read_stop(mode: str, count: int, until_text: str):
    """The 'stop after N posts' or 'stop at a date' choice -> (limit, until_iso, human text). Raises 400 on a bad date."""
    if mode == "date":
        d = scraper.parse_user_date(until_text)
        if d is None:
            raise HTTPException(400, f"Could not read \"{until_text}\" as a date. Try 03/15/2024, 2024-03-15 or Mar 15, 2024.")
        if d > date.today():
            raise HTTPException(400, f"{scraper.describe_date(d)} is in the future. Pick a day in the past.")
        return watcher.SAFETY_LIMIT, d.isoformat(), f"posts dated before {scraper.describe_date(d)}"
    n = max(1, min(count, 5000))
    return n, "", f"{n} imported posts"


def watch_rows(c) -> list[dict]:
    now, out = time.time(), []
    for w in c.execute("SELECT * FROM watches ORDER BY id"):
        d = dict(w)
        d["state"] = ("running" if watcher.running_wid == w["id"] else "paused" if not w["enabled"]
                      else "queued" if w["next_run"] <= now else "waiting")
        d["in_min"] = max(1, -(-int(w["next_run"] - now) // 60))
        d["failing"] = w["fails"] >= core.FAIL_RUNS
        d["stop_text"] = (f"back to {scraper.describe_date(date.fromisoformat(w['until']))}" if w["until"]
                          else f"up to {w['max_posts']} new posts")
        out.append(d)
    return out
