"""The sidebar on computers, its saved searches, and the one-row toolbar."""
import pytest
from fastapi.testclient import TestClient

from minibooru import core


@pytest.fixture
def cl(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "DATA", tmp_path / "d")
    monkeypatch.delenv("MINIBOORU_PASSWORD", raising=False)
    from minibooru.web import create_app
    return TestClient(create_app())


def side(page):
    return page[page.index('<aside class="side"'):page.index("</aside>")]


def test_sidebar_marks_where_you_are(cl):
    for path, label in (("/", "All posts"), ("/?view=videos", "Videos"), ("/tags", "Tags"), ("/stats", "Stats"), ("/bin", "Bin"),
                        ("/scrape", "Scrape")):
        s = side(cl.get(path).text)
        assert s.count('aria-current="page"') == 1, path
        assert f'title="{label}" class="on"' in s, path
    assert 'aria-current' not in side(cl.get("/?q=cat").text)          # a search is not "All posts"


def test_setup_page_has_no_sidebar(cl, monkeypatch):
    monkeypatch.delenv("MINIBOORU_SKIP_SETUP", raising=False)
    from minibooru.web import create_app
    page = TestClient(create_app()).get("/setup").text
    assert '<aside class="side"' not in page and "<body>" in page


def test_save_open_rename_and_remove_a_search(cl):
    assert "then save it here" in side(cl.get("/").text)
    s = side(cl.get("/?q=flower+-night&view=videos&page=1").text)
    assert 'action="/searches/save"' in s and "/?q=flower+-night&amp;view=videos" in s
    url = "/?q=flower+-night&view=videos"
    r = cl.post("/searches/save", data={"name": "Day <b>flowers</b>", "url": url}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == url
    s = side(cl.get("/?view=videos&q=flower++-night&sort=new").text)   # the same search, written differently
    assert "Day &lt;b&gt;flowers&lt;/b&gt;" in s and "<b>flowers" not in s
    assert s.count('aria-current="page"') == 1 and 'action="/searches/save"' not in s
    cl.post("/searches/save", data={"name": "Daytime", "url": url})
    with core.connect() as c:
        assert core.saved_searches(c) == [{"name": "Daytime", "url": url}]
    cl.post("/searches/delete", data={"url": url, "next": "/"})
    assert "then save it here" in side(cl.get("/").text)


def test_saved_search_is_always_a_gallery_search(cl):
    cl.post("/searches/save", data={"name": "x", "url": "https://evil.example/?q=a&view=nope&sort=old"}, follow_redirects=False)
    with core.connect() as c:
        assert core.saved_searches(c) == [{"name": "x", "url": "/?q=a&sort=old"}]
        core.set_setting(c, "saved_searches", "broken")
    assert cl.get("/").status_code == 200
    for bad in ({"name": " ", "url": "/?q=a"}, {"name": "x", "url": "/?view=videos"}, {"name": "x", "url": "/"}):
        assert cl.post("/searches/save", data=bad).status_code == 400


def test_toolbar_buttons_still_belong_to_the_selection_form(cl):
    page = cl.get("/").text
    bar = page[page.index('id="gtool"'):page.index('<form id="bulk"')]
    for b in ("sel-on", "sel-tags", "sel-merge", "sel-del", "up-open"):
        assert f'id="{b}"' in bar and page.count(f'id="{b}"') == 1
    assert bar.count('<button form="bulk"') == 2                        # merge and delete submit the form below
