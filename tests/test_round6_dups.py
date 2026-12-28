"""Duplicate clean-up must not lose pictures: colour variants, missing files, merged posts; blocked tags; title searches."""
import pytest
from PIL import Image, ImageDraw

from minibooru import core, similar
from test_copies import scene
from test_sure_dups import data, flag, post  # noqa: F401  (a fixture and helpers)


def variant(colour, seed=1):
    """The same drawing with its main shape in another colour; red and this green are the same grey."""
    im = scene(seed)
    ImageDraw.Draw(im).rectangle([200, 120, 420, 300], fill=colour)
    return im


RED, GREEN = (255, 0, 0), (0, 130, 0)


def ingest(c, im, path):
    im.save(path)
    return core.ingest(c, path, ["x"], title=path.stem, source="https://example.com/" + path.stem)[0]


def test_colour_variants_in_one_post_are_both_kept(tmp_path):
    red, green, small = tmp_path / "red.png", tmp_path / "green.png", tmp_path / "small.jpg"
    variant(RED).save(red)
    variant(GREEN).save(green)
    variant(RED).resize((300, 200)).save(small, quality=70)
    assert similar.copy_diff(similar._copy_info(red), similar._copy_info(green))[0] < 1       # alike in grey
    kept, dropped = similar.drop_copies([red, green, small])
    assert kept == [red, green] and dropped == 1                                              # a real copy still goes


def test_colour_variants_are_never_sure_duplicates(data):  # noqa: F811
    with core.connect() as c:
        ingest(c, variant(RED), data / "red.png")
        ingest(c, variant(GREEN), data / "green.png")
        assert c.execute("SELECT dist FROM dup_flags WHERE status='open'").fetchone()[0] <= core.SURE_MAX_DIST
        assert core.sure_duplicates(c) == []
        a = ingest(c, scene(5), data / "big.png")
        b = ingest(c, scene(5).resize((300, 200)), data / "small.png")
        assert core.sure_duplicates(c) == [(a, b)]


def test_a_post_whose_file_is_gone_is_not_kept_over_a_good_one(data):  # noqa: F811
    with core.connect() as c:
        a = ingest(c, scene(5), data / "big.png")
        b = ingest(c, scene(5).resize((300, 200)), data / "small.png")
        assert core.sure_duplicates(c) == [(a, b)]
        sha = c.execute("SELECT sha256 FROM posts WHERE id=?", (a,)).fetchone()[0]
        (core.DATA / "files" / sha[:2] / f"{sha}.png").unlink()
        assert core.sure_duplicates(c) == []


def test_merging_keeps_look_alike_pairs(data):  # noqa: F811
    with core.connect() as c:
        a, b, other, done = (post(c, data, n, (60, 60), n, []) for n in ("red", "blue", "lime", "navy"))
        flag(c, b, other, 1)
        flag(c, a, b, 3)
        flag(c, a, done, 2)
        c.execute("UPDATE dup_flags SET status='dismissed' WHERE dist=2")
        flag(c, b, done, 4)
        core.merge_posts(c, [a, b])
        assert sorted(tuple(r) for r in c.execute("SELECT a, b, dist, status FROM dup_flags")) == [
            (a, other, 1, "open"), (a, done, 2, "dismissed")]                    # your own decision stays


def test_collapsing_copies_looks_for_matches_again(data):  # noqa: F811
    with core.connect() as c:
        a = ingest(c, scene(1).resize((150, 100)), data / "thumb.png")
        scene(1).save(data / "big.png")
        core.add_media(c, a, data / "big.png")
        b = ingest(c, scene(7), data / "else.png")
        c.execute("DELETE FROM dup_flags")
        flag(c, a, b, 2)                                                         # only the small copy matched b
        assert core.collapse_copies(c, a) == 1
        assert c.execute("SELECT COUNT(*) FROM dup_flags").fetchone()[0] == 0


def test_a_blocked_tag_does_not_come_back_through_another_tag(data):  # noqa: F811
    with core.connect() as c:
        pid = post(c, data, "red", (60, 60), "red", [])
        core.add_implication(c, "preview", "spoiler")
        c.execute("INSERT INTO blocked_tags VALUES ('spoiler')")
        core.add_tags(c, pid, ["preview"])
        assert [t["name"] for t in core.post_tags(c, pid)] == ["preview"]
        with pytest.raises(ValueError, match="blocked"):
            core.add_implication(c, "teaser", "spoiler")


def test_title_search_takes_signs_literally(data):  # noqa: F811
    with core.connect() as c:
        for n, colour in (("photo_1", "red"), ("photoA1", "blue"), ("photo21", "lime")):
            post(c, data, n, (60, 60), colour, [])
        assert [r["title"] for r in core.search(c, "title:photo_1")[0]] == ["photo_1"]


def test_a_video_frame_that_times_out_keeps_its_place(tmp_path, monkeypatch):
    import subprocess
    calls = []

    def run(cmd, **kw):
        if cmd[0] == "ffprobe":
            return subprocess.CompletedProcess(cmd, 0, stdout="60")
        calls.append(cmd)
        if len(calls) == 2:
            raise subprocess.TimeoutExpired(cmd, 60)
        return subprocess.CompletedProcess(cmd, 0, stdout=bytes((len(calls) * 7 + i * i) % 256 for i in range(72)))
    monkeypatch.setattr(similar.shutil, "which", lambda n: n)
    monkeypatch.setattr(similar.subprocess, "run", run)
    hashes = similar.video_hashes(tmp_path / "x.mp4")
    assert len(hashes) == similar.VID_FRAMES and hashes[1] == 0
