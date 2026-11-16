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
    assert api.depth_pass(str(clip), start=30, end=90).cache_hit
