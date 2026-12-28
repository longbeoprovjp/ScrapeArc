"""Tags: names, aliases, implications, adding and removing them on posts."""

import re

from .tagtypes import OTHER, tag_type


# ---------- tag names ----------
def normalize_tag(name: str) -> str:
    """lowercase, whitespace -> '_', strip characters with special meaning in search."""
    name = re.sub(r"[\s]+", "_", name.strip().lower())
    name = re.sub(r"[,:\\/*?\"<>|]+", "_", name)
    return re.sub(r"_+", "_", name).strip("_-")


def is_english_tag(name: str) -> bool:
    """True when every letter in the tag is plain ASCII (Korean, Japanese, Cyrillic, accented... are rejected)."""
    return bool(name.strip()) and all(ch.isascii() or not ch.isalpha() for ch in name)


def english_tags(tags):
    """Keep only English tags from an iterable of 'name' or ('name', 'category'). Returns (kept, dropped_count)."""
    kept, dropped = [], 0
    for t in tags:
        if is_english_tag(t if isinstance(t, str) else t[0]):
            kept.append(t)
        else:
            dropped += 1
    return kept, dropped


def lookup_tag(c, name: str):
    """tag id for a name or alias, or None. Never creates anything."""
    n = normalize_tag(name)
    row = c.execute("SELECT tag_id FROM aliases WHERE alias=?", (n,)).fetchone()
    if row:
        return row[0]
    row = c.execute("SELECT id FROM tags WHERE name=?", (n,)).fetchone()
    return row[0] if row else None


def get_or_create_tag(c, name: str, category: str | None = None) -> int | None:
    n = normalize_tag(name)
    if not n:
        return None
    tid = lookup_tag(c, n)
    kind = tag_type(c, category)
    if tid is None:
        cur = c.execute("INSERT INTO tags(name, category) VALUES (?, ?)", (n, kind))
        return cur.lastrowid
    if kind != OTHER:  # an 'other' tag gets a type when a post shows it as one; a typed tag is never downgraded
        c.execute("UPDATE tags SET category=? WHERE id=? AND category='other'", (kind, tid))
    return tid


def expand_implications(c, tag_ids):
    seen, stack = set(), list(tag_ids)
    while stack:
        t = stack.pop()
        if t in seen:
            continue
        seen.add(t)
        stack += [r[0] for r in c.execute("SELECT implies_id FROM implications WHERE tag_id=?", (t,))]
    return seen


def _blocked_ids(c) -> set[int]:
    return {r[0] for r in c.execute("SELECT id FROM tags WHERE name IN (SELECT name FROM blocked_tags)")}


def add_tags(c, post_id: int, tags) -> None:
    """tags: iterable of 'name' or ('name', 'category')."""
    ids = set()
    blocked = {r[0] for r in c.execute("SELECT name FROM blocked_tags")}
    for t in tags:
        name, cat = (t, None) if isinstance(t, str) else t
        if normalize_tag(name) in blocked:
            continue
        tid = get_or_create_tag(c, name, cat)
        if tid:
            ids.add(tid)
    for tid in expand_implications(c, ids) - _blocked_ids(c):   # an implied tag can be blocked too
        c.execute("INSERT OR IGNORE INTO post_tags VALUES (?, ?)", (post_id, tid))


def set_tags(c, post_id: int, names) -> None:
    c.execute("DELETE FROM post_tags WHERE post_id=?", (post_id,))
    add_tags(c, post_id, names)


def bulk_tags(c, post_ids, add=(), remove=()) -> tuple[int, int]:
    """Add and/or remove tags on many posts at once ("Select posts" -> Edit tags). Removing goes first, so a tag in both
    lists ends up on the posts. Removing only takes off the tag named (or the tag an alias points to), not what it implies.
    Returns (posts that exist, tag links taken off)."""
    ids = [r[0] for r in c.execute(f"SELECT id FROM posts WHERE id IN ({','.join('?' * len(post_ids))})", list(post_ids))] \
        if post_ids else []
    gone = 0
    drop = {t for t in (lookup_tag(c, n) for n in remove) if t is not None}
    for pid in ids:
        for tid in drop:
            gone += c.execute("DELETE FROM post_tags WHERE post_id=? AND tag_id=?", (pid, tid)).rowcount
        if add:
            add_tags(c, pid, add)
    return len(ids), gone


def add_implication(c, tag: str, implies: str) -> None:
    a, b = get_or_create_tag(c, tag), get_or_create_tag(c, implies)
    if a is None or b is None or a == b:
        raise ValueError("invalid implication")
    implied = expand_implications(c, [b])
    if a in implied:
        raise ValueError("implication would create a loop")
    if b in _blocked_ids(c):
        raise ValueError(f"'{normalize_tag(implies)}' is a blocked tag; unblock it first")
    c.execute("INSERT OR IGNORE INTO implications VALUES (?, ?)", (a, b))
    # apply retroactively
    for (pid,) in c.execute("SELECT post_id FROM post_tags WHERE tag_id=?", (a,)).fetchall():
        c.executemany("INSERT OR IGNORE INTO post_tags VALUES (?, ?)", [(pid, tid) for tid in implied])


def add_alias(c, alias: str, target: str) -> None:
    al, tid = normalize_tag(alias), get_or_create_tag(c, target)
    if not al or tid is None:
        raise ValueError("invalid alias")
    if c.execute("SELECT 1 FROM tags WHERE name=?", (al,)).fetchone():
        raise ValueError(f"'{al}' is already a real tag; merge it first")
    c.execute("INSERT OR REPLACE INTO aliases VALUES (?, ?)", (al, tid))


def delete_tag(c, name: str, block: bool = False) -> bool:
    """Delete a tag everywhere (posts keep existing, just lose it). block=True also stops future imports re-adding it."""
    tid = lookup_tag(c, name)
    n = normalize_tag(name)
    if tid is not None:
        row = c.execute("SELECT name FROM tags WHERE id=?", (tid,)).fetchone()
        n = row[0]
        c.execute("DELETE FROM tags WHERE id=?", (tid,))   # cascades to post_tags, aliases, implications
    if block and n:
        c.execute("INSERT OR IGNORE INTO blocked_tags VALUES (?)", (n,))
    return tid is not None


def post_tags(c, post_id: int):
    return c.execute("""SELECT t.name, t.category, cat.color FROM post_tags pt
        JOIN tags t ON t.id=pt.tag_id JOIN categories cat ON cat.name=t.category
        WHERE pt.post_id=? ORDER BY t.category, t.name""", (post_id,)).fetchall()


def tags_for_posts(c, post_ids) -> dict:
    """{post_id: [(name, color), ...]} for many posts in one query (for grids)."""
    ids = list(post_ids)
    out = {i: [] for i in ids}
    if ids:
        q = ",".join("?" * len(ids))
        for r in c.execute(f"""SELECT pt.post_id, t.name, cat.color FROM post_tags pt
            JOIN tags t ON t.id=pt.tag_id JOIN categories cat ON cat.name=t.category
            WHERE pt.post_id IN ({q}) ORDER BY t.category, t.name""", ids):
            out[r[0]].append((r[1], r[2]))
    return out


UPLOAD_TAG = "upload"
