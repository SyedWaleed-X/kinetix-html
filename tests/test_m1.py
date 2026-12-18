"""M1: probe, all-intra proxy, eyes, ears, cache behaviour, CLI/registry parity."""

import importlib.util
import json
from fractions import Fraction
from pathlib import Path

import numpy as np
import pytest
from typer.testing import CliRunner

from conftest import BPM, CLIP_FRAMES, FPS, SHOT_FRAMES
from kinetix import api, cache, ears, eyes, media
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


@pytest.mark.parametrize("software", [False, True], ids=["detected-encoder", "cpu-fallback"])
def test_proxy_keyframes_are_where_the_index_says_and_it_is_cached(
    clip: Path, software: bool
) -> None:
    from kinetix import hardware, media
    from kinetix.proxy import build_proxy, read_index

    cpu = next(spec for spec in hardware.CANDIDATES if spec.name == "libx264")
    first = build_proxy(media.probe(clip), height=178, encoder=cpu if software else None)
    assert not first.cache_hit and first.frames == CLIP_FRAMES and first.height == 178
    ffprobe = which("ffprobe")
    assert ffprobe
    shown = ["-show_entries", "packet=flags", "-of", "csv=p=0"]
    packets = run([ffprobe, "-v", "error", "-select_streams", "v:0", *shown, first.path])
    flags = [line for line in packets.stdout.split() if line]
    assert len(flags) == CLIP_FRAMES
    keys = [i for i, flag in enumerate(flags) if flag.startswith("K")]
    index = read_index(first)
    # The index's keyframes are the stream's, never more than PROXY_GOP frames apart (x264
    # restarts its GOP at a scene cut, so positions shift; the bound on a seek holds).
    gaps = [b - a for a, b in zip([*keys], [*keys[1:], CLIP_FRAMES], strict=True)]
    assert index.keys == keys and keys[0] == 0 and max(gaps) <= hardware.PROXY_GOP, keys
    assert len(index.offsets) == CLIP_FRAMES
    again = build_proxy(media.probe(clip), height=178, encoder=cpu if software else None)
    assert again.cache_hit and again.path == first.path


@pytest.mark.parametrize("software", [False, True], ids=["detected-encoder", "cpu-fallback"])
def test_proxy_thumb_matches_the_proxy_and_finds_the_cuts(clip: Path, software: bool) -> None:
    from kinetix import hardware, media
    from kinetix.proxy import THUMB, build_proxy

    cpu = next(spec for spec in hardware.CANDIDATES if spec.name == "libx264")
    built = build_proxy(media.probe(clip), height=180, encoder=cpu if software else None)
    assert built.decode == "software" or not software
    thumbs = list(eyes.gray_frames(Path(built.thumb)))
    assert len(thumbs) == built.frames == CLIP_FRAMES
    assert thumbs[0].shape == (THUMB[1], THUMB[0])
    seen = eyes.observe(Path(built.thumb), Fraction(FPS))
    assert seen.cuts == CUTS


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


def test_one_inspected_frame_is_frame_exact_across_a_cut(clip: Path) -> None:
    before = api.inspect_frames(str(clip), str(CUTS[0] - 1))
    after = api.inspect_frames(str(clip), str(CUTS[0]))
    truth = [frame.astype(np.float64).mean() for frame in eyes.gray_frames(clip)]

    def brightness(png: str) -> float:
        return float(next(iter(eyes.gray_frames(Path(png)))).astype(np.float64).mean())

    assert abs(brightness(before.path) - truth[CUTS[0] - 1]) < 1.0
    assert abs(brightness(after.path) - truth[CUTS[0]]) < 1.0
    assert abs(truth[CUTS[0]] - truth[CUTS[0] - 1]) > 5.0, "fixture shots must differ"


def test_an_inspected_frame_out_of_range_fails(clip: Path) -> None:
    with pytest.raises(KinetixError):
        api.inspect_frames(str(clip), str(CLIP_FRAMES))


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
    named = {c.name: c for c in CAPABILITIES}
    for capability, extra, kwargs in (
        (named["probe"], [], {}),
        (named["analyze"], ["--height", "180"], {"height": 180}),
    ):
        outcome = runner.invoke(app, [capability.cli_name, str(clip), *extra, "--json"])
        assert outcome.exit_code == 0, outcome.output
        from_cli = json.loads(outcome.stdout)
        from_api = call(capability, src=str(clip), **kwargs)
        for timing in ("cache_hit", "seconds"):  # the first call may build, the second not
            from_cli.pop(timing, None), from_api.pop(timing, None)
        assert from_cli == from_api


def test_cli_error_is_json_with_fix() -> None:
    outcome = CliRunner().invoke(app, ["probe", "nope.mp4", "--json"])
    assert outcome.exit_code == 1
    assert json.loads(outcome.stdout)["fix"]


def test_seeking_a_constant_rate_video_returns_the_exact_frame(clip: Path) -> None:
    from kinetix import media, sheet
    from kinetix.proxy import build_proxy

    info = media.probe(clip)
    assert info.video is not None
    built = build_proxy(info, height=180)
    probes = [0, 1, 44, 45, 46, 74, 75, 76, CLIP_FRAMES - 1]
    neighbours = sorted({j for k in probes for j in (k - 1, k, k + 1) if 0 <= j < CLIP_FRAMES})
    truth = dict(
        zip(neighbours, sheet.proxy_tiles(built, neighbours).astype(np.int16), strict=True)
    )
    size = (info.video.width, info.video.height)
    seeked = sheet.seek_tiles(clip, info.video.fps, size, probes).astype(np.int16)
    for k, tile in zip(probes, seeked, strict=True):
        candidates = [j for j in (k - 1, k, k + 1) if j in truth]
        error = {j: float(np.abs(truth[j] - tile).mean()) for j in candidates}
        # Not argmin: shots 2 and 3 are still test cards, so neighbours differ only by
        # compression noise (< 1 level of 255). Across a cut or in motion they differ by far
        # more, so an off-by-one there still fails.
        assert error[k] <= min(error.values()) + 0.5, f"seeking frame {k} looks like {error}"


def test_inspect_frames_on_an_unproxied_video_does_not_build_a_proxy(
    clip: Path, tmp_path: Path
) -> None:
    import shutil

    from kinetix import media, proxy

    copy = tmp_path / "fresh.mp4"
    shutil.copyfile(clip, copy)
    with copy.open("ab") as handle:  # new bytes => new content hash => nothing cached
        handle.write(b"\0" * 16)
    looked = api.inspect_frames(str(copy), "0,45,75")
    assert looked.frames == [0, 45, 75] and Path(looked.path).is_file()
    assert proxy.cached_proxy(media.probe(copy)) is None


def _grid(bpm: float, seconds: float, sub: int = 1, offset: float = 0.0) -> np.ndarray:
    return np.arange(offset, seconds, 60.0 / bpm / sub)


def test_grid_tempo_fixes_a_three_two_error_and_keeps_the_counted_octave() -> None:
    """ADR-086: the tracker said 112 for a 168 BPM DnB track; the grid fit says 168. Hats on
    the 8ths do not double a 99 BPM count; onsets with no grid leave the tracker's tempo."""
    beats = _grid(168.0, 40.0)
    kicks = beats[::4]  # 4-on-the-floor accents on top
    times = np.sort(np.concatenate([beats, kicks + 1e-4]))
    weights = np.where(np.isin(times, kicks + 1e-4), 2.0, 1.0)
    bpm, scores = ears.grid_tempo(times, weights, 112.0)
    assert abs(bpm - 168.0) < 0.5, scores
    hats = _grid(99.0, 40.0, sub=2)
    strong = np.isclose((hats / (60 / 99.0)) % 1, 0) | np.isclose((hats / (60 / 99.0)) % 1, 1)
    bpm, scores = ears.grid_tempo(hats, np.where(strong, 1.0, 0.3), 99.0)  # quiet hats
    assert abs(bpm - 99.0) < 0.5, scores
    rng = np.random.default_rng(7)
    speech = np.sort(rng.uniform(0, 40, 160))
    bpm, _ = ears.grid_tempo(speech, np.ones_like(speech), 121.0)
    assert bpm == 121.0, "no grid fits better by SWITCH_MARGIN: the tracker's tempo stays"


def test_an_untagged_transfer_is_a_name_webcodecs_accepts() -> None:
    # A JPEG still (bt470bg matrix, no transfer tag) once handed VideoDecoder the transfer
    # "bt470bg": not a transfer, so configure() threw and photos could not be footage.
    valid = {"bt709", "smpte170m", "iec61966-2-1", "linear", "pq", "hlg"}
    for space in ("bt470bg", "bt709", "smpte170m", "bt2020nc", "gbr", ""):
        _, _, transfer, _ = media._color({"color_space": space}, 1080)
        assert transfer in valid, (space, transfer)
    assert media._color({"color_space": "bt470bg"}, 576)[2] == "smpte170m"
