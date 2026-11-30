"""Ingest a folder of clips, contact sheets, frame specs, and the parallel-request cache race."""

import json
import threading
from dataclasses import asdict
from pathlib import Path

import pytest

from conftest import CLIP_FRAMES, SHOT_FRAMES
from kinetix import api, cache, inventory, sheet
from kinetix.capabilities import to_jsonable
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


def _folder_of(count: int) -> api.Ingest:
    """`count` clips shaped like a real anime folder: long names, many shots, cache paths."""
    sheets, analysis = cache.folder("sheets"), cache.folder("analysis")
    clips = [
        api.ClipSummary(
            f"ep{i:02d}_final-battle-under-the-crimson-moon_{i:03d}.mp4", "video", 61.437,
            24000, 1001, 1473, 1920, 1080, 38, list(range(0, 1473, 39)),
            [100 + 37 * k for k in range(12)], 128.906, 131, 0.418, 0.466,
            [12.512, 31.448, 47.214], str(sheets / f"{i:032x}.png"),
            str(analysis / f"{i:032x}.json"),
        )
        for i in range(count)
    ]  # fmt: skip
    return api.Ingest("C:/Users/someone/Videos/a long library folder/clips", clips, 0.141, [])


def test_the_ingest_reply_of_nine_clips_fits_the_budget_and_loses_nothing() -> None:
    """V11-08: the full summary of 9 clips is over the 4K reply budget (KX-COLD-20's client cut
    it and lost 2 clips); the reply is rows under it, and `details` holds every field."""
    full = _folder_of(9)
    assert len(json.dumps(asdict(full), separators=(",", ":"))) > 4000  # the old reply
    shown = to_jsonable(inventory.rows_of(full))
    assert isinstance(shown, dict)
    assert len(json.dumps(shown, separators=(",", ":"))) < 4000
    assert [row[0] for row in shown["rows"]] == [c.name for c in full.clips]
    assert shown["rows"][0][shown["columns"].index("sheet")] == f"{0:032x}.png"
    details = json.loads(Path(shown["details"]).read_text(encoding="utf-8"))
    assert details == json.loads(json.dumps(asdict(full)))


def test_the_ingest_reply_stays_bounded_for_any_folder_and_says_what_it_left_out() -> None:
    shown = to_jsonable(inventory.rows_of(_folder_of(300)))
    assert isinstance(shown, dict)
    assert len(json.dumps(shown, separators=(",", ":"))) < 4000
    assert any("of 300: every clip is in `details`" in note for note in shown["notes"])


@pytest.mark.skipif(not api.ears.available(), reason="needs: uv sync --extra audio")
def test_analyze_takes_an_audio_file_on_the_edit_grid(clip: Path, tmp_path: Path) -> None:
    """V11-08b: an audio-only file was refused ("has no video stream"). Known answer: the
    clip's 120 BPM click as an m4a is 4.5 s = 270 frames at 60 fps, a beat every 30."""
    ffmpeg = which("ffmpeg")
    assert ffmpeg is not None
    song = tmp_path / "click.m4a"
    assert run([ffmpeg, "-v", "error", "-i", str(clip), "-vn", "-c:a", "copy", str(song)]).ok
    seen = api.analyze(str(song))
    assert (seen.fps_num, seen.fps_den, seen.frames) == (60, 1, 270)
    assert seen.shots == [] and seen.impacts == [] and seen.proxy == ""
    # Octave errors (60 BPM) are the tracker's known ambiguity (test_m1); the pulse is not.
    assert seen.beat_period_frames in (30.0, 60.0), seen.beat_frames
    assert seen.beat_frames and all(min(f % 30, 30 - f % 30) <= 2 for f in seen.beat_frames)
    video = api.analyze(str(clip))  # the same sound under a picture: the same beats, in seconds
    in_s = [f / 60 for f in seen.beat_frames]
    assert len(in_s) == len(video.beat_frames)
    assert all(abs(a - f / 30) <= 1 / 30 for a, f in zip(in_s, video.beat_frames, strict=True))
    assert any("audio only" in note for note in seen.notes)
    assert api.analyze(str(song)).cache_hit


def test_no_sheet_is_wider_than_1000_px(clip: Path) -> None:
    """V11-08b: a 6-column sheet of 48 frames was 1940 px wide (~3.8K tokens to look at).
    Known answer: 4 columns of 246 px + 3 gaps = 996 px; any column count stays inside."""
    assert sheet.fit(4) == 246 and sheet.fit(1) == sheet.TILE_WIDTH and sheet.fit(8) == 120
    assert all(c * sheet.fit(c, 800) + (c - 1) * sheet.GAP <= sheet.MAX_WIDTH for c in range(1, 49))
    many = api.inspect_frames(str(clip), "0-134:3")  # 45 frames, default layout
    assert many.width == 996 and many.columns == 4, (many.width, many.columns)
    wide = api.inspect_frames(str(clip), "0-47", columns=12)
    assert wide.width <= sheet.MAX_WIDTH, wide.width
