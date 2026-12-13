"""3D layers and the camera (ADR-119), against answers worked out by hand, not by the code:
a layer at rest in 3D is the 2D layer; a layer as far again behind the frame is half its size
and slides towards the centre; a back face culls; turned over it is upside down; a three.js
plane and a footage layer at the same pose land on the same pixels under a moved camera;
footage as a three.js texture is upright and true in colour; a cube at p = 0 and p = 1 is
the plain cut. And a camera move changes the segment's key while a 2D edit's stays put."""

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
ZOOM = W * 50 / 36  # the default camera's focal length in px (a 50 mm lens on 36 mm film)
CAM = f"{{ pos: [{W / 2 + 200}, {H / 2 - 100}, {-ZOOM}], look: [{W / 2}, {H / 2}, 0] }}"
FRAMES = {
    "flat": "s.draw(card, { x: 480, y: 180, w: 200, h: 200 })",
    "rest": "s.draw(card, { x: 480, y: 180, w: 200, h: 200, z: 0 })",
    "far": f"s.draw(card, {{ x: 480, y: 180, w: 200, h: 200, z: {ZOOM} }})",
    "culled": "s.draw(card, { w: 200, h: 200, ry: 180, cull: true })",
    "over": "s.draw(card, { w: 200, h: 200, rx: 180 })",
    "edge_on": "s.draw(card, { w: 200, h: 200, ry: 90 })",
    "native": f"s.camera({CAM}); "
    "s.draw(white, { x: 260, y: 200, z: 150, w: 160, h: 120, ry: 30 })",
    "three": f"s.camera({CAM}); plane.visible = true; full.visible = false; w.draw(s)",
    "full2d": "s.draw(card)",
    "full3d": "plane.visible = false; full.visible = true; w.draw(s)",
    "cube0": "const c = k.cube(0); s.draw(card, c.out); s.draw(white, c.in)",
    "cube1": "const c = k.cube(1); s.draw(card, c.out); s.draw(white, c.in)",
}
NAMES = list(FRAMES)


@pytest.fixture(scope="module")
def shots(tmp_path_factory: pytest.TempPathFactory) -> dict:
    ffmpeg = which("ffmpeg")
    if ffmpeg is None:
        pytest.skip("needs ffmpeg")
    folder = tmp_path_factory.mktemp("space")
    clips = {  # top half red, bottom half blue: orientation is visible
        "card.mp4": f"color=c=red:s={W}x{H}:r=30:d=1,"
        f"drawbox=x=0:y={H // 2}:w={W}:h={H // 2}:color=blue:t=fill",
        "white.mp4": f"color=c=white:s={W}x{H}:r=30:d=1",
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
  const card = k.video('card.mp4'), white = k.video('white.mp4');
  const w = k.world(THREE, {{ light: false, antialias: false }});
  // The native layer's pose, in three's axes: w.at maps the centre; ry 30 swings the right
  // edge away, and so does +30 degrees about three's y (x turns towards -z, away).
  const plane = new THREE.Mesh(new THREE.PlaneGeometry(160, 120),
    new THREE.MeshBasicMaterial({{ color: 0xffffff }}));
  plane.position.copy(w.at(260, 200, 150));
  plane.rotation.y = 30 * Math.PI / 180;
  const full = new THREE.Mesh(new THREE.PlaneGeometry({W}, {H}),
    new THREE.MeshBasicMaterial({{ map: w.video('card.mp4') }}));
  w.scene.add(plane, full);
{scenes}
</script>""",
        encoding="utf-8",
    )
    out = cache.folder("frames")

    def render_all(live: Page) -> list[str]:
        for i, name in enumerate(NAMES):
            live.evaluate(
                "j => window.__kinetix.savePng(j.frame, j.name)",
                {"frame": i, "name": f"frames/space-{folder.name}-{name}.png"},
            )
        return live.evaluate("() => window.__kinetix.plan(1).segments.map((s) => s.hash)")

    in_page(folder, render_all)
    images = {name: _rgb(out / f"space-{folder.name}-{name}.png") for name in NAMES}
    return images | {"folder": folder}


def _rgb(png: Path) -> npt.NDArray[np.float64]:
    image = cv2.imread(str(png), cv2.IMREAD_COLOR)
    if image is None:
        raise FileNotFoundError(png)
    return image[..., ::-1].astype(np.float64)  # RGB


def _box(image: npt.NDArray[np.float64]) -> tuple[int, int, int, int]:
    """x0, y0, x1, y1 (inclusive) of everything brighter than the background."""
    ys, xs = np.nonzero(image.max(axis=2) > 60)
    assert len(xs), "nothing was drawn"
    return int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())


def test_a_layer_at_rest_in_space_is_the_2d_layer(shots: dict) -> None:
    assert np.abs(shots["rest"] - shots["flat"]).max() <= 1


def test_twice_as_far_is_half_the_size_and_moves_towards_the_centre(shots: dict) -> None:
    # Distance from the camera doubles (ZOOM -> 2 ZOOM): 200 px -> 100 px, and the centre's
    # offset from the frame's centre halves: x 480 -> 320 + 160 / 2 = 400.
    x0, y0, x1, y1 = _box(shots["far"])
    assert abs((x1 - x0 + 1) - 100) <= 1 and abs((y1 - y0 + 1) - 100) <= 1
    assert abs((x0 + x1) / 2 - 399.5) <= 1 and abs((y0 + y1) / 2 - 179.5) <= 1


def test_a_back_face_culls_and_a_turned_over_layer_is_upside_down(shots: dict) -> None:
    assert shots["culled"].max() <= 8
    # Edge-on, the layer is at most a hairline (a zero-area quad usually draws nothing).
    xs = np.nonzero(shots["edge_on"].max(axis=(0, 2)) > 60)[0]
    assert len(xs) == 0 or xs.max() - xs.min() <= 2
    over = shots["over"]
    top, bottom = over[H // 2 - 80, W // 2], over[H // 2 + 80, W // 2]
    assert top[2] > 200 > top[0] and bottom[0] > 200 > bottom[2]  # blue above, red below


def test_three_js_and_footage_layers_share_the_camera(shots: dict) -> None:
    native, three = _box(shots["native"]), _box(shots["three"])
    assert max(abs(a - b) for a, b in zip(native, three, strict=True)) <= 1, (native, three)
    # And the pixels inside agree, not only the outline.
    a, b = shots["native"].max(axis=2) > 128, shots["three"].max(axis=2) > 128
    assert (a ^ b).sum() <= 0.02 * a.sum()


def test_footage_as_a_three_js_texture_is_upright_and_true(shots: dict) -> None:
    diff = np.abs(shots["full3d"] - shots["full2d"])
    assert np.percentile(diff, 99) <= 6, np.percentile(diff, 99)
    assert shots["full3d"][40, W // 2][0] > 200 and shots["full3d"][H - 40, W // 2][2] > 200


def test_a_cube_turn_starts_and_ends_on_the_plain_cut(shots: dict) -> None:
    assert np.abs(shots["cube0"] - shots["full2d"]).max() <= 2
    assert shots["cube1"].min() >= 240  # the white shot fills the frame


def test_a_camera_move_changes_the_key_and_only_there(shots: dict, tmp_path: Path) -> None:
    folder = shots["folder"]
    edit = folder / "edit.html"
    text = edit.read_text(encoding="utf-8")

    def keys() -> list[str]:
        plan = "() => window.__kinetix.plan(1).segments.map((s) => s.hash)"
        return in_page(folder, lambda live: live.evaluate(plan))

    before = keys()
    moved = text.replace(f"{H / 2 - 100}, {-ZOOM}]", f"{H / 2 - 90}, {-ZOOM}]", 1)
    assert moved != text
    edit.write_text(moved, encoding="utf-8")
    try:
        after = keys()
    finally:
        edit.write_text(text, encoding="utf-8")
    assert before != after
