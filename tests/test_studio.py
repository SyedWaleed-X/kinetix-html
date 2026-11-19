"""Studio (B1): its edits are patch ops with exact answers, and the page drives them."""

import json
import shutil
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from conftest import in_page
from kinetix import api, director, studio, timeline
from kinetix.browser import chromium_page
from kinetix.errors import KinetixError

RUN = [[0, 0.8, "linear"], [58, 0.8, "linear"], [116, 2.6, "inExpo"]]  # a draft's run shot


def _doc() -> dict:
    cut = {"clip": "a.mp4", "section": "run", "drop": False, "whip": None, "match": None}
    return {
        "frames": 600,
        "cuts": [
            {**cut, "at": 0.0, "src": 1.0, "speed": [[0, 1.0, "linear"]]},
            {**cut, "at": 2.0, "src": 8.25, "speed": RUN, "drop": True, "whip": 90},
            {**cut, "at": 5.0, "src": 3.0, "speed": [[0, 0.5, "linear"], [30, 1.5, "outExpo"]]},
        ],
        "drops": [2.0],
    }


def _consumed(stops: list, frames: int) -> float:
    return director.consumed_s(tuple((int(f), float(v), str(e)) for f, v, e in stops), frames)


def test_a_split_plays_on_exactly_where_the_shot_had_got_to() -> None:
    doc = _doc()
    ops = studio.split_ops(doc, 1, 120 + 70)  # cut 1 starts at frame 120
    after = timeline.apply(doc, ops)
    second = after["cuts"][2]
    assert after["cuts"][1] == doc["cuts"][1], "the first half is untouched"
    assert second["at"] == pytest.approx(190 / 60)
    assert second["src"] == pytest.approx(8.25 + _consumed(RUN, 70), abs=1e-12)
    # The rest of the curve is the old one exactly, eased segment included.
    for j in range(0, 120):
        assert _consumed(second["speed"], j) == pytest.approx(
            _consumed(RUN, 70 + j) - _consumed(RUN, 70), abs=1e-12
        ), j
    assert second["speed"][0][0] < 0, "the stop before the split is kept, at a negative frame"
    assert (second["drop"], second["whip"]) == (False, None), "a shot's start belongs to it"
    tail = studio.split_ops(doc, 1, 120 + 150)[1]["value"]
    assert tail["speed"] == [[0, 2.6, "linear"]], "past the last stop: one constant stop"


def test_a_roll_keeps_what_plays_after_the_cut() -> None:
    doc = _doc()
    later = timeline.apply(doc, studio.roll_ops(doc, 2, 300 + 12))["cuts"][2]
    for j in range(0, 60):
        assert later["src"] + _consumed(later["speed"], j) == pytest.approx(
            3.0 + _consumed(doc["cuts"][2]["speed"], 12 + j), abs=1e-12
        )
    earlier = timeline.apply(doc, studio.roll_ops(doc, 2, 300 - 20))["cuts"][2]
    assert earlier["at"] == pytest.approx(280 / 60)
    off_grid = {**doc, "cuts": [doc["cuts"][0], {**doc["cuts"][1], "at": 2.004}, doc["cuts"][2]]}
    rolled = timeline.apply(off_grid, studio.roll_ops(off_grid, 1, 150))["cuts"][1]
    assert rolled["at"] == 2.5, "new times land on the edit's frame grid"
    assert earlier["src"] == pytest.approx(3.0 - 20 * 0.5 / 60), "reaches back at its first speed"
    for j in range(0, 60):  # from the old start on, the same source time as before
        assert earlier["src"] + _consumed(earlier["speed"], 20 + j) == pytest.approx(
            3.0 + _consumed(doc["cuts"][2]["speed"], j), abs=1e-12
        )
    with pytest.raises(KinetixError, match="opens the edit"):
        studio.roll_ops(doc, 0, 10)
    with pytest.raises(KinetixError, match="can start between frames 123 and 597, not 599"):
        studio.roll_ops(doc, 2, 599)


def test_delete_lets_the_shot_before_play_on_and_the_next_one_open_the_edit() -> None:
    doc = _doc()
    middle = timeline.apply(doc, studio.delete_ops(doc, 1))
    assert [c["at"] for c in middle["cuts"]] == [0.0, 5.0], "no ripple: later cuts stay put"
    first = timeline.apply(doc, studio.delete_ops(doc, 0))
    opener = first["cuts"][0]
    assert opener["at"] == 0.0 and opener["src"] == pytest.approx(8.25 - 120 * 0.8 / 60)
    assert opener["src"] + _consumed(opener["speed"], 120) == pytest.approx(8.25, abs=1e-12)
    with pytest.raises(KinetixError, match="before its clip does"):
        studio.delete_ops({**doc, "cuts": [doc["cuts"][0], {**doc["cuts"][1], "src": 0.5}]}, 0)


def test_many_cuts_go_in_one_patch() -> None:
    doc = _doc()
    gone = timeline.apply(doc, studio.ops_for(doc, {"kind": "delete", "cuts": [0, 2]}))
    assert [c["src"] for c in gone["cuts"]] == [pytest.approx(8.25 - 120 * 0.8 / 60)]
    assert gone["cuts"][0]["at"] == 0.0, "cut 1 opens the edit, cut 2's time is its own"
    ops = studio.ops_for(doc, {"kind": "apply", "select": "drops", "field": "whip", "value": 0})
    assert ops == [{"op": "replace", "path": "/cuts/[drops]/whip", "value": 0}]
    with pytest.raises(KinetixError, match="needs a selector and a field"):
        studio.apply_ops("", "whip", 0)


def test_a_note_keeps_what_was_on_screen_when_it_was_written() -> None:
    doc = _doc()
    note = studio.note_value(doc, 190, "  slower here ", [0.8, 0.1, 0.5, 0.2], [2.9, 3.2, 3.5])
    assert (note["cut"], note["clip"], note["text"], note["done"]) == (
        1,
        "a.mp4",
        "slower here",
        False,
    )
    assert note["src"] == pytest.approx(8.25 + _consumed(RUN, 70), abs=1e-3)
    assert note["beat"] == 3.2 and note["at"] == pytest.approx(190 / 60, abs=1e-3)
    assert note["region"] == [0.8, 0.1, 0.2, 0.2], "a box past the frame's edge is clipped"
    assert studio.note_value(doc, 0, "x", None, [])["beat"] is None
    with pytest.raises(KinetixError, match="needs words"):
        studio.note_value(doc, 10, "  ", None, [])
    with pytest.raises(KinetixError, match="bad region"):
        studio.note_value(doc, 10, "x", [0.1, 0.1, 0, 0.2], [])


def test_requests_become_ops_or_say_what_is_wrong() -> None:
    doc = _doc()
    assert studio.ops_for(doc, {"kind": "marker", "seconds": 1.23456}) == [
        {"op": "add", "path": "/markers", "value": [1.235]}
    ]
    assert studio.marker_ops({**doc, "markers": [1.0]}, 2.0)[0]["path"] == "/markers/-"
    with pytest.raises(KinetixError, match="unknown studio edit"):
        studio.ops_for(doc, {"kind": "ripple"})
    with pytest.raises(KinetixError, match="bad field"):
        studio.ops_for(doc, {"kind": "split", "cut": 1})
    with pytest.raises(KinetixError, match="room on both sides"):
        studio.split_ops(doc, 1, 121)
    guard = studio.split_ops(doc, 1, 190)[0]
    assert guard == {"op": "test", "path": "/cuts/1/at", "value": 2.0}, "lost races fail"


@pytest.mark.slow
def test_the_runtime_plays_shifted_stops_as_the_original_curve(tmp_path: Path) -> None:
    folder = tmp_path / "ramp"
    folder.mkdir()
    (folder / "edit.html").write_text(
        '<!doctype html><meta charset="utf-8"><script src="/kinetix.js"></script><script>'
        "const k = window.k = Kinetix.edit({ size: [64, 36], fps: 60, frames: 2 });"
        "const fx = k.shader('vec4 pixel(vec2 uv) { return vec4(uv, 0.0, 1.0); }');"
        "k.scene('a', 0, 2, (s) => s.fill(fx));</script>",
        encoding="utf-8",
    )
    shifted = studio.split_ops(_doc(), 1, 190)[1]["value"]["speed"]
    worst = in_page(
        folder,
        lambda page: page.evaluate(
            """([run, shifted]) => {
              const a = k.ramp(run), b = k.ramp(shifted);
              let worst = 0;
              for (let j = 0; j <= 150; j += 0.5) {
                worst = Math.max(worst, Math.abs(a(70 + j) - a(70) - b(j)));
              }
              return worst;
            }""",
            [RUN, shifted],
        ),
    )
    assert worst < 1e-9, worst


def _post(url: str, body: dict) -> dict:
    request = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST")
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read())


@pytest.mark.slow
def test_the_studio_page_edits_the_timeline_through_patches(clip: Path, tmp_path: Path) -> None:
    folder = tmp_path / "studio" / "clips"
    folder.mkdir(parents=True)
    shutil.copyfile(clip, folder / "a.mp4")
    made = api.draft(str(folder), title="Studio")
    edit = Path(made.path)
    data = edit.parent / "timeline.json"
    cuts = json.loads(data.read_text(encoding="utf-8"))["cuts"]
    with studio.hosted(edit) as server:
        with urllib.request.urlopen(server.url("__kinetix/studio/model"), timeout=30) as reply:
            model = json.loads(reply.read())
        assert [c["i"] for c in model["cuts"]] == list(range(len(cuts)))
        assert model["beats"] and len(model["energy"]) > 10
        with urllib.request.urlopen(
            server.url("__kinetix/studio/thumb?clip=a.mp4&t=1"), timeout=30
        ) as reply:
            assert reply.read()[:2] == b"\xff\xd8", "a JPEG"
        # The page's own keys: S splits the cut under the playhead; it lands as a patch.
        start = round(cuts[0]["at"] * 60)
        with chromium_page(server.url("__kinetix/studio"), width=1280, height=720) as (page, _):
            page.evaluate("() => studio.ready")
            page.evaluate(f"() => studio.seek({start + 12})")
            page.keyboard.press("s")
            page.wait_for_function(f"() => studio.model.cuts.length === {len(cuts) + 1}")
            page.keyboard.press("Control+z")
            page.wait_for_function(f"() => studio.model.cuts.length === {len(cuts)}")
            # N: a note for the agent at the playhead.
            page.keyboard.press("n")
            page.keyboard.type("hold this shot longer")
            page.keyboard.press("Enter")
            page.wait_for_function("() => studio.model.notes.length === 1")
        assert json.loads(data.read_text(encoding="utf-8"))["cuts"] == cuts, "undone exactly"
        note = json.loads((edit.parent / "directives.json").read_text(encoding="utf-8"))["notes"][0]
        assert (note["frame"], note["text"], note["cut"]) == (
            start + 12,
            "hold this shot longer",
            0,
        )
        log = [(entry.kind, entry.file) for entry in timeline.log(edit.parent)]
        assert log[-3:] == [("patch", "timeline.json"), ("undo", "timeline.json"),
                            ("patch", "directives.json")], log  # fmt: skip
        bad = urllib.request.Request(
            server.url("__kinetix/studio/edit"), data=b'{"kind": "split", "cut": 0, "frame": 0}'
        )
        with pytest.raises(urllib.error.HTTPError) as refused:
            urllib.request.urlopen(bad, timeout=30)
        assert refused.value.code == 400 and b"fix:" in refused.value.read()
        assert _post(server.url("__kinetix/studio/undo?redo=1"), {})["done"]
        with urllib.request.urlopen(
            server.url("__kinetix/studio/select?spec=every:2"), timeout=30
        ) as reply:
            every = json.loads(reply.read())["cuts"]
        assert every == list(range(0, len(cuts) + 1, 2))
        applied = _post(
            server.url("__kinetix/studio/edit"),
            {"kind": "apply", "select": "every:2", "field": "whip", "value": 45},
        )
        assert applied["ops"] == len(every)
        whips = [c["whip"] for c in json.loads(data.read_text(encoding="utf-8"))["cuts"]]
        assert [i for i, w in enumerate(whips) if w == 45] == every
    assert len(json.loads(data.read_text(encoding="utf-8"))["cuts"]) == len(cuts) + 1
