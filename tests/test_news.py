"""The bell: which scrapes count as new, what it links to, and when the number goes away."""
import itertools

from PIL import Image

from minibooru import core
from test_sidebar import cl  # noqa: F401  (fixture)


COUNT = itertools.count(1)


def run(c, tmp_path, n, started, finished, status="imported", kind="auto", url="https://www.site.example/list"):
    """One finished scrape that saved n posts."""
    ids = []
    for i in range(n):
        k = next(COUNT)                                   # every picture its own size and colour
        f = tmp_path / f"{k}.png"
        Image.new("RGB", (30 + k, 20), (k * 7 % 256, 40, 90)).save(f)
        pid, _ = core.ingest(c, f, ["t"])
        c.execute("UPDATE posts SET created=?, posted='2020-01-01 00:00:00' WHERE id=?", (started, pid))
        c.execute("INSERT INTO scraped(post_url, post_id, status) VALUES (?,?,?)", (f"https://site.example/{f.name}", pid, status))
        ids.append(pid)
    if status == "imported":
        c.execute("INSERT INTO scrape_runs(url, keywords, started, finished, seen, matched, new, duplicate, already, errors, kind)"
                  " VALUES (?,?,?,?,9,9,?,0,0,0,?)", (url, "cat", started, finished, n, kind))
    c.commit()
    return ids


def test_old_scrapes_are_not_news_after_an_update(cl, tmp_path):
    with core.connect() as c:
        run(c, tmp_path, 2, "2020-01-01 10:00:00", "2020-01-01 10:01:00")
    r = cl.get("/news").json()
    assert r["unread"] == 0 and [x["unread"] for x in r["runs"]] == [False]


def test_new_posts_are_counted_until_the_list_was_opened(cl, tmp_path):
    with core.connect() as c:
        core.set_setting(c, "news_seen", "2020-01-01 00:00:00")
        run(c, tmp_path, 3, "2020-01-02 10:00:00", "2020-01-02 10:01:00")
        run(c, tmp_path, 0, "2020-01-02 11:00:00", "2020-01-02 11:01:00")          # found nothing: not listed
        run(c, tmp_path, 1, "2020-01-03 10:00:00", "2020-01-03 10:01:00", kind="manual")
    r = cl.get("/news").json()
    assert r["unread"] == 4 and [x["new"] for x in r["runs"]] == [1, 3]
    assert (r["runs"][1]["site"], r["runs"][1]["words"], r["runs"][1]["auto"]) == ("site.example", "cat", True)
    cl.post("/news/seen", data={"upto": r["runs"][1]["finished"]})                  # the newest one ended after the list was drawn
    assert cl.get("/news").json()["unread"] == 1
    cl.post("/news/seen", data={"upto": "1999"})
    assert cl.get("/news").json()["unread"] == 1                                    # never backwards
    cl.post("/news/seen", data={"upto": "9999"})
    with core.connect() as c:
        assert cl.get("/news").json()["unread"] == 0 and core.get_setting(c, "news_seen") < "9999"


def test_the_link_shows_exactly_what_that_scrape_saved(cl, tmp_path):
    with core.connect() as c:
        first = run(c, tmp_path, 2, "2020-01-02 10:00:00", "2020-01-02 10:01:00")
        run(c, tmp_path, 1, "2020-01-03 10:00:00", "2020-01-03 10:01:00")
        run(c, tmp_path, 1, "2020-01-02 10:00:30", "", status="bookmark")          # saved by hand meanwhile
        rid = c.execute("SELECT MIN(id) FROM scrape_runs").fetchone()[0]
        rows, total = core.search(c, f"run:{rid}")
        assert total == 2 and {r["id"] for r in rows} == set(first)
        for bad in ("run:999", "run:x", "run:", "run:" + "9" * 40):
            assert core.search(c, bad)[1] == 0
    assert "2 posts" in cl.get(f"/?q=run:{rid}").text


def test_the_bell_is_on_every_page_but_not_in_setup(cl, monkeypatch):
    for path in ("/", "/tags", "/stats"):
        assert cl.get(path).text.count('id="bell"') == 1
    monkeypatch.delenv("MINIBOORU_SKIP_SETUP", raising=False)
    from fastapi.testclient import TestClient
    from minibooru.web import create_app
    page = TestClient(create_app()).get("/setup").text
    assert 'id="bell"' not in page and "news.js" not in page


def test_the_list_needs_the_login(cl, monkeypatch):
    monkeypatch.setenv("MINIBOORU_PASSWORD", "a-long-password")
    from fastapi.testclient import TestClient
    from minibooru.web import create_app
    c2 = TestClient(create_app())
    assert c2.get("/news", follow_redirects=False).status_code == 303
    assert c2.post("/news/seen", data={"upto": "9"}, follow_redirects=False).status_code == 401
