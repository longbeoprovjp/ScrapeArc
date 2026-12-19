"""Each install picks its own name and icon; nothing personal is built in."""
from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from minibooru import core


PW = {"new_password": "a-test-password", "again": "a-test-password"}


def png(color="teal", size=(300, 200)):
    b = BytesIO()
    Image.new("RGB", size, color).save(b, "PNG")
    return b.getvalue()


@pytest.fixture
def app_client(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "DATA", tmp_path / "d")
    monkeypatch.delenv("MINIBOORU_SKIP_SETUP", raising=False)
    monkeypatch.delenv("MINIBOORU_PASSWORD", raising=False)
    from minibooru.web import create_app
    return lambda: TestClient(create_app())


def test_first_run_asks_for_a_name_then_never_again(app_client):
    cl = app_client()
    r = cl.get("/tags", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/setup?next=%2Ftags"
    page = cl.get("/setup").text
    assert 'value="ScrapeArc"' in page                                     # the default name
    assert cl.get("/favicon.ico").status_code == 200                        # icons never redirect
    r = cl.post("/setup", data={**PW, "name": "  My   Archive ", "next": "/tags"}, follow_redirects=False)
    assert r.headers["location"] == "/tags"
    page = cl.get("/").text
    assert "<title>My Archive</title>" in page and ">My Archive</span></a>" in page
    assert cl.get("/tags", follow_redirects=False).status_code == 200      # no more setup
    again = app_client()                                                    # after a restart: log in, no setup
    again.post("/login", data={"password": PW["new_password"]})
    assert again.get("/", follow_redirects=False).status_code == 200


def test_setup_keeps_default_name_and_takes_an_icon(app_client):
    cl = app_client()
    cl.post("/setup", data={**PW, "name": "", "next": "/"}, files={"icon": ("i.png", png(), "image/png")})
    with core.connect() as c:
        info = core.brand_info(c)
    assert info["name"] == "ScrapeArc" and info["configured"] and info["icon_v"]
    got = cl.get("/brand/icon-128.png")
    assert got.status_code == 200 and Image.open(BytesIO(got.content)).size == (128, 128)
    assert f'/brand/icon-128.png?v={info["icon_v"]}' in cl.get("/").text


def test_customize_changes_name_and_icon(app_client):
    cl = app_client()
    cl.post("/setup", data={**PW, "name": "First", "next": "/"})
    default = cl.get("/brand/favicon-64.png").content
    assert cl.post("/settings/name", data={"name": "Second"}).json()["name"] == "Second"
    assert ">Second</span></a>" in cl.get("/").text and "<h1>Second</h1>" in cl.get("/login").text
    assert cl.post("/settings/name", data={"name": "   "}).status_code == 400
    assert cl.post("/settings/name", data={"name": "x" * 41}).status_code == 400
    assert cl.post("/settings/icon", files={"file": ("i.png", png("orange"), "image/png")}).json()["icon_v"]
    assert cl.get("/brand/favicon-64.png").content != default
    assert cl.post("/settings/icon", files={"file": ("i.png", b"nope", "image/png")}).status_code == 400
    assert cl.post("/settings/icon/reset").json()["icon_v"] == 0
    assert cl.get("/brand/favicon-64.png").content == default
    assert cl.get("/brand/secret.txt").status_code == 404


def test_password_login_comes_before_setup(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "DATA", tmp_path / "d")
    monkeypatch.delenv("MINIBOORU_SKIP_SETUP", raising=False)
    monkeypatch.setenv("MINIBOORU_PASSWORD", "pw")
    from minibooru.web import create_app
    cl = TestClient(create_app())
    assert cl.get("/", follow_redirects=False).headers["location"].startswith("/login")
    assert "<h1>ScrapeArc</h1>" in cl.get("/login").text
    assert cl.post("/setup", data={"name": "Hack"}, follow_redirects=False).status_code == 401
    cl.post("/login", data={"password": "pw"})
    assert cl.get("/", follow_redirects=False).headers["location"].startswith("/setup")


def test_no_personal_icon_in_the_code():
    from pathlib import Path
    import minibooru
    static = Path(minibooru.__file__).parent / "static"
    files = [p for p in static.rglob("*") if p.is_file()]
    code = {".js", ".css"}                                        # the tour, and driver.js with its licence
    assert sorted(p.name for p in files if p.suffix not in code and "vendor" not in p.parts) == sorted(core.ICON_FILES)
    assert {p.name for p in files if "vendor" in p.parts} == {"driver.js", "driver.css", "LICENSE", "VERSION"}
    assert not (static / "default-bg").exists()                  # no bundled background pictures either


def test_new_install_starts_plain_dark_blue(app_client):
    cl = app_client()
    cl.post("/setup", data={**PW, "name": "", "next": "/"})
    assert core.background_versions() == {}                    # no picture until you add one
    page = cl.get("/").text
    assert ':root{--bgimg:none}' in page and "--bg:#0a1224" in page   # plain dark blue page
    assert "--dim:0.5;" in page                                # a picture you add later is faded enough to read text over it


def test_existing_install_keeps_its_own_background(tmp_path):
    core.set_background("desktop", png("red"), tmp_path)
    assert core.background_versions(tmp_path)
    with core.connect(tmp_path) as c:
        assert core.brand_info(c, tmp_path)["dim"] == 0.0         # older installs keep their look


def test_example_password_is_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "DATA", tmp_path / "d")
    monkeypatch.setenv("MINIBOORU_PASSWORD", "change-me-to-something-long")
    from minibooru.web import create_app
    with pytest.raises(SystemExit):
        create_app()


def test_safety_headers_and_no_svg(app_client, tmp_path):
    cl = app_client()
    r = cl.get("/favicon.ico")
    assert r.headers["x-content-type-options"] == "nosniff" and r.headers["x-frame-options"] == "DENY"
    assert cl.get("/brand/icon-128.png").headers["content-security-policy"] == "sandbox"
    svg = tmp_path / "x.svg"
    svg.write_text('<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>')
    with core.connect() as c, pytest.raises(ValueError, match="unsupported"):
        core.ingest(c, svg, [("a", "other")])


def test_setup_picks_tag_types(app_client):
    cl = app_client()
    assert 'name="types"' in cl.get("/setup").text
    cl.post("/setup", data={**PW, "name": "", "next": "/", "types": "Person, artist,\nplace, other, person"})
    with core.connect() as c:
        assert core.type_names(c) == ["person", "artist", "place", "other"]    # cleaned, no duplicates, other stays last
        assert core.tag_rule(c) == ("other", "other", "other")                 # scraping rule is opt-in
    assert cl.post("/setup", data={**PW, "name": "", "next": "/", "types": "bad/type"}).status_code == 400


def test_clip_window_uses_this_installs_types(app_client):
    cl = app_client()
    cl.post("/setup", data={**PW, "name": "", "next": "/", "types": "person"})
    page = cl.get("/clip").text
    assert '<option value="person">' in page and '"person": "#e91e63"' in page and "idol" not in page


def test_new_install_keeps_its_colours_apart(tmp_path):
    with core.connect(tmp_path / "a") as c:
        a = core.brand_info(c, tmp_path / "a")["theme_key"]
    with core.connect(tmp_path / "b") as c:
        b = core.brand_info(c, tmp_path / "b")["theme_key"]
    assert a.startswith("mb-theme-") and b.startswith("mb-theme-") and a != b   # a fresh install starts with default colours
    import sqlite3
    raw = sqlite3.connect(tmp_path / "a" / "db.sqlite")
    raw.execute("DELETE FROM settings WHERE key='install_id'"); raw.commit(); raw.close()
    with core.connect(tmp_path / "a") as c:
        assert core.brand_info(c, tmp_path / "a")["theme_key"] == "mb-theme"      # older installs keep their saved colours


def test_first_run_chooses_the_password(app_client):
    cl = app_client()
    assert cl.get("/login", follow_redirects=False).headers["location"] == "/"    # nothing to log in with yet
    page = cl.get("/setup").text
    assert 'name="new_password"' in page and 'name="again"' in page
    bad = cl.post("/setup", data={"name": "A", "new_password": "short", "again": "short"})
    assert bad.status_code == 400 and "at least 8" in bad.text
    bad = cl.post("/setup", data={"name": "A", "new_password": "a-long-one-1", "again": "a-long-one-2"})
    assert bad.status_code == 400 and "differ" in bad.text
    assert cl.get("/", follow_redirects=False).headers["location"].startswith("/setup")   # still not set up
    r = cl.post("/setup", data={**PW, "name": "Mine", "next": "/tags"}, follow_redirects=False)
    assert r.headers["location"] == "/tags" and cl.get("/tags", follow_redirects=False).status_code == 200
    with core.connect() as c:
        stored = core.get_setting(c, "password_hash")
    assert stored.startswith("pbkdf2_sha256$") and "a-test-password" not in stored      # only a salted hash
    other = app_client()                                       # another browser, and after a restart
    assert other.get("/", follow_redirects=False).headers["location"].startswith("/login")
    assert other.post("/login", data={"password": "wrong-password"}).status_code == 401
    other.post("/login", data={"password": "a-test-password"})
    assert other.get("/tags", follow_redirects=False).status_code == 200
    assert 'action="/logout"' in other.get("/tags").text
    # setup can't be used again to replace the password
    other.post("/setup", data={"name": "Mine", "new_password": "x-new-password", "again": "x-new-password"})
    assert app_client().post("/login", data={"password": "x-new-password"}).status_code == 401


def test_change_password_needs_the_old_one_and_logs_others_out(app_client):
    cl = app_client()
    cl.post("/setup", data={**PW, "name": "Mine"})
    second = app_client()
    second.post("/login", data={"password": "a-test-password"})
    assert cl.post("/password", data={"current": "nope-nope", "new_password": "b-new-password",
                                      "again": "b-new-password"}).status_code == 401
    r = cl.post("/password", data={"current": "a-test-password", "new_password": "b-new-password",
                                   "again": "b-new-password"}, follow_redirects=False)
    assert r.headers["location"] == "/password?done=1"
    assert "Password changed" in cl.get("/password?done=1").text                  # this browser stays logged in
    assert second.get("/tags", follow_redirects=False).headers["location"].startswith("/login")
    assert app_client().post("/login", data={"password": "a-test-password"}).status_code == 401
    assert app_client().post("/login", data={"password": "b-new-password"}, follow_redirects=False).status_code == 303


def test_password_in_settings_file_wins(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "DATA", tmp_path / "d")
    monkeypatch.delenv("MINIBOORU_SKIP_SETUP", raising=False)
    monkeypatch.setenv("MINIBOORU_PASSWORD", "env-password")
    from minibooru.web import create_app
    cl = TestClient(create_app())
    cl.post("/login", data={"password": "env-password"})
    assert 'name="new_password"' not in cl.get("/setup").text                   # no second password to choose
    cl.post("/setup", data={"name": "Mine"})
    page = cl.get("/password").text
    assert "MINIBOORU_PASSWORD" in page and 'action="/password"' not in page
    assert cl.post("/password", data={"new_password": "c-new-password", "again": "c-new-password"}).status_code == 400


def test_older_open_install_can_add_a_password(app_client):
    with core.connect() as c:                                   # set up before passwords could be chosen in the app
        core.set_setting(c, "site_name", "Old")
    cl = app_client()
    assert cl.get("/tags", follow_redirects=False).status_code == 200            # stays open, as before
    assert "No password yet" in cl.get("/password").text
    cl.post("/password", data={"new_password": "d-new-password", "again": "d-new-password"})
    assert app_client().get("/tags", follow_redirects=False).headers["location"].startswith("/login")
