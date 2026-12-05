"""The Stats page (sizes are cached briefly: measuring a big archive takes a while)."""
import os
import shutil
import time

from fastapi import Request

from .. import core
from .helpers import human_size


def register(app, ctx):
    tpl, disk_cache, low_space = ctx.tpl, ctx.disk_cache, ctx.low_space

    def data_size() -> dict:
        """Bytes used by pictures/videos and thumbnails (walking 30,000+ files takes a moment: kept for 10 minutes)."""
        if disk_cache.get("at", 0) > time.time() - 600:
            return disk_cache
        out = {}
        for part in ("files", "thumbs", "trash"):
            total, stack = 0, [core.DATA / part]
            while stack:
                try:
                    with os.scandir(stack.pop()) as it:
                        for e in it:
                            if e.is_dir(follow_symlinks=False):
                                stack.append(e.path)
                            elif e.is_file(follow_symlinks=False):
                                total += e.stat(follow_symlinks=False).st_size
                except OSError:
                    pass
            out[part] = total
        db = core.DATA / "db.sqlite"
        out["db"] = db.stat().st_size if db.exists() else 0
        du = shutil.disk_usage(core.DATA)
        out.update(free=du.free, disk=du.total, at=time.time())
        disk_cache.clear()
        disk_cache.update(out)
        return out

    @app.get("/stats")
    def stats(request: Request):
        with core.connect() as c:
            one = lambda sql, *a: c.execute(sql, a).fetchone()[0]
            files = """SELECT mime FROM posts UNION ALL SELECT mime FROM post_media"""
            nums = {"posts": one("SELECT COUNT(*) FROM posts"),
                    "files": one(f"SELECT COUNT(*) FROM ({files})"),
                    "videos": one(f"SELECT COUNT(*) FROM ({files}) WHERE mime LIKE 'video/%'"),
                    "tags": one("SELECT COUNT(DISTINCT tag_id) FROM post_tags"),
                    "fav": one("SELECT COUNT(*) FROM posts WHERE favorite=1"),
                    "dups": one("SELECT COUNT(*) FROM dup_flags WHERE status='open'"),
                    "bookmarked": one(f"SELECT COUNT(*) FROM posts p WHERE {core.BOOKMARK_SQL}"),
                    "week": one("SELECT COUNT(*) FROM posts WHERE created >= datetime('now', '-7 days')"),
                    "runs": one("SELECT COUNT(*) FROM scrape_runs"),
                    "imported": one("SELECT COALESCE(SUM(new), 0) FROM scrape_runs")}
            nums["pictures"] = nums["files"] - nums["videos"]
            months = c.execute("""SELECT substr(COALESCE(posted, created), 1, 7) AS m, COUNT(*) AS n FROM posts
                                  GROUP BY m ORDER BY m DESC LIMIT 24""").fetchall()[::-1]
            days = c.execute("""SELECT substr(created, 1, 10) AS d, COUNT(*) AS n FROM posts
                                WHERE created >= date('now', '-13 days') GROUP BY d ORDER BY d""").fetchall()
            top = c.execute("""SELECT t.name, cat.color, COUNT(*) AS n FROM post_tags pt JOIN tags t ON t.id=pt.tag_id
                               JOIN categories cat ON cat.name=t.category WHERE t.name != ?
                               GROUP BY pt.tag_id ORDER BY n DESC LIMIT 24""", (core.UPLOAD_TAG,)).fetchall()
            last = c.execute("SELECT * FROM scrape_runs ORDER BY id DESC LIMIT 1").fetchone()
        disk = data_size()
        with core.connect() as c:
            bin_n = c.execute("SELECT COUNT(*) FROM trash").fetchone()[0]
        per_post = (disk["files"] / nums["posts"]) if nums["posts"] else 0
        return tpl.TemplateResponse(request, "stats.html", {
            "n": nums, "months": months, "mmax": max([r["n"] for r in months] or [1]), "days": days,
            "dmax": max([r["n"] for r in days] or [1]), "top": top, "last": last, "disk": disk,
            "posts_left": int(disk["free"] / per_post) if per_post else None, "size": human_size,
            "bin_n": bin_n, "low": low_space()})
