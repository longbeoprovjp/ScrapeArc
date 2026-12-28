"""Tag types (person, artist, place, ...): their order and colours, and the rule that types scraped tags by
their position on the site."""

import re

from .settings import get_setting, set_setting


# Tag types are chosen per install (Tags page, or the first-run setup). "other" always exists and catches everything
# that has no type of its own. Each type has a colour and a place in the list (pos).
OTHER = "other"


OTHER_COLOR = "#9e9e9e"


TYPE_COLORS = ["#e91e63", "#ff9800", "#2196f3", "#4caf50", "#9c27b0", "#00bcd4", "#795548", "#607d8b"]


# Old databases (before tag types could be chosen) had these, plus a rule that typed scraped tags by their position
LEGACY_TYPES = [("idol", "#e91e63"), ("creator", "#ff9800"), (OTHER, OTHER_COLOR)]


_LEGACY_CREATOR = {"creator", "creators", "artist", "artists", "photographer", "photographers", "uploader", "uploaders",
                   "author", "authors"}


_LEGACY_IDOL = {"idol", "idols", "group", "groups", "person", "people", "member", "members"}


def clean_type_name(name: str) -> str:
    n = re.sub(r"\s+", "_", str(name or "").strip().lower())
    if not re.fullmatch(r"[\w-]{1,24}", n):
        raise ValueError("a tag type is 1 to 24 letters, digits, _ or -")
    return n


def tag_types(c) -> list:
    """[(name, color)] in display order; 'other' is always last."""
    rows = c.execute("SELECT name, color FROM categories ORDER BY name=?, pos, name", (OTHER,)).fetchall()
    return [(r[0], r[1]) for r in rows]


def type_names(c) -> list[str]:
    return [n for n, _ in tag_types(c)]


def tag_type(c, category) -> str:
    """A category name from a site, importer or form -> one of this install's types ('other' when it has no such type)."""
    n = re.sub(r"\s+", "_", (category or "").strip().lower())
    return n if n and c.execute("SELECT 1 FROM categories WHERE name=?", (n,)).fetchone() else OTHER


def add_type(c, name: str, color: str | None = None) -> str:
    n = clean_type_name(name)
    if c.execute("SELECT 1 FROM categories WHERE name=?", (n,)).fetchone():
        raise ValueError(f"there is already a tag type called {n}")
    if len(type_names(c)) >= 20:
        raise ValueError("at most 20 tag types")
    used = {col for _, col in tag_types(c)}
    color = color or next((col for col in TYPE_COLORS if col not in used), TYPE_COLORS[0])
    pos = c.execute("SELECT COALESCE(MAX(pos), 0) + 1 FROM categories WHERE name<>?", (OTHER,)).fetchone()[0]
    c.execute("INSERT INTO categories(name, color, pos) VALUES (?, ?, ?)", (n, _color(color), pos))
    return n


def _color(color: str) -> str:
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", color or ""):
        raise ValueError("a colour looks like #e91e63")
    return color.lower()


def edit_type(c, name: str, new_name: str | None = None, color: str | None = None) -> str:
    """Rename and/or recolour a type (its tags and the scraping rule follow the new name)."""
    old = tag_type(c, name)
    if old != name:
        raise ValueError("no such tag type")
    if color:
        c.execute("UPDATE categories SET color=? WHERE name=?", (_color(color), old))
    if new_name is None or clean_type_name(new_name) == old:
        return old
    if old == OTHER:
        raise ValueError("'other' can't be renamed")
    new = clean_type_name(new_name)
    if c.execute("SELECT 1 FROM categories WHERE name=?", (new,)).fetchone():
        raise ValueError(f"there is already a tag type called {new}")
    rule = tag_rule(c)
    c.execute("INSERT INTO categories(name, color, pos) SELECT ?, color, pos FROM categories WHERE name=?", (new, old))
    c.execute("UPDATE tags SET category=? WHERE category=?", (new, old))
    c.execute("DELETE FROM categories WHERE name=?", (old,))
    set_tag_rule(c, *[new if k == old else k for k in rule])
    return new


def delete_type(c, name: str) -> int:
    """Remove a type; its tags become 'other'. Returns how many tags moved."""
    if name == OTHER:
        raise ValueError("'other' can't be deleted")
    if not c.execute("SELECT 1 FROM categories WHERE name=?", (name,)).fetchone():
        raise ValueError("no such tag type")
    moved = c.execute("UPDATE tags SET category=? WHERE category=?", (OTHER, name)).rowcount
    c.execute("DELETE FROM categories WHERE name=?", (name,))
    set_tag_rule(c, *[OTHER if k == name else k for k in tag_rule(c)])
    return moved


def set_tag_types(c, names) -> None:
    """Make sure these types exist (used by the first-run setup); existing ones are kept."""
    have = set(type_names(c))
    for n in names:
        if clean_type_name(n) not in have:
            have.add(add_type(c, n))


# Scraped tags can be typed by their position in the post's tag list (many sites list them in a fixed order,
# e.g. author first). The rule names the type for the first tag, the tags in between, and the last tag.
def tag_rule(c) -> tuple[str, str, str]:
    raw = (get_setting(c, "tag_rule") or "").split(",")
    names = set(type_names(c))
    return tuple(k if k in names else OTHER for k in (raw + [OTHER] * 3)[:3])


def set_tag_rule(c, first: str, middle: str, last: str) -> None:
    names = set(type_names(c))
    set_setting(c, "tag_rule", ",".join(k if k in names else OTHER for k in (first, middle, last)))


def _legacy_type(category) -> str:
    c = (category or "").strip().lower()
    return "creator" if c in _LEGACY_CREATOR else "idol" if c in _LEGACY_IDOL else OTHER
