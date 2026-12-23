"""MINIBOORU_TAILSCALE_USERS: the listed Tailscale logins count as signed in; nobody else, and off by default."""
import pytest
from fastapi.testclient import TestClient

from minibooru import core


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "DATA", tmp_path / "data")
    monkeypatch.setenv("MINIBOORU_PASSWORD", "pw")
    from minibooru.web import create_app
    return lambda: TestClient(create_app(), follow_redirects=False)


def test_listed_login_gets_in(app, monkeypatch):
    monkeypatch.setenv("MINIBOORU_TAILSCALE_USERS", "me@example.com, other@example.com")
    r = app().get("/", headers={"Tailscale-User-Login": "Me@Example.com"})
    assert r.status_code == 200


def test_other_login_must_sign_in(app, monkeypatch):
    monkeypatch.setenv("MINIBOORU_TAILSCALE_USERS", "me@example.com")
    r = app().get("/", headers={"Tailscale-User-Login": "someone@example.com"})
    assert r.status_code == 303 and r.headers["location"].startswith("/login")


def test_off_by_default(app, monkeypatch):
    monkeypatch.delenv("MINIBOORU_TAILSCALE_USERS", raising=False)
    r = app().get("/", headers={"Tailscale-User-Login": "me@example.com"})
    assert r.status_code == 303
