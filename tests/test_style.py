"""Style (D1, "steal this look"): a reference's contrast, saturation and pacing come back as
the draft defaults that reproduce them. Known answers: references made from the footage
with a known S-curve and a known saturation."""

from pathlib import Path
from shutil import which

import numpy as np
import pytest

from kinetix import director, draft, style
from kinetix.proc import run_bytes


def test_a_known_contrast_comes_back_as_the_amount_that_made_it() -> None:
    rgb = np.random.default_rng(1).uniform(0, 1, (20000, 3))
    for amount in (0.4, -0.3, 0.0):
        made = style._contrast(rgb, amount)
        assert style.contrast_for(rgb, style.stats(made).spread) == pytest.approx(amount, abs=0.01)
    # Tones that barely respond to a contrast curve name no amount: mid-grey, pure extremes.
    assert style.contrast_for(np.full((100, 3), 0.5), 0.9) is None
    extremes = np.random.default_rng(2).choice([0.0, 1.0], (20000, 3))
    assert style.contrast_for(extremes, 0.5) is None
    assert style.contrast_for(rgb, 0.99) == style.CONTRAST_RANGE[1], "out of reach: the end"


def test_saturation_and_pace_are_ratios_inside_their_ranges() -> None:
    assert style.saturation_for(0.06, 0.03) == 0.5
    assert style.saturation_for(0.06, 0.5) == style.SATURATION_RANGE[1]
    assert style.saturation_for(0.0, 0.05) == 1.0, "gray footage: nothing to scale"
    assert style.pace_for(1.6, 0.8) == 2.0
    assert style.pace_for(1.0, 0.8) == 1.25, "quarter steps"
    assert style.pace_for(20.0, 0.8) == style.PACE_RANGE[1]
    assert style.pace_for(0.1, 0.8) == style.PACE_RANGE[0]


def _encode(frames: np.ndarray, out: Path) -> Path:
    """RGB float frames (n, h, w, 3) -> an H.264 file, as a reference would arrive."""
    ffmpeg = which("ffmpeg")
    if ffmpeg is None:
        pytest.skip("needs ffmpeg")
    _, h, w, _ = frames.shape
    cmd = [ffmpeg, "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}"]
    cmd += ["-r", "30", "-i", "-", "-c:v", "libx264", "-crf", "12", "-pix_fmt", "yuv420p"]
    run_bytes([*cmd, "-y", str(out)], stdin=(frames * 255 + 0.5).astype(np.uint8).tobytes())
    return out


@pytest.mark.slow
def test_a_reference_made_from_the_footage_is_measured_back(clip: Path, tmp_path: Path) -> None:
    # Footage with a wide, continuous tonal range (a warm-to-cool ramp that drifts), and
    # references graded from it exactly as the engine grades: one change each.
    x = np.linspace(0, 1, 320)[None, :, None]
    t = np.arange(60)[:, None, None, None] / 60
    ramp = np.clip(x[None] * 0.9 + 0.05 + 0.05 * np.sin(6 * t), 0, 1)
    frames = np.broadcast_to(ramp, (60, 180, 320, 1)) * np.array([1.0, 0.8, 0.6])
    frames = np.clip(frames + np.array([0.0, 0.05, 0.15]) * (1 - x[None]), 0, 1)
    footage = _encode(frames, tmp_path / "footage.mp4")
    contrasty = _encode(style._contrast(frames, 0.4), tmp_path / "contrast.mp4")
    luma = (frames @ style.LUMA)[..., None]
    muted = _encode(luma + (frames - luma) * 0.5, tmp_path / "muted.mp4")
    music = director.Music("m.m4a", 20.0, tuple(i * 0.5 for i in range(40)), ())
    styled = draft._draft_style(contrasty, [footage], music, 20.0)
    assert styled.look["contrast"] == pytest.approx(0.4, abs=0.05), styled
    assert styled.look["halation"] == styled.look["vignette"] == 0.0
    assert "pacing kept" in styled.note, "one shot says nothing about pacing"
    assert draft._draft_style(muted, [footage], music, 20.0).look["sat"] == pytest.approx(
        0.5, abs=0.06
    )
    # The test clip's three shots (1.5, 1.0, 2.0 s): a 1.5 s median against a default draft
    # whose 20 s without drops are all build shots of 4-8 beats (2-4 s): cut twice as fast.
    # Its bars barely respond to contrast, so contrast is kept and said so.
    paced = draft._draft_style(clip, [clip], music, 20.0)
    assert paced.pace == style.pace_for(1.5, director.median_shot_s(music, 20.0)) == 0.5
    assert "shots x0.5" in paced.note and "contrast kept" in paced.note, paced.note
    assert "contrast" not in paced.look
    cut = [t for t, _ in director.cut_times(music, 20.0, paced.pace)]
    default = [t for t, _ in director.cut_times(music, 20.0)]
    assert np.median(np.diff(cut)) == pytest.approx(np.median(np.diff(default)) / 2, abs=0.25)
