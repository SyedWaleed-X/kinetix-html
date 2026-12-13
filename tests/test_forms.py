"""World forms (ADR-121), against answers known without the code: a depth mesh with no depth
is the flat picture; with depth and a dolly in, its torn outline never opens onto black (the
far copy fills it); a shatter before its time is the whole picture and after it the impact
is open; light writes more as progress grows and nothing at 0; letters are one mesh each,
laid left to right. And only the clips something visible samples are decoded."""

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
FRAMES = {
    "flat": "s.draw(pic)",
    "mesh0": "flatMesh.visible = true; w.draw(s)",
    "dolly": f"s.camera({{ pos: [{W / 2}, {H / 2}, -300] }}); deepMesh.visible = true; w.draw(s)",
    "whole": "glass.visible = true; glass.time = -1; w.draw(s)",
    "broken": "glass.visible = true; glass.time = 0.4; w.draw(s)",
    "ink0": "ink.visible = true; ink.progress = 0; w.draw(s)",
    "ink50": "ink.visible = true; ink.progress = 0.5; w.draw(s)",
    "ink100": "ink.visible = true; ink.progress = 1; w.draw(s)",
}
NAMES = list(FRAMES)


@pytest.fixture(scope="module")
def shots(tmp_path_factory: pytest.TempPathFactory) -> dict:
    ffmpeg = which("ffmpeg")
    if ffmpeg is None:
        pytest.skip("needs ffmpeg")
    folder = tmp_path_factory.mktemp("forms")
    clips = {  # a textured picture, a depth with a hard step (left near, right far), flat depth
        "pic.mp4": f"testsrc2=s={W}x{H}:r=30:d=1",
        "step.mp4": f"color=c=black:s={W}x{H}:r=30:d=1,"
        f"drawbox=x=0:y=0:w={W // 2}:h={H}:color=white:t=fill",
        "mid.mp4": f"color=c=gray:s={W}x{H}:r=30:d=1",
    }
    for name, graph in clips.items():
        cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", graph]
        cmd += ["-c:v", "libx264", "-qp", "0", "-pix_fmt", "yuv420p", "-y", str(folder / name)]
        assert run(cmd, timeout=60.0).ok
    scenes = "\n".join(
        f"  k.scene('{n}', {i}, {i + 1}, (s) => {{ s.clear(0, 0, 0); "
        f"for (const m of all) m.visible = false; {code}; }});"
        for i, (n, code) in enumerate(FRAMES.items())
    )
    (folder / "edit.html").write_text(
        f"""<!doctype html><meta charset="utf-8">
<script src="/kinetix.js"></script>
<script type="module">
  import * as THREE from 'three';
  const k = Kinetix.edit({{ size: [{W}, {H}], fps: 30, frames: {len(FRAMES)} }});
  const pic = k.video('pic.mp4');
  const w = k.world(THREE, {{ light: false, antialias: false }});
  const flatMesh = w.footage('pic.mp4', {{ depth: 'mid.mp4', amount: 0, overscan: 1 }});
  const deepMesh = w.footage('pic.mp4', {{ depth: 'step.mp4', amount: 300, overscan: 1.3 }});
  const glass = w.shatter(w.video('pic.mp4'), {{ at: [{W // 2}, {H // 2}], pieces: 60 }});
  const ink = w.writeOn('Ka', {{ size: 200, width: 3 }});
  const word = w.letters('KX', {{ size: 120 }});
  const all = [flatMesh, deepMesh, glass, ink, word];
  window.__word = word;
{scenes}
</script>""",
        encoding="utf-8",
    )
    out = cache.folder("frames")

    def render_all(live: Page) -> dict:
        for i, name in enumerate(NAMES):
            live.evaluate(
                "j => window.__kinetix.savePng(j.frame, j.name)",
                {"frame": i, "name": f"frames/forms-{folder.name}-{name}.png"},
            )
        return live.evaluate(
            "() => ({ n: window.__word.children.length,"
            " xs: window.__word.children.map((m) => m.position.x) })"
        )

    word = in_page(folder, render_all)
    images = {n: _rgb(out / f"forms-{folder.name}-{n}.png") for n in NAMES}
    return images | {"word": word}


def _rgb(png: Path) -> npt.NDArray[np.float64]:
    image = cv2.imread(str(png), cv2.IMREAD_COLOR)
    if image is None:
        raise FileNotFoundError(png)
    return image[..., ::-1].astype(np.float64)


def test_a_depth_mesh_with_no_depth_is_the_flat_picture(shots: dict) -> None:
    diff = np.abs(shots["mesh0"] - shots["flat"])
    assert np.percentile(diff, 99) <= 10, np.percentile(diff, 99)


def test_a_torn_depth_edge_never_opens_onto_black(shots: dict) -> None:
    middle = shots["dolly"][H // 4 : 3 * H // 4, W // 4 : 3 * W // 4]
    black = (middle.max(axis=2) < 6).mean()
    assert black < 0.005, black  # the step at the centre is torn; the far copy fills it


def test_a_shatter_is_whole_before_its_time_and_open_after(shots: dict) -> None:
    assert np.percentile(np.abs(shots["whole"] - shots["flat"]), 99) <= 12
    centre = shots["broken"][H // 2 - 30 : H // 2 + 30, W // 2 - 30 : W // 2 + 30]
    assert (centre.max(axis=2) < 10).mean() > 0.3  # the impact has blown open


def test_light_writes_more_as_progress_grows(shots: dict) -> None:
    lit = {n: int((shots[n].max(axis=2) > 60).sum()) for n in ("ink0", "ink50", "ink100")}
    assert lit["ink0"] == 0 and 0 < lit["ink50"] < lit["ink100"], lit


def test_letters_are_one_mesh_each_left_to_right(shots: dict) -> None:
    word = shots["word"]
    assert word["n"] == 2 and word["xs"][0] < word["xs"][1], word
