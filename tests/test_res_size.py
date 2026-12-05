"""Filtering by resolution (res:<band>) and sorting by file size."""
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from minibooru import core


@pytest.fixture
def data(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "DATA", tmp_path / "data")
    monkeypatch.delenv("MINIBOORU_PASSWORD", raising=False)
    return tmp_path


def make(c, tmp, name, size, tags=("cat",), noise=False):
    im = Image.new("RGB", size, "red")
    if noise:   # noisy pixels make a much bigger PNG
        import random
        im.putdata([(random.randrange(256), random.randrange(256), random.randrange(256)) for _ in range(size[0] * size[1])])
    im.save(tmp / f"{name}.png")
    return core.ingest(c, tmp / f"{name}.png", list(tags), title=name)[0]


def ids(c, q="", sort="new"):
    return [r["id"] for r in core.search(c, q, 1, per=50, sort=sort)[0]]


def test_resolution_filter(data):
    with core.connect() as c:
        small = make(c, data, "s", (640, 480))        # shorter side 480 -> up to 480p
        hd = make(c, data, "h", (1920, 1080))         # 1080p
        tall = make(c, data, "t", (1080, 1920))       # portrait 1080p: the shorter side counts
        uhd = make(c, data, "u", (3840, 2160))        # 4K
        assert ids(c, "res:480p") == [small]
        assert sorted(ids(c, "res:1080p")) == sorted([hd, tall])
        assert ids(c, "res:4K") == [uhd]              # case doesn't matter
        assert ids(c, "res:720p") == []
        assert sorted(ids(c, "cat res:1080p")) == sorted([hd, tall])   # with a tag
        assert core.title_words(c, "res:1080p") == []                  # not looked for in titles


def test_sort_by_size(data):
    with core.connect() as c:
        tiny = make(c, data, "tiny", (20, 20))
        big = make(c, data, "big", (300, 300), noise=True)
        mid = make(c, data, "mid", (120, 120), noise=True)
        Image.new("RGB", (200, 200), "blue").save(data / "extra.png")
        assert ids(c, sort="big") == [big, mid, tiny]
        assert ids(c, sort="small") == [tiny, mid, big]
        c.execute("DELETE FROM file_sizes")          # files saved before sizes were kept
    assert core.fill_file_sizes(core.connect, core.DATA) == 3
    with core.connect() as c:
        assert ids(c, sort="big") == [big, mid, tiny]


def test_pages_use_resolution_and_size(data):
    from minibooru.web import create_app
    with core.connect() as c:
        hd = make(c, data, "h", (1920, 1080), tags=("stage",))
        sd = make(c, data, "s", (640, 480), tags=("stage",))
    cl = TestClient(create_app())
    r = cl.get("/?q=res:1080p")
    assert "1 post" in r.text and f"/post/{hd}" in r.text and f"/post/{sd}\"" not in r.text
    assert "Biggest files first" in r.text and 'value="1080p" selected' in r.text
    r = cl.get("/tag/stage?q=res:480p")
    assert f"/post/{sd}" in r.text and f"/post/{hd}\"" not in r.text
    assert cl.get("/tag/stage?q=res:480p+something").status_code == 200   # only the res word is used there
    assert cl.get("/?sort=big").status_code == 200
