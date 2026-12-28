"""The bell: which scrapes count as new, what it links to, and when the number goes away."""
import itertools
import re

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
    return {int(x) for x in re.findall(r'aria-label="Select post (\d+)"', page)}


def new_ids(text):
    return {int(x) for x in re.findall(r'data-new="(\d+)"', text)}


def start_2020(c):
    for k in ("news_seen", "new_base"):
        core.set_setting(c, k, "2020-01-01 12:00:00")


def test_a_post_is_new_until_you_have_seen_it(cl, tmp_path):
    with core.connect() as c:
        start_2020(c)
        old = run(c, tmp_path, 1, "2020-01-01 10:00:00", "2020-01-01 10:01:00")
        a = run(c, tmp_path, 3, "2020-01-02 10:00:00", "2020-01-02 10:01:00")
        b = run(c, tmp_path, 1, "2020-01-03 10:00:00", "2020-01-03 10:01:00", kind="manual")
        run(c, tmp_path, 1, "2020-01-02 10:00:30", "", status="bookmark")          # saved by hand meanwhile
        between = run(c, tmp_path, 1, "2020-01-02 18:00:00", "", status="upload")    # no scrape ran then
    assert cl.get("/news").json()["list"] == 4 and ">4</i>" in cl.get("/").text
    assert new_ids(cl.get("/").text) == set(a + b)                                   # the dots, in every list
    page = cl.get("/new")
    assert ids_on(page.text) == new_ids(page.text) == set(a + b) and not ids_on(page.text) & set(old + between)
    assert cl.get("/news").json()["list"] == 4                                       # opening the list isn't seeing its posts
    r = cl.post("/new/seen", data={"ids": a[:2]})                                    # scrolled past two
    assert r.json() == {"list": 2, "unread": 0}
    again = cl.get(str(page.url)).text                                               # the open list keeps them (reload, next page, Back) ...
    assert ids_on(again) == set(a + b) and new_ids(again) == {a[2], b[0]}
    cl.get(f"/post/{a[2]}")                                                          # opening one counts too
    assert ids_on(cl.get("/new").text) == set(b)                                     # ... the next one doesn't
    with core.connect() as c:
        newer = run(c, tmp_path, 1, "2020-01-04 10:00:00", "2020-01-04 10:01:00")
    assert ids_on(cl.get("/new").text) == set(b + newer)
    cl.get(f"/post/{old[0]}")
    assert cl.post("/new/seen", data={"ids": [999999]}).json()["list"] == 2


def test_mark_all_as_seen_leaves_what_came_later(cl, tmp_path):
    with core.connect() as c:
        start_2020(c)
        run(c, tmp_path, 3, "2020-01-02 10:00:00", "2020-01-02 10:01:00")
    upto = re.search(r'name="upto" value="([^"]+)"', cl.get("/new").text)[1]
    with core.connect() as c:
        late = run(c, tmp_path, 1, "2020-01-02 11:00:00", "2099-01-01 00:00:00")
    assert ids_on(cl.post("/new/all", data={"upto": upto}).text) == set()            # that scrape ends after this list, too
    assert cl.get("/news").json()["list"] == 1 and new_ids(cl.get("/").text) == set(late)


def test_you_choose_what_counts_as_seen(cl, tmp_path):
    assert 'data-seen="scroll"' in cl.get("/").text
    page = cl.post("/new/rule", data={"rule": "open"}).text
    assert 'data-seen="open"' in page and '<option value="open" selected>' in page
    cl.post("/new/rule", data={"rule": "sideways"})
    assert 'data-seen="open"' in cl.get("/").text


def test_the_bell_counts_only_what_you_have_not_seen(cl, tmp_path):
    with core.connect() as c:
        start_2020(c)
        a = run(c, tmp_path, 3, "2020-01-02 10:00:00", "2020-01-02 10:01:00")
    assert cl.get("/news").json()["unread"] == 3
    assert cl.post("/new/seen", data={"ids": a[:2]}).json() == {"list": 1, "unread": 1}
    cl.get("/new")
    assert cl.get("/news").json()["unread"] == 0


def test_an_empty_or_odd_new_list(cl):
    page = cl.get("/new").text
    assert "all caught up" in page and "Nothing here yet" not in page and "Let's fill your archive" not in page
    for q in ("new:", "new:yesterday", "new:2020-01-01", "new:2020-01-01_10:00:00%27--"):
        assert cl.get(f"/?q={q}").status_code == 200
    with core.connect() as c:
        assert core.search(c, "new:yesterday")[1] == 0


def test_new_list_works_with_tags_and_prev_next(cl, tmp_path):
    with core.connect() as c:
        start_2020(c)
        ids = run(c, tmp_path, 3, "2020-01-02 10:00:00", "2020-01-02 10:01:00")
        run(c, tmp_path, 1, "2019-01-02 10:00:00", "2019-01-02 10:01:00")
        q = core.open_new_posts(c)
        core.set_tags(c, ids[1], ["cat"])
        assert [r["id"] for r in core.search(c, q + " cat")[0]] == [ids[1]]
        core.see_posts(c, ids)
        assert core.neighbors(c, ids[0], q) == (ids[1], None)                        # Next still works after seeing them


def test_an_update_goes_on_from_the_earlier_list(cl):
    with core.connect() as c:
        c.execute("DELETE FROM settings WHERE key='new_base'")
        core.set_setting(c, "new_from", "2026-12-01 10:00:00")
        core.start_news(c)
        assert core.get_setting(c, "new_base") == "2026-12-01 10:00:00"


def test_a_post_from_the_bin_stays_seen(cl, tmp_path):
    with core.connect() as c:
        start_2020(c)
        a = run(c, tmp_path, 2, "2020-01-02 10:00:00", "2020-01-02 10:01:00")
        core.see_posts(c, a[:1])
        for i in a:
            core.delete_post(c, i)
        assert core.new_posts(c) == 0
        for (t,) in c.execute("SELECT id FROM trash").fetchall():
            core.restore_post(c, t)
        assert core.new_posts(c) == 1


def test_the_new_list_needs_the_login(cl, monkeypatch):
    monkeypatch.setenv("MINIBOORU_PASSWORD", "a-long-password")
    from fastapi.testclient import TestClient
    from minibooru.web import create_app
    assert TestClient(create_app()).get("/new", follow_redirects=False).headers["location"].startswith("/login")
