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


def ids_on(page):
    import re
    return {int(x) for x in re.findall(r'aria-label="Select post (\d+)"', page)}


def test_the_new_posts_list_holds_everything_since_it_was_last_opened(cl, tmp_path):
    with core.connect() as c:
        core.set_setting(c, "news_seen", "2020-01-01 00:00:00")
        core.set_setting(c, "new_upto", "2020-01-01 12:00:00")
        old = run(c, tmp_path, 1, "2020-01-01 10:00:00", "2020-01-01 10:01:00")
        a = run(c, tmp_path, 2, "2020-01-02 10:00:00", "2020-01-02 10:01:00")
        b = run(c, tmp_path, 1, "2020-01-03 10:00:00", "2020-01-03 10:01:00", kind="manual")
        run(c, tmp_path, 1, "2020-01-02 10:00:30", "", status="bookmark")          # saved by hand meanwhile
        between = run(c, tmp_path, 1, "2020-01-02 18:00:00", "", status="upload")    # no scrape ran then
    assert cl.get("/news").json()["list"] == 3
    cl.post("/news/seen", data={"upto": "9999"})                                    # a look at the bell doesn't empty the list
    r = cl.get("/news").json()
    assert (r["unread"], r["list"]) == (0, 3)
    assert ">3</i>" in cl.get("/").text
    page = cl.get("/new")
    assert page.url.query == b"q=new%3A2020-01-01_12%3A00%3A00"
    assert ids_on(page.text) == set(a + b) and not ids_on(page.text) & set(old + between)
    assert 'data-utc="2020-01-01 12:00:00"' in page.text
    assert cl.get("/news").json()["list"] == 0
    assert ids_on(cl.get("/new").text) == set(a + b)                                # opened again: the same list
    with core.connect() as c:
        newer = run(c, tmp_path, 1, "2020-01-04 10:00:00", "2020-01-04 10:01:00")
    assert ids_on(cl.get("/new").text) == set(newer)                                # the next one starts where it ended


def test_opening_the_list_also_clears_the_bell(cl, tmp_path):
    with core.connect() as c:
        for k in ("news_seen", "new_upto"):
            core.set_setting(c, k, "2020-01-01 00:00:00")
        run(c, tmp_path, 2, "2020-01-02 10:00:00", "2020-01-02 10:01:00")
    cl.get("/new")
    assert cl.get("/news").json()["unread"] == 0


def test_an_empty_or_odd_new_list(cl):
    page = cl.get("/new").text
    assert "Nothing new since" in page and "Nothing here yet" not in page and "Let's fill your archive" not in page
    for q in ("new:", "new:yesterday", "new:2020-01-01", "new:2020-01-01_10:00:00%27--"):
        assert cl.get(f"/?q={q}").status_code == 200
    with core.connect() as c:
        assert core.search(c, "new:yesterday")[1] == 0


def test_new_list_works_with_tags_and_prev_next(cl, tmp_path):
    with core.connect() as c:
        core.set_setting(c, "new_upto", "2020-01-01 00:00:00")
        ids = run(c, tmp_path, 3, "2020-01-02 10:00:00", "2020-01-02 10:01:00")
        run(c, tmp_path, 1, "2019-01-02 10:00:00", "2019-01-02 10:01:00")
        q = core.open_new_posts(c)
        core.set_tags(c, ids[1], ["cat"])
        assert [r["id"] for r in core.search(c, q + " cat")[0]] == [ids[1]]
        assert core.neighbors(c, ids[0], q) == (ids[1], None)


def test_the_new_list_needs_the_login(cl, monkeypatch):
    monkeypatch.setenv("MINIBOORU_PASSWORD", "a-long-password")
    from fastapi.testclient import TestClient
    from minibooru.web import create_app
    assert TestClient(create_app()).get("/new", follow_redirects=False).headers["location"].startswith("/login")
