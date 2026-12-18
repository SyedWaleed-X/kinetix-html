"""Studio (B1): its edits are patch ops with exact answers, and the page drives them."""

import base64
import json
import shutil
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from conftest import in_page
from kinetix import api, director, pins, review, studio, timeline
from kinetix.browser import chromium_page
from kinetix.errors import KinetixError
from kinetix.proc import run, which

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


def test_sound_effects_are_a_row_and_a_removal_is_guarded(clip: Path, tmp_path: Path) -> None:
    shutil.copyfile(clip, tmp_path / "hit.mp4")  # a file effect: its length is probed
    edit = tmp_path / "edit.html"
    rows = [
        studio.effect_row(
            edit, 0, {"src": "sfx:riser?seconds=1.5&seed=2", "at": 3.0, "gain": 0.45}
        ),
        studio.effect_row(edit, 1, {"src": "hit.mp4", "at": 4.5, "gain": 0.5}),
        studio.effect_row(edit, 2, {"src": "sfx:boom", "at": 6.0, "gain": 1}),
    ]
    assert rows[0] == {"i": 0, "src": "sfx:riser?seconds=1.5&seed=2", "at": 3.0,
                       "seconds": 1.5, "gain": 0.45, "label": "riser"}  # fmt: skip
    assert (rows[1]["seconds"], rows[1]["label"]) == (4.5, "hit")  # 135 frames at 30 fps
    assert (rows[2]["seconds"], rows[2]["label"]) == (0.0, "? sfx:boom"), "shown, to be removed"
    doc = {**_doc(), "sfx": [{"src": "sfx:sub", "at": 1.0, "gain": 0.7}]}
    assert studio.ops_for(doc, {"kind": "remove_sfx", "i": 0, "src": "sfx:sub"}) == [
        {"op": "test", "path": "/sfx/0/src", "value": "sfx:sub"},
        {"op": "remove", "path": "/sfx/0"},
    ]
    with pytest.raises(KinetixError, match="no sound effect /sfx/3"):
        studio.ops_for(doc, {"kind": "remove_sfx", "i": 3, "src": "sfx:sub"})


def _tiny_page(tmp_path: Path) -> Path:
    """A 2-frame edit exposing `k`: the runtime's own k.ramp and K.key to evaluate."""
    folder = tmp_path / "ramp"
    folder.mkdir()
    (folder / "edit.html").write_text(
        '<!doctype html><meta charset="utf-8"><script src="/kinetix.js"></script><script>'
        "const k = window.k = Kinetix.edit({ size: [64, 36], fps: 60, frames: 2 });"
        "const fx = k.shader('vec4 pixel(vec2 uv) { return vec4(uv, 0.0, 1.0); }');"
        "k.scene('a', 0, 2, (s) => s.fill(fx));</script>",
        encoding="utf-8",
    )
    return folder


@pytest.mark.slow
def test_the_runtime_plays_shifted_stops_as_the_original_curve(tmp_path: Path) -> None:
    folder = _tiny_page(tmp_path)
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
        # E: the cut inspector. A speed curve, then a real drag of its ease handle and of a
        # stop; each mouse-up lands as one guarded patch with a CSS cubic-bezier.
        with chromium_page(server.url("__kinetix/studio"), width=1280, height=720) as (page, _):
            page.evaluate("() => studio.ready")
            page.evaluate(f"() => studio.seek({start + 2})")
            shot = "c => Math.round(c.end * 60) - Math.round(c.at * 60)"
            span = page.evaluate(f"() => ({shot})(studio.model.cuts[0])")
            slow = [[0, 0.5, "linear"], [span - 2, 0.9, "inCubic"]]
            page.evaluate("s => studio.edit({ kind: 'speed', cut: 0, stops: s }, 'speed')", slow)
            page.wait_for_function("() => studio.model.cuts[0].speed.length === 2")
            page.keyboard.press("e")
            points = page.evaluate("() => studio.curvePoints()")
            assert points["cut"] == 0 and len(points["handles"][1]) == 2
            x, y = points["handles"][1][1]
            page.mouse.move(x, y)
            page.mouse.down()
            page.mouse.move(x, y - 30, steps=4)
            page.mouse.up()
            page.wait_for_function("() => studio.model.cuts[0].speed[1][2].startsWith('cubic')")
            x, y = page.evaluate("() => studio.curvePoints()")["stops"][1]
            page.mouse.move(x, y)
            page.mouse.down()
            page.mouse.move(x, y + 25, steps=4)
            page.mouse.up()
            page.wait_for_function("() => studio.model.cuts[0].speed[1][1] < 0.9")
            # The effect stack: the menu adds one (the engine's own list), 1 switches it off.
            page.wait_for_selector("#fx-add")
            page.select_option("#fx-add", "kx_grain")
            page.wait_for_function("() => studio.model.cuts[0].fx.length === 1")
            page.keyboard.press("1")
            page.wait_for_function("() => studio.model.cuts[0].fx[0].on === false")
            speed = json.loads(data.read_text(encoding="utf-8"))["cuts"][0]["speed"]
            bezier = [float(v) for v in speed[1][2][len("cubic-bezier(") : -1].split(",")]
            assert bezier[:2] == [0.32, 0.0], "the other handle stays where inCubic put it"
            assert bezier[3] > 0, "dragged up: the speed arrives sooner than inCubic"
            assert speed[0] == [0, 0.5, "linear"] and speed[1][0] == span - 2 and speed[1][1] < 0.9
            last = [(e.kind, e.file) for e in timeline.log(edit.parent)][-5:]
            assert last == [("patch", "timeline.json")] * 5, last
            # B5: R runs the agent's own review; its findings become markers. Then known
            # findings are written as a review keeps them, on known frames, for the page.
            reviewed = _post(server.url("__kinetix/studio/review"), {})
            with urllib.request.urlopen(server.url("__kinetix/studio/model"), timeout=30) as reply:
                kept = json.loads(reply.read())["review"]
            assert kept["score"] == reviewed["score"] and kept["stale"] is False
            assert len(kept["findings"]) == reviewed["findings"]
            with urllib.request.urlopen(
                server.url("__kinetix/studio/review.png?which=sheet"), timeout=30
            ) as reply:
                assert reply.read()[:4] == b"\x89PNG"
            file = edit.parent / review.LAST_REVIEW
            written = json.loads(file.read_bytes())
            written["findings"] = [
                {
                    "frame": 40,
                    "rule": "off_beat_cut",
                    "message": "cut 3 frames late",
                    "fix": "move it",
                },
                {
                    "frame": 150,
                    "rule": "low_contrast",
                    "message": "2.1:1",
                    "fix": "darken under it",
                },
                {"frame": None, "rule": "code", "message": "Math.random", "fix": "K.random"},
            ]
            file.write_bytes(json.dumps(written).encode())
            # The page picks the written review up through its own poll.
            page.wait_for_function("() => studio.model.review?.findings.length === 3")
            page.keyboard.press("e")  # close the inspector: the timeline as usual
            page.evaluate("() => studio.seek(0)")
            page.keyboard.press("f")
            page.wait_for_function("() => studio.frame === 40")
            assert "off_beat_cut: cut 3 frames late → move it" in page.inner_text("#where")
            page.keyboard.press("f")
            page.wait_for_function("() => studio.frame === 150")
            page.keyboard.press("Shift+f")
            page.wait_for_function("() => studio.frame === 40")
            lint = f"lint {reviewed['score']} · 3 findings (1 in the code)"
            assert lint in page.inner_text("#lint")
            # A click on a marker goes to it too.
            x = page.evaluate("() => studio.xOfFrame(150)")
            box = page.locator("#tl").bounding_box()
            assert box is not None
            page.mouse.click(box["x"] + x, box["y"] + 210)
            page.wait_for_function("() => studio.frame === 150")
            # The sfx row (C3): an agent adds two effects; a click on one selects it and goes
            # to it, X removes exactly that one (a guarded patch), Ctrl+Z brings it back.
            effects = [
                {"op": "add", "path": "/sfx/-", "value": {"src": src, "at": at, "gain": 0.4}}
                for src, at in (("sfx:riser?seconds=1&seed=0", 1.0), ("sfx:impact", 2.0))
            ]
            before = json.loads(data.read_text(encoding="utf-8"))["sfx"]  # drafts write a list
            api.patch(str(edit.parent), json.dumps(effects))
            n = len(before) + 2
            page.wait_for_function(f"() => studio.model.sfx.length === {n}")
            impact = page.evaluate(f"() => studio.sfxBlocks().find((b) => b.i === {n - 1})")
            page.mouse.click(box["x"] + impact["x"], box["y"] + impact["y"])
            page.wait_for_function("() => studio.frame === 120")
            assert f"/sfx/{n - 1} sfx:impact gain 0.4" in page.inner_text("#where")
            page.keyboard.press("x")
            page.wait_for_function(f"() => studio.model.sfx.length === {n - 1}")
            left = json.loads(data.read_text(encoding="utf-8"))["sfx"]
            assert [e["src"] for e in left[len(before) :]] == ["sfx:riser?seconds=1&seed=0"]
            page.keyboard.press("Control+z")
            page.wait_for_function(f"() => studio.model.sfx.length === {n}")
    assert len(json.loads(data.read_text(encoding="utf-8"))["cuts"]) == len(cuts) + 1


def test_a_speed_curve_is_checked_and_never_runs_out_of_footage() -> None:
    doc = _doc()
    curve = [[0, 0.5, "linear"], [40, 1.5, "cubic-bezier(0.2, 0, 0, 1)"]]
    ops = studio.speed_ops(doc, 2, curve, clip_s=60.0)
    assert ops[0] == {"op": "test", "path": "/cuts/2/speed", "value": doc["cuts"][2]["speed"]}
    assert timeline.apply(doc, ops)["cuts"][2]["speed"] == curve
    # Cut 2 runs frames 300..600: 300 frames from 3.0 s of its clip.
    plays = 3.0 + _consumed(curve, 300)
    with pytest.raises(KinetixError, match="past its end"):
        studio.speed_ops(doc, 2, curve, clip_s=plays - 0.1)
    assert studio.speed_ops(doc, 2, curve, clip_s=plays)
    bad = {
        "at least one stop": [],
        "bad speed stop 0": [[0, 0, "linear"]],
        "unknown ease": [[0, 1, "linear"], [10, 2, "cubic-bezier(1.5, 0, 1, 1)"]],
        "not after stop 0": [[10, 1, "linear"], [10, 2, "linear"]],
    }
    for why, stops in bad.items():
        with pytest.raises(KinetixError, match=why):
            studio.speed_ops(doc, 2, stops, clip_s=60.0)
    request = {"kind": "speed", "cut": 2, "stops": curve}
    with pytest.raises(KinetixError, match="past its end"):
        studio.ops_for(doc, request, lambda name: 4.0 if name == "a.mp4" else 99.0)


def test_effect_stack_edits_are_guarded_patch_ops() -> None:
    doc = _doc()
    first = studio.fx_ops(doc, 0, {"add": "kx_grain"})
    assert first == [{"op": "add", "path": "/cuts/0/fx", "value": [{"fx": "kx_grain", "on": True}]}]
    doc = timeline.apply(doc, first)
    doc = timeline.apply(doc, studio.fx_ops(doc, 0, {"add": "kx_chroma"}))
    stack = doc["cuts"][0]["fx"]
    assert [e["fx"] for e in stack] == ["kx_grain", "kx_chroma"]
    doc = timeline.apply(doc, studio.fx_ops(doc, 0, {"move": [1, 0]}))
    assert [e["fx"] for e in doc["cuts"][0]["fx"]] == ["kx_chroma", "kx_grain"]
    toggled = studio.fx_ops(doc, 0, {"toggle": 1})
    assert toggled[0]["op"] == "test", "a lost race fails"
    doc = timeline.apply(doc, toggled)
    assert doc["cuts"][0]["fx"][1]["on"] is False
    doc = timeline.apply(doc, studio.fx_ops(doc, 0, {"remove": 0}))
    assert doc["cuts"][0]["fx"] == [{"fx": "kx_grain", "on": False}]
    for request, why in (({"toggle": 5}, "no effect 5"), ({"add": "grain"}, "no effect 'grain'"),
                         ({}, "add, toggle, move or remove")):  # fmt: skip
        with pytest.raises(KinetixError, match=why):
            studio.fx_ops(doc, 0, request)


BEZIERS = [
    "cubic-bezier(0.3333333333333333, 0.9, 0.6666666666666666, -0.4)",  # x(t) = t: closed form
    "cubic-bezier(1, 0, 1, 1)",  # Newton meets a flat slope: the bisection path
    "cubic-bezier(0.16, 1, 0.3, 1)",
    "cubic-bezier(0.34, 1.56, 0.64, 1)",  # overshoots
]


@pytest.mark.slow
def test_the_page_and_python_get_the_same_bezier_speed_curves(tmp_path: Path) -> None:
    curves = [[[0, 0.4, "linear"], [17, 0.4, "linear"], [77, 2.2, e]] for e in BEZIERS]
    us = [k / 97 for k in range(98)]
    page = in_page(
        _tiny_page(tmp_path),
        lambda page: page.evaluate(
            """([eases, us, curves]) => ({
              keys: eases.map((e) => us.map((u) => Kinetix.key(u * 60, [[0, 0], [60, 1, e]]))),
              ramps: curves.map((c) => [40, 77, 100].map((n) => k.ramp(c)(n))),
            })""",
            [BEZIERS, us, curves],
        ),
    )
    for e, keys in zip(BEZIERS, page["keys"], strict=True):
        assert keys == [director.key(u * 60, ((0, 0, "linear"), (60, 1, e))) for u in us], e
    for curve, ramps in zip(curves, page["ramps"], strict=True):
        for n, played in zip((40, 77, 100), ramps, strict=True):
            assert played == pytest.approx(_consumed(curve, n), abs=1e-12), (curve[-1], n)

    # Known answer for the first: speed 0.4 -> 2.2 along the closed-form Bernstein cubic.
    def speed(f: float) -> float:
        if f <= 17:
            return 0.4
        if f >= 77:
            return 2.2  # constant after the last stop
        u = (f - 17) / 60
        return 0.4 + 1.8 * (3 * (1 - u) ** 2 * u * 0.9 + 3 * (1 - u) * u**2 * -0.4 + u**3)

    exact = sum(speed(i + 0.5) for i in range(100)) / 60
    assert page["ramps"][0][2] == pytest.approx(exact, abs=1e-11)


def test_a_bake_covers_exactly_what_the_shot_plays_and_sets_its_matte(
    clip: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "roto"
    folder.mkdir()
    shutil.copyfile(clip, folder / "a.mp4")  # 30 fps, 135 frames
    (folder / "edit.html").write_text("<!doctype html><script>const MATTES = {};</script>", "utf-8")
    doc = {**_doc(), "clips": {"a.mp4": ["a.mp4", 30, 1]}}
    (folder / timeline.DATA_FILE).write_bytes(json.dumps(doc).encode())
    edit = folder / "edit.html"
    # Cut 0 plays source 1.0 s at 1x for 120 edit frames (2 s): clip frames 30..90, + 1.
    assert studio.shot_source(edit, doc, 0) == ((folder / "a.mp4").resolve(), 30, 91)
    # Cut 2 plays 0.5x -> 1.5x (outExpo) from 3.0 s: past the clip's end, so it stops there.
    assert studio.shot_source(edit, doc, 2)[1:] == (90, 135)
    calls = []

    def fake_rotoscope(src: str, include: str, start: int, end: int, exclude: str, out: str):
        calls.append((Path(src).name, include, start, end, exclude, Path(out).relative_to(folder)))

    monkeypatch.setattr(api, "rotoscope", fake_rotoscope)
    request = {"cut": 0, "include": [[0.5, 0.25]], "exclude": [[0.1, 0.9]]}
    studio.bake_matte(edit, request)
    assert calls == [
        ("a.mp4", "0.5000,0.2500", 30, 91, "0.1000,0.9000", Path("mattes/a-30-91.mp4"))
    ]
    after = json.loads((folder / timeline.DATA_FILE).read_bytes())
    assert after["cuts"][0]["matte"] == {"src": "mattes/a-30-91.mp4", "start": 30}
    for bad, why in (
        ({"cut": 0, "include": []}, "no point"),
        ({"cut": 0, "include": [[2, 0]]}, "leave"),
    ):
        with pytest.raises(KinetixError, match=why):
            studio.bake_matte(edit, bad)


def test_a_crop_is_a_still_window_or_a_pan_and_a_lost_race_fails() -> None:
    doc = _doc()
    # No crop yet: a plain add; a still crop at x.
    assert studio.crop_ops(doc, 0, 0.3) == [
        {"op": "add", "path": "/cuts/0/crop", "value": [[0, 0.3]]}
    ]
    doc["cuts"][1]["crop"] = [[0, 0.4]]
    guard = {"op": "test", "path": "/cuts/1/crop", "value": [[0, 0.4]]}
    assert studio.crop_ops(doc, 1, 0.61234) == [
        guard,
        {"op": "add", "path": "/cuts/1/crop", "value": [[0, 0.6123]]},
    ]
    # end: a pan from where the shot starts now to x, over the whole shot (2 s to 5 s).
    pan = studio.crop_ops(doc, 1, 0.7, end=True)[1]["value"]
    assert pan == [[0, 0.4], [179, 0.7, "inOutCubic"]]
    assert timeline.apply(doc, studio.crop_ops(doc, 1, 0.7, end=True))["cuts"][1]["crop"] == pan
    with pytest.raises(KinetixError, match="outside the frame"):
        studio.crop_ops(doc, 1, 1.2)
    ops = studio.crop_ops(doc, 1, 0.5)  # drawn over 0.4
    doc["cuts"][1]["crop"] = [[0, 0.9]]  # someone else moved it meanwhile
    with pytest.raises(KinetixError):
        timeline.apply(doc, ops)


@pytest.mark.slow
def test_the_crop_view_drags_a_vertical_shots_window(clip: Path, tmp_path: Path) -> None:
    folder = tmp_path / "tall" / "clips"
    folder.mkdir(parents=True)
    shutil.copyfile(clip, folder / "a.mp4")
    edit = Path(api.draft(str(folder), title="Tall", aspect="9:16").path)
    data = edit.parent / "timeline.json"

    def crop() -> list:
        return json.loads(data.read_text(encoding="utf-8"))["cuts"][0]["crop"]

    half = (9 / 16) / (16 / 9) / 2  # the window's half width on 16:9 footage
    first = crop()[0][1]
    step = -0.2 if first > 0.5 else 0.2
    with (
        studio.hosted(edit) as server,
        chromium_page(server.url("__kinetix/studio"), width=1280, height=720) as (page, _),
    ):
        page.evaluate("() => studio.ready")
        page.evaluate("() => studio.seek(0)")
        page.keyboard.press("c")
        page.wait_for_function(
            "() => { const w = studio.cropWindow(); return w && w.width > 100; }"
        )
        w = page.evaluate("() => studio.cropWindow()")
        assert w["cut"] == 0
        # Drag the window `step` of the source width: a still crop lands there.
        page.mouse.move(w["x0"], w["y"])
        page.mouse.down()
        page.mouse.move(w["x0"] + step * w["width"] / 2, w["y"], steps=4)
        page.mouse.move(w["x0"] + step * w["width"], w["y"], steps=4)
        page.mouse.up()
        page.wait_for_function(f"() => studio.model.cuts[0].crop[0][1] !== {first}")
        moved = crop()
        target = min(max(first + step, half), 1 - half)  # the window stays in the frame
        assert len(moved) == 1 and moved[0][1] == pytest.approx(target, abs=0.005)
        # Shift+drag: where the pan ends; the start stays.
        w = page.evaluate("() => studio.cropWindow()")
        back = -step / 2
        page.keyboard.down("Shift")
        page.mouse.move(w["x1"], w["y"])
        page.mouse.down()
        page.mouse.move(w["x1"] + back * w["width"], w["y"], steps=4)
        page.mouse.up()
        page.keyboard.up("Shift")
        page.wait_for_function("() => studio.model.cuts[0].crop.length === 2")
        pan = crop()
        assert pan[0][1] == moved[0][1]
        assert pan[1][1] == pytest.approx(min(max(moved[0][1] + back, half), 1 - half), abs=0.005)
        page.keyboard.press("Control+z")  # works inside the crop view
        page.wait_for_function("() => studio.model.cuts[0].crop.length === 1")
        page.keyboard.press("Escape")
        assert page.evaluate("() => studio.cropWindow()") is None
    assert crop() == moved


def test_a_bespoke_engines_own_fields_are_shown_not_edited() -> None:
    cut = {"fx": "flare", "speed": "slam", "crop": [0.2, 0.8]}  # ae_showcase's engine shapes
    assert studio.studio_shapes(cut) == {"fx": [], "speed": [], "crop": None, "own": cut}
    stack = {"fx": [{"fx": "kx_grain", "on": True}], "speed": [[0, 1.0, "linear"]]}
    assert studio.studio_shapes(stack)["own"] == {}
    doc = _doc()
    doc["cuts"][0]["fx"] = "flare"
    with pytest.raises(KinetixError, match='own value "flare"') as caught:
        studio.fx_ops(doc, 0, {"add": "kx_grain"})
    assert "0 fx=" in str(caught.value.fix), "the fix is an apply-bar line"


@pytest.mark.slow
def test_the_studio_opens_a_bespoke_edit_and_shows_errors_instead_of_loading(
    clip: Path, tmp_path: Path
) -> None:
    """ae_showcase stayed black on "loading": its `fx` is a name, draw() threw in a promise
    nobody caught. Now it opens, and a broken edit names its error on the picture."""
    folder = _tiny_page(tmp_path)
    page = (folder / "edit.html").read_text(encoding="utf-8").replace("frames: 2", "frames: 120")
    (folder / "edit.html").write_text(page, encoding="utf-8")
    shutil.copyfile(clip, folder / "a.mp4")
    cut = {"at": 0.0, "clip": "a.mp4", "src": 0.5, "fx": "flare", "speed": "slam"}
    doc = {"frames": 120, "clips": {"a.mp4": ["a.mp4"]}, "cuts": [cut, {**cut, "at": 1.0}]}
    (folder / "timeline.json").write_text(json.dumps(doc), encoding="utf-8")
    with (
        studio.hosted(folder / "edit.html") as server,
        chromium_page(server.url("__kinetix/studio"), width=1280, height=720) as (tab, _),
    ):
        tab.evaluate("() => studio.ready")
        assert tab.evaluate("() => studio.model.cuts[1].own") == {
            "fx": "flare",
            "speed": "slam",
        }
        assert tab.evaluate("() => document.getElementById('fault').textContent") == ""
        (folder / "edit.html").write_text(
            page.replace("const k =", "throw new Error('boom in the edit'); const k ="),
            encoding="utf-8",
        )
        tab.reload()
        failed = tab.evaluate("() => studio.ready.then(() => '', (e) => String(e))")
        shown = tab.evaluate("() => document.getElementById('fault').textContent")
    assert "boom in the edit" in failed, failed
    assert "boom in the edit" in shown and "edit.html" in shown, shown


def test_pins_say_what_kind_of_change_and_when() -> None:
    assert pins.kinds_of("add a whoosh and a red glow on his eye") == ["sfx", "vfx"]
    assert pins.kinds_of('put "LET IT BURN" here') == ["text"]
    assert pins.kinds_of("don't like it's pacing") == ["other"], "apostrophes are not quotes"
    assert pins.clock(84.256) == "1:24.26"
    assert pins.bar_beat([0.5, 1.0, 1.5, 2.0, 2.5], 2.4) == "2.1"
    value = studio.note_value(_doc(), 130, "slow this down", None, [], [0.25, 0.5], 200)
    assert (value["kinds"], value["when"], value["until"], value["point"]) == (
        ["speed"],
        "0:02.17-0:03.33",
        200,
        [0.25, 0.5],
    )
    with pytest.raises(KinetixError, match="range end 100 is not after 130"):
        studio.note_value(_doc(), 130, "x", None, [], None, 100)


@pytest.mark.slow
def test_a_pin_follows_what_was_clicked_through_its_shot(tmp_path: Path) -> None:
    """A still 120x120 test pattern (testsrc2 animates inside: frozen with loop) slides
    right at 200 px/s over black: pinned at its centre on frame 60, the track must sit on
    the centre on every frame, before and after the click."""
    folder = tmp_path / "pin"
    folder.mkdir()
    graph = ("color=black:s=640x360:r=60:d=2[bg];testsrc2=s=120x120:r=60:d=1,"
             "trim=end_frame=1,loop=loop=150:size=1,setpts=N/60/TB[fg];"
             "[bg][fg]overlay=x='100+200*t':y=120:shortest=1")  # fmt: skip
    ffmpeg = which("ffmpeg")
    if ffmpeg is None:
        pytest.skip("needs ffmpeg")
    run([ffmpeg, "-v", "error", "-filter_complex", graph, "-c:v", "libx264", "-pix_fmt",
         "yuv420p", "-crf", "12", str(folder / "m.mp4")])  # fmt: skip
    cut = {"at": 0.0, "clip": "m.mp4", "src": 0.0, "speed": [[0, 1.0, "linear"]]}
    doc = {"frames": 120, "size": [640, 360], "clips": {"m.mp4": ["m.mp4"]}, "cuts": [cut]}
    (folder / "timeline.json").write_text(json.dumps(doc), encoding="utf-8")
    (folder / "edit.html").write_text(
        f"<!doctype html><!-- {studio.DRAFT_SIGN} -->", encoding="utf-8"
    )
    truth = lambda f: (160 + 200 * f / 60) / 640  # noqa: E731
    studio.add_note(
        folder / "edit.html", {"frame": 60, "text": "a red glint here", "point": [truth(60), 0.5]}
    )
    note = json.loads((folder / "directives.json").read_text(encoding="utf-8"))["notes"][0]
    track = note["track"]
    assert track[0][0] == 0 and track[-1][0] >= 116, "the whole shot, both ways from frame 60"
    worst = max(max(abs(x - truth(f)), abs(y - 0.5)) for f, x, y in track)
    assert worst < 0.01, worst  # < 6.4 px of 640
    assert note["kinds"] == ["vfx"] and (folder / note["look"]).is_file()


def test_a_bespoke_engines_pin_keeps_its_look_and_claims_no_track(tmp_path: Path) -> None:
    """ae_showcase moves its picture with its own camera: a point on the edit is not a known
    point on the source, so the pin keeps the Studio's picture and says why it has no track."""
    folder = tmp_path / "own"
    folder.mkdir()
    (folder / "edit.html").write_text("<!doctype html><script>/* own engine */</script>")
    doc = {"frames": 120, "cuts": [{"at": 0.0, "clip": "a.mp4", "src": 0.0}]}
    (folder / "timeline.json").write_text(json.dumps(doc), encoding="utf-8")
    jpeg = "data:image/jpeg;base64," + base64.b64encode(b"\xff\xd8\xff\xe0 tiny").decode()
    request = {"frame": 30, "text": "glow", "point": [0.5, 0.5], "look_jpeg": jpeg}
    studio.add_note(folder / "edit.html", request)
    note = json.loads((folder / "directives.json").read_text(encoding="utf-8"))["notes"][0]
    assert note["track"] is None and "own engine" in note["track_note"]
    assert (folder / note["look"]).read_bytes().startswith(b"\xff\xd8")
    with pytest.raises(KinetixError, match="JPEG data URL"):
        studio.save_look(folder / "edit.html", 30, "data:image/png;base64,AAAA")


@pytest.mark.slow
def test_pin_modes_refuse_a_half_made_pin_and_pages_switch(clip: Path, tmp_path: Path) -> None:
    """ADR-090: a from-to pin without its end is refused with what is missing; a click on the
    timeline ends it; the pin can be deleted; the bottom pages switch the left panel."""
    folder = _tiny_page(tmp_path)
    page = (folder / "edit.html").read_text(encoding="utf-8").replace("frames: 2", "frames: 240")
    (folder / "edit.html").write_text(page, encoding="utf-8")
    shutil.copyfile(clip, folder / "a.mp4")
    cut = {"at": 0.0, "clip": "a.mp4", "src": 0.5, "speed": [[0, 1.0, "linear"]]}
    doc = {"frames": 240, "clips": {"a.mp4": ["a.mp4"]}, "cuts": [cut]}
    (folder / "timeline.json").write_text(json.dumps(doc), encoding="utf-8")
    with (
        studio.hosted(folder / "edit.html") as server,
        chromium_page(server.url("__kinetix/studio"), width=1440, height=900) as (tab, _),
    ):
        tab.evaluate("() => studio.ready")
        tab.click('#pages [data-page="words"]')
        assert "transcribe" in tab.inner_text("#side")
        tab.click('#pages [data-page="pins"]')
        tab.click('#side [data-pin-mode="range"]')
        tab.keyboard.type("slow motion here")
        tab.keyboard.press("Enter")
        assert "click the timeline where it should end" in tab.inner_text("#status")
        box = tab.eval_on_selector("#tl", "e => e.getBoundingClientRect().toJSON()")
        x = box["x"] + box["width"] * 0.75  # 3 s of 4 s
        tab.mouse.click(x, box["y"] + 40)
        assert "↔ 0:00.00 → 0:0" in tab.inner_text("#note-what")
        tab.focus("#note-text")
        tab.keyboard.press("Enter")
        tab.wait_for_function("() => studio.model.notes.length === 1")
        note = tab.evaluate("() => studio.model.notes[0]")
        assert note["until"] > 150 and note["kinds"] == ["speed"], note
        tab.evaluate("() => studio.edit({kind: 'unpin', i: 0, text: 'slow motion here'}, 'x')")
        tab.wait_for_function("() => studio.model.notes.length === 0")


@pytest.mark.parametrize(
    ("body", "said"),
    [(b"{", "not JSON"), (b"\xff", "not JSON"), (b"[]", "not list"), (b'"x"', "not str")],
)
def test_a_bad_studio_body_is_a_named_error_not_a_dropped_socket(body: bytes, said: str) -> None:
    from kinetix.errors import KinetixError

    with pytest.raises(KinetixError) as raised:
        studio._request(body)
    assert "studio request" in str(raised.value) and said in str(raised.value)
    assert raised.value.fix
    assert studio._request(b"") == {} and studio._request(b'{"kind":"x"}') == {"kind": "x"}


@pytest.mark.slow
def test_ten_quick_deletes_delete_ten_cuts(clip: Path, tmp_path: Path) -> None:
    """F-51: 10 X presses on a draft deleted ONE cut, silently: every press posted at once
    with an index from the model before the first delete. Now presses queue in order and
    each names, by id, the cut under the playhead when its turn comes."""
    folder = tmp_path / "x" / "clips"
    folder.mkdir(parents=True)
    shutil.copyfile(clip, folder / "a.mp4")
    edit = Path(api.draft(str(folder), title="X").path)
    data = edit.parent / "timeline.json"
    drafted = json.loads(data.read_text(encoding="utf-8"))
    assert all(c["id"] for c in drafted["cuts"]), "a draft's cuts are born with ids"
    # 14 cuts of 0.25 s (no ids: patch gives them theirs), inside the draft's length.
    one = {k: v for k, v in drafted["cuts"][0].items() if k not in ("id", "crop")}
    one["speed"] = [[0, 1]]
    many = [{**one, "at": k / 4, "src": k / 8} for k in range(14)]
    assert drafted["frames"] >= 14 * 15
    api.patch(str(edit.parent), json.dumps({"op": "replace", "path": "/cuts", "value": many}))
    cuts = json.loads(data.read_text(encoding="utf-8"))["cuts"]
    ids = [c["id"] for c in cuts]
    assert len(set(ids)) == 14 and not set(ids) & {c["id"] for c in drafted["cuts"]}
    with (
        studio.hosted(edit) as server,
        chromium_page(server.url("__kinetix/studio"), width=1280, height=720) as (page, _),
    ):
        page.evaluate("() => studio.ready")
        last = round(max(c["at"] for c in cuts) * studio.FPS) + 2  # inside the last shot
        page.evaluate(f"() => studio.seek({last})")
        for _ in range(10):
            page.keyboard.press("x")  # no waiting between presses
        want = f"() => studio.model.cuts.length === {len(cuts) - 10}"
        page.wait_for_function(want, timeout=30_000)
    left = json.loads(data.read_text(encoding="utf-8"))["cuts"]
    assert len(left) == len(cuts) - 10
    gone = {c["id"] for c in cuts} - {c["id"] for c in left}
    latest = sorted(cuts, key=lambda c: c["at"])[-10:]
    assert gone == {c["id"] for c in latest}, "the last ten, one per press, back from the end"


def _minimal_edit(folder: Path) -> Path:
    folder.mkdir(parents=True)
    edit = folder / "edit.html"
    edit.write_text("<!doctype html>", encoding="utf-8")
    doc = {"frames": 60, "cuts": [{"at": 0, "clip": "a.mp4", "src": 0, "id": "c1"}]}
    (folder / "timeline.json").write_bytes(timeline.dumps(doc).encode())
    return edit


def test_a_change_reaches_the_open_studio_as_an_event_within_a_tick(tmp_path: Path) -> None:
    """V11-14: /events replaced the page's 300 ms poll. Known answer: an agent's patch is an
    event within ~50 ms; the 9th stream is refused (a cap); a stream ends at its deadline."""
    import time

    from kinetix import serve

    edit = _minimal_edit(tmp_path / "ev")
    with studio.hosted(edit) as server:
        url = server.url("__kinetix/studio/events")
        with urllib.request.urlopen(url, timeout=10) as feed:
            assert feed.headers["Content-Type"].startswith("text/event-stream")

            def next_data() -> str:
                while not (line := feed.readline().decode()).startswith("data: "):
                    pass
                return line.removeprefix("data: ").strip()

            first = next_data()
            assert first == studio.data_key(edit)
            started = time.perf_counter()
            api.patch(str(edit.parent), '{"op": "replace", "path": "/frames", "value": 61}')
            assert next_data() != first
            assert time.perf_counter() - started < 0.3
            more = [urllib.request.urlopen(url, timeout=10) for _ in range(serve.MAX_STREAMS - 1)]
            try:
                with pytest.raises(urllib.error.HTTPError) as full:
                    urllib.request.urlopen(url, timeout=10)
                assert full.value.code == 503
            finally:
                for extra in more:
                    extra.close()
    ended = list(studio.events(edit, life_s=0.2, tick_s=0.05))
    assert ended[0].startswith(b"retry:") and ended[1].startswith(b"data: ")


def test_bad_studio_input_is_a_400_naming_the_field(tmp_path: Path) -> None:
    """F-44: `{}`, `[]`, `"i": "x"` and a NUL path dropped the socket ("failed to fetch").
    Known answer: each is answered 400, and the answer names what was wrong."""
    edit = _minimal_edit(tmp_path / "bad")

    def status(url: str, body: bytes | None = None) -> tuple[int, str]:
        asked = urllib.request.Request(url, data=body, method="POST" if body else "GET")
        try:
            with urllib.request.urlopen(asked, timeout=30) as reply:
                return reply.status, reply.read().decode()
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read().decode()

    with studio.hosted(edit) as server:
        post = server.url("__kinetix/studio/edit")
        cases = [
            (post, b"[]", "JSON object"),
            (post, b"{}", "unknown studio edit"),
            (post, b'{"kind": "unpin", "i": "x"}', "'i'"),
            (post, b'{"kind": "split", "cut": "c404", "frame": 3}', "c404"),
            (server.url("__kinetix/studio/roto/frame?cut=x"), None, "'cut'"),
            (server.url("__kinetix/studio/look?name=%00x"), None, ""),
            (server.url("__kinetix/studio/thumb?clip=a.mp4&t=x"), None, ""),
        ]
        for url, body, said in cases:
            code, text = status(url, body)
            assert code == 400 and said in text, (url, body, code, text[:200])
