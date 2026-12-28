"""Posts a scrape used to miss: after a rescan that was cut short, in big galleries, behind redirects and small previews."""
import threading
import types

import httpx
import pytest
from bs4 import BeautifulSoup

from minibooru import core, scraper, watcher
from test_scraper import db, jpg, opts  # noqa: F401  (fixtures and helpers)


SITE = {}


@pytest.fixture
def site(monkeypatch):
    """A made-up site answered without a network: SITE maps an address to (status, type, body or redirect)."""
    SITE.clear()
    asked = []

    def answer(req):
        asked.append(str(req.url))
        status, kind, body = SITE.get(req.url.path, (404, "text/plain", b""))
        if status in (301, 302):
            return httpx.Response(status, headers={"location": body}, request=req)
        return httpx.Response(status, headers={"content-type": kind}, content=body, request=req)
    real = httpx.Client
    monkeypatch.setattr(scraper.httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(answer), **kw))
    monkeypatch.setenv("MINIBOORU_ALLOW_PRIVATE", "1")
    return asked


def html(text):
    return (200, "text/html", text.encode())


def listing(numbers):
    """The newest posts of a site, newest first; every post has one picture of its own colour."""
    SITE["/list/"] = html("".join(f"<article><h2><a href='/post/{n}/'>Robin number {n}</a></h2></article>" for n in numbers))
    for n in numbers:
        SITE[f"/post/{n}/"] = html(f"<article><img src='/{n}.jpg' width='800'></article>")
        SITE[f"/{n}.jpg"] = (200, "image/jpeg", jpg((n * 9 % 256, n * 37 % 256, 80)))


def watch(c, limit):
    wid = c.execute("INSERT INTO watches(url, keywords, max_posts, interval_min) VALUES ('http://site.test/list/', 'robin', ?, 60)", (limit,)).lastrowid
    c.commit()
    return wid


def saved(c):
    c.commit()
    return {int(r[0].rstrip("/").split("/")[-1]) for r in c.execute("SELECT post_url FROM scraped")}


def earlier(c, days=1):
    """Everything so far happened a while ago (times are kept to the second)."""
    for table, cols in (("scraped", ["at"]), ("scrape_runs", ["started", "finished"])):
        for col in cols:
            c.execute(f"UPDATE {table} SET {col}=datetime({col}, '-{days} days')")
    c.execute("UPDATE watches SET gap_since=datetime(gap_since, ?) WHERE gap_since<>''", (f"-{days} days",))
    c.commit()


def test_a_rescan_that_reached_its_limit_goes_back_for_the_rest(site, db):
    wid = watch(db, 3)
    listing([2, 1])
    watcher.run_watch(wid)
    earlier(db)
    listing([10, 9, 8, 7, 6, 5, 4, 3, 2, 1])                      # 8 new ones, 3 at a time
    watcher.run_watch(wid)
    assert saved(db) == {1, 2, 10, 9, 8}
    assert "the rest comes next time" in db.execute("SELECT last_result FROM watches").fetchone()[0]
    for _ in range(2):
        earlier(db, 0)
        watcher.run_watch(wid)
    assert saved(db) == set(range(1, 11))
    assert db.execute("SELECT gap_since FROM watches").fetchone()[0] == ""            # caught up
    before = len(site)
    watcher.run_watch(wid)
    assert not [u for u in site[before:] if "/post/" in u]        # and back to stopping at the first known post


def test_a_new_watch_does_not_pull_in_the_whole_site(site, db):
    wid = watch(db, 2)
    listing([9, 8, 7, 6, 5])
    for _ in range(3):
        watcher.run_watch(wid)
    assert saved(db) == {9, 8}


def test_catching_up_ends_after_a_week(db):
    assert watcher._gap({"gap_since": "2020-01-01 00:00:00"}) == "" and watcher._gap({"gap_since": "2999-01-01 00:00:00"})


def test_stopping_a_rescan_keeps_its_failure_warning(site, db):
    wid = watch(db, 3)
    listing([1])
    db.execute("UPDATE watches SET fails=4, fail_since='2026-01-01 00:00'")
    db.commit()
    stop = threading.Event()
    stop.set()
    watcher.run_watch(wid, cancel_event=stop)
    db.commit()
    assert tuple(db.execute("SELECT fails, fail_since FROM watches").fetchone()) == (4, "2026-01-01 00:00")
    watcher.run_watch(wid)
    db.commit()
    assert db.execute("SELECT fails FROM watches").fetchone()[0] == 0


def test_a_gallery_of_45_pictures_is_saved_whole():
    page = BeautifulSoup("<article>" + "".join(f"<img src='/{n}.jpg' width='800'>" for n in range(45)) + "</article>", "html.parser")
    assert len(scraper.find_all_media(page, "http://site.test/p/", opts())) == 45


def test_a_small_preview_that_links_to_the_big_picture_counts():
    page = BeautifulSoup("""<article><img src='/one.jpg' width='800'><a href='/two.jpg'><img src='/two-s.jpg' width='100' height='100'></a>
        <img src='/icon.png' width='32'><a href='https://else.test/x'><img src='/badge.jpg' width='80'></a></article>""", "html.parser")
    assert scraper.find_all_media(page, "http://site.test/p/", opts()) == ["http://site.test/one.jpg", "http://site.test/two.jpg"]


def test_relative_links_start_from_the_address_after_a_redirect(site, db):
    SITE["/post/42"] = (301, "", "/post/42/")
    SITE["/post/42/"] = html("<article><h1>Robin</h1><img src='photo.jpg' width='800'></article>")
    SITE["/post/42/photo.jpg"] = (200, "image/jpeg", jpg("red"))
    st = scraper.scrape_single(db, "http://site.test/post/42", opts(single=True), log=lambda m: None)
    assert (st["new"], st["error"]) == (1, 0) and "http://site.test/post/42/photo.jpg" in site


def test_a_redirect_into_a_part_robots_txt_forbids_is_not_followed(site, db):
    SITE["/robots.txt"] = (200, "text/plain", b"User-agent: *\nDisallow: /archive/\n")
    SITE["/public/1"] = (302, "", "/archive/1")
    SITE["/archive/1"] = html("<article><img src='/a.jpg' width='800'></article>")
    st = scraper.scrape_single(db, "http://site.test/public/1", opts(single=True), log=lambda m: None)
    assert st["error"] == 1 and not [u for u in site if "/archive/" in u]


def test_one_old_pinned_post_shown_twice_does_not_end_a_run(site, db, monkeypatch):
    listing([5, 4])
    old = scraper.Card("http://site.test/post/1/", "Robin, pinned", [], "2024-12-01 00:00:00")
    cards = [old, types.SimpleNamespace(**vars(old))] + [scraper.Card(f"http://site.test/post/{n}/", f"Robin {n}", [], "2025-02-01 00:00:00") for n in (5, 4)]
    monkeypatch.setattr(scraper, "parse_listing", lambda *a: cards)
    st = scraper.scrape(db, "http://site.test/list/", opts(until="2025-01-01", pages=1, limit=99), log=lambda m: None)
    assert st["new"] == 2
