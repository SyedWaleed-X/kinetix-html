"""w.reel (ADR-126): a shot list of stills made 3D in one call, against answers worked out by
hand: each shot owns its frames; a transition's flat stand-in frames the shot exactly as the
world did a frame earlier (no pop at the seam, even under a camera push); the `depth` blade
finds the outgoing shot's own depth pass; a shot without a depth pass fails by name."""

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
# shot A: frames 0-29 (push), B arrives at 30 through a 'slide' of 8 (26..33), C at 50 through
# 'depth' with no depth given (46..53). A white square sits off-centre in A: its box measures
# the framing. The world draws frame 25 (A, last world frame); frame 26 is the flat stand-in.
FRAMES = [0, 25, 26, 40, 50, 60]  # 50: inside the depth blade (throws without its pass)


def _still(path: Path, colour: tuple[int, int, int], square: bool) -> None:
    img = np.zeros((H, W, 3), np.uint8)
    img[:] = colour[::-1]
    if square:
        img[60:120, 420:500] = 255
    cv2.imwrite(str(path), img)


@pytest.fixture(scope="module")
def frames(tmp_path_factory: pytest.TempPathFactory) -> dict:
    ffmpeg = which("ffmpeg")
    if ffmpeg is None:
        pytest.skip("needs ffmpeg")
    folder = tmp_path_factory.mktemp("reel")
    _still(folder / "a.png", (150, 20, 20), True)
    _still(folder / "b.png", (20, 20, 150), False)
    _still(folder / "c.png", (20, 150, 20), False)
    for name in ("da", "db", "dc"):  # flat depth: mid grey = every point on z 0
        cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i",
               f"color=c=gray:s={W}x{H}:r=30:d=1", "-c:v", "libx264", "-qp", "0",
               "-pix_fmt", "yuv420p", "-y", str(folder / f"{name}.mp4")]  # fmt: skip
        assert run(cmd, timeout=60.0).ok
    (folder / "edit.html").write_text(
        f"""<!doctype html><meta charset="utf-8">
<script src="/kinetix.js"></script>
<script type="module">
  import * as THREE from 'three';
  const k = Kinetix.edit({{ size: [{W}, {H}], fps: 30, frames: 70 }});
  const w = k.world(THREE, {{ light: false, antialias: false }});
  window.__w = w;
  const reel = w.reel([
    {{ at: 0, src: 'a.png', depth: 'da.mp4', move: 'push', amount: 1.5 }},
    {{ at: 30, src: 'b.png', depth: 'db.mp4', in: ['slide', {{ dir: 'left' }}], len: 8 }},
    {{ at: 50, src: 'c.png', depth: 'dc.mp4', in: ['depth'], len: 8 }},
  ]);
  k.scene('reel', 0, 70, (s) => {{ reel.draw(s); }});
</script>""",
        encoding="utf-8",
    )
    out = cache.folder("frames")

    def render(live: Page) -> str:
        for f in FRAMES:
            live.evaluate(
                "j => window.__kinetix.savePng(j.frame, j.name)",
                {"frame": f, "name": f"frames/reel-{folder.name}-{f}.png"},
            )
        return live.evaluate(
            "() => { try { window.__w.reel([{ at: 0, src: 'a.png' }]); return ''; }"
            " catch (e) { return e.message; } }"
        )

    message = in_page(folder, render)
    images = {f: _rgb(out / f"reel-{folder.name}-{f}.png") for f in FRAMES}
    return {"images": images, "message": message}


def _rgb(png: Path) -> npt.NDArray[np.float64]:
    image = cv2.imread(str(png), cv2.IMREAD_COLOR)
    if image is None:
        raise FileNotFoundError(png)
    return image[..., ::-1].astype(np.float64)


def _square(image: npt.NDArray[np.float64]) -> tuple[int, int, int, int]:
    ys, xs = np.nonzero(image.min(axis=2) > 200)
    assert len(xs), "the white square is not on screen"
    return int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())


def test_each_shot_owns_its_frames(frames: dict) -> None:
    centre = (H // 2 + 40, W // 2)
    a, b, c = (frames["images"][f][centre] for f in (0, 40, 60))
    assert a[0] > 120 and a[2] < 60  # red still
    assert b[2] > 120 and b[0] < 60  # blue
    assert c[1] > 120 and c[0] < 60  # green: the depth blade found A->B's pass and finished


def test_the_flat_stand_in_frames_the_shot_like_the_world(frames: dict) -> None:
    # frame 25 is the world render (a push of amount 1.5 in progress), frame 26 the transition's
    # flat stand-in at q = 0: the square must not jump. One frame of push moves it < 2 px.
    world, flat = _square(frames["images"][25]), _square(frames["images"][26])
    assert max(abs(p - q) for p, q in zip(world, flat, strict=True)) <= 3, (world, flat)
    # and the push is real: the square grew and moved out since frame 0
    first = _square(frames["images"][0])
    assert world[2] - world[0] > first[2] - first[0] + 4


def test_a_shot_without_its_depth_pass_fails_by_name(frames: dict) -> None:
    assert "shot 0 needs { src, depth }" in frames["message"]
