"""Duplicates: merging posts, the 'Sure duplicates' clean-up, and collapsing resized copies inside a post."""
import hashlib

from .. import similar
from .base import base_dir
from .tags import lookup_tag, UPLOAD_TAG
from .files import post_files
from .trash import delete_post, _remove_file_if_unused


def merge_posts(c, ids) -> int | None:
    """Merge posts into the first one (in the order given): it gets every file of the others (after its own, in order,
    each file once), all their tags, and the favorite star if any had it; their scrape records point at it, so a
    rescan doesn't save them again. The other posts are removed; no file is deleted. Returns the merged post's id."""
    ids = list(dict.fromkeys(int(i) for i in ids))
    ids = [i for i in ids if c.execute("SELECT 1 FROM posts WHERE id=?", (i,)).fetchone()]
    if len(ids) < 2:
        return ids[0] if ids else None
    target, others = ids[0], ids[1:]
    have = {f["sha"] for f in post_files(c, target)}
    pos = c.execute("SELECT COALESCE(MAX(pos), 0) FROM post_media WHERE post_id=?", (target,)).fetchone()[0]
    for pid in others:
        for f in post_files(c, pid):
            if f["sha"] not in have:
                pos += 1
                have.add(f["sha"])
                c.execute("INSERT INTO post_media VALUES (?,?,?,?,?,?,?)",
                          (target, pos, f["sha"], f["ext"], f["mime"], f["w"], f["h"]))
    q = ",".join("?" * len(others))
    c.execute(f"INSERT OR IGNORE INTO post_tags SELECT ?, tag_id FROM post_tags WHERE post_id IN ({q}) AND tag_id IS NOT ?",
              (target, *others, lookup_tag(c, UPLOAD_TAG)))   # 'upload' stays only if the merged post is an upload itself
    c.execute(f"UPDATE posts SET favorite=MAX(favorite, (SELECT MAX(favorite) FROM posts WHERE id IN ({q}))) WHERE id=?",
              (*others, target))
    c.execute(f"UPDATE scraped SET post_id=? WHERE post_id IN ({q})", (target, *others))
    c.execute(f"UPDATE deleted_media SET post_id=? WHERE post_id IN ({q})", (target, *others))
    for a, b, dist in c.execute(f"SELECT a, b, dist FROM dup_flags WHERE status='open' AND (a IN ({q}) OR b IN ({q})) ORDER BY dist",
                                (*others, *others)).fetchall():   # what looked like one of them now looks like the merged post
        rest = {a, b} - set(ids)
        if rest:
            c.execute("INSERT OR IGNORE INTO dup_flags(a, b, dist) VALUES (?,?,?)", (*sorted((target, rest.pop())), dist))
    c.execute(f"DELETE FROM posts WHERE id IN ({q})", others)   # cascades: their post_media, post_tags, dup_flags
    return target


def resolve_duplicate(c, keep: int, drop: int, data=None) -> bool:
    """`drop` is a copy of `keep`. `keep` gets drop's tags (but not the upload tag: that one only stays on a post that was
    uploaded itself), its favorite star and its scrape records, and drop's file is remembered as removed, so a rescan
    doesn't save the copy again. Then drop is deleted. Returns False if either post is gone."""
    if keep == drop or c.execute("SELECT COUNT(*) FROM posts WHERE id IN (?,?)", (keep, drop)).fetchone()[0] != 2:
        return False
    c.execute("INSERT OR IGNORE INTO post_tags SELECT ?, tag_id FROM post_tags WHERE post_id=? AND tag_id IS NOT ?",
              (keep, drop, lookup_tag(c, UPLOAD_TAG)))
    c.execute("UPDATE posts SET favorite=MAX(favorite, (SELECT favorite FROM posts WHERE id=?)) WHERE id=?", (drop, keep))
    c.execute("UPDATE scraped SET post_id=? WHERE post_id=?", (keep, drop))
    c.execute("UPDATE deleted_media SET post_id=? WHERE post_id=?", (keep, drop))
    keep_shas = {f["sha"] for f in post_files(c, keep)}
    for f in post_files(c, drop):
        if f["sha"] not in keep_shas:
            c.execute("INSERT OR REPLACE INTO deleted_media(sha256, post_id) VALUES (?, ?)", (f["sha"], keep))
    delete_post(c, drop, data)
    return True


def _img_hash(c, sha: str):
    """The stored 64-bit picture fingerprint of a file, or None (video, not fingerprinted, or a flat picture)."""
    r = c.execute("SELECT hashes FROM fingerprints WHERE sha256=? AND kind='image'", (sha,)).fetchone()
    if not r or not r[0]:
        return None
    h = int(r[0].split()[0], 16)
    return h if similar.informative(h) else None


def closest_files(c, fa: list, fb: list):
    """(i, j, distance) of the two most alike pictures between two posts' file lists (post_files), or None."""
    hb = [_img_hash(c, f["sha"]) if f["is_image"] else None for f in fb]
    best = None
    for i, f in enumerate(fa):
        ha = _img_hash(c, f["sha"]) if f["is_image"] else None
        if ha is None:
            continue
        for j, h in enumerate(hb):
            if h is not None and (best is None or (ha ^ h).bit_count() < best[2]):
                best = (i, j, (ha ^ h).bit_count())
    return best


SURE_MAX_DIST = 2   # of 64 fingerprint bits; IMG_MAX_DIST (5) flags a pair, this close counts as certain


def _same_shape(a: dict, b: dict) -> bool:
    return bool(a["w"] and a["h"] and b["w"] and b["h"]) and abs(a["w"] / a["h"] - b["w"] / b["h"]) < 0.02


def pairs_digest(pairs) -> str:
    """Which pairs a page showed, so its button can't resolve other ones."""
    h = hashlib.sha256()
    for keep, drop, *_ in pairs:
        h.update(f"{keep},{drop}\n".encode())
    return h.hexdigest()[:16]


def sure_duplicates(c, data=None, detail=False) -> list:
    """Open look-alike pairs that are certainly the same picture, as (keep, drop) pairs ((keep, drop, sha of the kept
    post's matching file) with detail=True). Two kinds:
      * two single-picture posts, fingerprints at most SURE_MAX_DIST bits apart and the same shape: keep the bigger
        picture, then the bigger file, then the older post;
      * a single picture that is already one of the pictures of a multi-file post (same test against its closest
        file): the multi-file post is kept, so none of its pictures is lost. Left for review by hand when the single
        picture is sharper than the copy inside the other post.
    Videos, two multi-file posts, colour variants and less certain pairs are left for review by hand."""
    base = base_dir(data)

    def rank(pid):
        p = c.execute("SELECT sha256, ext, width, height FROM posts WHERE id=?", (pid,)).fetchone()
        f = base / "files" / p[0][:2] / f"{p[0]}.{p[1]}"
        return (p[2] * p[3], f.stat().st_size if f.exists() else 0, -pid)

    found = []
    for a, b in c.execute("""SELECT f.a, f.b FROM dup_flags f JOIN posts pa ON pa.id=f.a JOIN posts pb ON pb.id=f.b
        WHERE f.status='open' AND f.dist <= ? AND pa.mime LIKE 'image/%' AND pb.mime LIKE 'image/%'
          AND pa.width > 0 AND pa.height > 0 AND pb.width > 0 AND pb.height > 0
          AND ABS(1.0 * pa.width / pa.height - 1.0 * pb.width / pb.height) < 0.02
          AND NOT EXISTS (SELECT 1 FROM post_media m WHERE m.post_id IN (f.a, f.b))
        ORDER BY f.dist, f.a, f.b""", (SURE_MAX_DIST,)).fetchall():
        keep, drop = (a, b) if rank(a) >= rank(b) else (b, a)
        found.append((keep, drop, c.execute("SELECT sha256 FROM posts WHERE id=?", (keep,)).fetchone()[0]))
    for a, b in c.execute("""SELECT f.a, f.b FROM dup_flags f WHERE f.status='open'
        AND EXISTS (SELECT 1 FROM post_media m WHERE m.post_id IN (f.a, f.b)) ORDER BY f.dist, f.a, f.b""").fetchall():
        fa, fb = post_files(c, a), post_files(c, b)
        if (len(fa) == 1) == (len(fb) == 1):          # two multi-file posts: by hand
            continue
        single, multi, fs, fm = (a, b, fa, fb) if len(fa) == 1 else (b, a, fb, fa)
        m = closest_files(c, fs, fm)
        if not fs[0]["is_image"] or not m or m[2] > SURE_MAX_DIST or not _same_shape(fs[0], fm[m[1]]):
            continue
        if fm[m[1]]["w"] * fm[m[1]]["h"] < fs[0]["w"] * fs[0]["h"]:   # the single one is sharper: by hand
            continue
        found.append((multi, single, fm[m[1]]["sha"]))
    out, gone = [], set()
    for keep, drop, sha in found:
        if keep in gone or drop in gone:   # chains (a~b, b~c): each post is removed at most once
            continue
        match = next(f for f in post_files(c, keep) if f["sha"] == sha)
        pair = (match, post_files(c, drop)[0])
        files = [base / "files" / f["sha"][:2] / f"{f['sha']}.{f['ext']}" for f in pair]
        if not all(f.exists() for f in files) or any(similar.is_animated(f) for f in files):
            continue
        small = [t if t.exists() else f for t, f in zip([base / "thumbs" / f"{f['sha']}.jpg" for f in pair], files)]
        if not similar.same_colours(*small):   # alike in grey only (a colour variant, or can't be read): by hand
            continue
        out.append((keep, drop, sha) if detail else (keep, drop))
        gone.add(drop)
    return out


def collapse_copies(c, pid: int, data=None, apply: bool = True) -> int:
    """For a post saved before copies were caught at import: keep only the highest-resolution copy of each picture
    (see similar.drop_copies). The post's first file becomes that best copy when needed. Returns files removed
    (or that would be removed, with apply=False)."""
    base = base_dir(data)
    files = post_files(c, pid)
    if len(files) < 2:
        return 0
    paths = [base / "files" / f["sha"][:2] / f"{f['sha']}.{f['ext']}" for f in files]
    present = [p for p in paths if p.exists()]
    if len(present) != len(paths):
        return 0       # a file is missing on disk: leave this post alone
    kept, dropped = similar.drop_copies(paths)
    if not dropped or not apply:
        return dropped
    by_path = dict(zip(paths, files))
    keep = [by_path[p] for p in kept]
    first = keep[0]
    if first["sha"] != files[0]["sha"]:
        other = c.execute("SELECT id FROM posts WHERE sha256=? AND id!=?", (first["sha"], pid)).fetchone()
        if other:
            return 0   # that file is another post's main file (posts.sha256 is unique): leave this post alone
        c.execute("UPDATE posts SET sha256=?, ext=?, mime=?, width=?, height=? WHERE id=?",
                  (first["sha"], first["ext"], first["mime"], first["w"], first["h"], pid))
    c.execute("DELETE FROM post_media WHERE post_id=?", (pid,))
    c.executemany("INSERT INTO post_media VALUES (?,?,?,?,?,?,?)",
                  [(pid, i, f["sha"], f["ext"], f["mime"], f["w"], f["h"]) for i, f in enumerate(keep[1:], 1)])
    kept_shas = {f["sha"] for f in keep}
    for f in files:
        if f["sha"] not in kept_shas:
            _remove_file_if_unused(c, base, f["sha"], f["ext"])
    # a removed copy may have been what matched another post: look again with the pictures that are left
    c.execute("DELETE FROM dup_flags WHERE (a=? OR b=?) AND status='open'", (pid, pid))
    for f in keep:
        similar.check_file(c, pid, base, f["sha"], f["ext"], f["mime"])
    return dropped
