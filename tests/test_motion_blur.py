"""Motion blur from a layer's own move: a 20 px white bar travelling 40 px per frame under a
180 degree shutter is smeared over the 20 px it travelled while the shutter was open:
exactly the sharp bar averaged over that travel, centred 10 px behind it, as bright in
total. Layers that do not move, and a scene's first frame, are untouched."""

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

W, H, SPEED = 320, 180, 40
# Frame by frame: the layer's centre x and whether motionBlur is on. Scenes restart the
# layer's history, so the first frame of each has no previous pose.
CASES = {
    "first": (100, True),  # scene 'moving' frame 0
    "blur": (140, True),
    "blur2": (180, True),
    "sharp": (180, False),  # scene 'sharp': same pose as blur2, no motionBlur
    "still": (160, True),  # scene 'still': not moving, frame 1
    "still_sharp": (160, False),
}


@pytest.fixture(scope="module")
def board(tmp_path_factory: pytest.TempPathFactory) -> dict:
    ffmpeg = which("ffmpeg")
    if ffmpeg is None:
        pytest.skip("needs ffmpeg")
    folder = tmp_path_factory.mktemp("blur")
    bar = f"color=c=black:s={W}x{H}:r=30:d=1,drawbox=x=150:y=0:w=20:h={H}:color=white:t=fill"
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", bar]
    cmd += ["-c:v", "libx264", "-qp", "0", "-pix_fmt", "yuv420p", "-y", str(folder / "bar.mp4")]
    assert run(cmd, timeout=60.0).ok
    (folder / "edit.html").write_text(
        f"""<!doctype html><meta charset="utf-8">
<script src="/kinetix.js"></script>
<script>
  const k = Kinetix.edit({{ size: [{W}, {H}], fps: 30, frames: 8 }});
  const bar = k.video('bar.mp4');
  // Moving 40 px a frame from x 100 (the bar sits at the layer's centre +-10 px).
  const x = (s) => 100 + {SPEED} * s.frame;
  k.scene('moving', 0, 3, (s) => s.draw(bar, {{ frame: 0, x: x(s), motionBlur: true }}));
  k.scene('sharp', 3, 6, (s) => s.draw(bar, {{ frame: 0, x: x(s) }}));
  k.scene('still', 6, 8, (s) => s.draw(bar, {{ frame: 0, motionBlur: s.frame === 1 }}));
</script>""",
        encoding="utf-8",
    )
    frames = {"first": 0, "blur": 1, "blur2": 2, "sharp": 5, "still": 7, "still_sharp": 6}
    shots = cache.folder("frames")

    def render_all(live: Page) -> list[str]:
        for name, f in frames.items():
            live.evaluate(
                "j => window.__kinetix.savePng(j.frame, j.name)",
                {"frame": f, "name": f"frames/blur-{folder.name}-{name}.png"},
            )
        return live.evaluate("() => window.__kinetix.plan(1).segments.map((s) => s.hash)")

    keys = in_page(folder, render_all)
    # Full size: eyes.gray_frames downsamples, which would halve every distance measured here.
    return {"plan": keys} | {
        name: _gray(shots / f"blur-{folder.name}-{name}.png") for name in frames
    }


def _gray(png: Path) -> npt.NDArray[np.float64]:
    image = cv2.imread(str(png), cv2.IMREAD_GRAYSCALE)
    if image is None:
        raise FileNotFoundError(png)
    return image.astype(np.float64)


def profile(gray: npt.NDArray[np.float64]) -> npt.NDArray[np.float64]:
    columns = gray.mean(axis=0)
    return np.clip(columns - np.median(columns), 0, None)  # minus the black background


def centroid(p: npt.NDArray[np.float64]) -> float:
    return float((p * np.arange(p.size)).sum() / p.sum())


def test_a_moving_layer_smears_over_the_distance_the_shutter_saw(board: dict) -> None:
    sharp, blurred = profile(board["sharp"]), profile(board["blur2"])
    assert abs(centroid(sharp) - 180) < 1.0, centroid(sharp)
    # 180 degrees of a 40 px/frame move = the last 20 px of travel. Pixel x saw the bar
    # wherever it was during the shutter: the sharp profile averaged over x .. x + 19.
    travel = SPEED // 2
    padded = np.concatenate([sharp, np.zeros(travel)])
    exact = np.array([padded[x : x + travel].mean() for x in range(sharp.size)])
    assert abs(centroid(blurred) - (180 - travel / 2)) < 1.0, centroid(blurred)
    assert abs(blurred.sum() / sharp.sum() - 1) < 0.02  # light is spread, not lost
    error = np.abs(blurred - exact)
    # Taps every 1.5 px make a fine staircase of the exact ramp: measured 0.8 / 9.3 levels.
    assert error.mean() < 1.5 and error.max() < 14, (error.mean(), error.max())


def test_still_layers_and_first_frames_are_untouched(board: dict) -> None:
    assert np.array_equal(board["still"], board["still_sharp"])
    first = profile(board["first"])
    assert abs(centroid(first) - 100) < 1.0 and first.max() > 0.9 * profile(board["sharp"]).max()


def test_the_blur_is_part_of_the_frame_hash(board: dict) -> None:
    """Frames 2 and 5 draw the same video frame at the same pose and local frame; only the
    blur differs. Equal keys would let an export reuse the sharp segment."""
    keys = board["plan"]
    assert keys[2] != keys[5], keys
