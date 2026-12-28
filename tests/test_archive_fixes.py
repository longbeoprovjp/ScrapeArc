"""Regression tests for file storage, the Bin, look-alikes, pagination and post navigation."""
import shutil

import pytest
from PIL import Image

from minibooru import core, scraper, similar
from minibooru.core.search import SORTS, neighbors


@pytest.fixture
def data(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "DATA", tmp_path / "data")
    monkeypatch.delenv("MINIBOORU_PASSWORD", raising=False)
    return tmp_path


def make(c, tmp, name, color, tags=(), source=""):
    Image.new("RGB", (60, 40), color).save(tmp / f"{name}.png")
    return core.ingest(c, tmp / f"{name}.png", list(tags), title=name, source=source)[0]


def stored(sha, ext="png"):
    return core.DATA / "files" / sha[:2] / f"{sha}.{ext}"


def test_restore_after_shared_extra_removed(data):
    with core.connect() as c:
        a = make(c, data, "a", "red")
        b = make(c, data, "b", "green")
        path = data / "extra.png"
        Image.new("RGB", (30, 30), "blue").save(path)
        assert core.add_media(c, a, path)
        assert core.add_media(c, b, path)
        sha = core.file_sha(path)
        assert core.delete_post(c, a)
        tid = c.execute("SELECT id FROM trash WHERE post_id=?", (a,)).fetchone()[0]
        assert stored(sha).exists()   # B still uses it
        core.remove_file(c, b, sha)
        assert not stored(sha).exists()
        assert (core.DATA / "trash" / "files" / sha[:2] / f"{sha}.png").exists()
        assert (core.DATA / "trash" / "thumbs" / f"{sha}.jpg").exists()
        back = core.restore_post(c, tid)
        assert sha in [f["sha"] for f in core.post_files(c, back)]
        assert stored(sha).read_bytes() == path.read_bytes()
        assert (core.DATA / "thumbs" / f"{sha}.jpg").exists()


def test_ingest_replaces_cut_off_copy(data):
    with core.connect() as c:
        path = data / "a.png"
        Image.new("RGB", (60, 40), "red").save(path)
        dest = stored(core.file_sha(path))
        dest.parent.mkdir(parents=True, exist_ok=True)
        contents = path.read_bytes()
        dest.write_bytes(contents[:len(contents) // 2])
        core.ingest(c, path, [])
        assert dest.read_bytes() == contents
        assert not list(dest.parent.glob("*.part"))


def test_failed_copy_leaves_no_file(data, monkeypatch):
    def cut_off(src, dst):
        contents = src.read_bytes()
        dst.write_bytes(contents[:len(contents) // 2])
        raise OSError("disk full")

    with core.connect() as c:
        path = data / "a.png"
        Image.new("RGB", (60, 40), "red").save(path)
        dest = stored(core.file_sha(path))
        monkeypatch.setattr(shutil, "copyfile", cut_off)
        with pytest.raises(OSError, match="disk full"):
            core.ingest(c, path, [])
        assert not dest.exists()
        assert not list(dest.parent.glob("*.part"))


def test_remove_file_rechecks_only_open_flags(data, monkeypatch):
    with core.connect() as c:
        a = make(c, data, "a", "red")
        b = make(c, data, "b", "green")
        d = make(c, data, "d", "yellow")
        path = data / "extra.png"
        Image.new("RGB", (30, 30), "blue").save(path)
        assert core.add_media(c, b, path)
        c.execute("INSERT OR REPLACE INTO dup_flags(a, b, status) VALUES (?, ?, 'open')", (a, b))
        c.execute("INSERT OR REPLACE INTO dup_flags(a, b, status) VALUES (?, ?, 'dismissed')", (b, d))
        checked = []

        def check_file(c, pid, base, sha, ext, mime):
            checked.append((pid, sha))

        # Solid colours can look alike, so keep the recheck from adding the pair back.
        monkeypatch.setattr(similar, "check_file", check_file)
        core.remove_file(c, b, core.file_sha(path))
        assert not c.execute("SELECT 1 FROM dup_flags WHERE a=? AND b=?", (a, b)).fetchone()
        assert c.execute("SELECT status FROM dup_flags WHERE a=? AND b=?", (b, d)).fetchone()[0] == "dismissed"
        assert checked == [(b, core.file_sha(data / "b.png"))]


@pytest.mark.parametrize("url, expected", [
    ("https://example.com/?page=2&tag=cats", "https://example.com/?page=3&tag=cats"),
    ("https://example.com/?tag=cats&page=2", "https://example.com/?tag=cats&page=3"),
    ("https://example.com/?s=cats#results", "https://example.com/page/2/?s=cats"),
])
def test_guess_next_keeps_filters(url, expected):
    assert scraper.guess_next(url) == expected


@pytest.mark.parametrize("sort", ["big", "small", "new", "old"])
def test_neighbors_follow_sort(data, sort):
    with core.connect() as c:
        a = make(c, data, "a", "red")
        b = make(c, data, "b", "green")
        d = make(c, data, "d", "blue")
        # Size order differs from date order, with a tie to check the id ordering.
        for pid, size, posted in [(a, 300, "2024-01-01"), (b, 100, "2024-01-02"), (d, 300, "2024-01-03")]:
            sha = core.post_files(c, pid)[0]["sha"]
            c.execute("INSERT OR REPLACE INTO file_sizes(sha256, bytes) VALUES (?, ?)", (sha, size))
            c.execute("UPDATE posts SET posted=? WHERE id=?", (posted, pid))
        ids = [r[0] for r in c.execute(f"SELECT p.id FROM posts p ORDER BY {SORTS[sort]}")]
        for i, pid in enumerate(ids):
            prev = ids[i - 1] if i else None
            nxt = ids[i + 1] if i + 1 < len(ids) else None
            assert neighbors(c, pid, sort=sort) == (prev, nxt)
