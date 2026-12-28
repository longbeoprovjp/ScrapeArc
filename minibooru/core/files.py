"""Files: storing pictures and videos by content hash, thumbnails, file sizes, saving a post."""

import hashlib
import mimetypes
import shutil
import subprocess
from pathlib import Path
from uuid import uuid4

from .. import similar
from .base import base_dir
from .tags import add_tags, UPLOAD_TAG


# ---------- ingest ----------
def video_thumb(src: Path, out: Path):
    """Best effort: grab a frame with ffmpeg and read the size with ffprobe. Returns (w, h) or (None, None)."""
    if not shutil.which("ffmpeg"):
        return None, None
    out.parent.mkdir(exist_ok=True)
    try:
        for ts in ("1", "0"):  # short clips have no frame at 1s
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", ts, "-i", str(src), "-frames:v", "1",
                            "-vf", "scale=320:320:force_original_aspect_ratio=decrease", str(out)],
                           check=False, timeout=60, stdin=subprocess.DEVNULL)
            if out.exists() and out.stat().st_size:
                break
        probe = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                                "stream=width,height", "-of", "csv=p=0", str(src)],
                               capture_output=True, text=True, timeout=30).stdout.strip().split(",")
        return int(probe[0]), int(probe[1])
    except (subprocess.SubprocessError, ValueError, IndexError):
        return None, None


def note_size(c, base: Path, sha: str, ext: str) -> None:
    """Remember a stored file's size (files never change, so once is enough)."""
    f = base / "files" / sha[:2] / f"{sha}.{ext}"
    if f.exists():
        c.execute("INSERT OR IGNORE INTO file_sizes VALUES (?, ?)", (sha, f.stat().st_size))


def fill_file_sizes(connect, base: Path, log=lambda m: None) -> int:
    """Sizes for files stored before sizes were kept (once, in the background; small batches)."""
    with connect() as c:
        todo = c.execute("""SELECT sha256, ext FROM posts WHERE sha256 NOT IN (SELECT sha256 FROM file_sizes)
                            UNION SELECT sha256, ext FROM post_media WHERE sha256 NOT IN (SELECT sha256 FROM file_sizes)""").fetchall()
    for i in range(0, len(todo), 500):
        with connect() as c:
            for sha, ext in todo[i:i + 500]:
                note_size(c, base, sha, ext)
    if todo:
        log(f"file sizes: noted {len(todo)} existing file(s)")
    return len(todo)


def _store(path: Path, base: Path):
    """Copy a media file into the store and make its thumbnail. Returns (sha, ext, mime, width, height, existed)."""
    mime = mimetypes.guess_type(path.name)[0] or ""
    if not mime.startswith(("image/", "video/")) or mime == "image/svg+xml":   # SVG can carry script
        raise ValueError(f"unsupported file type: {path.name}")
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    sha = h.hexdigest()
    ext = path.suffix.lower().lstrip(".")
    dest = base / "files" / sha[:2] / f"{sha}.{ext}"
    if dest.exists() and dest.stat().st_size == path.stat().st_size:
        return sha, ext, mime, None, None, True
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.parent / f".{sha}.{uuid4().hex}.part"
    try:
        shutil.copyfile(path, tmp)
        tmp.replace(dest)   # only a complete copy gets the final name
    finally:
        tmp.unlink(missing_ok=True)
    width = height = None
    if mime.startswith("image/"):
        try:
            from PIL import Image
            with Image.open(dest) as im:
                width, height = im.size
                th = im.convert("RGB")
                th.thumbnail((320, 320))
                (base / "thumbs").mkdir(exist_ok=True)
                th.save(base / "thumbs" / f"{sha}.jpg", quality=82)
        except Exception:
            dest.unlink(missing_ok=True)
            raise ValueError(f"unreadable image: {path.name}")
    else:
        width, height = video_thumb(dest, base / "thumbs" / f"{sha}.jpg")
    return sha, ext, mime, width, height, False


def ingest(c, path, tags=(), title="", source="", data=None, posted=None):
    """Store a media file. Returns (post_id, 'new' | 'duplicate'). Duplicates get tags merged.
    posted: 'YYYY-MM-DD HH:MM:SS' UTC, when the post was uploaded on the original site (optional)."""
    path = Path(path)
    base = base_dir(data)
    sha, ext, mime, width, height, _ = _store(path, base)
    note_size(c, base, sha, ext)
    row = c.execute("SELECT id FROM posts WHERE sha256=? UNION ALL SELECT post_id FROM post_media WHERE sha256=? LIMIT 1",
                    (sha, sha)).fetchone()   # also inside multi-file posts (e.g. merged ones)
    if row:
        if c.execute("SELECT source FROM posts WHERE id=?", (row[0],)).fetchone()[0] != "upload":
            tags = [t for t in tags if (t if isinstance(t, str) else t[0]) != UPLOAD_TAG]   # a scraped post stays unmarked
        add_tags(c, row[0], tags)
        if posted:
            c.execute("UPDATE posts SET posted=? WHERE id=? AND posted IS NULL", (posted, row[0]))
        return row[0], "duplicate"
    cur = c.execute("INSERT INTO posts(sha256, ext, mime, width, height, title, source, posted) VALUES (?,?,?,?,?,?,?,?)",
                    (sha, ext, mime, width, height, title, source, posted))
    add_tags(c, cur.lastrowid, tags)
    similar.check_file(c, cur.lastrowid, base, sha, ext, mime)
    return cur.lastrowid, "new"


def add_media(c, post_id: int, path, data=None) -> bool:
    """Attach one more picture/video to an existing post. False if the post already has that exact file."""
    path = Path(path)
    base = base_dir(data)
    sha, ext, mime, width, height, existed = _store(path, base)
    note_size(c, base, sha, ext)
    if c.execute("SELECT 1 FROM posts WHERE id=? AND sha256=?", (post_id, sha)).fetchone() or \
       c.execute("SELECT 1 FROM post_media WHERE post_id=? AND sha256=?", (post_id, sha)).fetchone():
        return False
    if existed:   # file already stored for another post: reuse its size info
        r = c.execute("SELECT width, height FROM posts WHERE sha256=? UNION ALL SELECT width, height FROM post_media WHERE sha256=?",
                      (sha, sha)).fetchone()
        width, height = (r[0], r[1]) if r else (None, None)
    pos = c.execute("SELECT COALESCE(MAX(pos), 0) + 1 FROM post_media WHERE post_id=?", (post_id,)).fetchone()[0]
    c.execute("INSERT INTO post_media VALUES (?,?,?,?,?,?,?)", (post_id, pos, sha, ext, mime, width, height))
    similar.check_file(c, post_id, base, sha, ext, mime)
    return True


def post_files(c, pid: int):
    """Every file of a post, first one first: [{sha, ext, mime, w, h, url, thumb}]."""
    p = c.execute("SELECT sha256, ext, mime, width, height FROM posts WHERE id=?", (pid,)).fetchone()
    if not p:
        return []
    rows = [tuple(p)] + [tuple(r) for r in c.execute(
        "SELECT sha256, ext, mime, width, height FROM post_media WHERE post_id=? ORDER BY pos", (pid,))]
    return [{"sha": s, "ext": e, "mime": m, "w": w, "h": h, "is_image": m.startswith("image/"),
             "url": f"/files/{s[:2]}/{s}.{e}", "thumb": f"/thumbs/{s}.jpg"} for s, e, m, w, h in rows]


def file_sha(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def is_deleted_file(c, sha: str) -> bool:
    return c.execute("SELECT 1 FROM deleted_media WHERE sha256=?", (sha,)).fetchone() is not None


def heic_to_jpeg(path: Path) -> Path:
    """iPhone photos (HEIC/HEIF) -> JPEG, since most browsers can't show HEIC. Other files are returned unchanged."""
    path = Path(path)
    if path.suffix.lower() not in (".heic", ".heif"):
        return path
    try:
        import pillow_heif
        from PIL import Image, ImageOps
        pillow_heif.register_heif_opener()
        with Image.open(path) as im:
            exif = im.getexif()
            im = ImageOps.exif_transpose(im).convert("RGB")   # turn the picture the way the phone held it
        if exif:
            exif[0x0112] = 1   # orientation is now applied
        out = path.with_suffix(".jpg")
        im.save(out, "JPEG", quality=92, exif=exif.tobytes() if exif else b"")
        return out
    except Exception as e:   # unreadable: let the normal checks reject it
        print(f"HEIC conversion failed: {type(e).__name__}", flush=True)
        return path
