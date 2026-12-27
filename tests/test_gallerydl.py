"""The gallery-dl importer, without the network: a stand-in gallery-dl writes the files and their JSON sidecars."""
import argparse
import json
from pathlib import Path

import pytest
from PIL import Image

from minibooru.importers import gallerydl


def make_args(**overrides):
    values = {
        "url": "https://example.test/gallery",
        "tag_field": ["tags", "user:source"],
        "title_field": ["title", "description"],
        "keyword": [],
        "limit": 5,
        "sleep": 0,
        "cookies": None,
    }
    values.update(overrides)
    return argparse.Namespace(**values)


def write_media(dest, name, metadata=None, extension=".png"):
    path = Path(dest) / name
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (2, 2), "red").save(path)
    if metadata is not None:
        path.with_name(path.name + ".json").write_text(json.dumps(metadata))
    return path


def test_dig_handles_dotted_missing_and_non_dict_values():
    assert gallerydl.dig({"user": {"name": "Robin"}}, "user.name") == "Robin"
    assert gallerydl.dig({"user": {}}, "user.name") is None
    assert gallerydl.dig({"user": "Robin"}, "user.name") is None


def test_as_list_normalizes_values():
    assert gallerydl.as_list(None) == []
    assert gallerydl.as_list([1, 2]) == ["1", "2"]
    assert gallerydl.as_list(" robin, , bird ") == ["robin", "bird"]


def test_run_imports_media_with_tags_and_title(monkeypatch, tmp_path):
    monkeypatch.setattr(gallerydl, "DATA", tmp_path / "data")
    calls = []

    def fake_run(cmd, check):
        dest = cmd[cmd.index("--dest") + 1]
        write_media(dest, "bird.png", {
            "tags": ["robin", "red"],
            "user": "wild",   # --tag-field user:source = the "user" field, tagged as type "source"
            "title": "A bird",
            "category": "gallery",
        })
        (Path(dest) / "notes.txt").write_text("skip me")
        return None

    def fake_ingest(c, path, tags, title, source):
        calls.append((path.name, tags, title, source))
        return (1, "new")

    monkeypatch.setattr(gallerydl.subprocess, "run", fake_run)
    monkeypatch.setattr(gallerydl, "ingest", fake_ingest)

    stats = gallerydl.run(object(), make_args())

    assert stats == {"new": 1, "duplicate": 0, "filtered": 0, "error": 0}
    assert len(calls) == 1
    name, tags, title, source = calls[0]
    assert name == "bird.png"
    assert title == "A bird"
    assert source == "gallery"
    assert {tag for tag, _ in tags} >= {"robin", "red", "wild"}
    assert {category for tag, category in tags if tag == "wild"} == {"source"}


def test_run_keyword_filters(monkeypatch, tmp_path):
    monkeypatch.setattr(gallerydl, "DATA", tmp_path / "data")
    calls = []

    def fake_run(cmd, check):
        dest = cmd[cmd.index("--dest") + 1]
        write_media(dest, "matching.png", {"title": "", "description": "Robin in a tree"})
        write_media(dest, "filtered.png", {"title": "Blue jay"})
        write_media(dest, "bare.png")   # no sidecar: no text to match, so filtered too

    def fake_ingest(c, path, tags, title, source):
        calls.append((path.name, title))
        return (1, "new")

    monkeypatch.setattr(gallerydl.subprocess, "run", fake_run)
    monkeypatch.setattr(gallerydl, "ingest", fake_ingest)

    stats = gallerydl.run(
        object(),
        make_args(keyword=["robin"], title_field=["title", "description"]),
    )

    assert stats == {"new": 1, "duplicate": 0, "filtered": 2, "error": 0}
    assert calls == [("matching.png", "Robin in a tree")]


def test_run_without_sidecar_imports_with_the_file_name(monkeypatch, tmp_path):
    monkeypatch.setattr(gallerydl, "DATA", tmp_path / "data")
    calls = []
    monkeypatch.setattr(gallerydl.subprocess, "run",
                        lambda cmd, check: write_media(cmd[cmd.index("--dest") + 1], "bare.png"))
    monkeypatch.setattr(gallerydl, "ingest",
                        lambda c, path, tags, title, source: calls.append((title, tags, source)) or (1, "new"))
    assert gallerydl.run(object(), make_args())["new"] == 1
    assert calls == [("bare", [], "https://example.test/gallery")]


def test_run_cookies_and_value_error_count(monkeypatch, tmp_path):
    monkeypatch.setattr(gallerydl, "DATA", tmp_path / "data")
    commands = []

    def fake_run(cmd, check):
        commands.append(cmd)
        dest = cmd[cmd.index("--dest") + 1]
        write_media(dest, "bad.png", {"title": "Bad"})
        write_media(dest, "good.png", {"title": "Good"})

    def fake_ingest(c, path, tags, title, source):
        if path.name == "bad.png":
            raise ValueError("invalid media")
        return (1, "new")

    monkeypatch.setattr(gallerydl.subprocess, "run", fake_run)
    monkeypatch.setattr(gallerydl, "ingest", fake_ingest)

    stats = gallerydl.run(object(), make_args(cookies="cookies.txt"))

    assert stats == {"new": 1, "duplicate": 0, "filtered": 0, "error": 1}
    assert "--cookies" in commands[0]
    assert commands[0][commands[0].index("--cookies") + 1] == "cookies.txt"

    commands.clear()
    gallerydl.run(object(), make_args(cookies=None))
    assert all("--cookies" not in cmd for cmd in commands)
