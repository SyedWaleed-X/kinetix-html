"""`ingest` as the agent sees it: one row per clip, the full summary in a file (V11-08).

The full per-clip summary (`api.ingest`, which `draft` and the Studio read) cost ~600 chars a
clip, half of it two absolute cache paths: a 10-clip folder replied 6.1K, over the 4K reply
budget, and an agent's client cut it, losing clips (KX-COLD-20). Rows name their columns once,
sheets are file names in one folder, and the rows stop at a char budget, so the reply stays
bounded however many clips the folder holds (law 8). Everything else is in `details`.
"""

from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass
from fractions import Fraction
from pathlib import Path
from typing import Any

import numpy as np

from kinetix import cache, ears, media, sheet
from kinetix import proxy as proxies
from kinetix.analysis import ANALYZER_VERSION, analyze
from kinetix.errors import KinetixError
from kinetix.timeline import Json

VIDEO_SUFFIXES = frozenset({".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v"})


AUDIO_SUFFIXES = frozenset({".mp3", ".wav", ".m4a", ".flac", ".ogg", ".aac", ".opus"})


AUDIO_GRID = Fraction(100)  # audio-only analysis runs on a 10 ms grid, reported in seconds


@dataclass(frozen=True, slots=True)
class ClipSummary:
    name: str  # relative to the ingested folder: use it as k.video()/k.audio() src from there
    kind: str  # "video" | "audio"
    duration_s: float
    fps_num: int  # 0 for audio-only files
    fps_den: int
    frames: int
    width: int
    height: int
    shot_count: int
    shot_starts: list[int]  # clip frames where each shot begins (first 400)
    impacts: list[int]  # clip frames of the strongest visual hits
    tempo_bpm: float | None
    beat_count: int  # exact beat frames: `analyze` with a start/end window
    first_beat_s: float | None  # seconds: comparable across clips with different frame rates
    beat_period_s: float | None  # median beat spacing
    drops_s: list[float]  # seconds where the energy jumps
    sheet: str  # contact sheet PNG of the clip ("" for audio)
    analysis: str  # full analysis JSON (per-frame motion, energy, words, ...)


@dataclass(frozen=True, slots=True)
class Ingest:
    folder: str
    clips: list[ClipSummary]
    seconds: float
    notes: list[str]


def audio_summary(source: Path, name: str, notes: list[str]) -> ClipSummary:
    """`ingest` of one audio file (not a capability: the Studio reads a music bed's
    beats with it). Cached; appends a note when the audio tier is missing."""
    info = media.probe(source)
    full: dict[str, Any] | None = None
    key = cache.key_of("audio-analysis", ANALYZER_VERSION, "sections", info.sha256)
    out = cache.entry("analysis", key, ".json")
    if out.is_file():
        full = json.loads(out.read_text(encoding="utf-8"))
    elif ears.available():
        steps = max(1, round(info.duration_s * AUDIO_GRID))
        heard = ears.listen(source, AUDIO_GRID, steps)
        full = {
            "source": asdict(info),
            "grid_hz": int(AUDIO_GRID),
            "tempo_bpm": heard.tempo_bpm,
            "beats_s": [b / AUDIO_GRID.numerator for b in heard.beat_frames],
            "downbeats_s": (downs := [b / AUDIO_GRID.numerator for b in heard.downbeat_frames]),
            "beat_source": heard.beat_source,
            "sections": [asdict(x) for x in ears.sections(downs, heard.energy, float(AUDIO_GRID))],
            "onsets_s": [b / AUDIO_GRID.numerator for b in heard.onset_frames],
            "drops_s": [b / AUDIO_GRID.numerator for b in heard.drop_frames],
            "energy": heard.energy,
        }
        with cache.atomic_output(out) as tmp:
            tmp.write_text(json.dumps(full, separators=(",", ":")), encoding="utf-8")
    else:
        notes.append(f"{name}: audio tier not installed, beats skipped (fix: {ears.AUDIO_FIX})")
    beats: list[float] = full["beats_s"] if full else []
    return ClipSummary(
        name=name,
        kind="audio",
        duration_s=round(info.duration_s, 3),
        fps_num=0,
        fps_den=1,
        frames=0,
        width=0,
        height=0,
        shot_count=0,
        shot_starts=[],
        impacts=[],
        tempo_bpm=full["tempo_bpm"] if full else None,
        beat_count=len(beats),
        first_beat_s=round(beats[0], 3) if beats else None,
        beat_period_s=round(float(np.median(np.diff(beats))), 3) if len(beats) > 1 else None,
        drops_s=[round(b, 3) for b in full["drops_s"]] if full else [],
        sheet="",
        analysis=str(out) if full else "",
    )


def _video_summary(source: Path, name: str, words: bool) -> ClipSummary:
    result = analyze(str(source), words=words)
    proxy = proxies.build_proxy(media.probe(source))
    rate = result.fps_num / result.fps_den
    picks = sheet.overview_frames(result.shots, result.frames)
    starts = {shot.start for shot in result.shots}
    labels = [f"{k}  {k / rate:.2f}s{'  CUT' if k in starts and k else ''}" for k in picks]
    return ClipSummary(
        name=name,
        kind="video",
        duration_s=result.duration_s,
        fps_num=result.fps_num,
        fps_den=result.fps_den,
        frames=result.frames,
        width=proxy.width,
        height=proxy.height,
        shot_count=result.shot_count,
        shot_starts=[shot.start for shot in result.shots],
        impacts=result.impacts[:12],
        tempo_bpm=result.tempo_bpm,
        beat_count=result.beat_count,
        first_beat_s=round(result.beat_frames[0] / rate, 3) if result.beat_frames else None,
        beat_period_s=(
            round(result.beat_period_frames / rate, 3) if result.beat_period_frames else None
        ),
        drops_s=[round(d / rate, 3) for d in result.drop_frames],
        sheet=str(
            sheet.build(
                Path(proxy.path).stem, picks, labels, lambda w: sheet.proxy_tiles(proxy, picks, w)
            )
        ),
        analysis=result.path,
    )


def ingest(folder: str, words: bool = False) -> Ingest:
    """The full per-clip summary of a folder (`draft` and the Studio read it): shots,
    impacts, tempo, beat grid and drops in seconds, a contact sheet and the analysis path.
    Probes, proxies and analyses every video and audio file, cached by content. Agents get
    it as rows plus a details file: the `ingest` capability (`kinetix.inventory`)."""
    started = time.perf_counter()
    root = Path(folder)
    if not root.is_dir():
        raise KinetixError(f"no such folder: {folder}", fix="pass a folder of clips")
    files = sorted(
        p
        for p in root.rglob("*")
        if p.is_file()
        and p.suffix.lower() in VIDEO_SUFFIXES | AUDIO_SUFFIXES
        and not any(part.startswith(".") for part in p.relative_to(root).parts)
    )
    if not files:
        kinds = ", ".join(sorted(VIDEO_SUFFIXES | AUDIO_SUFFIXES))
        raise KinetixError(f"no media in {folder}", fix=f"add files of type {kinds}")
    notes: list[str] = []
    clips: list[ClipSummary] = []
    for file in files:
        name = file.relative_to(root).as_posix()
        try:
            has_video = media.probe(file).video is not None
            clips.append(
                _video_summary(file, name, words) if has_video else audio_summary(file, name, notes)
            )
        except KinetixError as exc:
            # One unreadable file must not hide the rest of the folder from the agent.
            notes.append(f"{name}: skipped ({exc})")
    return Ingest(
        folder=str(root.resolve()),
        clips=clips,
        seconds=round(time.perf_counter() - started, 3),
        notes=notes,
    )


def music_beats(file: Path) -> tuple[list[float], list[float], float]:
    """(beats in seconds, energy curve, energy samples per second) of a music bed, from the
    cached analysis `ingest` made (not a capability: patch selectors and the Studio read it).
    """
    info = media.probe(file)
    if info.video is not None:
        full = json.loads(Path(analyze(str(file)).path).read_text(encoding="utf-8"))
        rate = float(Fraction(int(full["fps"][0]), int(full["fps"][1])))
        audio = full.get("audio") or {}
        beats = [round(b / rate, 4) for b in audio.get("beat_frames", [])]
        return beats, list(audio.get("energy", [])), rate
    clip = audio_summary(file, file.name, [])
    if not clip.analysis:
        return [], [], 1.0
    full = json.loads(Path(clip.analysis).read_text(encoding="utf-8"))
    return [round(b, 4) for b in full["beats_s"]], list(full["energy"]), float(full["grid_hz"])


def timeline_beats(doc: Json, data_file: Path) -> list[float]:
    """The beats (seconds) of the music a timeline names, for [beats:N] selectors."""
    music = doc.get("music") if isinstance(doc, dict) else None
    if not isinstance(music, str) or not music:
        raise KinetixError(
            f"{data_file.name} names no music, so [beats:N] has no grid", fix='add "music"'
        )
    beats, _, _ = music_beats((data_file.parent / music).resolve())
    if not beats:
        raise KinetixError(f"no beats found in {music}", fix="select cuts by index instead")
    return beats


COLUMNS = (
    "name", "kind", "duration_s", "fps", "frames", "size", "shots", "tempo_bpm", "beats",
    "first_beat_s", "beat_period_s", "drops_s", "sheet",
)  # fmt: skip
ROWS_BUDGET = 3_000  # chars of rows; the rest of the reply is ~600 chars of paths and notes

type Cell = str | int | float | list[float] | None


@dataclass(frozen=True, slots=True)
class Inventory:
    folder: str
    details: str  # JSON: every clip in full (shot_starts, impacts, analysis path, ...)
    sheets: str  # the folder holding each row's contact sheet PNG
    columns: tuple[str, ...]
    rows: list[list[Cell]]
    seconds: float
    notes: list[str]


def _row(clip: ClipSummary, sheets: Path) -> list[Cell]:
    sheet = Path(clip.sheet) if clip.sheet else None
    shown = "" if sheet is None else sheet.name if sheet.parent == sheets else clip.sheet
    fps = round(clip.fps_num / clip.fps_den, 3) if clip.fps_num else 0
    size = f"{clip.width}x{clip.height}" if clip.width else ""
    return [clip.name, clip.kind, clip.duration_s, fps, clip.frames, size, clip.shot_count,
            clip.tempo_bpm, clip.beat_count, clip.first_beat_s, clip.beat_period_s,
            clip.drops_s, shown]  # fmt: skip


def rows_of(full: Ingest) -> Inventory:
    """The reply for a full ingest; writes the details file (cached by its content)."""
    blob = json.dumps(asdict(full), separators=(",", ":"))
    details = cache.entry("ingest", cache.key_of("ingest-details", blob), ".json")
    if not details.is_file():
        with cache.atomic_output(details) as tmp:
            tmp.write_text(blob, encoding="utf-8")
    sheets = cache.folder("sheets")
    rows: list[list[Cell]] = []
    used = 0
    for clip in full.clips:
        row = _row(clip, sheets)
        used += len(json.dumps(row, separators=(",", ":")))
        if used > ROWS_BUDGET:
            break
        rows.append(row)
    notes = list(full.notes)
    if len(rows) < len(full.clips):
        notes.append(f"rows {len(rows)} of {len(full.clips)}: every clip is in `details`")
    return Inventory(full.folder, str(details), str(sheets), COLUMNS, rows, full.seconds, notes)
