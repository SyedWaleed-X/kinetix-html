"""M2/M3 walking skeleton: timeline validation, deterministic engine, dirty-segment export."""

import copy
import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from kinetix import api, edit, eyes, timeline
from kinetix.browser import chromium_page
from kinetix.errors import KinetixError
from kinetix.export import plan_segments
from kinetix.serve import serve

FPS = 30
FRAMES = 150  # 5 s => three 2-second segments: [0,60) [60,120) [120,150)
WHITE_FROM = 75  # a full-frame white layer switches on here


def make_timeline() -> dict[str, Any]:
    return {
        "version": 1,
        "fps": [FPS, 1],
        "size": [640, 360],
        "durationFrames": FRAMES,
        "background": [0, 0, 0],
        "layers": [
            {"id": "field", "type": "shader", "shader": "grain_field", "in": 0, "out": WHITE_FROM},
            {
                "id": "white",
                "type": "solid",
                "color": [1, 1, 1, 1],
                "in": WHITE_FROM,
                "out": FRAMES,
            },
            {
                "id": "mover",
                "type": "solid",
                "color": [0.9, 0.3, 0.1, 1],
                "size": [80, 80],
                "in": 0,
                "out": FRAMES,
                "position": [
                    {"f": 0, "v": [100, 180]},
                    {"f": 50, "v": [500, 180], "ease": "outExpo"},
                    {"f": 130, "v": [500, 180]},
                    {"f": 149, "v": [500, 60], "ease": "inCubic"},
                ],
            },
        ],
    }


def write(tmp_path: Path, data: dict[str, Any], name: str = "t.json") -> Path:
    path = tmp_path / name
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


# --- validation ----------------------------------------------------------------------


def test_valid_timeline_parses() -> None:
    model = timeline.parse(make_timeline())
    assert (model.width, model.height, model.frames) == (640, 360, FRAMES)
    assert [layer.id for layer in model.layers] == ["field", "white", "mover"]


@pytest.mark.parametrize(
    ("mutate", "expected"),
    [
        (lambda t: t.update(colour=1), "unknown key"),
        (lambda t: t["layers"][2].update(colour=[1, 1, 1, 1]), "unknown key"),
        (lambda t: t["layers"][2]["position"][1].update(ease="bouncy"), "unknown ease"),
        (lambda t: t["layers"][2]["position"][1].update(f=0), "strictly ascending"),
        (lambda t: t["layers"][0].update(shader="nope"), "unknown shader"),
        (lambda t: t["layers"][0].update(params={"speed": 1}), "may only set"),
        (lambda t: t["layers"][1].update(out=FRAMES + 1), "in < out"),
        (lambda t: t["layers"][1].update(id="field"), "unique"),
        (lambda t: t.update(size=[641, 360]), "even"),
    ],
)
def test_invalid_timelines_are_rejected_precisely(mutate: Any, expected: str) -> None:
    data = make_timeline()
    mutate(data)
    with pytest.raises(KinetixError, match=expected) as excinfo:
        timeline.parse(data)
    assert excinfo.value.fix


def test_shader_headers_are_the_single_source_of_truth() -> None:
    assert timeline.shader_uniforms()["grain_field"] == ("drift", "warmth")
    assert "grain_field" in edit.build(timeline.parse(make_timeline()))


def test_far_away_keyframe_edit_dirties_only_its_own_segment() -> None:
    before = timeline.parse(make_timeline())
    edited_data = copy.deepcopy(make_timeline())
    edited_data["layers"][2]["position"][3]["v"] = [500, 20]  # the move ending at frame 149
    after = timeline.parse(edited_data)
    old, new = plan_segments(before, 1_000_000), plan_segments(after, 1_000_000)
    changed = [a[2] != b[2] for a, b in zip(old, new, strict=True)]
    assert changed == [False, False, True]


# --- engine + export (real browser) ---------------------------------------------------


@pytest.mark.slow
def test_seek_frame_is_deterministic(tmp_path: Path) -> None:
    (tmp_path / "edit.html").write_text(edit.build(timeline.parse(make_timeline())), "utf-8")
    script = """async () => {
      const k = window.__kinetix; const hashes = [];
      for (const f of [40, 10, 40, 149, 40]) {
        await k.seekFrame(f); hashes.push(await k.frameHash());
      }
      return hashes;
    }"""
    with (
        serve(root=tmp_path) as server,
        chromium_page(server.url("edit.html"), width=640, height=360) as (page, _),
    ):
        first, other, again, last, third = page.evaluate(script)
    assert first == again == third, "same frame must give the same pixels after seeking away"
    assert len({first, other, last}) == 3, "different frames must differ"


@pytest.mark.slow
def test_export_matches_timeline_and_reuses_segments(tmp_path: Path) -> None:
    source = write(tmp_path, make_timeline())
    out = tmp_path / "out.mp4"

    first = api.export(str(source), str(out), bitrate_mbps=2.0)
    assert (first.frames, first.segments, first.segments_rendered) == (FRAMES, 3, 3)

    brightness = [float(frame.astype(np.float64).mean()) for frame in eyes.gray_frames(out)]
    assert len(brightness) == FRAMES
    assert max(brightness[:WHITE_FROM]) < 140, "before the switch the frame is the dark field"
    assert min(brightness[WHITE_FROM:]) > 200, "from the switch on the frame is white"

    again = api.export(str(source), str(out), bitrate_mbps=2.0)
    assert again.segments_rendered == 0 and again.encoder == "cached"
    assert again.seconds < 1.0, "an unchanged export must splice from cache in under a second"

    edited = make_timeline()
    edited["layers"][2]["position"][3]["v"] = [500, 20]
    dirty = api.export(str(write(tmp_path, edited, "edited.json")), str(out), bitrate_mbps=2.0)
    assert dirty.segments_rendered == 1, "only the segment containing the edit re-renders"
    assert dirty.frames == FRAMES


def test_build_edit_writes_a_self_contained_page(tmp_path: Path) -> None:
    result = api.build_edit(str(write(tmp_path, make_timeline())))
    html = Path(result.path).read_text(encoding="utf-8")
    assert "const TIMELINE =" in html and "window.__kinetix" in html
    assert "src=" not in html and "http://" not in html, "no external resources"
    assert result.frames == FRAMES and result.layers == 3
