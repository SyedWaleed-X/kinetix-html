"""Ingest a folder of clips, contact sheets, frame specs, and the parallel-request cache race."""

import json
import threading
from pathlib import Path

import pytest

from conftest import CLIP_FRAMES, SHOT_FRAMES
from kinetix import api, cache, sheet
from kinetix.errors import KinetixError
from kinetix.eyes import Shot
from kinetix.proc import run, which


@pytest.mark.parametrize(
    ("spec", "expected"),
    [("3", [3]), ("1,4", [1, 4]), ("10-14", [10, 11, 12, 13, 14]), ("0-20:10,5", [0, 10, 20, 5])],
)
def test_parse_frames(spec: str, expected: list[int]) -> None:
    assert sheet.parse_frames(spec, 100) == expected


@pytest.mark.parametrize("spec", ["", "a", "5-2", "0-10:0", "100", "0-99"])
def test_parse_frames_rejects_with_a_fix(spec: str) -> None:
    with pytest.raises(KinetixError) as excinfo:
        sheet.parse_frames(spec, 100)
    assert excinfo.value.fix


def test_overview_frames_thin_many_shots_and_top_up_few() -> None:
    many = [Shot(i * 10, i * 10 + 10, 0, 0, 0, 0) for i in range(100)]
    picks = sheet.overview_frames(many, 1000, tiles=24)
    assert len(picks) == 24 and picks == sorted(set(picks))
    one = [Shot(0, 300, 0, 0, 0, 0)]
    picks = sheet.overview_frames(one, 300, tiles=24)
    assert len(picks) == 12 and picks[0] == 0 and picks[-1] == 299 and 149 in picks


def test_parallel_hashing_does_not_race(tmp_path: Path) -> None:
    files = []
    for i in range(12):
        file = tmp_path / f"f{i}.bin"
        file.write_bytes(bytes([i]) * 4096)
        files.append(file)
    failures: list[BaseException] = []

    def work(file: Path) -> None:
        try:
            cache.file_sha256(file)
        except OSError as exc:  # the bug this guards against was a PermissionError
            failures.append(exc)

    threads = [threading.Thread(target=work, args=(file,)) for file in files]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert not failures
    memo = json.loads((cache.entry("index", "sha256", ".json")).read_text(encoding="utf-8"))
    assert all(any(str(f.resolve()) in key for key in memo) for f in files)


@pytest.fixture(scope="module")
def footage(clip: Path, tmp_path_factory: pytest.TempPathFactory) -> Path:
    folder = tmp_path_factory.mktemp("footage")
    (folder / "a.mp4").write_bytes(clip.read_bytes())
    ffmpeg = which("ffmpeg")
    assert ffmpeg
    result = run(
        [
            ffmpeg,
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(clip),
            "-vn",
            "-c:a",
            "copy",
            str(folder / "music.m4a"),
        ]
    )
    assert result.ok, result.stderr
    (folder / "broken.mp4").write_bytes(b"not a video")
    (folder / ".hidden").mkdir()
    (folder / ".hidden" / "skip.mp4").write_bytes(clip.read_bytes())
    return folder


def test_ingest_summarises_every_clip(footage: Path) -> None:
    result = api.ingest(str(footage))
    by_name = {c.name: c for c in result.clips}
    assert set(by_name) == {"a.mp4", "music.m4a"}, "hidden folders skipped, broken file reported"
    assert any("broken.mp4" in note for note in result.notes)
    video, audio = by_name["a.mp4"], by_name["music.m4a"]
    assert video.kind == "video" and video.frames == CLIP_FRAMES
    assert video.shot_starts == [0, SHOT_FRAMES[0], SHOT_FRAMES[0] + SHOT_FRAMES[1]]
    assert Path(video.sheet).stat().st_size > 1000
    assert audio.kind == "audio" and audio.sheet == "" and audio.duration_s > 4


@pytest.mark.skipif(not api.ears.available(), reason="needs: uv sync --extra audio")
def test_beats_agree_in_seconds_between_a_video_and_its_audio(footage: Path) -> None:
    clips = {c.name: c for c in api.ingest(str(footage)).clips}
    video, audio = clips["a.mp4"], clips["music.m4a"]
    assert video.beat_count and video.beat_count == audio.beat_count
    assert video.first_beat_s is not None and audio.first_beat_s is not None
    assert abs(video.first_beat_s - audio.first_beat_s) < 0.05
    assert video.beat_period_s and audio.beat_period_s
    assert abs(video.beat_period_s - audio.beat_period_s) < 0.01
    assert len(video.drops_s) == len(audio.drops_s)


def test_ingest_rejects_an_empty_folder(tmp_path: Path) -> None:
    with pytest.raises(KinetixError, match="no media"):
        api.ingest(str(tmp_path))


def test_inspect_frames_builds_one_labelled_grid(clip: Path) -> None:
    result = api.inspect_frames(str(clip), "0-120:20", columns=4)
    assert result.frames == [0, 20, 40, 60, 80, 100, 120]
    assert Path(result.path).suffix == ".png" and Path(result.path).stat().st_size > 1000
    again = api.inspect_frames(str(clip), "0-120:20", columns=4)
    assert again.path == result.path, "sheets are cached by content"


def test_analyze_window_and_cap_keep_responses_bounded(clip: Path) -> None:
    whole = api.analyze(str(clip))
    window = api.analyze(str(clip), start=45, end=75)
    assert (window.start, window.end) == (45, 75)
    assert [shot.start for shot in window.shots] == [45]
    assert all(45 <= f < 75 for f in window.beat_frames)
    assert window.beat_frames == [f for f in whole.beat_frames if 45 <= f < 75]
    assert (window.shot_count, window.beat_count) == (whole.shot_count, whole.beat_count)
    assert not whole.truncated
