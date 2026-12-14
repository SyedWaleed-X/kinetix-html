"""Named moves and transitions (ADR-122), against answers worked out by hand: every
transition at q = 0 is exactly the outgoing shot and at q = 1 exactly the incoming one (so the
ends of a transition are clean cuts); a cube turning left brings the next shot in from the
right; a shockwave has the new shot at its centre before its edge; the vertigo move keeps the
subject's plane the same size while a plane behind it shrinks; k.cuts puts the cut frame on
B with q = 0.5; names the runtime does not know fail loudly with the list."""

from pathlib import Path
from shutil import which

import cv2
import numpy as np
import numpy.typing as npt
import pytest
from playwright.sync_api import Page

from conftest import in_page
from kinetix import cache
from kinetix.proc import run

pytestmark = pytest.mark.slow

W, H = 640, 360
ZOOM = W * 50 / 36
TRANSITIONS = [
    "cut", "cube", "flip", "tunnel", "spin", "door", "swing", "drop", "carousel", "slide",
    "depth", "hold", "mosh", "glitch", "lens", "shockwave", "flash", "burn", "whip", "zoom", "luma",
]  # fmt: skip
EDGE_ON = {"carousel"}  # A ends turned 90 degrees: an edge-on hairline
FRAMES: dict[str, str] = {"a": "s.draw(A)", "b": "s.draw(B)"}
for _name in TRANSITIONS:
    for _q in (0, 1):
        _opts = {"depth": "{ depth: D }", "hold": "{ matte: D }", "mosh": "{ flow: F }"}.get(
            _name, "{}"
        )
        FRAMES[f"{_name}{_q}"] = f"k.transition(s, '{_name}', {_q}, [A, {{}}], [B, {{}}], {_opts})"
FRAMES |= {
    "cube_quarter": "k.transition(s, 'cube', 0.5, [A, {}], [B, {}], { dir: 'left' })",
    "shock_early": "k.transition(s, 'shockwave', 0.3, [A, {}], [B, {}])",
    # Depth: the left half is near (white), the right half far: the blade reaches far first.
    "depth_half": "k.transition(s, 'depth', 0.5, [A, {}], [B, {}], { depth: D, across: 0 })",
    # Hold: the matte's white left half is the subject; after the cut it is still A there.
    "hold_after": "k.transition(s, 'hold', 0.6, [A, {}], [B, {}], { matte: D, rim: 0 })",
    # Mosh: B's flow moves everything 16 quadrant px down a frame; half-way after the cut A's
    # pixels have travelled 3 frames of it: the red/blue boundary slides from 0.5 to 0.77.
    "mosh_mid": "k.transition(s, 'mosh', 0.75, [A, {}], [B, {}], { flow: F, len: 12 })",
    "dust0": "dust.progress = 0; ramp.visible = false; w.draw(s)",
    "dust1": "dust.progress = 1; ramp.visible = false; w.draw(s)",
    # A world clip held on one frame, then moved: the held frame is decoded once and kept.
    "hold_a": "dust.visible = false; ramp.visible = true; rampTex.userData.frame = 5; w.draw(s)",
    "hold_b": "dust.visible = false; ramp.visible = true; rampTex.userData.frame = 5; w.draw(s)",
    "hold_c": "dust.visible = false; ramp.visible = true; rampTex.userData.frame = 20; w.draw(s)",
    "subject": "s.draw(A, { w: 200, h: 200, z: 0 })",
    "subject_vertigo": "s.camera(k.move('vertigo', 1)); s.draw(A, { w: 200, h: 200, z: 0 })",
    "behind": f"s.draw(A, {{ w: 200, h: 200, z: {ZOOM} }})",
    "behind_vertigo": f"s.camera(k.move('vertigo', 1)); s.draw(A, {{ w: 200, h: 200, z: {ZOOM} }})",
}
NAMES = list(FRAMES)


@pytest.fixture(scope="module")
def shots(tmp_path_factory: pytest.TempPathFactory) -> dict:
    ffmpeg = which("ffmpeg")
    if ffmpeg is None:
        pytest.skip("needs ffmpeg")
    folder = tmp_path_factory.mktemp("fx")
    clips = {  # A: red over blue (orientation visible); B: green
        "a.mp4": f"color=c=red:s={W}x{H}:r=30:d=1,"
        f"drawbox=x=0:y={H // 2}:w={W}:h={H // 2}:color=blue:t=fill",
        "b.mp4": f"color=c=0x00ff00:s={W}x{H}:r=30:d=1",
        "ramp.mp4": f"color=c=black:s={W}x{H}:r=30:d=1,geq=lum='N*8':cb=128:cr=128",
        # A kinetix flow frame by hand: quadrants F01.x F01.y / F10.x F10.y, codes 127 = 0;
        # F01.y = +16 px is sqrt(16 / 256) * 127 + 127 = 159 (flow.encode).
        "f.mp4": f"color=c=0x7f7f7f:s={W}x{H}:r=30:d=1,"
        f"drawbox=x={W // 2}:y=0:w={W // 2}:h={H // 2}:color=0x9f9f9f:t=fill",
        "d.mp4": f"color=c=black:s={W}x{H}:r=30:d=1,"
        f"drawbox=x=0:y=0:w={W // 2}:h={H}:color=white:t=fill",
    }
    for name, graph in clips.items():
        cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", graph]
        cmd += ["-c:v", "libx264", "-qp", "0", "-pix_fmt", "yuv420p", "-y", str(folder / name)]
        assert run(cmd, timeout=60.0).ok
    scenes = "\n".join(
        f"  k.scene('{name}', {i}, {i + 1}, (s) => {{ {code}; }});"
        for i, (name, code) in enumerate(FRAMES.items())
    )
    (folder / "edit.html").write_text(
        f"""<!doctype html><meta charset="utf-8">
<script src="/kinetix.js"></script>
<script type="module">
  import * as THREE from 'three';
  const k = Kinetix.edit({{ size: [{W}, {H}], fps: 30, frames: {len(FRAMES)} }});
  const A = k.video('a.mp4'), B = k.video('b.mp4'), D = k.video('d.mp4'), F = k.video('f.mp4');
  const w = k.world(THREE, {{ light: false, antialias: false }});
  const dust = w.dust('a.mp4', {{ depth: 'd.mp4', amount: 0 }});
  const rampTex = w.video('ramp.mp4');
  const ramp = new THREE.Mesh(new THREE.PlaneGeometry({W}, {H}),
    new THREE.MeshBasicMaterial({{ map: rampTex }}));
  ramp.visible = false; w.scene.add(ramp);
  const tl = k.cuts([{{ at: 0 }}, {{ at: 10, in: 'cube', len: 6 }}, {{ at: 20 }}], {{ end: 30 }});
  window.fx = {{ k, tl }};
{scenes}
</script>""",
        encoding="utf-8",
    )
    out = cache.folder("frames")

    def render_all(live: Page) -> dict:
        for i, name in enumerate(NAMES):
            live.evaluate(
                "j => window.__kinetix.savePng(j.frame, j.name)",
                {"frame": i, "name": f"frames/fx-{folder.name}-{name}.png"},
            )
        return live.evaluate(
            """() => {
              const { k, tl } = window.fx, cam = (n, p) => k.move(n, p);
              const caught = (fn) => { try { fn(); return ''; } catch (e) { return e.message; } };
              const brief = (x) => ({ i: x.i, since: x.since,
                t: x.t && { name: x.t.name, q: x.t.q, a: x.t.a.i, b: x.t.b.i } });
              return {
                names: k.transition.names, moves: k.move.names,
                still: cam('still', 0.5), dolly: cam('dolly', 1), orbit: cam('orbit', 1),
                vertigo: cam('vertigo', 1),
                frames: [6, 7, 9, 10, 12, 13, 25].map((f) => brief(tl.at(f))),
                unknown: caught(() => k.move('dolly-zoom', 0)),
                badCut: caught(() => k.cuts([{ at: 0 }, { at: 5, in: 'wipe' }])),
              };
            }"""
        )

    facts = in_page(folder, render_all)
    images = {name: _rgb(out / f"fx-{folder.name}-{name}.png") for name in NAMES}
    return images | {"facts": facts}


def _rgb(png: Path) -> npt.NDArray[np.float64]:
    image = cv2.imread(str(png), cv2.IMREAD_COLOR)
    if image is None:
        raise FileNotFoundError(png)
    return image[..., ::-1].astype(np.float64)


def _box(image: npt.NDArray[np.float64]) -> tuple[int, int, int, int]:
    ys, xs = np.nonzero(image.max(axis=2) > 60)
    assert len(xs), "nothing was drawn"
    return int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())


def test_the_test_covers_every_transition(shots: dict) -> None:
    assert sorted(shots["facts"]["names"]) == sorted(TRANSITIONS)


@pytest.mark.parametrize("name", TRANSITIONS)
def test_a_transition_starts_on_a_and_ends_on_b(shots: dict, name: str) -> None:
    # Exact, every pixel: the ends of a transition are the plain shots. Only the cards that
    # end edge-on may leave a hairline (a 2 px column at most, 0.4 % of a 640 px frame).
    q = 99.6 if name in EDGE_ON else 100
    start = np.percentile(np.abs(shots[f"{name}0"] - shots["a"]).max(axis=2), q)
    end = np.percentile(np.abs(shots[f"{name}1"] - shots["b"]).max(axis=2), q)
    assert start <= 4 and end <= 4, (name, start, end)


def test_a_cube_turning_left_brings_b_in_from_the_right(shots: dict) -> None:
    img = shots["cube_quarter"]
    left, right = img[H // 2 - 30, W // 4], img[H // 2 - 30, 3 * W // 4]
    assert left[0] > 150 and left[1] < 80, left  # still A (red top) on the left
    assert right[1] > 150 and right[0] < 80, right  # B (green) on the right


def test_a_shockwave_shows_b_in_its_centre_first(shots: dict) -> None:
    img = shots["shock_early"]
    centre, corner = img[H // 2, W // 2], img[10, 10]
    assert centre[1] > 150 and centre[0] < 100, centre
    assert corner[0] > 150 and corner[1] < 80, corner


def test_vertigo_holds_the_subject_and_the_world_behind_swims(shots: dict) -> None:
    def size(name: str) -> int:
        x0, _, x1, _ = _box(shots[name])
        return x1 - x0 + 1

    assert abs(size("subject_vertigo") - size("subject")) <= 2
    # Behind it, ZOOM away: half size at rest; the camera backs off 900 px with the lens
    # tightened, so the far plane is (Z + 900) / (2Z + 900) of the subject's size.
    expected = 200 * (ZOOM + 900) / (2 * ZOOM + 900)
    assert abs(size("behind") - 100) <= 2
    assert abs(size("behind_vertigo") - expected) <= 2, (size("behind_vertigo"), expected)


def test_moves_are_the_cameras_worked_out_by_hand(shots: dict) -> None:
    f = shots["facts"]
    assert f["still"]["pos"] == [W / 2, H / 2, -ZOOM]
    assert f["dolly"]["pos"] == pytest.approx([W / 2, H / 2, -ZOOM + 300])
    assert f["orbit"]["pos"][0] > W / 2  # positive yaw: the camera to the right
    assert f["vertigo"]["zoom"] == pytest.approx(ZOOM + 900)
    assert "dolly" in f["moves"] and "dolly-zoom" in f["unknown"] and "vertigo" in f["unknown"]


def test_cuts_put_the_cut_frame_on_b_at_q_half(shots: dict) -> None:
    rows = shots["facts"]["frames"]  # frames 6, 7, 9, 10, 12, 13, 25; cube len 6 at 10
    assert rows[0]["t"] is None and rows[0]["i"] == 0  # before the window
    assert rows[1]["t"] == {"name": "cube", "q": 0, "a": 0, "b": 1}  # window opens at 10 - 3
    assert rows[2]["t"]["q"] == pytest.approx(2 / 6) and rows[2]["i"] == 0
    assert rows[3]["t"]["q"] == 0.5 and rows[3]["i"] == 1 and rows[3]["since"] == 0
    assert rows[4]["t"]["q"] == pytest.approx(5 / 6)
    assert rows[5]["t"] is None and rows[5]["i"] == 1  # window closed at 10 + 3
    assert rows[6]["i"] == 2 and rows[6]["since"] == 5
    assert "wipe" in shots["facts"]["badCut"] and "cube" in shots["facts"]["badCut"]


def test_the_depth_blade_reaches_the_far_side_first(shots: dict) -> None:
    img = shots["depth_half"]
    near, far = img[H // 2 - 60, W // 4], img[H // 2 - 60, 3 * W // 4]
    assert near[0] > 150 and near[1] < 100, near  # the near half is still A
    assert far[1] > 150 and far[0] < 100, far  # the far half is already B


def test_dust_is_the_picture_whole_and_nothing_when_gone(shots: dict) -> None:
    # Whole: square grains tiling the frame reproduce it (red over blue, upright).
    whole = shots["dust0"]
    assert np.percentile(np.abs(whole - shots["a"]).max(axis=2), 90) <= 12
    assert shots["dust1"].max() <= 8  # every grain has blown away and faded


def test_a_held_world_frame_stays_and_a_new_one_shows(shots: dict) -> None:
    # The ramp's luma is 8 x its frame: frame 5 ~ 40, frame 20 ~ 160 (limited range, sRGB).
    a, b, c = (float(shots[n][H // 2, W // 2].mean()) for n in ("hold_a", "hold_b", "hold_c"))
    assert abs(a - b) <= 2, (a, b)  # held: the same picture, not a stale or black one
    assert c - a > 60, (a, c)  # moved: the new frame, not the held one


def test_hold_keeps_the_subject_while_the_world_turns_into_b(shots: dict) -> None:
    img = shots["hold_after"]
    subject, world = img[H // 2 - 60, W // 4], img[H // 2 - 60, 3 * W // 4]
    assert subject[0] > 150 and subject[1] < 100, subject  # A's subject, held past the cut
    assert world[1] > 150 and world[0] < 100, world  # the world behind it is already B


def test_mosh_drags_a_along_bs_motion(shots: dict) -> None:
    moved = shots["mosh_mid"][round(H * 0.65), W // 2]
    # Still A's red (dragged down past its own boundary), with B bleeding in where it moves.
    assert moved[0] > 150 and moved[2] < 80, moved
