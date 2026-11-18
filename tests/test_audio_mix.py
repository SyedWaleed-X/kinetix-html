"""Audio tracks: an in-point, a length and a gain curve land in the exported mix where the
edit says. Known answer: a tone file silent for its first second, placed at 0.5 s from 1.0 s
into it, for 1.5 s, at full gain until 1.0 s and fading linearly to 0 at 2.0 s."""

from pathlib import Path
from shutil import which

import numpy as np
import pytest

from kinetix import api, export
from kinetix.proc import run, run_bytes

RATE = 30
TONE_RMS = 0.5 / np.sqrt(2)  # a 0.5 amplitude sine


def test_gain_filter_is_a_constant_or_a_linear_curve_on_edit_seconds() -> None:
    assert export.gain_filter(0.4, 30.0) == "volume=0.4"
    curve = export.gain_filter([[30, 1.0], [60, 0.0]], 30.0)
    assert curve.startswith("volume='if(lt(t,1.000000),1.0,") and curve.endswith(":eval=frame")


@pytest.mark.slow
def test_in_point_length_and_fade_are_where_the_edit_puts_them(tmp_path: Path) -> None:
    ffmpeg = which("ffmpeg")
    if ffmpeg is None:
        pytest.skip("needs ffmpeg")
    tone = "aevalsrc=if(gte(t\\,1)\\,0.5*sin(2*PI*1000*t)\\,0):s=48000:d=3"
    made = run([ffmpeg, "-v", "error", "-y", "-f", "lavfi", "-i", tone, str(tmp_path / "tone.wav")])
    assert made.ok, made.error_line
    (tmp_path / "edit.html").write_text(
        """<!doctype html><meta charset="utf-8">
<script src="/kinetix.js"></script>
<script>
  const k = Kinetix.edit({ size: [320, 180], fps: 30, frames: 90 });
  k.audio('tone.wav', { at: 15, from: 1.0, length: 45, gain: [[30, 1], [60, 0]] });
  k.scene('black', 0, 90, (s) => s.clear(0, 0, 0));
</script>""",
        encoding="utf-8",
    )
    result = api.export(str(tmp_path))
    assert result.audio_tracks == 1
    raw = run_bytes(
        [ffmpeg, "-v", "error", "-i", result.path, "-ac", "1", "-ar", "48000", "-f", "f32le", "-"],
        timeout=60.0,
    )
    samples = np.frombuffer(raw, np.float32)
    window = 2400  # 50 ms
    rms = np.sqrt((samples[: samples.size // window * window].reshape(-1, window) ** 2).mean(1))
    t = (np.arange(rms.size) + 0.5) * window / 48000
    # 0.5..1.0 s full tone (the file's silent first second was skipped by `from`), then a
    # linear fade to silence at 2.0 s, then nothing (`length` ended it at 2.0 s anyway).
    expected = np.where(t < 0.5, 0.0, np.where(t < 1.0, 1.0, np.clip(2.0 - t, 0, 1))) * TONE_RMS
    steady = np.abs(t - np.round(t * 2) / 2) > 0.06  # skip windows straddling a boundary
    error = np.abs(rms - expected)[steady]
    assert error.max() < 0.03, list(zip(t[steady].round(2), rms[steady].round(3), strict=True))
