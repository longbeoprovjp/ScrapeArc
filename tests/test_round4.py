"""The missing page, posts without a source, and times shown in the device's own time zone."""
import re

import pytest
from fastapi.testclient import TestClient

from minibooru import core
from minibooru.web import create_app


@pytest.fixture()
def cl(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "DATA", tmp_path / "d")
    monkeypatch.delenv("MINIBOORU_PASSWORD", raising=False)
    return TestClient(create_app())


def add_post(tmp_path, **kw):
    from PIL import Image
    f = tmp_path / "new.png"
    Image.new("RGB", (64, 48), "teal").save(f)
    with core.connect() as c:
        return core.ingest(c, f, ["lake"], **kw)[0]


def test_a_missing_page_says_so_and_leads_back(cl):
    for path in ("/post/9999", "/no-such-page"):
        r = cl.get(path)
        assert r.status_code == 404 and "Nothing here" in r.text and "Not Found" not in r.text
        box = r.text[r.text.index('class="empty"'):]
        assert 'href="/bin"' in box and 'href="/"' in box and 'href="/scrape"' not in box


def test_a_post_without_a_source_has_no_source_line(cl, tmp_path):
    page = cl.get(f"/post/{add_post(tmp_path)}").text
    assert "Source:" not in page
    assert re.search(r'Saved here <span class="d-saved"><time class="utc" data-utc="[^"]+">[^<]+ UTC</time></span></div>', page)


def test_a_post_with_a_source_links_to_it(cl, tmp_path):
    page = cl.get(f"/post/{add_post(tmp_path, source='https://site.example/p/1')}").text
    assert 'Source: <a href="https://site.example/p/1"' in page


def test_an_untitled_post_still_has_a_name_for_screen_readers(cl, tmp_path):
    pid = add_post(tmp_path)
    assert f'aria-label="Untitled post {pid}"' in cl.get("/").text
