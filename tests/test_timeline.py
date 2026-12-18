"""A2 edit data: JSON Patch ops, history (undo/redo), the JSON script route, variants."""

import json
from pathlib import Path

import cv2
import pytest

from kinetix import api, project, timeline
from kinetix.errors import KinetixError

DOC: timeline.Json = {
    "title": "A",
    "look": {"grain": 0.04},
    "cuts": [{"at": 0.0}, {"at": 1.5}],
    "x/y": 1,
}


def test_ops_follow_rfc_6902() -> None:
    out = timeline.apply(
        DOC,
        [
            {"op": "replace", "path": "/look/grain", "value": 0.1},
            {"op": "add", "path": "/cuts/1", "value": {"at": 0.75}},
            {"op": "add", "path": "/cuts/-", "value": {"at": 3.0}},
            {"op": "remove", "path": "/cuts/0"},
            {"op": "replace", "path": "/x~1y", "value": 2},  # "~1" is "/" (RFC 6901)
            {"op": "test", "path": "/title", "value": "A"},
            {"op": "add", "path": "/look/halation", "value": 0.4},
        ],
    )
    assert out["look"] == {"grain": 0.1, "halation": 0.4}
    assert [c["at"] for c in out["cuts"]] == [0.75, 1.5, 3.0]
    assert out["x/y"] == 2 and DOC["look"]["grain"] == 0.04, "the input is never mutated"


@pytest.mark.parametrize(
    ("op", "message"),
    [
        ({"op": "replace", "path": "/look/grain", "value": "0.1"}, "holds a number"),
        ({"op": "replace", "path": "/look/grian", "value": 0.1}, "does not exist"),
        ({"op": "remove", "path": "/cuts/5"}, "past the end"),
        ({"op": "test", "path": "/title", "value": "B"}, "test failed"),
        ({"op": "move", "path": "/title"}, "bad op"),
        ({"op": "add", "path": "cuts/0", "value": 1}, "must start with /"),
    ],
)
def test_a_bad_op_says_what_is_wrong_and_applies_nothing(op: dict, message: str) -> None:
    ok = {"op": "replace", "path": "/title", "value": "Z"}
    with pytest.raises(KinetixError, match=message):
        timeline.apply(DOC, [ok, op])
    assert DOC["title"] == "A"


def test_patch_undo_redo_walk_the_history(tmp_path: Path) -> None:
    (tmp_path / "edit.html").write_text("<script></script>", encoding="utf-8")
    data = tmp_path / "timeline.json"
    data.write_bytes(timeline.dumps(DOC).encode())
    states = [data.read_bytes()]
    for value in (0.1, 0.2):
        ops = json.dumps([{"op": "replace", "path": "/look/grain", "value": value}])
        done = api.patch(str(tmp_path), ops)
        assert done.changed and done.paths == ["/look/grain"]
        states.append(data.read_bytes())
    assert b"\r\n" not in states[-1], "data stays LF on every platform"
    noop = api.patch(str(tmp_path), '{"op": "replace", "path": "/title", "value": "A"}')
    assert not noop.changed and len(timeline.log(tmp_path)) == 2, "a no-op is not logged"
    assert api.undo(str(tmp_path)).done and data.read_bytes() == states[1]
    assert api.undo(str(tmp_path)).done and data.read_bytes() == states[0]
    assert not api.undo(str(tmp_path)).done, "nothing older"
    assert api.undo(str(tmp_path), redo=True).done and data.read_bytes() == states[1]
    assert api.undo(str(tmp_path), redo=True).done and data.read_bytes() == states[2]
    assert not api.undo(str(tmp_path), redo=True).done
    # A new patch after an undo drops the redo branch, as in any editor.
    api.undo(str(tmp_path))
    api.patch(str(tmp_path), '[{"op": "replace", "path": "/title", "value": "B"}]')
    assert not api.undo(str(tmp_path), redo=True).done
    # History lives in .kinetix/, which never changes what the edit draws.
    stamp = project.fingerprint(tmp_path / "edit.html")
    (tmp_path / ".kinetix" / "history" / "extra.json").write_bytes(b"{}")
    (tmp_path / ".kinetix-variant-x.html").write_bytes(b"<p>")
    assert project.fingerprint(tmp_path / "edit.html") == stamp


PAGE = """<!doctype html><meta charset="utf-8">
<script src="/kinetix.js"></script>
<script src="/__kinetix/json?src=timeline.json&as=TIMELINE"></script>
<script>
  const k = Kinetix.edit({ size: [320, 180], fps: 30, frames: TIMELINE.frames });
  const fill = k.shader(`uniform float v; vec4 pixel(vec2 uv) { return vec4(vec3(v), 1.0); }`);
  k.scene('a', 0, TIMELINE.frames, (s) => s.fill(fill, { v: TIMELINE.v }));
</script>"""


@pytest.mark.slow
def test_data_sizes_the_edit_and_variants_render_each_value(tmp_path: Path) -> None:
    (tmp_path / "edit.html").write_text(PAGE, encoding="utf-8")
    (tmp_path / "timeline.json").write_bytes(timeline.dumps({"frames": 45, "v": 0.5}).encode())
    made = api.export(str(tmp_path), bitrate_mbps=1.0)
    assert made.frames == 45, "the data file sized the edit before K.edit ran"

    grid = api.variants(str(tmp_path), "/v", "[0.0, 1.0]", "10,30")
    assert grid.values == ["0.0", "1.0"] and grid.frames == [10, 30]
    image = cv2.imread(grid.sheet, cv2.IMREAD_GRAYSCALE)
    assert image is not None
    half = image.shape[0] // 2
    top, bottom = float(image[: half - 40].mean()), float(image[half + 4 : -40].mean())
    assert top < 20 and bottom > 235, (top, bottom)  # row 1 is v=0 (black), row 2 v=1 (white)
    assert json.loads((tmp_path / "timeline.json").read_text())["v"] == 0.5, "nothing written"
    assert not list(tmp_path.glob(".kinetix-variant-*")), "variant pages are cleaned up"

    api.patch(str(tmp_path), '[{"op": "replace", "path": "/frames", "value": 60}]')
    assert api.export(str(tmp_path), bitrate_mbps=1.0).frames == 60, "a patch shows at once"


def test_variants_need_an_edit_that_reads_the_data(tmp_path: Path) -> None:
    (tmp_path / "edit.html").write_text("<script></script>", encoding="utf-8")
    (tmp_path / "timeline.json").write_bytes(timeline.dumps({"v": 1}).encode())
    with pytest.raises(KinetixError, match=r"never reads timeline.json"):
        api.variants(str(tmp_path), "/v", "[0, 1]", "0")


SELECTED = {
    "cuts": [
        {"at": 0.0, "clip": "a.mp4", "section": "build", "drop": False, "whip": None},
        {"at": 1.0, "clip": "b.mp4", "section": "run", "drop": True, "whip": None},
        {"at": 1.5, "clip": "a.mp4", "section": "run", "drop": False, "whip": 90},
        {"at": 2.02, "clip": "b.mp4", "section": "breath", "drop": True, "whip": None},
        {"at": 3.0, "clip": "a.mp4", "section": "run", "drop": False, "whip": None},
    ],
    "drops": [1.0, 2.0],
}
BEATS = [0.0, 0.5, 1.0, 1.5, 2.0, 2.5, 3.0]  # 120 BPM


@pytest.mark.parametrize(
    ("spec", "chosen"),
    [
        ("3", [3]),
        ("1-3", [1, 2, 3]),
        ("4,0,1-2", [0, 1, 2, 4]),
        ("all", [0, 1, 2, 3, 4]),
        ("every:2", [0, 2, 4]),
        ("drops", [1, 3]),
        ("section:run", [1, 2, 4]),
        ("clip:a.mp4", [0, 2, 4]),
        ("drops,clip:a.mp4", [0, 1, 2, 3, 4]),
        # Beats 0, 2, 4, 6 = 0.0, 1.0, 2.0, 3.0 s; the cut at 2.02 s is one frame off: on it.
        ("beats:2", [0, 1, 3, 4]),
        ("beats:4", [0, 3]),
    ],
)
def test_a_selector_names_the_items_it_should(spec: str, chosen: list[int]) -> None:
    assert timeline.select(SELECTED["cuts"], spec, lambda: BEATS) == chosen


def test_a_selector_op_becomes_one_op_per_item_and_removes_run_backwards() -> None:
    asked = []
    no_beats = lambda: asked.append(1) or []  # noqa: E731
    ops = [{"op": "replace", "path": "/cuts/[drops]/whip", "value": 0}]
    assert timeline.expand(SELECTED, ops, no_beats) == [
        {"op": "replace", "path": "/cuts/1/whip", "value": 0},
        {"op": "replace", "path": "/cuts/3/whip", "value": 0},
    ]
    gone = timeline.apply(
        SELECTED, timeline.expand(SELECTED, [{"op": "remove", "path": "/cuts/[0,2,4]"}], no_beats)
    )
    assert [c["at"] for c in gone["cuts"]] == [1.0, 2.02], "each remove named its own item"
    assert (
        timeline.expand(
            SELECTED, [{"op": "add", "path": "/cuts/[all]/note", "value": "x"}], no_beats
        )[4]["path"]
        == "/cuts/4/note"
    )
    assert not asked, "the music is read only for [beats:N]"


@pytest.mark.parametrize(
    ("path", "message"),
    [
        ("/cuts/[9]/whip", r"outside 0\.\.4"),
        ("/cuts/[section:outro]/whip", "selects nothing"),
        ("/cuts/[wobble]/whip", "unknown selector part"),
        ("/cuts/[all]/speed/[all]", r"one \[selector\] per path"),
        ("/drops/[all]/x", r"/drops/0/x does not exist|is a value"),
        ("/title/[all]", "not an array"),
    ],
)
def test_a_bad_selector_says_what_is_wrong(path: str, message: str) -> None:
    doc = {**SELECTED, "title": "T"}
    with pytest.raises(KinetixError, match=message):
        timeline.apply(
            doc, timeline.expand(doc, [{"op": "replace", "path": path, "value": 0}], list)
        )
    with pytest.raises(KinetixError, match="needs a key after it"):
        timeline.expand(doc, [{"op": "add", "path": "/cuts/[all]", "value": {}}], list)


def test_patch_applies_a_selector_as_one_logged_patch(tmp_path: Path) -> None:
    folder = tmp_path / "sel"
    folder.mkdir()
    (folder / "edit.html").write_text("<!doctype html>", encoding="utf-8")
    data = folder / "timeline.json"
    data.write_text(json.dumps(SELECTED), encoding="utf-8")
    done = api.patch(
        str(folder),
        json.dumps([{"op": "replace", "path": "/cuts/[section:run]/whip", "value": 45}]),
    )
    assert done.ops == 3 and done.paths == ["/cuts/1/whip", "/cuts/2/whip", "/cuts/4/whip"]
    assert [c["whip"] for c in json.loads(data.read_text(encoding="utf-8"))["cuts"]] == [
        None,
        45,
        45,
        None,
        45,
    ]
    entry = timeline.log(folder)[-1]
    assert [op["path"] for op in entry.ops] == done.paths, "the log holds concrete ops"
    with pytest.raises(KinetixError, match="names no music"):
        api.patch(
            str(folder), json.dumps([{"op": "replace", "path": "/cuts/[beats:4]/whip", "value": 1}])
        )
    api.undo(str(folder))
    assert json.loads(data.read_text(encoding="utf-8")) == SELECTED


def test_a_bad_index_in_an_add_names_itself() -> None:
    """The undo of an add was worked out before its index was checked: `/cuts/first` reached an
    agent as "invalid literal for int()", with no fix."""
    with pytest.raises(KinetixError, match=r"op 0 \(add /cuts/first\).*'first' is not an array"):
        timeline.apply_inverse({"cuts": [1, 2]}, [{"op": "add", "path": "/cuts/first", "value": 3}])
