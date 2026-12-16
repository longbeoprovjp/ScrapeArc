"""The app's name, icon and backgrounds."""

import re
from pathlib import Path

from .base import base_dir
from .settings import get_setting, set_setting


# ---------- settings and branding (each install picks its own name and icon) ----------
DEFAULT_NAME = "ScrapeArc"


ICON_FILES = ("icon-128.png", "icon-192.png", "apple-touch-icon.png", "favicon-64.png", "favicon.ico")


def upload_key(c, new: bool = False) -> str:
    """Secret that lets the iPhone Shortcut upload without logging in (only /upload accepts it)."""
    key = get_setting(c, "upload_key")
    if new or not key:
        import secrets
        key = secrets.token_urlsafe(24)
        set_setting(c, "upload_key", key)
    return key


def clean_site_name(name: str) -> str:
    name = re.sub(r"\s+", " ", str(name or "")).strip()
    if not name:
        raise ValueError("the name can't be empty")
    if len(name) > 40:
        raise ValueError("the name can be at most 40 characters")
    return name


def make_icon_set(im, dest: Path) -> None:
    """Every icon size the app uses, from one picture (center-cropped to a square)."""
    from PIL import Image, ImageDraw, ImageOps
    im = ImageOps.exif_transpose(im).convert("RGB")
    side = min(im.size)
    im = im.crop(((im.width - side) // 2, (im.height - side) // 2, (im.width + side) // 2, (im.height + side) // 2))
    dest.mkdir(parents=True, exist_ok=True)

    def sized(n):
        return im.resize((n, n), Image.LANCZOS)

    def rounded(n, r):
        out = sized(n).convert("RGBA")
        m = Image.new("L", (n * 4, n * 4), 0)
        ImageDraw.Draw(m).rounded_rectangle([0, 0, n * 4 - 1, n * 4 - 1], r * 4, fill=255)
        out.putalpha(m.resize((n, n), Image.LANCZOS))
        return out

    tmp = {}
    tmp["icon-128.png"] = sized(128)              # header (rounded by CSS)
    tmp["icon-192.png"] = sized(192)
    tmp["apple-touch-icon.png"] = sized(180)      # iPhone rounds it itself
    tmp["favicon-64.png"] = rounded(64, 14)
    for name, img in tmp.items():
        img.save(dest / (name + ".tmp"), "PNG")
    rounded(64, 14).save(dest / "favicon.ico.tmp", "ICO", sizes=[(16, 16), (32, 32), (48, 48), (64, 64)])
    for name in ICON_FILES:
        (dest / (name + ".tmp")).replace(dest / name)


def branding_dir(data=None) -> Path:
    return base_dir(data) / "branding"


def set_icon(raw: bytes, data=None) -> None:
    from io import BytesIO
    from PIL import Image
    try:
        with Image.open(BytesIO(raw)) as im:
            im.load()
            make_icon_set(im, branding_dir(data))
    except (OSError, Image.DecompressionBombError) as e:
        raise ValueError(f"not a usable picture: {e}")


def reset_icon(data=None) -> None:
    for name in ICON_FILES:
        (branding_dir(data) / name).unlink(missing_ok=True)


def brand_info(c, data=None) -> dict:
    """{name, configured, icon_v}: icon_v is 0 for the built-in icon, else a version for cache busting."""
    name = get_setting(c, "site_name")
    custom = branding_dir(data) / "icon-128.png"
    try:   # how much the background is darkened by default (new installs: enough to keep text readable)
        dim = min(max(float(get_setting(c, "bg_dim", "0")), 0.0), 0.8)
    except ValueError:
        dim = 0.0
    iid = get_setting(c, "install_id")
    return {"name": name or DEFAULT_NAME, "configured": name is not None, "dim": dim,
            "theme_key": f"mb-theme-{iid}" if iid else "mb-theme",   # older installs keep their saved colours
            "icon_v": int(custom.stat().st_mtime) if custom.exists() else 0}


# ---------- backgrounds (one for desktop, one for phones; shared by every device) ----------
BG_SLOTS = ("desktop", "mobile")


def background_path(slot: str, data=None) -> Path:
    if slot not in BG_SLOTS:
        raise ValueError("background is 'desktop' or 'mobile'")
    return base_dir(data) / "backgrounds" / f"{slot}.jpg"


def set_background(slot: str, raw: bytes, data=None) -> None:
    """Store a background picture (re-encoded as JPEG, at most 2560px, so any odd upload ends up a plain image)."""
    from io import BytesIO
    from PIL import Image, ImageOps
    dest = background_path(slot, data)
    try:
        with Image.open(BytesIO(raw)) as im:
            im = ImageOps.exif_transpose(im).convert("RGB")
            im.thumbnail((2560, 2560))
            dest.parent.mkdir(parents=True, exist_ok=True)
            tmp = dest.with_suffix(".tmp")
            im.save(tmp, "JPEG", quality=85)
            tmp.replace(dest)
    except (OSError, Image.DecompressionBombError) as e:
        raise ValueError(f"not a usable picture: {e}")


NEW_INSTALL_DIM = "0.5"   # new installs fade a background picture you add this much, so text over it stays readable


def background_versions(data=None) -> dict:
    """{slot: version} for the backgrounds that are set (version changes when the picture does, for cache busting)."""
    out = {}
    for slot in BG_SLOTS:
        p = background_path(slot, data)
        if p.exists():
            out[slot] = int(p.stat().st_mtime)
    return out
