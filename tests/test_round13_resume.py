"""A scrape that a restart cut off continues at the right address, with the right number of posts left."""
import json
import threading
import time

from fastapi.testclient import TestClient

from minibooru import core, scraper, watcher
from minibooru.web import create_app


# constant spec used for all bookmarks
_SPEC = {
    "url": "https://example.com/g",
    "keywords": ["robin"],
    "single": False,
    "limit": 10,
    "until": "",
    "stop_text": "after 10 posts",
    "card": "",
    "title": "",
    "tag": "",
    "media": "",
    "date": "",
    "start_page": 1,
}


def bookmark(**kw):
    """Write an unfinished_run setting with the default spec and given overrides."""
    data = {
        "spec": _SPEC,
        "started": "2026-01-01 00:00:00",
        "resumes": 0,
        "page": 2,
        **kw,
    }
    with core.connect() as c:
        core.set_setting(c, "unfinished_run", json.dumps(data))


def saved():
    """Return the current unfinished_run setting (raw JSON string or None)."""
    with core.connect() as c:
        return core.get_setting(c, "unfinished_run")


def wait_idle():
    """Block until the global scrape lock is released, or 5 seconds have passed."""
    deadline = time.time() + 5.0
    while time.time() < deadline:
        if not watcher.scrape_lock.locked():
            return
        time.sleep(0.05)


def test_resume_uses_the_saved_address_and_remaining_limit(monkeypatch, tmp_path):
    monkeypatch.setattr(core, "DATA", tmp_path / "d")
    app = create_app()
    bookmark(done=7, page_url="https://example.com/g?offset=20")

    captured = {}

    def fake(c, url, opt, log):
        captured["start_page"] = opt.start_page
        captured["start_url"] = opt.start_url
        captured["limit"] = opt.limit
        return {}

    monkeypatch.setattr(scraper, "scrape", fake)

    app.state.resume_unfinished(0)
    wait_idle()

    assert captured.get("start_page") == 2
    assert captured.get("start_url") == "https://example.com/g?offset=20"
    assert captured.get("limit") == 3
    assert saved() is None


def test_nothing_left_means_no_run(monkeypatch, tmp_path):
    monkeypatch.setattr(core, "DATA", tmp_path / "d")
    app = create_app()
    bookmark(done=10)

    call_count = {"cnt": 0}

    def fake(c, url, opt, log):
        call_count["cnt"] += 1
        return {}

    monkeypatch.setattr(scraper, "scrape", fake)

    app.state.resume_unfinished(0)
    wait_idle()

    assert call_count["cnt"] == 0
    assert saved() is None


def test_imports_and_address_are_saved_while_running(monkeypatch, tmp_path):
    monkeypatch.setattr(core, "DATA", tmp_path / "d")
    app = create_app()

    captured = {}

    def fake(c, url, opt, log):
        log("Listing page 3: https://example.com/g?offset=40")
        # simulate two successful imports
        opt.on_import()
        opt.on_import()
        # read the unfinished_run setting while the scrape is still running
        with core.connect() as c2:
            state = core.get_setting(c2, "unfinished_run")
            captured["saved"] = json.loads(state) if state else None
        return {}

    monkeypatch.setattr(scraper, "scrape", fake)

    client = TestClient(app)
    client.post(
        "/scrape",
        data={
            "url": "https://example.com/g",
            "keywords": "robin",
            "stop_mode": "count",
            "limit": "10",
        },
    )
    wait_idle()

    saved_state = captured.get("saved")
    assert saved_state is not None
    assert saved_state["page"] == 3
    assert saved_state["page_url"] == "https://example.com/g?offset=40"
    assert saved_state["done"] == 2
    assert saved_state["spec"]["limit"] == 10


def test_resume_waits_while_something_else_scrapes(monkeypatch, tmp_path):
    monkeypatch.setattr(core, "DATA", tmp_path / "d")
    app = create_app()
    bookmark(done=1)

    call_count = {"cnt": 0}

    def fake(c, url, opt, log):
        call_count["cnt"] += 1
        return {}

    monkeypatch.setattr(scraper, "scrape", fake)

    # acquire the global scrape lock to block the resume
    watcher.scrape_lock.acquire()
    try:
        t = threading.Thread(
            target=app.state.resume_unfinished, args=(0, 0.05), daemon=True
        )
        t.start()
        time.sleep(0.2)

        # while the lock is held the fake should not have been called
        assert call_count["cnt"] == 0
        # the setting should still indicate zero resumes
        state = json.loads(saved())
        assert state["resumes"] == 0
    finally:
        watcher.scrape_lock.release()
        t.join(timeout=5)

    wait_idle()
    assert call_count["cnt"] == 1


def test_old_bookmark_without_a_count(monkeypatch, tmp_path):
    monkeypatch.setattr(core, "DATA", tmp_path / "d")
    app = create_app()
    bookmark()  # no "done" field

    captured = {}

    def fake(c, url, opt, log):
        captured["limit"] = opt.limit
        captured["start_url"] = opt.start_url
        return {}

    monkeypatch.setattr(scraper, "scrape", fake)

    app.state.resume_unfinished(0)
    wait_idle()

    assert captured.get("limit") == 10
    assert captured.get("start_url") == ""


def test_a_new_run_does_not_overwrite_the_bookmark(monkeypatch, tmp_path):
    monkeypatch.setattr(core, "DATA", tmp_path / "d")
    app = create_app()
    bookmark(done=4)
    monkeypatch.setattr(scraper, "scrape", lambda c, url, opt, log: {})
    form = {"url": "https://example.com/other", "keywords": "robin", "stop_mode": "count", "limit": "5"}
    client = TestClient(app)
    app.state.resuming.set()               # as in the first minute after a restart
    assert client.post("/scrape", data=form).status_code == 409
    assert json.loads(saved())["done"] == 4 and not watcher.scrape_lock.locked()
    app.state.resuming.clear()             # nothing will continue it any more: it must not block new runs
    assert client.post("/scrape", data=form, follow_redirects=False).status_code == 303
    wait_idle()
    assert saved() is None


def test_a_run_started_after_the_restart_is_not_taken_for_an_unfinished_one(monkeypatch, tmp_path):
    monkeypatch.setattr(core, "DATA", tmp_path / "d")
    app = create_app()
    t = threading.Thread(target=app.state.resume_unfinished, args=(0.3, 0.05), daemon=True)
    t.start()
    time.sleep(0.1)
    bookmark(done=10)                      # a new run's own bookmark, with its limit reached
    t.join(timeout=5)
    assert not t.is_alive() and saved()
