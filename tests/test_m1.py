"""M1: probe, all-intra proxy, eyes, ears, cache behaviour, CLI/registry parity."""

import importlib.util
import json
from fractions import Fraction
from pathlib import Path

import numpy as np
import pytest
from typer.testing import CliRunner

from conftest import BPM, CLIP_FRAMES, FPS, SHOT_FRAMES
from kinetix import api, cache, ears, eyes
from kinetix.capabilities import CAPABILITIES, call
from kinetix.cli import app
from kinetix.errors import KinetixError
from kinetix.peaks import spaced_top
from kinetix.proc import run, which

HAS_AUDIO_TIER = importlib.util.find_spec("librosa") is not None
CUTS = [SHOT_FRAMES[0], SHOT_FRAMES[0] + SHOT_FRAMES[1]]


def test_probe_reports_exact_rational_rate(clip: Path) -> None:
    info = api.probe(str(clip))
    assert info.video is not None and info.audio is not None
    assert (info.video.width, info.video.height) == (640, 360)
    assert info.video.fps == Fraction(FPS, 1) and not info.video.vfr
    assert info.video.frames == CLIP_FRAMES
    assert len(info.sha256) == 64


def test_probe_missing_file_has_a_fix() -> None:
    with pytest.raises(KinetixError) as excinfo:
        api.probe("definitely-not-here.mp4")
    assert excinfo.value.fix


def test_proxy_is_all_intra_cfr_and_cached(clip: Path) -> None:
    first = api.preview_proxy(str(clip), height=180)
    assert not first.cache_hit and first.frames == CLIP_FRAMES and first.height == 180
    ffprobe = which("ffprobe")
    assert ffprobe
    shown = ["-show_entries", "packet=flags", "-of", "csv=p=0"]
    packets = run([ffprobe, "-v", "error", "-select_streams", "v:0", *shown, first.path])
    flags = [line for line in packets.stdout.split() if line]
    assert len(flags) == CLIP_FRAMES
    assert all(flag.startswith("K") for flag in flags), "every packet must be a keyframe"
    again = api.preview_proxy(str(clip), height=180)
    assert again.cache_hit and again.path == first.path


def test_eyes_find_the_real_cuts(clip: Path) -> None:
    result = api.analyze(str(clip), height=180)
    assert result.frames == CLIP_FRAMES
    assert [shot.start for shot in result.shots] == [0, *CUTS]
    assert [shot.end for shot in result.shots] == [*CUTS, CLIP_FRAMES]
    assert not set(result.impacts) & set(CUTS), "a cut is not an impact"


def test_analysis_second_run_is_a_cache_hit(clip: Path) -> None:
    api.analyze(str(clip), height=180)
    again = api.analyze(str(clip), height=180)
    assert again.cache_hit and again.seconds < 1.0
    full = json.loads(Path(again.path).read_text(encoding="utf-8"))
    assert len(full["motion"]) == CLIP_FRAMES


@pytest.mark.skipif(not HAS_AUDIO_TIER, reason="needs: uv sync --extra audio")
def test_ears_lock_onto_the_click_track(clip: Path) -> None:
    result = api.analyze(str(clip), height=180)
    assert result.tempo_bpm is not None
    # Octave errors (60/240) are a known beat-tracker ambiguity; the pulse must still match.
    assert min(abs(result.tempo_bpm - BPM * k) for k in (0.5, 1, 2)) < 4
    period = FPS * 60 / BPM
    offsets = [(frame % period) for frame in result.beat_frames]
    assert result.beat_frames and all(min(o, period - o) <= 2 for o in offsets)


def test_frame_energy_handles_fractional_samples_per_frame() -> None:
    fps = Fraction(24000, 1001)
    samples = np.ones(ears.SAMPLE_RATE * 2, dtype=np.float32)
    energy = ears.frame_energy(samples, fps, frames=47)
    assert energy.shape == (47,) and np.allclose(energy, 1.0)


def test_find_cuts_ignores_animation_on_threes() -> None:
    # Held frames then a new drawing every 3rd frame: big periodic diffs, zero real cuts.
    motion = np.tile([0.0, 0.0, 0.12], 30).astype(np.float64)
    assert eyes.find_cuts(motion) == []
    motion[45] = 0.6
    assert eyes.find_cuts(motion) == [45]


def test_spaced_top_keeps_strongest_and_enforces_spacing() -> None:
    scores = {10: 1.0, 11: 0.9, 12: 0.8, 40: 0.5, 41: 0.7}
    assert spaced_top(scores, scores.__getitem__, spacing=5, limit=8) == [10, 41]


def test_inspect_frame_is_frame_exact_across_a_cut(clip: Path) -> None:
    before = api.inspect_frame(str(clip), CUTS[0] - 1, height=180)
    after = api.inspect_frame(str(clip), CUTS[0], height=180)
    proxy = Path(api.preview_proxy(str(clip), height=180).path)
    truth = [frame.astype(np.float64).mean() for frame in eyes.gray_frames(proxy)]

    def brightness(png: str) -> float:
        return float(next(iter(eyes.gray_frames(Path(png)))).astype(np.float64).mean())

    assert abs(brightness(before.path) - truth[CUTS[0] - 1]) < 1.0
    assert abs(brightness(after.path) - truth[CUTS[0]]) < 1.0
    assert abs(truth[CUTS[0]] - truth[CUTS[0] - 1]) > 5.0, "fixture shots must differ"


def test_inspect_frame_out_of_range(clip: Path) -> None:
    with pytest.raises(KinetixError):
        api.inspect_frame(str(clip), CLIP_FRAMES, height=180)


def test_cache_key_is_order_and_value_sensitive(tmp_path: Path) -> None:
    assert cache.key_of("a", 1) == cache.key_of("a", 1)
    assert cache.key_of("a", 1) != cache.key_of("a", 2)
    target = tmp_path / "x" / "out.bin"
    with pytest.raises(RuntimeError), cache.atomic_output(target) as tmp:
        tmp.write_bytes(b"partial")
        raise RuntimeError("encode died")
    assert not target.exists() and not list(target.parent.iterdir())


def test_cli_json_equals_registry_call(clip: Path) -> None:
    runner = CliRunner()
    for capability, extra, kwargs in (
        (CAPABILITIES[0], [], {}),
        (CAPABILITIES[1], ["--height", "180"], {"height": 180}),
    ):
        outcome = runner.invoke(app, [capability.cli_name, str(clip), *extra, "--json"])
        assert outcome.exit_code == 0, outcome.output
        from_cli = json.loads(outcome.stdout)
        from_api = call(capability, src=str(clip), **kwargs)
        from_cli.pop("cache_hit", None), from_api.pop("cache_hit", None)
        assert from_cli == from_api


def test_cli_error_is_json_with_fix() -> None:
    outcome = CliRunner().invoke(app, ["probe", "nope.mp4", "--json"])
    assert outcome.exit_code == 1
    assert json.loads(outcome.stdout)["fix"]
