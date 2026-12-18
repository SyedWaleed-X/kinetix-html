"""Flow slow motion: the stored flow round-trips, and a warped in-between lands where the
truth is (a texture panning a known 8 px per frame; the truth clip pans 2 px per frame, so
source frame k + x must look like truth frame 4 (k + x)). Blending the same two frames is a
double exposure and must score far worse."""

from dataclasses import replace
from pathlib import Path
from shutil import which

import numpy as np
import numpy.typing as npt
import pytest
from playwright.sync_api import Page

from conftest import in_page
from kinetix import api, cache, eyes, flow
from kinetix.proc import feed

W, H, STEP, FRAMES = 320, 192, 8, 12


def test_companding_is_fine_near_rest_and_clamps_past_the_span() -> None:
    f = np.array([0.0, 0.05, -0.5, 3.0, -40.0, 200.0, 999.0, -999.0], np.float32)
    back = flow.decode(flow.encode(f))
    assert back[0] == 0.0
    # Half a code step at |f|: d f / d code = 2 sqrt(|f| SPAN) / 127.
    step = 2 * np.sqrt(np.abs(f[1:6]) * flow.SPAN) / flow.ZERO
    assert np.all(np.abs(back[1:6] - f[1:6]) <= step / 2 + 0.02), (back, f)
    assert back[6] == flow.SPAN and back[7] == -flow.SPAN


def test_pack_puts_each_component_in_its_quadrant() -> None:
    f01 = np.zeros((4, 6, 2), np.float32)
    f10 = np.zeros((4, 6, 2), np.float32)
    f01[..., 0], f01[..., 1], f10[..., 0], f10[..., 1] = 1.0, 4.0, -9.0, 16.0
    frame = flow.pack(f01, f10)
    assert frame.shape == (8, 12)
    a, b = flow.unpack(frame)
    assert np.allclose(a[..., 0], 1, atol=0.1) and np.allclose(a[..., 1], 4, atol=0.2)
    assert np.allclose(b[..., 0], -9, atol=0.3) and np.allclose(b[..., 1], 16, atol=0.4)


def _write(out: Path, frames: list[npt.NDArray[np.uint8]]) -> Path:
    ffmpeg = which("ffmpeg")
    if ffmpeg is None:
        pytest.skip("needs ffmpeg")
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-f", "rawvideo"]
    cmd += ["-pix_fmt", "gray", "-s", f"{W}x{H}", "-r", "30", "-i", "pipe:0"]
    cmd += ["-c:v", "libx264", "-qp", "0", "-pix_fmt", "yuv420p", str(out)]
    assert feed(cmd, (f.tobytes() for f in frames)).ok
    return out


def _texture() -> npt.NDArray[np.uint8]:
    """Blurred noise: detail at every scale, so a misplaced pixel shows, but no aliasing."""
    import cv2

    noise = np.random.default_rng(7).uniform(0, 255, (H, W + STEP * FRAMES)).astype(np.float32)
    return np.clip(cv2.GaussianBlur(noise, (0, 0), 2.5) * 3 - 255, 0, 255).astype(np.uint8)


CASES = {
    "flow": "s.draw(clip, { frame: 4.5, flow: [fl, 0] });",
    "blend": "s.draw(clip, { frame: 4.5 });",
    "truth": "s.draw(truth, { frame: 18 });",
    "whole_flow": "s.draw(clip, { frame: 4, flow: [fl, 0] });",
    "whole": "s.draw(clip, { frame: 4 });",
    "outside_flow": "s.draw(clip, { frame: 8.5, flow: [fl, 0] });",  # flow covers 0..6
    "outside": "s.draw(clip, { frame: 8.5 });",
    "quarter_flow": "s.draw(clip, { frame: 3.25, flow: [fl, 0] });",
    "quarter_truth": "s.draw(truth, { frame: 13 });",  # 3.25 * 8 px = 26 px = truth 13
}


@pytest.fixture(scope="module")
def board(tmp_path_factory: pytest.TempPathFactory) -> dict[str, npt.NDArray[np.float64]]:
    folder = tmp_path_factory.mktemp("flow")
    tex = _texture()
    src = _write(folder / "pan.mp4", [tex[:, STEP * k : STEP * k + W] for k in range(FRAMES)])
    fine = STEP // 4
    _write(folder / "truth.mp4", [tex[:, fine * j : fine * j + W] for j in range(4 * FRAMES - 3)])
    made = flow.flow(src, 0, 6, [])
    assert made.frames == 6 and made.cuts == 0
    assert abs(made.max_motion_px - STEP / 2) < 1.0, made  # quadrant px = half the frame
    (folder / "pan.flow.mp4").write_bytes(Path(made.path).read_bytes())
    branches = "\n".join(f"    case {i}: {draw} break;" for i, draw in enumerate(CASES.values()))
    (folder / "edit.html").write_text(
        f"""<!doctype html><meta charset="utf-8">
<script src="/kinetix.js"></script>
<script>
  const k = Kinetix.edit({{ size: [{W}, {H}], fps: 30, frames: {len(CASES)} }});
  const clip = k.video('pan.mp4'), truth = k.video('truth.mp4'), fl = k.video('pan.flow.mp4');
  k.scene('cases', 0, {len(CASES)}, (s) => {{ switch (s.frame) {{
{branches}
  }} }});
</script>""",
        encoding="utf-8",
    )

    def render_all(live: Page) -> None:
        for i in range(len(CASES)):
            name = f"frames/flow-{folder.name}-{i}.png"
            live.evaluate(
                "j => window.__kinetix.savePng(j.frame, j.name)", {"frame": i, "name": name}
            )

    shots = cache.folder("frames")  # the page's sink only writes into an existing folder
    in_page(folder, render_all)
    return {
        name: next(iter(eyes.gray_frames(shots / f"flow-{folder.name}-{i}.png"))).astype(np.float64)
        for i, name in enumerate(CASES)
    }


def psnr(a: npt.NDArray[np.float64], b: npt.NDArray[np.float64]) -> float:
    inner = (slice(8, -8), slice(16, -16))  # the edges see texture that entered the frame
    return float(10 * np.log10(255**2 / max(((a[inner] - b[inner]) ** 2).mean(), 1e-9)))


@pytest.mark.slow
def test_flow_warps_the_in_between_where_the_truth_is(board: dict) -> None:
    warped, blended = psnr(board["flow"], board["truth"]), psnr(board["blend"], board["truth"])
    quarter = psnr(board["quarter_flow"], board["quarter_truth"])
    # Measured 60.8 / 67.5 dB (half / quarter) vs 23.5 for the blend.
    assert warped > 45 and quarter > 45, (warped, quarter)
    assert warped > blended + 20, (warped, blended)


@pytest.mark.slow
def test_a_pair_across_a_shot_cut_holds_no_motion(tmp_path: Path) -> None:
    import cv2

    tex = _texture()
    src = _write(tmp_path / "pan.mp4", [tex[:, STEP * k : STEP * k + W] for k in range(FRAMES)])
    made = flow.flow(src, 0, 6, [3])  # a cut at 3: pair (2, 3) joins two shots
    assert made.cuts == 1
    cap = cv2.VideoCapture(made.path)
    grays = [cap.read()[1][..., 1].astype(np.int16) for _ in range(made.frames)]
    still = [float(np.abs(g - flow.ZERO).mean()) for g in grays]
    assert still[2] < 1.5 < still[1], still  # limited-range YUV moves a flat code by ~1


@pytest.mark.slow
def test_flow_leaves_whole_frames_and_frames_outside_its_range_alone(board: dict) -> None:
    assert np.array_equal(board["whole_flow"], board["whole"])
    assert np.array_equal(board["outside_flow"], board["outside"])


@pytest.mark.slow
def test_a_cached_pass_from_before_cache_hit_was_stored_still_answers(clip: Path) -> None:
    """Caches on disk outlive the code: older metadata has no `cache_hit` field."""
    first = api.flow(str(clip), 0, 6)
    meta = Path(first.path).with_suffix(".json")
    saved = cache.read_json(meta)
    del saved["cache_hit"]
    cache.write_json(meta, saved)
    assert api.flow(str(clip), 0, 6) == replace(first, cache_hit=True)
