"""Regression tests for gallery-dl errors, upload chunks and repeated tag types."""
import argparse
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from minibooru import core
from minibooru.core.tagtypes import set_tag_types, type_names
from minibooru.importers import gallerydl


@pytest.fixture
def data(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "DATA", tmp_path / "data")
    monkeypatch.setattr(gallerydl, "DATA", tmp_path / "data")
    monkeypatch.delenv("MINIBOORU_PASSWORD", raising=False)
    return tmp_path


def run_gallerydl(monkeypatch, returncode):
    def fake_run(cmd, check):
        dest = Path(cmd[cmd.index("--dest") + 1])
        for i, color in enumerate(("red", "green", "blue")):
            path = dest / f"{i}.png"
            Image.new("RGB", (2, 2), color).save(path)
            path.with_name(path.name + ".json").write_text("{" if i == 1 else "{}")
        return SimpleNamespace(returncode=returncode)

    monkeypatch.setattr(gallerydl.subprocess, "run", fake_run)
    args = argparse.Namespace(url="https://example.test/gallery", tag_field=[], title_field=[],
                              keyword=[], limit=5, sleep=0, cookies=None)
    with core.connect() as c:
        return gallerydl.run(c, args)


def test_gallerydl_skips_broken_sidecar(data, monkeypatch):
    stats = run_gallerydl(monkeypatch, 0)
    assert stats["new"] == 2
    assert stats["error"] == 1


def test_gallerydl_counts_nonzero_returncode(data, monkeypatch):
    stats = run_gallerydl(monkeypatch, 4)
    assert stats["new"] == 2
    assert stats["error"] == 2


def test_upload_together_missing_post(data):
    from minibooru.web import create_app
    cl = TestClient(create_app())
    image = BytesIO()
    Image.new("RGB", (2, 2), "red").save(image, format="PNG")
    response = cl.post("/upload", data={"together": "1", "into": "999", "ajax": "1"},
                       files={"files": ("bird.png", image.getvalue(), "image/png")})
    assert response.status_code == 404
    assert "The post these files belong to is gone (deleted meanwhile?). Nothing from this part was added." in response.text
    with core.connect() as c:
        assert c.execute("SELECT COUNT(*) FROM posts").fetchone()[0] == 0


def test_set_tag_types_adds_cleaned_names_once(data):
    with core.connect() as c:
        set_tag_types(c, ["Artist", "artist"])
        assert type_names(c) == ["artist", "other"]
