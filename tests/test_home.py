"""Studio Home (ADR-080): the edits it lists, the folders it browses, the starter pack's
picks, and the buttons (draft, open, export) through its own HTTP endpoints."""

import json
import os
import shutil
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import pytest

from kinetix import fetch, home
from kinetix.errors import KinetixError


def _edit(folder: Path, size: list[int] | None = None, frames: int = 0) -> Path:
    folder.mkdir(parents=True)
    (folder / "edit.html").write_text("<!doctype html>", encoding="utf-8")
    if size:
        doc = {"size": size, "frames": frames, "cuts": [{"at": 0}]}
        (folder / "timeline.json").write_text(json.dumps(doc), encoding="utf-8")
    return folder


def test_the_home_lists_recent_then_examples_drafts_and_code(tmp_path: Path) -> None:
    # The recents are the worker's: another Home test may have drafted (and remembered) first.
    home.recent_path().unlink(missing_ok=True)
    root = tmp_path / "work"
    opener = _edit(root / "examples" / "opener")
    _edit(root / "drafts" / "tall", [1080, 1920], 1800)
    _edit(root / "drafts" / "tall" / "clips" / "inner")  # inside an edit: not another edit
    _edit(root / "node_modules" / "pkg")  # tooling: never walked
    _edit(root / "a" / "b" / "c" / "d" / "e" / "deep")  # past SCAN_DEPTH
    os.utime(opener / "edit.html", (1_000, 1_000))  # older than the draft: listed after it
    elsewhere = _edit(tmp_path / "mine" / "wide", [1920, 1080], 600)
    home.remember(elsewhere)  # drafted from the Home: listed though outside root
    cards = home.cards(root)
    assert [(c.name, c.group) for c in cards] == [
        ("wide", "recent"),
        ("tall", "draft"),
        ("opener", "example"),
    ]
    wide = cards[0]
    assert (wide.studio, wide.aspect, wide.seconds, wide.out) == (True, "16:9", 10.0, False)
    assert (cards[1].aspect, cards[1].seconds) == ("9:16", 30.0)
    home.remember(opener)  # opened again: first, and listed once
    again = home.cards(root)
    assert [c.name for c in again][:2] == ["opener", "wide"] and len(again) == 3


def test_browsing_counts_media_and_lists_style_clips(tmp_path: Path) -> None:
    clips = tmp_path / "shoot" / "day1"
    clips.mkdir(parents=True)
    for name in ("a.mp4", "b.MOV", "song.mp3", "notes.txt"):
        (clips / name).write_bytes(b"x")
    (tmp_path / "shoot" / "ref.webm").write_bytes(b"x")
    got = home.browse(str(tmp_path / "shoot"), tmp_path)
    assert got.dirs == [home.Folder("day1", str(clips.resolve()), 2, 1)]
    assert got.files == [str((tmp_path / "shoot" / "ref.webm").resolve())]
    assert got.parent == str(tmp_path.resolve())
    top = home.browse("", tmp_path)  # empty: the root
    assert top.path == str(tmp_path.resolve())
    # Media one level down count: ref.webm + day1's two videos and its song.
    assert (top.dirs[0].videos, top.dirs[0].audios) == (3, 1)
    with pytest.raises(KinetixError, match="no folder"):
        home.browse(str(tmp_path / "missing"), tmp_path)


def _hit(n: int, title: str, seconds: float, kind: str = "video") -> fetch.Hit:
    return fetch.Hit(f"wikimedia:{kind}/{n}", title, "", "pdm", seconds, 0, 0, "", "", "webm")


def test_the_starter_pack_takes_short_distinct_shots_and_one_long_bed() -> None:
    videos = [
        _hit(1, "Ialy Traverses the Western Indian Ocean - labels", 9.2),
        _hit(2, "Ialy Traverses the Western Indian Ocean - nolabels", 9.2),  # the same clip
        _hit(3, "Surf at dawn", 1.0),  # a flash
        _hit(4, "A whole documentary", 3600),  # a film to download
        _hit(5, "Waves on rocks", 12),
    ]
    music = [_hit(9, "Jingle", 20, "audio"), _hit(10, "March", 160, "audio")]
    picks = home.starter_picks(videos, music)
    assert [h.id.split("/")[1] for h in picks] == ["1", "5", "10"]
    with pytest.raises(KinetixError, match="too little"):
        home.starter_picks(videos, music[:1])


def _post(url: str, body: dict, origin: str | None = None) -> dict:
    headers = {"Content-Type": "application/json"} | ({"Origin": origin} if origin else {})
    request = urllib.request.Request(url, json.dumps(body).encode(), headers, method="POST")
    with urllib.request.urlopen(request, timeout=120) as reply:
        return json.loads(reply.read())


@pytest.mark.slow
def test_the_home_drafts_opens_and_exports_through_its_buttons(clip: Path, tmp_path: Path) -> None:
    clips = tmp_path / "trip" / "clips"
    clips.mkdir(parents=True)
    shutil.copyfile(clip, clips / "a.mp4")
    with home.hosted(tmp_path) as server:
        with urllib.request.urlopen(server.url("/"), timeout=30) as reply:
            assert b"Kinetix" in reply.read()
        made = _post(server.url("__kinetix/home/draft"), {"clips": str(clips), "aspect": "9:16"})
        folder = Path(made["edit"])
        assert folder == (tmp_path / "trip" / "clips-draft").resolve() and made["cuts"] >= 1
        # The Studio of that edit, which links back here.
        assert made["url"].split("&kx=")[0].endswith(f"/__kinetix/studio?home={server.origin}")
        assert _post(server.url("__kinetix/home/open"), {"edit": str(folder)})["url"] == made["url"]
        with urllib.request.urlopen(server.url("__kinetix/home/state"), timeout=30) as reply:
            state = json.loads(reply.read())
        assert state["edits"][0]["folder"] == str(folder) and state["edits"][0]["aspect"] == "9:16"
        done = _post(server.url("__kinetix/home/export"), {"edit": str(folder)})
        assert Path(done["path"]) == folder / "out.mp4" and done["frames"] > 0
        with urllib.request.urlopen(done["url"], timeout=30) as reply:  # played from the Home
            assert reply.read(12)[4:8] == b"ftyp"
        poster = server.url(f"__kinetix/home/poster?edit={urllib.parse.quote(str(folder))}")
        with urllib.request.urlopen(poster, timeout=30) as reply:
            assert reply.read(2) == b"\xff\xd8"
        # A web page on another origin cannot press the buttons (no CORS on loopback POSTs).
        with pytest.raises(urllib.error.HTTPError) as refused:
            _post(server.url("__kinetix/home/export"), {"edit": str(folder)}, "https://evil.test")
        assert refused.value.code == 403
        with pytest.raises(urllib.error.HTTPError) as missing:
            _post(server.url("__kinetix/home/draft"), {"clips": str(tmp_path / "nope")})
        assert missing.value.code == 400 and b"browse to a folder" in missing.value.read()
