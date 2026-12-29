"""Test watch behavior around gap handling after a rescan."""
from minibooru import watcher
from test_round5_scraper import (  # noqa: F401 (site and db are fixtures)
    site, db, html, listing, watch, saved, earlier, SITE,
)


def test_rescan_gap_handling(site, db):
    # initial watch with limit 3
    wid = watch(db, 3)
    listing([2, 1])
    watcher.run_watch(wid)

    # make everything look old
    earlier(db)

    # new posts, more than limit, should set gap_since
    listing([10, 9, 8, 7, 6, 5, 4, 3, 2, 1])
    watcher.run_watch(wid)

    # gap_since should now be non-empty
    gap = db.execute("SELECT gap_since FROM watches WHERE id=?", (wid,)).fetchone()[0]
    assert gap != ""

    # no new posts, gap_since must stay set
    earlier(db, 0)
    SITE["/list/"] = html("<p>nothing here</p>")
    watcher.run_watch(wid)
    gap2 = db.execute("SELECT gap_since FROM watches WHERE id=?", (wid,)).fetchone()[0]
    assert gap2 != ""

    # run through the remaining posts, clearing the gap
    for _ in range(3):
        earlier(db, 0)
        listing([10, 9, 8, 7, 6, 5, 4, 3, 2, 1])
        watcher.run_watch(wid)

    assert saved(db) == set(range(1, 11))
