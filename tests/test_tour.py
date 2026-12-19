"""The quick tour and the empty gallery. What the popups do is checked in a browser; here: the parts they point at."""
import re
from pathlib import Path

from PIL import Image

from minibooru import core
from test_sidebar import cl  # noqa: F401  (fixture)

STATIC = Path(core.__file__).parent.parent / "static"


def test_every_tour_step_points_at_something_on_the_page(cl):
    page = cl.get("/").text
    for ref in re.findall(r"#([a-z-]+)(?=[',])", " ".join(re.findall(r"at: .*?title", (STATIC / "tour.js").read_text()))):
        assert f'id="{ref}"' in page, ref
    assert page.count('href="/#tour"') == 2                                  # sidebar and phone menu
    for src in re.findall(r'(?:src|href)="(/static/[^"]+)"', page):
        assert cl.get(src).status_code == 200, src


def test_tour_files_load_only_on_the_gallery_and_from_this_app(cl):
    assert "tour.js" not in cl.get("/tags").text
    js = (STATIC / "tour.js").read_text() + (STATIC / "tour.css").read_text()
    assert "http" not in js
    assert "MIT" in (STATIC / "vendor/driver.js/LICENSE").read_text()


def test_empty_gallery_shows_ways_to_start(cl, tmp_path):
    assert 'class="empty start"' in cl.get("/").text
    for url in ("/?q=nothing", "/?view=videos", "/?src=upload"):
        page = cl.get(url).text
        assert "Nothing here yet" in page and 'class="empty start"' not in page
    Image.new("RGB", (40, 30), "red").save(tmp_path / "a.png")
    with core.connect() as c:
        core.ingest(c, tmp_path / "a.png", ["x"])
    assert 'class="empty' not in cl.get("/").text
