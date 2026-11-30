"""Depth: windowing/alignment against fake models with known answers, and the real pass."""

import importlib.util
import json
from pathlib import Path

import pytest

from kinetix import api, depth
from kinetix.proc import run, which

torch = pytest.importorskip("torch")


def test_shot_spans_split_only_at_cuts_inside_the_range() -> None:
    assert depth.shot_spans(30, 90, [45, 75]) == [(30, 45), (45, 75), (75, 90)]
    assert depth.shot_spans(50, 70, [45, 75]) == [(50, 70)]
    assert depth.shot_spans(45, 75, [45, 75]) == [(45, 75)]


@pytest.mark.parametrize(
    ("width", "height", "expected"),
    [(1080, 720, (784, 518)), (720, 1080, (518, 784)), (1280, 720, (924, 518))],
)
def test_model_size_is_patch_aligned(width: int, height: int, expected: tuple[int, int]) -> None:
    assert depth.model_size(width, height) == expected
    assert all(side % 14 == 0 for side in expected)


def _frames(count: int) -> list["torch.Tensor"]:
    # Each frame is a distinct ramp, so a least-squares scale/shift fit is well conditioned.
    ramp = torch.linspace(0.2, 1.0, 14 * 14).view(14, 14)
    return [torch.stack([ramp * (1 + 0.05 * i)] * 3) for i in range(count)]


class _Rescaling(torch.nn.Module):
    """Depth = the frame's first channel, times a different factor on every call (window):
    exactly the arbitrary per-window scale the alignment has to remove."""

    def __init__(self, factors: tuple[float, ...]) -> None:
        super().__init__()
        self.factors = factors
        self.calls = 0

    def forward(self, window: "torch.Tensor") -> "torch.Tensor":
        factor = self.factors[self.calls % len(self.factors)]
        self.calls += 1
        return window[:, :, 0] * factor


@pytest.mark.parametrize("count", [1, 5, 31, 32, 33, 54, 55, 60, 100])
def test_streamed_windows_keep_order_and_length(count: int) -> None:
    frames = _frames(count)
    out = list(depth._shot_depth(_Rescaling((1.0,)), iter(frames), count))
    assert len(out) == count
    for i, (got, frame) in enumerate(zip(out, frames, strict=True)):
        assert torch.allclose(got, frame[0], atol=1e-5), f"frame {i} out of place"


def test_alignment_removes_per_window_scale() -> None:
    frames = _frames(100)
    out = list(depth._shot_depth(_Rescaling((2.0, 0.5, 3.0, 1.5)), iter(frames), 100))
    # Every window is mapped onto the first window's scale (2.0), seams included.
    for i, (got, frame) in enumerate(zip(out, frames, strict=True)):
        assert torch.allclose(got, frame[0] * 2.0, rtol=1e-4), f"frame {i} not aligned"


def test_steady_range_maps_to_unit_interval() -> None:
    ramp = torch.linspace(0, 10, 100 * 100).view(100, 100)
    out = list(depth._steady(iter([ramp * 1.0] * 40)))
    assert len(out) == 40
    assert all(float(o.min()) == 0.0 and float(o.max()) == 1.0 for o in out)


def _gpu_ready() -> bool:
    return importlib.util.find_spec("torch") is not None and bool(torch.cuda.is_available())


@pytest.mark.slow
@pytest.mark.skipif(not _gpu_ready(), reason="needs the roto tier and a CUDA GPU")
def test_depth_pass_writes_a_cached_frame_exact_video(clip: Path, tmp_path: Path) -> None:
    result = api.depth_pass(str(clip), start=30, end=90, out=str(tmp_path / "d.mp4"))
    assert (result.frames, result.shots) == (60, 3), "the clip's cuts at 45 and 75 split it"
    assert result.peak_vram_mb < 6000
    ffprobe = which("ffprobe")
    assert ffprobe
    probe = run(
        [
            *(ffprobe, "-v", "error", "-count_frames", "-select_streams", "v:0"),
            *("-show_entries", "stream=nb_read_frames,width,height", "-of", "json", result.path),
        ],
        timeout=60.0,
    )
    stream = json.loads(probe.stdout)["streams"][0]
    assert int(stream["nb_read_frames"]) == 60
    assert (stream["width"], stream["height"]) == (result.width, result.height)
    again = api.depth_pass(str(clip), start=30, end=90)
    assert again.cache_hit and again.levels == result.levels and len(result.levels) == 8
    assert all(0 <= lv.far <= lv.mid <= lv.near <= 1 for lv in result.levels)


def test_levels_read_back_far_near_and_the_subject(tmp_path: Path) -> None:
    """V11-08b: KX-COLD-20's agent had no depth values and guessed focus 0.18, then 0.82.
    Known answer: a depth video whose left 30 % is 0.2 (far), right 30 % 0.8 (near) and
    middle 0.5 (the subject) reads back as exactly that, at the requested clip frames."""
    import numpy as np

    from kinetix.proc import feed
    from kinetix.proxy import Proxy, gray_video_command

    w, h, frames = 320, 180, 40
    plate = np.full((h, w), 0.5)
    plate[:, : round(w * 0.3)], plate[:, round(w * 0.7) :] = 0.2, 0.8
    gray = (plate * 255).round().astype(np.uint8).tobytes()
    fake = Proxy(path="", index="", thumb="", audio="", codec="", width=w, height=h,
                 fps_num=30, fps_den=1, frames=frames, encoder="", decode="", seconds=0.0,
                 speed_x=0.0, note="", cache_hit=False)  # fmt: skip
    out = tmp_path / "depth.mp4"
    assert feed(gray_video_command(fake, out), iter([gray] * frames)).ok
    found = depth.levels(out, 100, frames, (w, h))
    assert [lv.frame for lv in found] == [100, 106, 111, 117, 122, 128, 133, 139]
    for lv in found:
        assert abs(lv.far - 0.2) <= 0.02 and abs(lv.near - 0.8) <= 0.02, lv
        assert abs(lv.center - 0.5) <= 0.02 and abs(lv.mid - 0.5) <= 0.02, lv
