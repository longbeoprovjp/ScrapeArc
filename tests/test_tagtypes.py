"""Tag types: names, colours, display order and the rule for scraped tags."""
import pytest

from minibooru import core
from minibooru.core.settings import get_setting, set_setting
from minibooru.core.tagtypes import (
    OTHER_COLOR, TYPE_COLORS, add_type, clean_type_name, delete_type, edit_type,
    set_tag_rule, set_tag_types, tag_rule, tag_type, tag_types, type_names,
)


@pytest.fixture
def data(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "DATA", tmp_path / "data")
    monkeypatch.delenv("MINIBOORU_PASSWORD", raising=False)
    return tmp_path


def test_clean_type_name():
    assert clean_type_name("  Main   Artist  ") == "main_artist"
    assert clean_type_name("Artist-2") == "artist-2"
    assert clean_type_name("a" * 24) == "a" * 24


@pytest.mark.parametrize("name", ["", "   ", "a" * 25, "artist#"])
def test_clean_type_name_rejects_bad_names(name):
    with pytest.raises(ValueError):
        clean_type_name(name)


def test_fresh_database(data):
    with core.connect() as c:
        assert tag_types(c) == [("other", OTHER_COLOR)]
        assert tag_rule(c) == ("other", "other", "other")


def test_add_type_first_unused_colour_and_order(data):
    with core.connect() as c:
        assert add_type(c, "Main Artist") == "main_artist"
        add_type(c, "place", TYPE_COLORS[2])
        add_type(c, "person")
        add_type(c, "group")
        assert tag_types(c) == [
            ("main_artist", TYPE_COLORS[0]),
            ("place", TYPE_COLORS[2]),
            ("person", TYPE_COLORS[1]),
            ("group", TYPE_COLORS[3]),
            ("other", OTHER_COLOR),
        ]


def test_add_type_rejects_duplicate(data):
    with core.connect() as c:
        add_type(c, "main_artist")
        with pytest.raises(ValueError):
            add_type(c, " Main Artist ")


@pytest.mark.parametrize("color", ["red", "123456", "#123", "#abcdefg", "#gggggg"])
def test_add_type_rejects_bad_colour(data, color):
    with core.connect() as c:
        with pytest.raises(ValueError):
            add_type(c, "artist", color)
        assert type_names(c) == ["other"]


def test_add_type_limit(data):
    with core.connect() as c:
        for i in range(19):
            add_type(c, f"type{i}")
        assert len(type_names(c)) == 20
        with pytest.raises(ValueError, match="at most 20"):
            add_type(c, "extra")


def test_tag_type(data):
    with core.connect() as c:
        add_type(c, "main_artist")
        assert tag_type(c, "  Main   ARTIST ") == "main_artist"
        assert tag_type(c, "unknown") == "other"
        assert tag_type(c, "") == "other"
        assert tag_type(c, "   ") == "other"
        assert tag_type(c, None) == "other"


def test_edit_type_recolour(data):
    with core.connect() as c:
        add_type(c, "artist")
        assert edit_type(c, "artist", color="#ABCDEF") == "artist"
        assert tag_types(c) == [("artist", "#abcdef"), ("other", OTHER_COLOR)]


def test_edit_type_rename(data):
    with core.connect() as c:
        add_type(c, "artist", "#123456")
        add_type(c, "place")
        c.executemany("INSERT INTO tags(name, category) VALUES (?, ?)",
                      [("robin", "artist"), ("alex", "artist"), ("stage", "place")])
        set_tag_rule(c, "artist", "place", "artist")

        assert edit_type(c, "artist", "Main Artist") == "main_artist"
        assert tag_types(c) == [
            ("main_artist", "#123456"), ("place", TYPE_COLORS[0]), ("other", OTHER_COLOR),
        ]
        assert dict(c.execute("SELECT name, category FROM tags")) == {
            "robin": "main_artist", "alex": "main_artist", "stage": "place",
        }
        assert tag_rule(c) == ("main_artist", "place", "main_artist")


def test_edit_type_refuses_renaming_other(data):
    with core.connect() as c:
        with pytest.raises(ValueError):
            edit_type(c, "other", "misc")
        assert type_names(c) == ["other"]


def test_edit_type_refuses_existing_name(data):
    with core.connect() as c:
        add_type(c, "artist")
        add_type(c, "place")
        with pytest.raises(ValueError):
            edit_type(c, "artist", "Place")
        assert type_names(c) == ["artist", "place", "other"]


def test_delete_type(data):
    with core.connect() as c:
        add_type(c, "artist")
        add_type(c, "place")
        c.executemany("INSERT INTO tags(name, category) VALUES (?, ?)",
                      [("robin", "artist"), ("alex", "artist"), ("stage", "place")])
        set_tag_rule(c, "artist", "place", "artist")

        assert delete_type(c, "artist") == 2
        assert type_names(c) == ["place", "other"]
        assert dict(c.execute("SELECT name, category FROM tags")) == {
            "robin": "other", "alex": "other", "stage": "place",
        }
        assert tag_rule(c) == ("other", "place", "other")
        assert get_setting(c, "tag_rule") == "other,place,other"


@pytest.mark.parametrize("name", ["other", "unknown"])
def test_delete_type_refuses_other_and_unknown(data, name):
    with core.connect() as c:
        with pytest.raises(ValueError):
            delete_type(c, name)
        assert type_names(c) == ["other"]


def test_set_tag_rule_maps_unknown_names(data):
    with core.connect() as c:
        add_type(c, "artist")
        set_tag_rule(c, "unknown", "artist", "missing")
        assert get_setting(c, "tag_rule") == "other,artist,other"
        assert tag_rule(c) == ("other", "artist", "other")


def test_tag_rule_pads_missing_parts(data):
    with core.connect() as c:
        add_type(c, "artist")
        add_type(c, "place")
        set_setting(c, "tag_rule", "artist")
        assert tag_rule(c) == ("artist", "other", "other")
        set_setting(c, "tag_rule", "artist,place")
        assert tag_rule(c) == ("artist", "place", "other")


def test_set_tag_types_adds_only_missing(data):
    with core.connect() as c:
        add_type(c, "artist", "#123456")
        add_type(c, "place", "#654321")
        set_tag_types(c, ["Artist", "Main Subject", "other"])
        assert tag_types(c) == [
            ("artist", "#123456"),
            ("place", "#654321"),
            ("main_subject", TYPE_COLORS[0]),
            ("other", OTHER_COLOR),
        ]
