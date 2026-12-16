"""The capability functions. This module IS the product surface.

Each function: primitives in, frozen dataclass out, no printing, idempotent through the
content-addressed cache. `kinetix.capabilities` turns each one into both a CLI command and
an MCP tool, so the docstrings below are what humans read in `--help` and what agents read
as tool descriptions. Write them for someone who has never seen the code.
"""

from __future__ import annotations

import hashlib
import itertools
import json
import math
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, replace
from fractions import Fraction
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from kinetix import (
    artefact,
    cache,
    depth,
    director,
    ears,
    exported,
    eyes,
    media,
    mp4,
    paths,
    project,
    roto,
    session,
    sheet,
    taste,
    timeline,
    vendor,
)
from kinetix import captions as captions_pass
from kinetix import export as export_pass
from kinetix import faces as faces_pass
from kinetix import fetch as fetch_pass
from kinetix import flow as flow_pass
from kinetix import hear as hear_pass
from kinetix import lyrics as lyrics_pass
from kinetix import proxy as proxy_pass
from kinetix import reframe as reframe_pass
from kinetix import (
    review as review_pass,
)
from kinetix import style as style_pass
from kinetix import talk as talk_pass
from kinetix import voice as voice_pass
from kinetix import watch as watch_pass
from kinetix.depth import Depth
from kinetix.errors import KinetixError
from kinetix.export import Export
from kinetix.eyes import Shot
from kinetix.flow import Flow
from kinetix.media import FFMPEG_FIX, MediaInfo, VideoStream
from kinetix.proc import require, run_bytes
from kinetix.proxy import Proxy
from kinetix.roto import Matte
from kinetix.timeline import Json

ANALYZER_VERSION = 10  # bump when eyes/ears output changes: it is part of the cache key
# 5: word times were 1.378x late (whisper fed 22050 Hz as 16 kHz). 6: flow samples kept.
# 7: per-frame luminance (whole frame + quarters) for flash safety.
# Most items any one list in a response carries. A 20-minute clip has ~3200 beats: listing
# them all made `analyze` 54K characters of agent context. Responses stay bounded however
# long the footage is; windows (start/end) give exact detail, the analysis file has all.
LIST_CAP = 400


@dataclass(frozen=True, slots=True)
class Analysis:
    """Summary an editor needs to make cut decisions. Per-frame curves live in ``path``."""

    path: str  # full analysis.json: adds per-frame `motion`, `energy`, `onset_frames`, `words`
    proxy: str
    fps_num: int
    fps_den: int
    frames: int
    duration_s: float
    start: int  # the window the lists below cover: clip frames [start, end)
    end: int
    shot_count: int  # whole clip
    beat_count: int  # whole clip
    beat_period_frames: float | None  # median beat spacing over the whole clip
    shots: list[Shot]  # shots overlapping the window
    impacts: list[int]
    tempo_bpm: float | None
    beat_frames: list[int]
    downbeat_frames: list[int]  # bar starts (Beat This!; [] from librosa): cut sections here
    drop_frames: list[int]
    sections: list[ears.Section]  # the song's gears, whole clip: [{start_s, end_s, bars, level}]
    truncated: bool  # a list hit LIST_CAP items: narrow the window for the rest
    word_count: int
    notes: list[str]  # every skipped pass or fallback, with its reason
    seconds: float
    cache_hit: bool


@dataclass(frozen=True, slots=True)
class FrameImage:
    path: str
    frame: int
    time_s: float
    width: int
    height: int


def probe(src: str) -> MediaInfo:
    """Codec, size, exact rational fps, frame count, VFR flag and audio of one media file.
    When: checking a file you did not ingest (an export, a downloaded asset). ~50 ms.
    """
    return media.probe(Path(src))


def _period(beats: list[int]) -> float | None:
    if len(beats) < 2:
        return None
    return round(float(np.median(np.diff(beats))), 3)


def _summary(
    full: dict[str, Any], path: Path, seconds: float, window: tuple[int, int], *, cache_hit: bool
) -> Analysis:
    audio: dict[str, Any] = full.get("audio") or {}
    frames = int(full["frames"])
    start = min(max(0, window[0]), frames)
    end = frames if window[1] <= 0 else min(window[1], frames)
    beats: list[int] = list(audio.get("beat_frames", []))
    shots = [Shot(**s) for s in full["shots"] if s["end"] > start and s["start"] < end]
    impacts = [f for f in full["impacts"] if start <= f < end]
    beat_frames = [f for f in beats if start <= f < end]
    drops = [f for f in audio.get("drop_frames", []) if start <= f < end]
    downs: list[int] = list(audio.get("downbeat_frames", []))
    fps = int(full["fps"][0]) / int(full["fps"][1])
    lists: list[list[Any]] = [shots, impacts, beat_frames, drops]
    return Analysis(
        path=str(path),
        proxy=str(full["proxy"]["path"]),
        fps_num=int(full["fps"][0]),
        fps_den=int(full["fps"][1]),
        frames=frames,
        duration_s=float(full["duration_s"]),
        start=start,
        end=end,
        shot_count=len(full["shots"]),
        beat_count=len(beats),
        beat_period_frames=_period(beats),
        shots=shots[:LIST_CAP],
        impacts=impacts[:LIST_CAP],
        tempo_bpm=audio.get("tempo_bpm"),
        beat_frames=beat_frames[:LIST_CAP],
        downbeat_frames=[f for f in downs if start <= f < end][:LIST_CAP],
        drop_frames=drops[:LIST_CAP],
        sections=ears.sections([f / fps for f in downs], list(audio.get("energy", [])), fps),
        truncated=any(len(items) > LIST_CAP for items in lists),
        word_count=len(full.get("words") or []),
        notes=list(full["notes"]),
        seconds=round(seconds, 3),
        cache_hit=cache_hit,
    )


def analyze(
    src: str, words: bool = False, height: int = 720, start: int = 0, end: int = 0
) -> Analysis:
    """Exact numbers for one clip or audio file: shots, impacts, tempo, beat and drop frames, word
    count (words=True transcribes; audio counts frames at 1/60 s). When: you cut a section of one
    clip and need its exact frames; `ingest` already gives the overview. All positions are clip
    frames; lists cover [start, end) (end 0 = to the end), cap at 400 (`truncated`): window long
    footage. Cost: cached (ms); cold = the ingest pass (~70 s for 20 min). `path` has per-frame
    curves.
    """
    started = time.perf_counter()
    info = media.probe(Path(src))
    if info.video is None and info.audio is None:
        raise KinetixError(
            f"{Path(src).name} has no video or audio stream", fix="pass a media file"
        )
    # ears.available() is in the key: installing the audio tier later must not be answered
    # by a cached, audio-less analysis. So is the probed stream: when probing learns more
    # (rotation, the VFR grid) the frame grid changes and old analyses must not answer.
    key = cache.key_of(
        "analysis", ANALYZER_VERSION, info.sha256, height, words, ears.available(),
        asdict(info.video) if info.video else {"audio_fps": AUDIO_FPS},
    )  # fmt: skip
    out = cache.entry("analysis", key, ".json")
    if out.is_file():
        full = json.loads(out.read_text(encoding="utf-8"))
        return _summary(full, out, time.perf_counter() - started, (start, end), cache_hit=True)

    fps = info.video.fps if info.video else Fraction(AUDIO_FPS)
    if words:
        # Words are a layer on the plain analysis: asking for them later reuses the cached
        # picture and audio analysis (a 20-minute clip's eyes pass alone is ~1 minute)
        # instead of redoing everything under a different key.
        base = json.loads(Path(analyze(src, False, height).path).read_text(encoding="utf-8"))
        hear = info.audio is not None and ears.available()
        transcript = ears.transcribe(Path(src), fps) if hear else None
        base["words"] = [asdict(w) for w in transcript.words] if transcript else None
        if transcript is not None and transcript.note:
            base["notes"] = [
                *base["notes"],
                f"whisper ran on {transcript.device} ({transcript.note})",
            ]
        with cache.atomic_output(out) as tmp:
            tmp.write_text(json.dumps(base, separators=(",", ":")), encoding="utf-8")
        return _summary(base, out, time.perf_counter() - started, (start, end), cache_hit=False)
    if info.video is None:
        full = _heard_only(Path(src), info)
        with cache.atomic_output(out) as tmp:
            tmp.write_text(json.dumps(full, separators=(",", ":")), encoding="utf-8")
        return _summary(full, out, time.perf_counter() - started, (start, end), cache_hit=False)
    notes: list[str] = []
    hear = info.audio is not None and ears.available()
    # The audio passes (CPU) run while the proxy builds (GPU): on a 20-minute clip this hid
    # the 14 s beat analysis behind the 51 s proxy build. They start from the probed frame
    # count; the proxy's CFR count can differ for VFR sources, and then ears runs again.
    with ThreadPoolExecutor(max_workers=2, thread_name_prefix="kinetix-ears") as pool:
        hearing = pool.submit(ears.listen, Path(src), fps, info.video.frames) if hear else None
        proxy = proxy_pass.build_proxy(info, height=height)
        seen = eyes.observe(Path(proxy.thumb), fps)
        heard = hearing.result() if hearing else None
    if heard is not None and len(heard.energy) != seen.frames:
        heard = ears.listen(Path(src), fps, seen.frames)
    if proxy.note:
        notes.append(proxy.note)
    if info.audio is None:
        notes.append("no audio stream: beats/energy skipped")
    elif not ears.available():
        notes.append(f"audio tier not installed: beats/energy skipped (fix: {ears.AUDIO_FIX})")
    full = {
        "version": ANALYZER_VERSION,
        "source": asdict(info),
        "proxy": asdict(proxy),
        "fps": [fps.numerator, fps.denominator],
        "frames": seen.frames,
        "duration_s": round(float(seen.frames / fps), 4),
        "cuts": seen.cuts,
        "shots": [asdict(shot) for shot in seen.shots],
        "impacts": seen.impacts,
        "motion": seen.motion,
        "flow": seen.flow,
        "luma": seen.luma,
        "audio": asdict(heard) if heard else None,
        "words": None,
        "notes": notes,
    }
    with cache.atomic_output(out) as tmp:
        tmp.write_text(json.dumps(full, separators=(",", ":")), encoding="utf-8")
    return _summary(full, out, time.perf_counter() - started, (start, end), cache_hit=False)


# An audio file has no frame grid of its own: it is counted on the edit's (1 frame = 1/60 s),
# which is where its beats land when it scores an edit.
AUDIO_FPS = director.EDIT_FPS


def _heard_only(src: Path, info: MediaInfo) -> dict[str, Any]:
    """The analysis of a file with sound and no picture (a song, a vocal stem): beats, drops
    and energy on the edit's grid; no shots, impacts or proxy. Same shape as a clip's."""
    fps = Fraction(AUDIO_FPS)
    frames = max(1, round(info.duration_s * fps))
    notes = [f"audio only: frames are 1/{AUDIO_FPS} s (the edit grid); no shots or impacts"]
    heard = ears.listen(src, fps, frames) if ears.available() else None
    if heard is None:
        notes.append(f"audio tier not installed: beats/energy skipped (fix: {ears.AUDIO_FIX})")
    return {
        "version": ANALYZER_VERSION, "source": asdict(info), "proxy": {"path": ""},
        "fps": [fps.numerator, fps.denominator], "frames": frames,
        "duration_s": round(float(frames / fps), 4), "cuts": [], "shots": [], "impacts": [],
        "motion": [], "flow": [], "luma": [], "audio": asdict(heard) if heard else None,
        "words": None, "notes": notes,
    }  # fmt: skip


def _look_source(src: str, height: int = 720) -> tuple[MediaInfo, VideoStream, Proxy | None]:
    """What to read frames from: the proxy if it is already built; a constant-rate video
    directly by seeking (a fresh export: proxying 20 minutes to look at 9 frames took 58 s);
    otherwise build the proxy, whose CFR conform is what makes VFR frame indices exact."""
    info = media.probe(Path(src))
    if info.video is None:
        raise KinetixError(f"{Path(src).name} has no video stream", fix="pass a video file")
    proxy = proxy_pass.cached_proxy(info, height=height)
    if proxy is None and info.video.vfr:
        proxy = proxy_pass.build_proxy(info, height=height)
    return info, info.video, proxy


def _frame_png(src: str, frame: int, height: int = 720) -> FrameImage:
    """One exact frame of a video as a PNG at its proxy size (or the file's own size when
    it is read by seeking)."""
    info, video, proxy = _look_source(src, height)
    count = proxy.frames if proxy else video.frames
    if not 0 <= frame < count:
        raise KinetixError(
            f"frame {frame} is outside 0..{count - 1}", fix="use a frame index in range"
        )
    if proxy is None:
        out = cache.entry("inspect", cache.key_of("inspect-seek", info.sha256, frame), ".png")
        if not out.is_file():
            cmd = sheet.seek_command(Path(src), frame, video.fps)
            png = run_bytes(
                [*cmd, "-frames:v", "1", "-f", "image2pipe", "-c:v", "png", "pipe:1"],
                timeout=120.0,
            )
            with cache.atomic_output(out) as tmp:
                tmp.write_bytes(png)
        return FrameImage(
            path=str(out),
            frame=frame,
            time_s=round(float(frame / video.fps), 4),
            width=video.width,
            height=video.height,
        )
    out = cache.entry("inspect", cache.key_of("inspect", proxy.path, frame), ".png")
    if not out.is_file():
        ffmpeg = require("ffmpeg", fix=FFMPEG_FIX)
        # The bytes from the frame's keyframe through the frame, decoded in order; the
        # frame is the `skip`-th one out. No seeking, so no off-by-one from timestamps.
        data, skip = proxy_pass.decodable(proxy, frame, frame + 1)
        cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-f", "h264", "-i", "pipe:0"]
        cmd += ["-vf", f"select=eq(n\\,{skip})", "-fps_mode", "passthrough", "-frames:v", "1"]
        png = run_bytes(
            [*cmd, "-f", "image2pipe", "-c:v", "png", "pipe:1"], stdin=data, timeout=60.0
        )
        with cache.atomic_output(out) as tmp:
            tmp.write_bytes(png)
    return FrameImage(
        path=str(out),
        frame=frame,
        time_s=round(frame * proxy.fps_den / proxy.fps_num, 4),
        width=proxy.width,
        height=proxy.height,
    )


@dataclass(frozen=True, slots=True)
class NewEdit:
    path: str
    preview: str
    export: str
    libraries: list[str]  # <script src> paths of the pinned libraries the edit can load
    fonts: list[str]  # typefaces usable by family name: "Family (weights; widths) - role"
    notes: list[str]  # libraries or fonts that could not be fetched, with the fix


def _font_menu() -> list[str]:
    """One line per family: what an agent needs to pick type (axes it can animate)."""
    lines: list[str] = []
    seen: set[str] = set()
    fonts = vendor.present_fonts()
    for font in fonts:
        if font.family in seen or not font.role:
            continue
        seen.add(font.family)
        italic = any(f.family == font.family and f.style == "italic" for f in fonts)
        width = "" if font.stretch == "100%" else f"; width {font.stretch}"
        lines.append(
            f'"{font.family}" (weight {font.weight}{width}{"; italic" if italic else ""})'
            f" - {font.role}"
        )
    return lines


def new_edit(folder: str) -> NewEdit:
    """An empty edit to write by hand: a folder with edit.html (HTML/CSS/JS/GLSL
    against the Kinetix SDK; SKILL.md is the reference). Returns the pinned libraries'
    <script src> paths and the type library by family name. For footage cut to music,
    `draft` is faster to start from. ~ms.
    """
    path = project.create(Path(folder))
    notes = vendor.ensure_assets()
    libs = vendor.load_manifest().libs
    present = [f"/lib/{lib.file}" for lib in libs if vendor.present(lib, vendor.libs_dir())]
    return NewEdit(
        path=str(path),
        libraries=present,
        fonts=_font_menu(),
        notes=notes,
        # Quoted: a path with spaces must survive being pasted into bash, PowerShell or cmd.
        preview=f'uv run kinetix preview "{folder}"',
        export=f'uv run kinetix export "{folder}"',
    )


def export(edit: str, out: str = "", bitrate_mbps: float = 0.0) -> Export:
    """Render the final MP4 (H.264 on the GPU, with its audio) to `out` (default
    out.mp4 next to edit.html). Only 1 s segments whose draw commands changed re-render;
    `review` already exports, so after a review this is ~0.1 s. Cost cold: ~150-290
    frames/s at 1080p. When: the deliverable, or a different bitrate/path (0 = by size and
    rate: 25 Mbps at 1080p60, 12 at 1080p30).
    """
    source = project.locate(Path(edit))
    target = Path(out) if out else source.parent / "out.mp4"
    return export_pass.export(source, target, bitrate=round(bitrate_mbps * 1_000_000))


# --- seeing footage: contact sheets and whole-folder ingest -------------------------------

VIDEO_SUFFIXES = frozenset({".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v"})
AUDIO_SUFFIXES = frozenset({".mp3", ".wav", ".m4a", ".flac", ".ogg", ".aac", ".opus"})
AUDIO_GRID = Fraction(100)  # audio-only analysis runs on a 10 ms grid, reported in seconds


@dataclass(frozen=True, slots=True)
class FrameSheet:
    path: str  # PNG: the frames in a labelled grid; ONE frame: that frame alone, full size
    frames: list[int]
    columns: int
    width: int  # the PNG's size in px (one frame: the frame's own size, for positions)
    height: int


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


def inspect_frames(src: str, frames: str, columns: int = 4) -> FrameSheet:
    """Look at frames of any video (a clip or an export) as one labelled grid
    PNG. frames: '12,40-60:5,90' (clip frames; ranges inclusive, optional step, max 48). ONE
    frame comes back alone at full size, unlabelled, with its width/height: read positions
    off it (rotoscope points, where a face is). Use it to choose in-points and check motion
    around a hit before cutting. ~0.4 s, cached.
    """
    # An export is held to its own timing check first: frames read from a mistimed file are
    # not the frames a viewer sees (KX-COLD-20's 1,270 frames played as 51, V11-00).
    export_pass.check_written(Path(src))
    info, video, proxy = _look_source(src)
    chosen = sheet.parse_frames(frames, proxy.frames if proxy else video.frames)
    if len(chosen) == 1:
        shot = _frame_png(src, chosen[0])
        return FrameSheet(shot.path, chosen, 1, shot.width, shot.height)
    rate = float(video.fps)
    labels = [f"{k}  {k / rate:.2f}s" for k in chosen]
    if proxy is not None:
        found = proxy
        path = sheet.build(
            Path(found.path).stem,
            chosen,
            labels,
            lambda width: sheet.proxy_tiles(found, chosen, width),
            columns=columns,
        )
    else:
        size = (video.width, video.height)
        path = sheet.build(
            info.sha256,
            chosen,
            labels,
            lambda width: sheet.seek_tiles(Path(src), video.fps, size, chosen, width),
            columns=columns,
        )
    return FrameSheet(str(path), chosen, min(columns, len(chosen)), *sheet.png_size(path))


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
    proxy = proxy_pass.build_proxy(media.probe(source))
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


def rotoscope(
    src: str, include: str, start: int = 0, end: int = 0, exclude: str = "", out: str = ""
) -> Matte:
    """Alpha matte of a subject over a clip range, for type behind a person or
    effects on the background. include/exclude: points on/off the subject in frame `start`,
    'x,y;x,y' as 0..1 fractions (read them off a one-frame inspect_frames). start/end: clip
    frames (end 0 = to the end). Cost: ~10 fps at 720p (GPU), cached. out: copy next to
    edit.html. In a draft: patch /cuts/i/matte = {"src": out, "start": start}: the subject is
    drawn over the title/captions. Own code: k.video(matte); `textures: { matte: [m, f - start] }`.
    """
    matte = roto.rotoscope(
        Path(src), start, end, roto.parse_points(include), roto.parse_points(exclude)
    )
    return replace(matte, path=_copied(matte.path, out)) if out else matte


def depth_pass(src: str, start: int = 0, end: int = 0, out: str = "") -> Depth:
    """Depth video of a clip range (white = near), steady over time, reset at cuts.
    When: depth fog, focus pulls (blur by distance from a focus depth), near/far parallax
    layers. start/end: clip frames (end 0 = to the end). Cost: ~22 fps at 720p (GPU),
    cached. out: copy next to edit.html. In a draft: patch /cuts/i/depth = {"src": out,
    "start": start, "focus": 0.8, "blur": 12, "fog": 0.5} (focus may be k.key stops: a rack
    focus). `levels`: far/mid/near/center (0..1) of 8 frames: focus = center keeps the
    subject sharp. Own code: k.video(depth) and `textures: { depth: [d, f - start] }`.
    """
    analysis = analyze(src)
    cuts = [shot.start for shot in analysis.shots[1:]]
    result = depth.depth(Path(src), start, end, cuts)
    return replace(result, path=_copied(result.path, out)) if out else result


def flow(src: str, start: int = 0, end: int = 0, out: str = "") -> Flow:
    """Optical flow for a clip range so slow motion below ~0.5x WARPS frames into the
    in-betweens instead of cross-fading (ghosts). Drafts already do this for their own slow
    parts; use it for slow motion you write. Cover the source frames the slow part reads.
    Cost: ~20 fps at 720p (CPU), cached. In the edit: `const fl = k.video('x.flow.mp4')`;
    `s.draw(clip, { frame: x, flow: [fl, START] })` with START = this result's `start`.
    """
    analysis = analyze(src)
    cuts = [shot.start for shot in analysis.shots[1:]]
    result = flow_pass.flow(Path(src), start, end, cuts)
    return replace(result, path=_copied(result.path, out)) if out else result


def _copied(path: str, out: str) -> str:
    """Copy a cached asset next to the edit, which keeps the edit folder portable."""
    target = Path(out)
    with cache.atomic_output(target) as tmp:
        tmp.write_bytes(Path(path).read_bytes())
    return str(target.resolve())


@dataclass(frozen=True, slots=True)
class Draft:
    path: str  # the generated edit.html (refuses to overwrite an existing one)
    duration_s: float
    music: str  # the audio bed, relative to the ingested folder
    drops_s: list[float]
    big_drop_s: float  # colour floods in and the title lands (0 = no drops found)
    cuts: int
    cut_list: list[str]  # "#i edit_s section clip @src_s (len)": #i is /cuts/i; first 60
    export: str  # the command that renders it
    seconds: float
    notes: list[str]
    takes: list[str]  # takes > 1: "A tight: <folder> 41 cuts, median 0.75 s", one per take
    compare: str  # takes > 1: one PNG, per take its cut rhythm + frames at the same moments


DRAFT_LISTED = 60
# Rough cuts to choose from (D1): the same footage and music at three paces, so a person
# picks a rhythm instead of describing one. The multiplier scales every shot's length in
# beats (director.cut_times), on top of a style reference's own pace.
TAKES = (("A", "tight", 0.5), ("B", "on the beat", 1.0), ("C", "long takes", 2.0))
COMPARE_MOMENTS = 6  # frames per take on the sheet: the same edit seconds in every take
RHYTHM_STRIP_PX = 46  # cut_list lines (~45 chars each): a 5-minute draft has ~300 cuts
GENERIC_FOLDER_NAMES = frozenset({"clips", "footage", "media", "video", "videos", "src", "input"})


def _footage(summary: ClipSummary) -> director.Footage:
    full = json.loads(Path(summary.analysis).read_text(encoding="utf-8"))
    return director.Footage(
        name=summary.name,
        fps=Fraction(int(full["fps"][0]), int(full["fps"][1])),
        frames=int(full["frames"]),
        shots=tuple((int(s["start"]), int(s["end"])) for s in full["shots"]),
        impacts=tuple(int(i) for i in full["impacts"]),
        motion=tuple(float(m) for m in full["motion"]),
        flow=tuple((int(f), float(dx), float(dy)) for f, dx, dy in full.get("flow", [])),
    )


def _music(clips: list[ClipSummary]) -> director.Music | None:
    """The beat source: the longest music file if there is one, else the video with the most
    beats. Longest, not first: a sound effect fetched into the folder (assets/... sorts
    before music.m4a) would otherwise become the edit's clock."""
    tracks = [c for c in clips if c.kind == "audio" and c.analysis and c.beat_count]
    if tracks:
        clip = max(tracks, key=lambda c: c.duration_s)
        full = json.loads(Path(clip.analysis).read_text(encoding="utf-8"))
        beats, drops = tuple(full["beats_s"]), tuple(full["drops_s"])
        rises = director.drop_rises(full["energy"], float(full["grid_hz"]), drops)
        return director.Music(clip.name, clip.duration_s, beats, drops, rises)
    videos = sorted(
        (c for c in clips if c.kind == "video" and c.beat_count), key=lambda c: -c.beat_count
    )
    if not videos:
        return None
    clip = videos[0]
    full = json.loads(Path(clip.analysis).read_text(encoding="utf-8"))
    rate = float(Fraction(int(full["fps"][0]), int(full["fps"][1])))
    audio = full["audio"]
    beats = tuple(b / rate for b in audio["beat_frames"])
    drops = tuple(d / rate for d in audio["drop_frames"])
    rises = director.drop_rises(audio["energy"], rate, drops)
    return director.Music(clip.name, clip.duration_s, beats, drops, rises)


@dataclass(frozen=True, slots=True)
class MatchCuts:
    folder: str
    matches: list[director.Match]  # best first; at most `top`
    clips: int
    seconds: float


def match_cuts(folder: str, top: int = 12) -> MatchCuts:
    """Where to cut from one clip into another so a move carries across (a pan
    right into a pan right, a fall into a fall), best first, one per clip pair; drafts
    place some already. Score = cos(angle) x slower/faster speed (1 = same move; >= 0.5
    listed); directions in degrees, 0 = content moving right, 90 = down. Cost: ~0.5 s for
    20 clips (ingests if needed). In the edit: end the outgoing shot at `out_s`, enter the
    incoming at `in_s` (source seconds), same speed across the cut.
    """
    started = time.perf_counter()
    ingested = ingest(folder)
    videos = [c for c in ingested.clips if c.kind == "video"]
    found = director.match_cuts([_footage(c) for c in videos], top)
    return MatchCuts(ingested.folder, found, len(videos), round(time.perf_counter() - started, 3))


MIN_VOICE_WORDS = 6  # fewer is a shout or a stray word, not something said
PALETTE_FRAMES = 8  # per clip, evenly spaced: the palette of the footage, not of one shot


Rgb = tuple[float, float, float]


def palette(sources: list[Path]) -> tuple[Rgb, Rgb]:
    """Chroma (rgb / luma - 1, RGB order) of the footage's darkest and brightest quarter,
    from PALETTE_FRAMES small frames of each clip's proxy (cached decodes, ~0.1 s a clip).
    Near-black and clipped pixels carry no hue and are left out."""
    built = [proxy_pass.build_proxy(media.probe(src)) for src in sources]
    memo = cache.entry("palette", cache.key_of("palette", 1, PALETTE_FRAMES,
                                               [b.path for b in built]), ".json")  # fmt: skip
    if memo.is_file():
        (r0, g0, b0), (r1, g1, b1) = json.loads(memo.read_text(encoding="utf-8"))
        return (r0, g0, b0), (r1, g1, b1)
    found = style_pass.palette_of(_samples(sources))
    with cache.atomic_output(memo) as tmp:
        tmp.write_text(json.dumps(found), encoding="utf-8")
    return found


def _samples(sources: list[Path]) -> np.ndarray:
    """RGB pixels (N x 3, 0..1) of PALETTE_FRAMES small frames of each clip's proxy."""
    samples: list[np.ndarray] = []
    for src in sources:
        proxy = proxy_pass.build_proxy(media.probe(src))
        picks = sorted(
            {round(i * (proxy.frames - 1) / (PALETTE_FRAMES - 1)) for i in range(PALETTE_FRAMES)}
        )
        tiles = sheet.proxy_tiles(proxy, picks, 160)
        samples.append(tiles[..., ::-1].reshape(-1, 3).astype(np.float64) / 255)  # BGR -> RGB
    return np.concatenate(samples)


@dataclass(frozen=True, slots=True)
class _Styled:
    pace: float
    look: dict[str, float | list[float]]
    note: str


def _draft_style(
    reference: Path, sources: list[Path], music: director.Music, length: float
) -> _Styled:
    """A reference clip's look as draft defaults (kinetix.style): its pacing, palette,
    contrast and saturation, measured against the footage the draft cuts."""
    if not reference.is_file():
        raise KinetixError(f"no style reference at {reference}", fix="style= a video file")
    ref_rgb, footage_rgb = _samples([reference]), _samples(sources)
    ref, own = style_pass.stats(ref_rgb), style_pass.stats(footage_rgb)
    look: dict[str, float | list[float]] = dict(director.palette_look(ref.shadow, ref.highlight))
    contrast = style_pass.contrast_for(footage_rgb, ref.spread)
    if contrast is not None:
        look["contrast"] = contrast
    look["sat"] = style_pass.saturation_for(own.chroma, ref.chroma)
    # The default draft's own glow and vignette are not the reference's: whatever the
    # reference has of them is already in its measured spread and palette. Kept on, they
    # flattened a round trip twice (a draft's own export as the style read contrast -0.5).
    look["halation"], look["vignette"] = 0.0, 0.0
    info = media.probe(reference)
    shots = analyze(str(reference)).shots
    pace, pacing = 1.0, "pacing kept (it has under 3 cuts)"
    if info.video is not None and len(shots) >= style_pass.MIN_REFERENCE_SHOTS:
        fps = info.video.fps_num / info.video.fps_den
        shot_s = float(np.median([(s.end - s.start) / fps for s in shots]))
        pace = style_pass.pace_for(shot_s, director.median_shot_s(music, length))
        pacing = f"shots x{pace} (its median shot {shot_s:.2f} s)"
    toned = (
        f"contrast {contrast}"
        if contrast is not None
        else "contrast kept (these clips' tones barely respond to a contrast curve)"
    )
    note = f"style from {reference.name}: {pacing}, {toned}, saturation {look['sat']}, its palette"
    return _Styled(pace, look, note)


def _voice(
    root: Path, videos: list[ClipSummary], music: str
) -> tuple[director.Voice | None, list[captions_pass.Phrase], str]:
    """The clip with the most speech (not the one carrying the music), the run of phrases a
    draft gives a voice moment, and those phrases (clip seconds); or a note saying why not.
    Whisper runs only on the GPU here: on the CPU (~1x real time) a draft would wait minutes
    on every clip, so it says so instead."""
    talking = [c for c in videos if c.name != music and media.probe(root / c.name).audio]
    if not talking:
        return None, [], ""
    why = ears.whisper_off_gpu() if ears.available() else "the audio tier is not installed"
    if why:
        return None, [], f"no voice moment: whisper would run on the CPU ({why.split(' (fix')[0]})"
    best: tuple[int, ClipSummary, Analysis] | None = None
    with ears.whisper_loaded():  # one model load for every talking clip
        for clip in talking:
            heard = analyze(str(root / clip.name), words=True)
            if best is None or heard.word_count > best[0]:
                best = (heard.word_count, clip, heard)
    if best is None or best[0] < MIN_VOICE_WORDS:
        return None, [], ""
    _, clip, heard = best
    full = json.loads(Path(heard.path).read_text(encoding="utf-8"))
    fps = Fraction(int(full["fps"][0]), int(full["fps"][1]))
    said = captions_pass.phrases([ears.Word(**w) for w in full["words"]], fps)
    shots = [(s["start"] / float(fps), s["end"] / float(fps)) for s in full["shots"]]
    run = director.voice_run([(p.start_s, p.until_s, p.text) for p in said], shots)
    if run is None:
        return None, [], f"no voice moment: {clip.name} has no 2.5-7 s run of whole phrases"
    start, length = run
    inside = [p for p in said if start <= p.start_s and p.until_s <= start + length + 1e-6]
    return director.Voice(clip.name, start, length), inside, ""


def _faces_under_title(
    root: Path, made: director.Plan, footage: list[director.Footage]
) -> list[faces_pass.Face]:
    """Faces in the frames the title sits over: one `faces` call per clip."""
    wanted: dict[str, set[int]] = {}
    for clip, at_s in director.title_looks(made):
        shot = next(f for f in footage if f.name == clip)
        wanted.setdefault(clip, set()).add(min(round(at_s * float(shot.fps)), shot.frames - 1))
    return [
        face
        for clip, frames in wanted.items()
        for seen in faces(str(root / clip), ",".join(map(str, sorted(frames)))).frames
        for face in seen.faces
    ]


ASPECTS = {"16:9": (1920, 1080), "9:16": (1080, 1920)}
# A clip taller than the edit whose cover fit would keep less than this of its picture is
# shown whole over a blurred fill of itself: a 9:16 clip in a 16:9 edit kept 0.32, a band
# across the middle upscaled ~3x (a bunny's eye, a strip of bark: D2 mixed-folder sheet).
# 4:3 in 16:9 keeps 0.75 and still fills the frame.
FILL_BELOW = 0.5


def _fills(root: Path, clips: list[str], size: tuple[int, int]) -> frozenset[str]:
    """Clips much taller than the edit (FILL_BELOW): drawn whole over a blur of themselves."""
    edit_aspect = size[0] / size[1]
    tall: set[str] = set()
    for name in clips:
        video = media.probe(root / name).video
        if video is None:
            continue
        aspect = video.width / video.height
        if aspect < edit_aspect and aspect / edit_aspect < FILL_BELOW:
            tall.add(name)
    return frozenset(tall)


Crop = list[list[float | str]]


def _shot_crop(
    clip: Path,
    src_s: float,
    speed: tuple[tuple[int, float, str], ...],
    length_s: float,
    size: tuple[int, int],
    paths: dict[Path, list[float]],
) -> Crop | None:
    """A shot's crop stops (reframe.shot_crop) over exactly the source frames it plays (its
    speed curve integrated as k.ramp does); None when the clip is not wider than the edit.
    ``paths`` memoises each clip's subject path across shots."""
    info = media.probe(clip)
    video = info.video
    if video is None:
        return None
    window = (size[0] / size[1]) / (video.width / video.height)
    if window >= 1:  # a clip as tall as the edit or taller: nothing to choose
        return None
    if clip not in paths:
        thumb = Path(proxy_pass.build_proxy(info).thumb)
        paths[clip] = reframe_pass.subject_path(info, thumb, window)
    frames = max(1, round(length_s * director.EDIT_FPS))
    fps = video.fps_num / video.fps_den
    first = round(src_s * fps)
    last = max(first + 1, round((src_s + director.consumed_s(speed, frames)) * fps))
    return reframe_pass.shot_crop(paths[clip][first:last], window, frames)


def _draft_crops(root: Path, made: director.Plan, size: tuple[int, int]) -> dict[int, Crop]:
    """Cut index -> its crop stops, for clips wider than the edit."""
    paths: dict[Path, list[float]] = {}
    crops: dict[int, Crop] = {}
    for i, cut in enumerate(made.cuts):
        crop = _shot_crop(root / cut.clip, cut.src_s, cut.speed, cut.length_s, size, paths)
        if crop is not None:
            crops[i] = crop
    return crops


CutShot = tuple[str, float, tuple[tuple[int, float, str], ...], float]


def _shots(doc: Json) -> dict[int, CutShot]:
    """A vertical draft's cuts as index -> (clip, src, speed stops, length in seconds): what
    decides the source frames a shot plays, so a change to any of them moves its crop. A cut
    without them (written by hand) is left out: it has no crop to keep."""
    cuts = doc.get("cuts") if isinstance(doc, dict) else None
    frames = doc.get("frames") if isinstance(doc, dict) else None
    if not isinstance(cuts, list) or not isinstance(frames, int | float):
        return {}
    timed = [(float(c["at"]), i) for i, c in enumerate(cuts)
             if isinstance(c, dict) and isinstance(c.get("at"), int | float)]  # fmt: skip
    timed.sort()
    ends = [at for at, _ in timed[1:]] + [frames / director.EDIT_FPS]
    shots: dict[int, CutShot] = {}
    for (at, i), end in zip(timed, ends, strict=True):
        cut = cuts[i]
        speed = cut.get("speed")
        if not (isinstance(cut.get("clip"), str) and isinstance(cut.get("src"), int | float)):
            continue
        if not (isinstance(speed, list) and speed and all(
                isinstance(s, list) and len(s) >= 2 for s in speed)):  # fmt: skip
            continue
        stops = tuple((int(s[0]), float(s[1]), str(s[2]) if len(s) > 2 else "linear")
                      for s in speed)  # fmt: skip
        shots[i] = (cut["clip"], float(cut["src"]), stops, end - at)
    return shots


def _recrop_ops(edit_dir: Path, doc: Json, ops: list[dict[str, Json]]) -> list[dict[str, Json]]:
    """Ops that keep a vertical draft's crops on their subjects: a cut whose clip, in-point,
    speed or length the ops change gets its crop recomputed (D2: moving the wolf onto the
    big drop kept the bunny's crop, and the agent had to guess the wolf's x), unless the
    same ops set that crop themselves. Not a vertical draft: no ops."""
    size = doc.get("size") if isinstance(doc, dict) else None
    if not (isinstance(size, list) and len(size) == 2 and size[1] > size[0]):
        return []
    after = timeline.apply(doc, ops)
    old, new = _shots(doc), _shots(after)
    named = {str(op.get("path")) for op in ops}
    clips = after.get("clips") or {}
    paths: dict[Path, list[float]] = {}
    recrop: list[dict[str, Json]] = []
    for i, shot in new.items():
        where = f"/cuts/{i}/crop"
        if old.get(i) == shot or any(p == where or p.startswith(where + "/") for p in named):
            continue
        entry = clips.get(shot[0])
        if not isinstance(entry, list) or not entry:
            continue  # an unknown clip: the page names it when it loads
        crop = _shot_crop(edit_dir / str(entry[0]), shot[1], shot[2], shot[3],
                          (int(size[0]), int(size[1])), paths)  # fmt: skip
        had = "crop" in after["cuts"][i]
        if crop is not None:
            recrop.append({"op": "replace" if had else "add", "path": where, "value": crop})
        elif had:
            recrop.append({"op": "remove", "path": where})
    return recrop


def _draft_flows(
    root: Path, edit_dir: Path, made: director.Plan, footage: list[director.Footage]
) -> dict[str, tuple[str, list[tuple[int, int, int]]]]:
    """One flow video per clip over the source frames the draft plays below 0.5x, copied
    into the edit's flow/ folder: clip -> (path relative to the edit, ranges)."""
    spans = director.slow_spans(made, {f.name: f.fps for f in footage})
    flows: dict[str, tuple[str, list[tuple[int, int, int]]]] = {}
    for clip in dict.fromkeys(name for name, _, _ in spans):
        cuts_of = [shot.start for shot in analyze(str(root / clip)).shots[1:]]
        ranges = [(a, b) for name, a, b in spans if name == clip]
        made_flow = flow_pass.flow_ranges(root / clip, ranges, cuts_of, fast=True)
        stem = Path(clip).with_suffix("").as_posix().replace("/", "__")
        flow_out = edit_dir / "flow" / f"{stem}.flow.mp4"
        flow_out.parent.mkdir(exist_ok=True)
        _copied(made_flow.path, str(flow_out))
        flows[clip] = (flow_out.relative_to(edit_dir).as_posix(), made_flow.ranges)
    return flows


def draft(
    folder: str,
    out: str = "",
    title: str = "",
    seconds: float = 0.0,
    aspect: str = "16:9",
    style: str = "",
    takes: int = 1,
) -> Draft:
    """First edit from a folder of clips in one call: ingests (cached), cuts to the
    music's beats and drops, ramps, whips, flow slow motion, a voice moment if someone talks,
    the footage's palette, a title off faces. Writes timeline.json (the data you `patch`) and
    edit.html to `out` (default <folder>-draft). ~4-8 s cold, ~0.3 s cached. cut_list "#i"
    is /cuts/i. Next: `review`. seconds: cap the length (0 = all the music). aspect "9:16":
    wider footage reframed per shot on faces, else motion (/cuts/i/crop). style: a video
    whose pacing, palette, contrast, saturation to take. takes 3: A tight / B on the beat /
    C long takes in <out>/A.., + `compare` sheet.
    """
    if not 1 <= takes <= len(TAKES):
        raise KinetixError(f"takes={takes}", fix=f"takes is 1..{len(TAKES)}")
    if takes == 1:
        return _draft_one(folder, out, title, seconds, aspect, style, 1.0, ahead=True)
    started = time.perf_counter()
    root = Path(folder).resolve()
    base = Path(out) if out else root.parent / f"{root.name}-takes"
    made = []
    for letter, _, scale in TAKES[:takes]:
        # No render ahead: three exports queued on the session would hold up the sheet's
        # frames behind ~60 s of rendering nobody asked for yet.
        made.append(_draft_one(folder, str(base / letter), title, seconds, aspect, style, scale))
    compare = _compare_takes([Path(m.path) for m in made], base / "compare.png")
    lines = []
    for (letter, name, _), one in zip(TAKES, made, strict=False):
        shots = _shot_lengths(Path(one.path).parent)
        lines.append(f"{letter} {name}: {Path(one.path).parent.as_posix()} {one.cuts} cuts, "
                     f"median {float(np.median(shots)):.2f} s")  # fmt: skip
    first = made[min(1, len(made) - 1)]  # B, on the beat, when there is one: the default cut
    return replace(
        first,
        takes=lines,
        compare=str(compare),
        seconds=round(time.perf_counter() - started, 3),
        notes=[*first.notes, f"pick a take: open {compare.name}; each is a normal draft"],
    )


def _shot_lengths(edit_dir: Path) -> list[float]:
    doc = json.loads((edit_dir / DATA_FILE).read_text(encoding="utf-8"))
    starts = [*sorted(float(c["at"]) for c in doc["cuts"]), doc["frames"] / director.EDIT_FPS]
    return [b - a for a, b in itertools.pairwise(starts)]


def _compare_takes(pages: list[Path], target: Path) -> Path:
    """One sheet for choosing: per take, a strip of its cuts over the whole edit (the rhythm
    at a glance) above its frames at the same edit seconds (what each take shows there)."""
    docs = [json.loads((p.parent / DATA_FILE).read_text(encoding="utf-8")) for p in pages]
    frames = min(int(d["frames"]) for d in docs)
    moments = [round(frames * (k + 0.5) / COMPARE_MOMENTS) for k in range(COMPARE_MOMENTS)]
    spec = ",".join(str(f) for f in moments)
    rows = []
    for (letter, name, _), page, doc in zip(TAKES, pages, docs, strict=False):
        grid = sheet.read_image(Path(render_frames(str(page), spec, COMPARE_MOMENTS).path))
        if grid is None:
            raise KinetixError(f"no frames rendered for {page}", fix=f'kinetix review "{page}"')
        width = grid.shape[1]
        strip = np.full((RHYTHM_STRIP_PX, width, 3), 24, np.uint8)
        total = doc["frames"] / director.EDIT_FPS
        for cut in doc["cuts"]:
            x = round(float(cut["at"]) / total * (width - 1))
            color = (60, 180, 255) if cut.get("drop") else (200, 200, 200)
            cv2.line(strip, (x, 26), (x, RHYTHM_STRIP_PX - 4), color, 2 if cut.get("drop") else 1)
        for f in moments:  # where the frames below come from
            x = round(f / doc["frames"] * (width - 1))
            cv2.line(strip, (x, RHYTHM_STRIP_PX - 6), (x, RHYTHM_STRIP_PX - 1), (90, 120, 230), 3)
        label = f"{letter}  {name}  {len(doc['cuts'])} cuts, median shot " + (
            f"{float(np.median(_shot_lengths(page.parent))):.2f} s"
        )
        cv2.putText(strip, label, (10, 19), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (235, 235, 235), 1,
                    cv2.LINE_AA)  # fmt: skip
        rows.append(np.vstack([strip, grid]))
    width = max(r.shape[1] for r in rows)
    sheet_img = np.vstack([cv2.copyMakeBorder(r, 0, 8, 0, width - r.shape[1],
                                              cv2.BORDER_CONSTANT, value=(17, 17, 17))
                           for r in rows])  # fmt: skip
    target.parent.mkdir(parents=True, exist_ok=True)
    sheet.write_image(target, sheet_img)
    return target.resolve()


def _draft_one(
    folder: str,
    out: str,
    title: str,
    seconds: float,
    aspect: str,
    style: str,
    pace_scale: float,
    *,
    ahead: bool = False,
) -> Draft:
    started = time.perf_counter()
    if aspect not in ASPECTS:
        raise KinetixError(f"aspect {aspect!r}", fix="aspect is one of: " + ", ".join(ASPECTS))
    size = ASPECTS[aspect]
    root = Path(folder).resolve()
    ingested = ingest(str(root))
    videos = [c for c in ingested.clips if c.kind == "video"]
    if not videos:
        raise KinetixError(f"no video clips in {folder}", fix="add video files to the folder")
    music = _music(ingested.clips)
    notes = list(ingested.notes)
    if music is None:
        notes.append("no beats found (no music, or audio tier missing): cut on a 120 BPM grid")
        longest = max(videos, key=lambda c: c.duration_s)
        music = director.Music(longest.name, longest.duration_s, (), ())
    target = Path(out) if out else root.parent / f"{root.name}-draft"
    page = project.locate(target) if target.suffix == ".html" else target / project.EDIT_FILE
    if page.exists():
        raise KinetixError(f"{page} already exists", fix="pass out= a new folder, or delete it")
    footage = [_footage(c) for c in videos]
    styled = None
    if style:
        length = min(music.duration_s, seconds) if seconds > 0 else music.duration_s
        styled = _draft_style(Path(style), [root / c.name for c in videos], music, length)
        notes.append(styled.note)
    edit_dir = page.parent
    edit_dir.mkdir(parents=True, exist_ok=True)
    # The passes overlap where they are independent (A9: 9.1 s -> see ADR-056): the palette
    # (ffmpeg decodes) with whisper (GPU), then the flow (DIS on 8 CPU threads) with the
    # faces under the title (one ffmpeg + YuNet call per clip). The plan needs the voice;
    # flow and faces need the plan.
    with ThreadPoolExecutor(max_workers=2, thread_name_prefix="kinetix-draft") as pool:
        toning = pool.submit(palette, [root / c.name for c in videos])
        voice, voice_phrases, voice_note = _voice(root, videos, music.name)
        pace = (styled.pace if styled else 1.0) * pace_scale
        made = director.plan(footage, music, seconds, voice, pace)
        flowing = pool.submit(_draft_flows, root, edit_dir, made, footage)
        band = director.title_band(_faces_under_title(root, made, footage))
        crops = _draft_crops(root, made, size) if size[1] > size[0] else {}
        flows = flowing.result()
        shadow, highlight = toning.result()
    if voice_note:
        notes.append(voice_note)
    if band != "low":
        notes.append("title in the upper third: faces fill the lower third under it")

    def rel(name: str) -> str:
        return Path(os.path.relpath(root / name, edit_dir)).as_posix()

    named = root.name if root.name.lower() not in GENERIC_FOLDER_NAMES else root.parent.name
    clips = {f.name: (rel(f.name), f.fps) for f in footage}
    captions_file = ""
    if made.voice is not None and voice is not None:
        captions_file = "captions.json"
        chosen = [asdict(p) for p in voice_phrases if p.start_s < voice.src_s + voice.length_s]
        (edit_dir / captions_file).write_bytes(json.dumps(chosen, separators=(",", ":")).encode())
    tone: dict[str, float | list[float]] = (
        styled.look if styled else dict(director.palette_look(shadow, highlight))
    )
    effects = director.sound_effects(made, director.beat_period(music))
    spoken = [(w.start_s, w.end_s) for p in voice_phrases for w in p.words]
    data = director.timeline_json(
        made, clips, rel(music.name), title or named, band, flows, captions_file, tone,
        effects, spoken, size, crops, _fills(root, [f.name for f in footage], size),
    )  # fmt: skip
    born = json.loads(data)  # every cut is born with its stable id (F-51)
    if id_ops := timeline.cut_id_ops(born):
        data = timeline.dumps(timeline.apply(born, id_ops))
    notes += vendor.ensure_assets()  # the draft loads GSAP and library type
    # Bytes: text mode on Windows would write CRLF, and patches rewrite the file as LF.
    (edit_dir / DATA_FILE).write_bytes(data.encode("utf-8"))
    page.write_bytes(director.DRAFT_HTML.read_text(encoding="utf-8").encode("utf-8"))
    # The agent's next call is `review`, whose first export is the longest wait of a session
    # (ADR-056): in the MCP server it starts now, while the agent reads this reply.
    if ahead and session.ACTIVE is not None:
        session.ACTIVE.ahead_of_time(export_pass.render, page, edit_dir / "out.mp4")
    listed = [
        f"#{i} {c.at_s:.2f}s {c.section} {c.clip} @{c.src_s:.2f}s ({c.length_s:.2f}s)"
        + (" DROP" if c.on_drop else "")
        for i, c in enumerate(made.cuts[:DRAFT_LISTED])
    ]
    if len(made.cuts) > DRAFT_LISTED:
        notes.append(f"cut_list shows {DRAFT_LISTED} of {len(made.cuts)} cuts: the rest are "
                     f"/cuts/{DRAFT_LISTED}.. in {DATA_FILE}")  # fmt: skip
    return Draft(
        path=str(page.resolve()),
        duration_s=made.duration_s,
        music=music.name,
        drops_s=list(made.drops_s),
        big_drop_s=made.big_drop_s,
        cuts=len(made.cuts),
        cut_list=listed,
        export=f'uv run kinetix export "{edit_dir.resolve().as_posix()}"',
        seconds=round(time.perf_counter() - started, 3),
        notes=notes,
        takes=[],
        compare="",
    )


# --- judging an edit: the taste linter ---------------------------------------------------

LINT_CAP = 40  # findings listed; `counts` always covers all of them


@dataclass(frozen=True, slots=True)
class Lint:
    score: int  # 0-100: 100 minus capped penalties per rule (taste.WEIGHTS)
    counts: dict[str, int]  # findings per rule, all of them
    findings: list[taste.Finding]  # worst rules first, at most LINT_CAP
    cuts: int  # cuts seen in the exported picture
    beats: int  # beats the rhythm rules used (0: skipped: no steady pulse, see notes)
    export: str  # the MP4 that was judged
    notes: list[str]


TYPE_SAMPLES = 240  # type-contrast frames measured per lint, spread over the edit


def _type_step(frames: int, fps: float) -> int:
    """Frames between type samples: ~4 a second, at most TYPE_SAMPLES over the edit."""
    return max(round(fps / 4), math.ceil(frames / TYPE_SAMPLES))


TYPE_GRID = (32, 18)  # runtime measureType's GRID_X x GRID_Y


def _face_cover(face: faces_pass.Face, cells: set[int]) -> float:
    """Share of a face's grid cells that type covers."""
    gx, gy = TYPE_GRID
    xs = range(int(face.x * gx), min(gx, math.ceil((face.x + face.w) * gx)))
    ys = range(int(face.y * gy), min(gy, math.ceil((face.y + face.h) * gy)))
    under = [y * gx + x for y in ys for x in xs]
    return sum(cell in cells for cell in under) / len(under) if under else 0.0


def _type_samples(source: Path, plan: export_pass.Plan) -> list[dict[str, Any]]:
    """Type samples (~4 per second of type on screen): contrast, where the type is and,
    at 2 Hz, how much of any face under it the type covers (faces found on the plate, the
    picture WITHOUT the type, which would hide them). Cached per export segment (its key is
    the hash of its frames' draw commands): only changed segments are measured again. A
    whole 5-minute edit re-measured after a one-segment change took 1.7 s."""
    step = _type_step(plan.frames, float(plan.fps))
    per = plan.segment_frames
    wanted: dict[int, list[tuple[int, bool]]] = {}  # segment -> (frame, wants a plate)
    for k, frame in enumerate(range(0, plan.frames, step)):
        wanted.setdefault(frame // per, []).append((frame, k % 2 == 0))  # plates at 2 Hz
    entries = {
        i: cache.entry(
            "lint",
            cache.key_of("type-samples", 5, Path(plan.segments[i]).stem,
                         [(f - i * per, plate) for f, plate in chosen]),
            ".json",
        )
        for i, chosen in wanted.items()
    }  # fmt: skip
    missing = [i for i, entry in entries.items() if not entry.is_file()]
    if missing:
        cache.folder("lint-plates")
        jobs = [job for i in missing for job in wanted[i]]
        plates = f"lint-plates/{cache.key_of('plates', jobs, time.time_ns())}"
        measured = export_pass.measure_type(source, jobs, plates)
        for sample in measured:
            plate = sample.pop("plateFile", "")
            if not plate:
                continue
            image = sheet.read_image(paths.cache_dir() / plate)
            if image is None:
                raise KinetixError(f"lint could not read its own plate image {plate}")
            found = faces_pass.detect(image)
            cells = set(sample["cells"])
            cover = max((_face_cover(f, cells) for f in found), default=0.0)
            sample["face_cover"] = round(cover, 3)
            (paths.cache_dir() / plate).unlink()  # measured: the plate has done its job
        for i in missing:
            mine = [m for m in measured if m["frame"] // per == i]
            with cache.atomic_output(entries[i]) as tmp:
                tmp.write_text(json.dumps(mine), encoding="utf-8")
    samples: list[dict[str, Any]] = []
    for i in sorted(entries):
        samples += json.loads(entries[i].read_text(encoding="utf-8"))
    return samples


@dataclass(frozen=True, slots=True)
class _Judged:
    lint: Lint
    seen: exported.Seen
    plan: export_pass.Plan
    samples: list[dict[str, Any]]  # type samples (frames with type on screen)
    beats: list[int]  # the beat grid the rules used ([] when skipped)
    drops: list[int]


def _judge(source: Path) -> _Judged:
    """Export (dirty segments only), analyse the export piecewise (only changed segments
    are decoded) and run every taste rule."""
    with session.ensured():
        return _judged(source, export_pass.render(source, source.parent / "out.mp4"))


def _judged(source: Path, done: export_pass.Rendered) -> _Judged:
    plan = done.plan
    # Three independent jobs overlap: the MP4 splice (ffmpeg; nothing here reads the file:
    # it was 1.5 s of a 5-minute edit's one-change review), the picture analysis (ffmpeg +
    # numpy) and the type samples (the browser thread).
    with ThreadPoolExecutor(max_workers=2, thread_name_prefix="kinetix-judge") as pool:
        muxing = pool.submit(export_pass.finish, done)
        seeing = pool.submit(exported.observe, plan)
        samples = _type_samples(source, plan)
        seen = seeing.result()
        broken: list[taste.Finding] = []
        flaws: list[artefact.Flaw] = []
        try:
            made = muxing.result()
            exported_to, flaws = made.path, made.flaws
        except artefact.BrokenPicture as exc:
            exported_to, flaws = str(done.out), exc.flaws
        except mp4.BrokenTiming as exc:
            # A mistimed file must never score: it is what review once gave 100 (V11-00).
            exported_to = str(done.out)
            at = exc.frame / float(plan.fps)
            broken = [taste.Finding("broken_timing", at, str(exc), exc.fix)]
        broken += [
            taste.Finding(
                flaw.rule, flaw.frame / float(plan.fps), flaw.message, artefact.FIXES[flaw.rule]
            )
            for flaw in flaws
        ]
    heard = seen.ears
    fps = float(plan.fps)
    beats: list[int] = list(heard.beat_frames) if heard else []
    drops: list[int] = list(heard.drop_frames) if heard else []
    firm: list[int] = list(heard.firm_drop_frames) if heard else []
    soft: list[int] = list(heard.soft_drop_frames) if heard else []
    notes: list[str] = []
    if not plan.audio:
        notes.append("no audio track: beats/energy skipped")
    elif heard is None:
        notes.append(f"audio tier not installed: beats/energy skipped (fix: {ears.AUDIO_FIX})")
    clarity = taste.pulse(list(heard.accent_frames) if heard else [], beats, fps)
    # Beat This! judges music itself: an even pulse (ADR-124). The onset test below is the
    # fallback without it (it called a 93 BPM song "free time" at 0.59: a 100 that never
    # checked sync, found by a cold agent, 2026-12-14).
    if heard is not None and heard.steady is not None:
        clarity = 1.0 if heard.steady else 0.0
    if len(beats) < taste.MIN_BEATS:
        notes.append(
            f"fewer than {taste.MIN_BEATS} beats heard in the export: beat and drop rules skipped"
        )
    elif clarity < taste.PULSE_MIN:
        notes.append(
            "the audio has no steady pulse (Beat This! found no even beat): speech or free "
            "time, so beat and drop rules skipped"
            if heard is not None and heard.steady is not None
            else f"the audio has no steady pulse ({clarity:.2f} of onsets on the beat grid; music "
            f"is >= {taste.PULSE_MIN}): speech or free time, so beat and drop rules skipped; "
            "music? check its beats: `kinetix analyze` on the song"
        )
        beats, drops, firm, soft = [], [], [], []
    library = frozenset(f.family for f in vendor.load_manifest().fonts)
    picture = seen.eyes
    findings = (
        taste.rhythm(picture.cuts, beats, firm, picture.motion, fps, soft)
        + taste.code(source.read_text(encoding="utf-8"), library)
        + taste.strobe([list(row) for row in picture.luma], fps)
        + taste.contrast(samples, fps)
        + taste.type_over_face(samples, fps)
        + taste.tiny_type(samples, fps)
        + broken
    )
    counts: dict[str, int] = {}
    for f in findings:
        counts[f.rule] = counts.get(f.rule, 0) + 1
    worst = sorted(findings, key=lambda f: (-taste.WEIGHTS[f.rule][0], f.time_s or 0.0))
    lint = Lint(
        score=taste.score(findings),
        counts=counts,
        findings=worst[:LINT_CAP],
        cuts=len(picture.cuts),
        beats=len(beats),
        export=exported_to,
        notes=notes,
    )
    return _Judged(lint, seen, plan, samples, beats, drops)


# --- review: one call to judge and look ----------------------------------------------------

REVIEW_FINDINGS = 8  # findings listed in a review; `counts` covers all of them
REVIEW_TILE = 400  # px at most per tile of the review sheet
# The last review of an edit, kept next to it for the Studio (B5): every finding with its
# frame, message and fix, the sheet's moments, and the project's state when it was judged.
LAST_REVIEW = f"{timeline.HIDDEN}/review.json"


@dataclass(frozen=True, slots=True)
class Review:
    score: int  # lint score 0-100 (whole edit)
    counts: dict[str, int]  # findings per rule (whole edit)
    findings: list[taste.Finding]  # in the window, worst first, at most 8
    moments: list[review_pass.Moment]  # the sheet's tiles, in time order: frame + why
    sheet: str  # PNG: the moments as a labelled grid, findings framed in red
    watched: watch_pass.Watched  # every second of the file as a viewer meets it, and its level
    heard: hear_pass.Heard | None  # what is wrong with the sound, where, and the gain that fixes it
    map: str  # PNG: the whole edit on one axis: shots, beats, drops, energy, motion, type,
    # findings, changed segments; ticks mark the sheet's moments
    changed_s: list[tuple[float, float]]  # [start, end) seconds re-rendered since last review
    directives: list[review_pass.Directive]  # a person's pending notes from the Studio
    cuts: int  # cuts seen in the exported picture (whole edit)
    beats: int  # beats the rhythm rules used (0 = skipped: no steady pulse, see notes)
    export: str  # the MP4 that was judged
    notes: list[str]
    seconds: float
    # JSON, per sampled frame with type (~4/s): box [x, y, w, h] 0..1, contrast (:1), ink and
    # plate luminance, coverage, face_cover (share of a face under it, 2/s). Numbers, not
    # sheet-gazing: where a title sits and what it hides (V11-08b).
    type: str = ""


def type_boxes(samples: list[dict[str, Any]], fps: float) -> list[dict[str, Any]]:
    """The lint's type samples as rows an agent can read. The box bounds the TYPE_GRID cells
    the type covers (a cell is type when a tenth of its samples are)."""
    gx, gy = TYPE_GRID
    rows: list[dict[str, Any]] = []
    for s in samples:
        cells = s.get("cells") or []
        xs, ys = [c % gx for c in cells], [c // gx for c in cells]
        box = (
            [round(min(xs) / gx, 3), round(min(ys) / gy, 3),
             round((max(xs) + 1 - min(xs)) / gx, 3), round((max(ys) + 1 - min(ys)) / gy, 3)]
            if cells else None
        )  # fmt: skip
        row = {"frame": s["frame"], "s": round(s["frame"] / fps, 3), "box": box,
               "coverage": round(s["coverage"], 4), "contrast": round(s["ratio"], 2),
               "ink": round(s["text"], 3), "plate": round(s["plate"], 3),
               "cap_px_1080": round(s.get("glyph", 0) * 1080)}  # fmt: skip
        if "face_cover" in s:
            row["face_cover"] = s["face_cover"]
        rows.append(row)
    return rows


def _review_key(source: Path) -> Path:
    return cache.entry("reviews", cache.key_of("review", str(source.resolve())), ".json")


NOTES_FILE = "directives.json"  # the Studio's notes for the agent (B3)
DIRECTIVES_LISTED = 12


def _box(value: object) -> tuple[float, float, float, float] | None:
    """A note's region as (x, y, w, h), or None when it has none (or a malformed one)."""
    if (
        isinstance(value, list)
        and len(value) == 4
        and all(isinstance(v, int | float) for v in value)
    ):
        x, y, w, h = (float(v) for v in value)
        return x, y, w, h
    return None


def _point(value: object) -> tuple[float, float] | None:
    """A pin's clicked point, or None for a note without one."""
    if not (isinstance(value, list) and len(value) == 2):
        return None
    x, y = value
    ok = isinstance(x, int | float) and isinstance(y, int | float)
    return (float(x), float(y)) if ok else None


def _directives(source: Path) -> list[review_pass.Directive]:
    """The notes a person left in the Studio that nobody has marked done yet, oldest first."""
    file = source.parent / NOTES_FILE
    if not file.is_file():
        return []
    doc, _ = timeline.read(file)
    notes = doc.get("notes") if isinstance(doc, dict) else None
    pending = [
        review_pass.Directive(
            i=i,
            frame=int(n["frame"]),
            cut=int(n.get("cut", -1)),
            text=str(n.get("text", ""))[:300],
            region=_box(n.get("region")),
            when=str(n.get("when", "")),
            kinds=tuple(str(k) for k in n.get("kinds") or ()),
            point=_point(n.get("point")),
            until=int(n["until"]) if isinstance(n.get("until"), int) else None,
            look=str(n["look"]) if n.get("look") else None,
        )
        for i, n in enumerate(notes if isinstance(notes, list) else [])
        if isinstance(n, dict) and not n.get("done") and "frame" in n
    ]
    return pending[:DIRECTIVES_LISTED]


def _timeline_starts(source: Path, fps: float) -> list[tuple[int, int]]:
    """(edit frame, index) of the timeline's cuts (`cuts[i].at` seconds), sorted by frame;
    [] when the edit has no timeline.json with cuts (free-form code)."""
    data = source.parent / DATA_FILE
    if not data.is_file():
        return []
    doc, _ = timeline.read(data)
    cuts = doc.get("cuts") if isinstance(doc, dict) else None
    if not isinstance(cuts, list):
        return []
    return sorted(
        (round(float(c["at"]) * fps), i)
        for i, c in enumerate(cuts)
        if isinstance(c, dict) and "at" in c
    )


def review(edit: str, start: int = 0, end: int = 0) -> Review:
    """Export, watch, listen and judge in ONE call (only changed 1 s segments render; out.mp4 is
    the deliverable). Look at every picture in `watched.sheets`: the whole film, each second under
    what EDIT_PLAN.md promised there; `watched` also names dead, flat, repeated and unplanned
    seconds and the loudness fix. `heard` is your ears: words buried by music, a hit off its
    picture, a join off the beat, holes, clipping, each with the change to make. `findings`:
    off-beat cuts, dead drops, unreadable type, type over faces, strobing, each with a fix;
    `sheet` shows them framed red. `map`: the edit on one axis. "cut #i" and each moment's `cut`
    are /cuts/i in timeline.json. `directives`: what a person asked for in the Studio (their
    frame first on the sheet, their box outlined): do it, then patch file="directives.json"
    /notes/<i>/done = true and /notes/<i>/reply. `changed_s`: what re-rendered. start/end: edit
    frames to focus on. Cost: first = a full export; after a patch ~2-6 s.
    """
    started = time.perf_counter()
    source = project.locate(Path(edit))
    # The files as judged: a change after this makes the kept review stale (LAST_REVIEW).
    judged_state = project.fingerprint(source, exclude=source.parent / "out.mp4")
    judged = _judge(source)
    plan, picture = judged.plan, judged.seen.eyes
    frames, fps = plan.frames, float(plan.fps)
    lo, hi = max(0, start), end if 0 < end <= frames else frames
    if lo >= hi:
        raise KinetixError(f"empty window {start}..{end}", fix=f"use 0 <= start < end <= {frames}")
    # Every finding (not only the listed ones), on the frame grid.
    every = [(round(f.time_s * fps), f.rule) for f in judged.lint.findings if f.time_s is not None]
    type_frames = [int(sample["frame"]) for sample in judged.samples]
    type_spans = review_pass.spans(type_frames, _type_step(frames, fps))
    starts = _timeline_starts(source, fps)
    names = review_pass.cut_names(picture.cuts, starts)
    asked = _directives(source)
    moments = [
        replace(m, cut=review_pass.cut_at(m.frame, starts))
        for m in review_pass.pick_moments(
            frames=frames,
            window=(lo, hi),
            findings=every,
            drops=judged.drops,
            cuts=picture.cuts,
            cut_names=names,
            type_spans=type_spans,
            directives=asked,
        )
    ]
    memo = _review_key(source)
    before: list[str] = []
    if memo.is_file():
        before = list(json.loads(memo.read_text(encoding="utf-8")))
    changed = review_pass.changed_ranges(before, plan.segments, plan.segment_frames, frames)
    with cache.atomic_output(memo) as tmp:
        tmp.write_text(json.dumps(plan.segments), encoding="utf-8")

    picture_key = cache.key_of("export-picture", plan.segments)
    columns = 4 if plan.width >= plan.height else 6
    chosen = [m.frame for m in moments]
    labels = [
        f"{m.frame}  {m.frame / fps:.2f}s  {m.why.removeprefix('finding: ')}" for m in moments
    ]
    sheet_path = sheet.build(
        picture_key,
        chosen,
        labels,
        lambda width: exported.tiles(plan, chosen, width),
        columns=columns,
        widest=REVIEW_TILE,
        marked=frozenset(i for i, m in enumerate(moments) if m.flagged),
        regions={
            k: [n.region for n in asked if n.region and n.frame == m.frame]
            for k, m in enumerate(moments)
            if m.why.startswith("note ")
        },
    )
    heard = judged.seen.ears
    image = review_pass.draw_map(
        frames=frames,
        fps=fps,
        cuts=picture.cuts,
        cut_names=names,
        beats=judged.beats,
        drops=judged.drops,
        energy=list(heard.energy) if heard else [],
        motion=picture.motion,
        type_spans=type_spans,
        findings=every,
        changed=changed,
        moments=moments,
    )
    drawn = (every, changed, chosen, type_spans, names)
    map_key = cache.key_of("map", picture_key, plan.audio, *drawn)
    map_path = cache.entry("sheets", map_key, ".png")
    if not map_path.is_file():
        ok, encoded = cv2.imencode(".png", image)
        if not ok:
            raise KinetixError("could not encode the edit map")
        with cache.atomic_output(map_path) as tmp:
            tmp.write_bytes(encoded.tobytes())
    inside = [f for f in judged.lint.findings if f.time_s is None or lo <= f.time_s * fps < hi]
    notes = list(judged.lint.notes)
    if not before:
        notes.append("first review of this edit: `changed_s` starts with the next one")
    if stale := review_pass.plan_note(source.parent):
        notes.append(stale)
    _keep_review(source, judged_state, judged.lint, moments, fps, str(sheet_path), str(map_path))
    worst = inside[0] if inside else None
    review_pass.checkpoint(source.parent, [
        f"- reviewed {time.strftime('%Y-%m-%d %H:%M')}: score {judged.lint.score}, "
        f"{sum(judged.lint.counts.values())} findings {dict(judged.lint.counts)}",
        f"- export: {judged.lint.export} ({frames} frames, {judged.lint.cuts} cuts)",
        f"- open notes from the Studio: {len(asked)}",
        f"- next: {worst.message} (fix: {worst.fix})" if worst else "- next: no findings",
        *(f"- {n}" for n in notes if n.startswith(("no EDIT_PLAN", "EDIT_PLAN"))),
    ])  # fmt: skip
    boxes = type_boxes(judged.samples, fps)
    type_path = cache.entry("lint", cache.key_of("type-boxes", boxes), ".json")
    if not type_path.is_file():
        with cache.atomic_output(type_path) as tmp:
            tmp.write_text(json.dumps(boxes, separators=(",", ":")), encoding="utf-8")
    plan_file = source.parent / review_pass.PLAN_FILE
    intent = plan_file.read_text(encoding="utf-8") if plan_file.is_file() else ""
    return Review(
        score=judged.lint.score,
        counts=judged.lint.counts,
        findings=inside[:REVIEW_FINDINGS],
        moments=moments,
        sheet=str(sheet_path),
        watched=watch_pass.watch(plan, Path(judged.lint.export), intent),
        heard=_heard(source, plan, Path(judged.lint.export), intent),
        map=str(map_path),
        changed_s=[(round(a / fps, 2), round(b / fps, 2)) for a, b in changed[:20]],
        directives=asked,
        cuts=judged.lint.cuts,
        beats=judged.lint.beats,
        export=judged.lint.export,
        notes=notes,
        seconds=round(time.perf_counter() - started, 3),
        type=str(type_path),
    )


HEAR_MAX_S = 300  # every placed sound is rebuilt in memory: ~0.4 MB a second each


def _heard(source: Path, plan: export_pass.Plan, film: Path, intent: str) -> hear_pass.Heard | None:
    """The export's sound judged against the edit's own k.audio calls; None when it has none."""
    fps = float(plan.fps)
    if not plan.tracks or plan.frames / fps > HEAR_MAX_S:
        return None
    placed = hear_pass.placed_from_tracks(plan.tracks, source.parent, fps)
    frames = exported.film(plan).astype(np.float32), fps
    return hear_pass.hear(film, placed, hear_pass.spoken(placed), intent, frames)


def _keep_review(
    source: Path,
    state: str,
    lint: Lint,
    moments: list[review_pass.Moment],
    fps: float,
    sheet_path: str,
    map_path: str,
) -> None:
    """Write LAST_REVIEW: what the Studio draws as markers (B5). Findings in time order
    (the code's own, with no time, last), each on its frame, at most LINT_CAP of them."""
    timed = sorted(lint.findings, key=lambda f: (f.time_s is None, f.time_s or 0.0))
    kept = {
        "state": state,
        "score": lint.score,
        "counts": lint.counts,
        "findings": [
            {
                "frame": None if f.time_s is None else round(f.time_s * fps),
                "rule": f.rule,
                "message": f.message,
                "fix": f.fix,
            }
            for f in timed
        ],
        "moments": [{"frame": m.frame, "why": m.why, "cut": m.cut} for m in moments],
        "sheet": sheet_path,
        "map": map_path,
    }
    with cache.atomic_output(source.parent / LAST_REVIEW) as tmp:
        tmp.write_bytes(json.dumps(kept, separators=(",", ":")).encode("utf-8"))


def render_frames(edit: str, frames: str, columns: int = 4) -> FrameSheet:
    """Look at an edit's frames WITHOUT exporting, from the same render path as
    export. frames: '12,40-60:5,90' (edit frames, max 48) -> one labelled grid; ONE frame
    comes back alone at full output size. When: while writing code, before an export
    exists; once it exports, `review` shows the frames that matter. ~70 ms a frame warm.
    """
    source = project.locate(Path(edit))
    asked = sheet.parse_frames(frames, 1 << 30)  # the page checks the range
    if len(asked) == 1:
        png, info = export_pass.render_frame(source, asked[0])
        return FrameSheet(str(png), asked, 1, int(info["width"]), int(info["height"]))
    path, chosen = export_pass.render_sheet(source, frames, columns)
    return FrameSheet(str(path), chosen, min(columns, len(chosen)), *sheet.png_size(path))


# --- edit data: patch, undo, variants ---------------------------------------------------

DATA_FILE = "timeline.json"
PATCH_PATHS = 40  # paths listed in a patch reply; `ops` counts them all
MAX_VARIANTS = 4


@dataclass(frozen=True, slots=True)
class Patched:
    file: str  # the data file that changed
    rev: int  # the edit's log revision after this patch: pass it as base_rev next time
    ops: int  # concrete ops applied (a [selector] op counts once per item it selected)
    paths: list[str]  # the JSON pointers they touched, in order (first 40)
    before: str  # content keys: `undo` returns to `before`
    after: str
    changed: bool  # False: the ops left the data as it was (nothing logged)
    seconds: float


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


def timeline_beats(doc: timeline.Json, data_file: Path) -> list[float]:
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


def _data_file(edit: str, file: str) -> Path:
    source = project.locate(Path(edit))
    target = (source.parent / file).resolve()
    if source.parent not in target.parents:
        raise KinetixError(f"{file} is outside the edit folder", fix="a path relative to edit.html")
    return target


def patch(
    edit: str, ops: str, file: str = DATA_FILE, author: str = "agent", base_rev: int = -1
) -> Patched:
    """Change an edit's data instead of rewriting files: ops is a JSON Patch list,
    e.g. [{"op": "replace", "path": "/cuts/3/src", "value": 2.5}, {"op": "remove", "path":
    "/drops/2"}]; add/remove/replace (keeps the JSON type)/test (fails if the value is not
    what you read). Many items at once: a [selector] in the path, e.g. "/cuts/[drops]/whip",
    "/cuts/[2-5,9]/speed/0/1", [all], [every:4], [section:run], [clip:x.mp4], [beats:4].
    All ops apply or none; logged with an author ("agent"/"you"; `undo` walks back your
    own). base_rev: the `rev` you read; later changes elsewhere are rebased over, the same
    data is a conflict. ~10 ms; then `review`. A vertical draft's cut whose
    clip/src/speed/length changes gets its crop recomputed (in `paths`).
    """
    started = time.perf_counter()
    target = _data_file(edit, file)
    # One lock from the read to the write: selectors and crops are expanded against the
    # data the change lands on, never a copy another writer has moved since (F-10).
    with timeline.locked(target.parent):
        timeline.recover(target)
        doc, _ = timeline.read(target)
        concrete = timeline.expand(
            doc, timeline.parse_ops(ops), lambda: timeline_beats(doc, target)
        )
        if file == DATA_FILE:
            concrete += _recrop_ops(target.parent, doc, concrete)
            if timeline.uses_ids(doc):  # a cut a patch adds gets its id in the same change
                concrete += timeline.cut_id_ops(timeline.apply(doc, concrete))
        done = timeline.append(target, concrete, author=author, base_rev=base_rev)
    return Patched(
        file=str(target),
        rev=done.rev,
        ops=len(concrete),
        paths=[str(op.get("path")) for op in concrete[:PATCH_PATHS]],
        before=done.before,
        after=done.after,
        changed=done.changed,
        seconds=round(time.perf_counter() - started, 4),
    )


@dataclass(frozen=True, slots=True)
class Undone:
    file: str
    done: bool  # False: nothing to undo (or redo)
    restored: str  # content key now in the file
    previous: str  # content key it had ("" when nothing was done)
    rev: int  # the log's revision now


def undo(edit: str, file: str = DATA_FILE, redo: bool = False, author: str = "agent") -> Undone:
    """Undo YOUR latest change to an edit's data file (default timeline.json; author
    "agent", the Studio's person is "you"): a person's later edits stay. Call again to go
    further back; redo=True re-applies your latest undo. If someone changed the same data
    since, it is a conflict naming it. ~ms; then `review`.
    """
    target = _data_file(edit, file)
    moved = timeline.step_back(target, redo=redo, author=author)
    if moved is None:
        _, text = timeline.read(target)
        rev = timeline.head_rev(target.parent)
        return Undone(str(target), False, timeline.digest(text), "", rev)
    return Undone(str(target), True, moved.after, moved.before, moved.rev)


@dataclass(frozen=True, slots=True)
class CacheReport:
    folder: str
    mb: float  # the whole cache now
    kinds: list[cache.Usage]  # biggest first
    deleted: int  # files pruned by this call (0 without prune)
    freed_mb: float
    kept_segments: int  # segments of current exports that prune never touches


def cache_budget(prune: str = "") -> CacheReport:
    """The content cache (.kinetix-cache): size per kind. prune="10GB" deletes the least
    recently used entries until it fits, never a current export's segments (the next
    one-change re-export stays fast) nor anything written in the last 2 minutes. Every
    entry is rebuilt on demand, so pruning loses time, never work. ~1 s per 10K files.
    """
    deleted = freed = 0
    if prune:
        deleted, freed, _ = cache.prune(cache.parse_size(prune))
    kinds = cache.usage()
    return CacheReport(
        str(paths.cache_dir()), round(sum(k.mb for k in kinds), 1), kinds[:12], deleted,
        round(freed / 2**20, 1), len(cache.protected()),
    )  # fmt: skip


@dataclass(frozen=True, slots=True)
class Variants:
    sheet: str  # PNG: one row per value (labelled), one column per frame
    values: list[str]  # as JSON, in row order
    frames: list[int]
    seconds: float


def _variant_page(source: Path, file: str, data_path: str) -> str:
    """edit.html with every reference to the data file pointed at a variant of it."""
    html_text = source.read_text(encoding="utf-8")
    name = re.escape(file)
    swapped, count = re.subn(rf"(?<![\w./-]){name}(?![\w])", data_path, html_text)
    if not count:
        raise KinetixError(
            f"{source.name} never reads {file}, so its variants would all look the same",
            fix=f'load it: <script src="/__kinetix/json?src={file}&as=TIMELINE"></script>',
        )
    return swapped


def variants(edit: str, path: str, values: str, frames: str, file: str = DATA_FILE) -> Variants:
    """Decide in one look instead of patching and reviewing in turn: renders 2-4
    values of ONE data path side by side. path: a JSON pointer ("/look/grain",
    "/cuts/4/src"); values: a JSON list ("[0.02, 0.06]"); frames: edit frames ('120,300')
    (values x frames <= 48). Writes nothing: `patch` the row you pick. ~0.3 s a value +
    ~70 ms a tile, warm.
    """
    started = time.perf_counter()
    source = project.locate(Path(edit))
    target = _data_file(edit, file)
    try:
        chosen_values = json.loads(values)
    except json.JSONDecodeError as exc:
        raise KinetixError(f"values is not JSON: {exc}", fix='e.g. "[0.02, 0.06, 0.12]"') from exc
    if not isinstance(chosen_values, list):
        raise KinetixError("values must be a JSON list", fix='e.g. "[0.02, 0.06, 0.12]"')
    if not 1 <= len(chosen_values) <= MAX_VARIANTS:
        raise KinetixError(
            f"{len(chosen_values)} values: 1-{MAX_VARIANTS} side by side read best",
            fix="split them over two calls",
        )
    doc, _ = timeline.read(target)
    hidden = source.parent / timeline.HIDDEN / "variants"
    hidden.mkdir(parents=True, exist_ok=True)
    pages: list[Path] = []
    try:
        for value in chosen_values:
            text = timeline.dumps(
                timeline.apply(doc, [{"op": "replace", "path": path, "value": value}])
            )
            key = timeline.digest(text)
            (hidden / f"{key}.json").write_bytes(text.encode("utf-8"))
            relative = f"{timeline.HIDDEN}/variants/{key}.json"
            # A sibling of edit.html, so its relative media paths still resolve.
            page = source.parent / f"{timeline.HIDDEN}-variant-{key}.html"
            page.write_bytes(_variant_page(source, file, relative).encode("utf-8"))
            pages.append(page)
        count = len(sheet.parse_frames(frames, 1 << 30))
        if count * len(pages) > sheet.MAX_TILES:
            raise KinetixError(
                f"{len(pages)} values x {count} frames > {sheet.MAX_TILES} tiles",
                fix="fewer frames per variant",
            )
        # Tiles as wide as the sheet allows (texture, grain and type need pixels).
        width = sheet.fit(count, widest=800)
        tiles, chosen, rate = export_pass.render_rows(pages, frames, width)
    finally:
        for page in pages:
            page.unlink(missing_ok=True)
    shown = [json.dumps(v) for v in chosen_values]
    labels = [f"{v[:24]}  {f}  {f / rate:.2f}s" for v in shown for f in chosen]
    # Keyed by the pictures themselves: everything that can change one is in it (F-43: the same
    # values in a changed edit.html came back as the old sheet).
    shot = hashlib.sha256(tiles.tobytes()).hexdigest()
    key = cache.key_of("variants", [p.name for p in pages], chosen, shot)
    grid = sheet.build(
        key, chosen * len(pages), labels, lambda _w: tiles, columns=len(chosen), widest=width
    )
    return Variants(
        sheet=str(grid),
        values=shown,
        frames=chosen,
        seconds=round(time.perf_counter() - started, 3),
    )


# --- captions: what was said, as phrases a viewer can read --------------------------------


CAPTION_PREVIEW = 6  # phrases shown in the response (~90 chars a word); the rest is in `path`


@dataclass(frozen=True, slots=True)
class Captions:
    path: str  # JSON list of every phrase in the window: load it with k.data(...)
    phrase_count: int  # in the window
    word_count: int  # whole clip
    preview: list[captions_pass.Phrase]  # the first few, to see the shape and the timing
    notes: list[str]
    seconds: float


def captions(
    src: str, out: str = "", start: int = 0, end: int = 0, max_chars: int = 32,
    song: bool = False, lyrics: str = "",
) -> Captions:  # fmt: skip
    """What a clip or audio file (a vocal stem too) says, as readable caption phrases (balanced
    lines <= max_chars, no line ending on "and"/"the"), each word timed in clip SECONDS. All phrases
    go to a JSON file (`out`, e.g. "my-edit/captions.json"); the reply previews a few. start/end:
    clip frames. Cost: whisper, ~1 min of speech/s on the GPU, then cached. song=true: lyrics of
    music, even loud (vocals separated; heard by Gemini when GEMINI_API_KEY is set, else Qwen3-ASR;
    ~14 s/min first; `notes` says who heard them). lyrics="<confirmed text or .txt path>" (with
    song=true): THOSE words, force-aligned on the vocal stem (the published text you checked;
    `notes` names any word the aligner could not place). In the edit: `const lines =
    k.data('captions.json')`; per frame `K.captionInto(el, K.caption(seconds, lines.value))`.
    """
    started = time.perf_counter()
    notes: list[str] = []
    if lyrics and not song:
        raise KinetixError("lyrics= aligns sung words", fix="add song=true")
    if song:  # music: the lyrics pass separates the vocals first (plain speech: analyze)
        info = media.probe(Path(src))
        fps = info.video.fps if info.video else Fraction(100)
        if lyrics:
            heard, missing = lyrics_pass.transcribe_confirmed(Path(src), lyrics)
            if missing:
                gone = " ".join(missing[:12])
                notes.append(f"{len(missing)} confirmed word(s) the aligner could not place: "
                             f"{gone}: time them by hand on the stem")  # fmt: skip
        else:
            heard = lyrics_pass.transcribe(Path(src))
        words = [ears.Word(round(a * fps), max(round(a * fps) + 1, round(b * fps)), w)
                 for a, b, w in heard.words]  # fmt: skip
        frames = round(info.duration_s * fps)
        stamp = f"{info.sha256}-lyrics-{cache.key_of(lyrics) if lyrics else ''}"
        notes.append(f"lyrics of {Path(src).name} ({heard.language}); vocals stem: {heard.vocals}")
        remote = heard.heard_by.startswith("gemini")
        sent = "; its vocals went to Google, not stored" if remote else ""
        notes.append(f"heard by {heard.heard_by}{sent}: confirm the words before painting them")
    else:
        seen = analyze(src, words=True)
        full = json.loads(Path(seen.path).read_text(encoding="utf-8"))
        fps = Fraction(int(full["fps"][0]), int(full["fps"][1]))
        words = [ears.Word(**w) for w in full.get("words") or []]
        frames, stamp = seen.frames, seen.path
        notes += list(seen.notes)
    if not words:
        notes.append("no words found: no phrases (song=true for music with vocals)")
    first = max(0, start)
    last = frames if end <= 0 else end
    window = [w for w in words if w.end_frame > first and w.start_frame < last]
    found = captions_pass.phrases(window, fps, max_chars=max_chars)
    key = cache.key_of("captions", stamp, first, last, max_chars)
    path = cache.entry("captions", key, ".json")
    with cache.atomic_output(path) as tmp:
        tmp.write_text(json.dumps([asdict(p) for p in found], separators=(",", ":")), "utf-8")
    return Captions(
        path=_copied(str(path), out) if out else str(path),
        phrase_count=len(found),
        word_count=len(words),
        preview=found[:CAPTION_PREVIEW],
        notes=notes,
        seconds=round(time.perf_counter() - started, 3),
    )


# --- talk: a talking clip made tight ---------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Talk:
    path: str  # the cut clip: one continuous video with its sound
    plan: str  # JSON beside it: {segments: [{at, src, end}] (s), captions: [...] in EDIT seconds}
    segments: int
    source_s: float  # the windows' length
    edit_s: float  # what is left
    dropped_words: int  # fillers and stutters
    preview: str  # the first words as they now run
    notes: list[str]
    seconds: float


def talk(
    src: str, out: str, windows: str = "", max_gap: float = 0.3, pad: float = 0.08,
    max_chars: int = 32,
) -> Talk:  # fmt: skip
    """A talking recording (podcast, interview, vlog) cut tight into one clip: windows =
    "40-52.5; 12-18" (source seconds, in the order to PLAY them: open on the best line; "" = all);
    pauses over `max_gap` s, fillers (um, uh) and stutters go, every cut in the quietest 10 ms
    within `pad` of a word. Writes `out` (talk.mp4; .wav for a
    sound-only source) and talk.json beside it: the segments and the
    captions in the CUT clip's seconds. In the edit: `k.video('talk.mp4')` + `k.audio('talk.mp4')`,
    `K.caption(s.t, data.value.captions)`; `segments[i].at` are the jump cuts (punch in on
    alternate ones, or cover them). `rotoscope` and `depth` take the clip as is. Cost: whisper
    once per recording (cached), then ~1 s per 5 s of clip."""
    started = time.perf_counter()
    target = Path(out)
    picture = media.probe(Path(src)).video is not None
    wanted = ".mp4" if picture else ".wav"
    if target.suffix.lower() != wanted:
        raise KinetixError(f"talk: out must be a {wanted} path, not {out!r}",
                           fix=f"out='my-edit/talk{wanted}'")  # fmt: skip
    seen = analyze(src, words=True)
    full = json.loads(Path(seen.path).read_text(encoding="utf-8"))
    fps = Fraction(int(full["fps"][0]), int(full["fps"][1]))
    words = [(w["text"], float(w["start_frame"] / fps), float(w["end_frame"] / fps))
             for w in full.get("words") or []]  # fmt: skip
    asked = talk_pass.read_windows(windows, float(seen.frames / fps))
    rms = talk_pass.rms_curve(ears.decode_mono(Path(src)), ears.SAMPLE_RATE)
    segs, moved, dropped = talk_pass.tighten(words, rms, asked, max_gap, pad, fps)
    ms = [ears.Word(round(a * 1000), max(round(a * 1000) + 1, round(b * 1000)), text)
          for text, a, b in moved]  # fmt: skip
    phrases = captions_pass.phrases(ms, Fraction(1000), max_chars=max_chars)
    record = {"segments": [asdict(s) for s in segs], "captions": [asdict(p) for p in phrases]}
    plan = target.with_suffix(".json")
    with cache.atomic_output(plan) as tmp:
        tmp.write_text(json.dumps(record, separators=(",", ":")), "utf-8")
    with cache.atomic_output(target) as tmp:
        talk_pass.bake(Path(src), segs, tmp, picture)
    source_s = round(sum(b - a for a, b in asked), 3)
    edit_s = round(sum(s.end - s.src for s in segs), 3)
    notes = [f"{len(segs)} segments: {source_s:.1f} s -> {edit_s:.1f} s "
             f"({100 * (1 - edit_s / max(source_s, 1e-6)):.0f} % air and fillers cut)"]  # fmt: skip
    if len(segs) / max(edit_s, 1e-6) > 1.2:
        notes.append("more than 1.2 jump cuts/s: raise max_gap or cover cuts with B-roll/punch-ins")
    return Talk(
        path=str(target.resolve()), plan=str(plan.resolve()), segments=len(segs),
        source_s=source_s, edit_s=edit_s, dropped_words=dropped,
        preview=" ".join(text for text, _, _ in moved[:16]), notes=notes,
        seconds=round(time.perf_counter() - started, 3),
    )  # fmt: skip


# --- voice: a narrator when there is none -------------------------------------------------


@dataclass(frozen=True, slots=True)
class Voice:
    path: str  # the WAV (48 kHz stereo): k.audio('vo.wav', { at })
    captions: str  # its words in captions.json form (seconds from the WAV's start)
    length_s: float
    lines: list[voice_pass.Line]  # each script line's first-word start / last-word end, WAV s
    notes: list[str]
    seconds: float


def voice(
    text: str, out: str, voice: str = "af_heart", speed: float = 1.0, gap: float = 0.3,
    max_chars: int = 32,
) -> Voice:  # fmt: skip
    """Voice-over spoken offline (Kokoro-82M) from a script (`text`: the words themselves, or a
    .txt file's path): one breath per line, `gap` s after each (a blank line = one more gap), or
    "@7.2 Now, squeeze the Earth." to have that line's first word at 7.2 s: the whole narration in
    one call, already on its pictures.
    Writes `out` (e.g. "my-edit/vo.wav") and its words beside it (`vo.captions.json`, word times
    exact from synthesis, no ASR). Voices: af_heart (warm
    woman), af_bella (bright: ads), am_michael (calm man: explainers), am_fenrir (deep: trailers),
    bm_george (British narrator), bf_emma. Cost: ~1 s per 10 s of speech, then cached. In the edit:
    `k.audio('vo.wav', { at })`, cut on `lines` (+ at), `K.caption(s - at, k.data(...).value)`."""
    started = time.perf_counter()
    spoken = voice_pass.speak(text, voice=voice, speed=speed, gap=gap)
    ms = Fraction(1000)
    words = [ears.Word(round(a * 1000), max(round(a * 1000) + 1, round(b * 1000)), t)
             for t, a, b in spoken.words]  # fmt: skip
    found = captions_pass.phrases(words, ms, max_chars=max_chars)
    target = Path(out)
    if target.suffix.lower() != ".wav":
        raise KinetixError(
            f"voice: out must be a .wav path, not {out!r}", fix="out='my-edit/vo.wav'"
        )
    path = _copied(str(spoken.wav), out)
    side = target.with_suffix(".captions.json")
    with cache.atomic_output(side) as tmp:
        tmp.write_text(json.dumps([asdict(p) for p in found], separators=(",", ":")), "utf-8")
    speaking = sum(line.end_s - line.start_s for line in spoken.lines)  # placed lines leave gaps
    notes = [f"{len(words)} words in {speaking:.1f} s of speech "
             f"({len(words) / max(speaking, 1e-6):.1f} words/s; 2.5-3.2 reads best)"]  # fmt: skip
    return Voice(
        path=path,
        captions=str(side.resolve()),
        length_s=spoken.length_s,
        lines=spoken.lines,
        notes=notes,
        seconds=round(time.perf_counter() - started, 3),
    )


# --- faces: where the people are -----------------------------------------------------------

FACE_FRAMES_CAP = 60  # ~30 ms each at 720p on the CPU: a bounded look, not a pass


@dataclass(frozen=True, slots=True)
class FrameFaces:
    frame: int
    time_s: float
    faces: list[faces_pass.Face]  # largest first; x, y, w, h in 0..1 of the frame


@dataclass(frozen=True, slots=True)
class Faces:
    frames: list[FrameFaces]
    seconds: float


def faces(src: str, frames: str) -> Faces:
    """Where faces are in chosen frames of any video: boxes in 0..1 (x, y = top-left),
    largest first, with a confidence. frames: '0-300:30,450' (max 60). When: keeping titles
    and captions off faces (review flags type over a face), framing a punch-in on one.
    ~30 ms a frame (CPU), cached.
    """
    started = time.perf_counter()
    info, video, proxy = _look_source(src, 720)
    count = proxy.frames if proxy else video.frames
    chosen = sheet.parse_frames(frames, count)
    if len(chosen) > FACE_FRAMES_CAP:
        raise KinetixError(
            f"{len(chosen)} frames asked; faces looks at {FACE_FRAMES_CAP} at most",
            fix="pass a sparser spec, e.g. '0-3000:60'",
        )
    found: list[FrameFaces] = []
    for frame in chosen:
        key = cache.key_of(
            "faces", faces_pass.MODEL, info.sha256, proxy.path if proxy else "", frame
        )
        memo = cache.entry("faces", key, ".json")
        if memo.is_file():
            boxes = [faces_pass.Face(**f) for f in json.loads(memo.read_text(encoding="utf-8"))]
        else:
            shot = _frame_png(src, frame)
            image = sheet.read_image(Path(shot.path))
            if image is None:
                raise KinetixError(f"cannot read frame {frame} of {Path(src).name}")
            boxes = faces_pass.detect(image)
            with cache.atomic_output(memo) as tmp:
                tmp.write_text(json.dumps([asdict(b) for b in boxes]), encoding="utf-8")
        found.append(FrameFaces(frame, round(frame / float(video.fps), 4), boxes))
    return Faces(found, round(time.perf_counter() - started, 3))


@dataclass(frozen=True, slots=True)
class Found:
    id: str  # pass to fetch(id=...) to download
    title: str
    seconds: float  # 0 for images
    size: str  # "1920x1080" ("" for audio)
    licence: str  # pexels | pixabay | cc0 | pdm: free, no credit owed; by: CC BY, credit owed
    author: str


@dataclass(frozen=True, slots=True)
class Fetched:
    provider: str
    found: list[Found]  # a search's hits (empty after a download)
    path: str  # a download: relative to the folder, use it as-is in the edit
    credit: str  # the line appended to the folder's CREDITS.txt
    cached: bool
    notes: list[str]
    seconds: float
    sheet: str = ""  # a search's previews as one labelled PNG: LOOK, then download the best


def fetch(
    edit: str,
    query: str = "",
    kind: str = "video",
    id: str = "",
    provider: str = "",
    seconds: float = 0.0,
    attribution: bool = False,
) -> Fetched:
    """Stock footage, photos and sound effects. query -> up to 12 hits (kind video|image|audio,
    seconds = at most this long); then id=<a hit's id> downloads it into edit's folder (or a
    clips folder before `draft`) as assets/<provider>/..., credited in CREDITS.txt. CC0, PD,
    Pexels/Pixabay licences only. No key needed (Wikimedia Commons, Openverse,
    provider=archive); KINETIX_PEXELS_KEY etc. add Pexels... Image searches return `sheet`:
    the previews in one PNG, look before downloading (largest wins only if it is the best
    picture). attribution=true adds CC BY (Blender films, most good Commons photos; the credit
    must ship with the video). Cached 24 h; prefer sfx:<kind> / music:<mood> for sound (offline).
    """
    started = time.perf_counter()
    root = Path(edit)
    folder = root.parent if root.is_file() else root
    if not folder.is_dir():
        raise KinetixError(f"no folder at {edit}", fix="pass an edit's folder or a clips folder")
    if id:
        got = fetch_pass.download(id, folder.resolve())
        notes = []
        if got.width:
            listed = f" (listed {got.hit.width}x{got.hit.height})" if (got.width, got.height) != (
                got.hit.width, got.hit.height) else ""  # fmt: skip
            notes.append(f"delivered {got.width}x{got.height}{listed}")
            if min(got.width, got.height) < 1080:
                notes.append("under 1080 px on its short side: soft as a full 1080p frame; "
                             "use it small or in depth, or fetch a sharper one")  # fmt: skip
        return Fetched(
            provider=got.hit.id.split(":", 1)[0],
            found=[],
            path=got.path.relative_to(folder.resolve()).as_posix(),
            credit=got.credit,
            cached=got.cached,
            notes=notes,
            seconds=round(time.perf_counter() - started, 3),
        )
    result = fetch_pass.search(query, kind, provider, seconds, attribution)
    found = [
        Found(
            id=h.id,
            title=h.title[:60],
            seconds=h.seconds,
            size=f"{h.width}x{h.height}" if h.width else "",
            licence=h.licence,
            author=h.author[:40],
        )
        for h in result.hits
    ]
    previews = fetch_pass.contact_sheet(result.hits)
    return Fetched(
        provider=result.provider,
        found=found,
        path="",
        credit="",
        cached=result.cached,
        notes=result.notes,
        seconds=round(time.perf_counter() - started, 3),
        sheet=str(previews) if previews else "",
    )


@dataclass(frozen=True, slots=True)
class Gathered:
    files: list[str]  # "#n path (size)", n as on the sheet; paths relative to the edit
    sheet: str  # PNG of every file that has a picture: look, keep what earns its place
    notes: list[str]
    seconds: float


def gather(
    edit: str, wants: str, kind: str = "image", take: int = 2, attribution: bool = True
) -> Gathered:
    """Everything a film needs from the world, in ONE call: wants = things separated by ";"
    ("tin robot; alarm clock; crumpled paper texture"), kind image|video|audio. Finds and
    downloads the best `take` of each (Wikimedia, Openverse, Archive; CC0, PD and CC BY, all
    credited in CREDITS.txt) into <edit>/assets/ and returns one picture of them all. Sounds come
    as .wav from their attack, at the same level as `sfx:`. Plain two
    word wants find most. attribution=false: only what needs no credit. `fetch` searches one
    thing at a time, with a choice of hits. ~1-3 s a want, then cached.
    """
    started = time.perf_counter()
    asked = [want.strip() for want in wants.split(";") if want.strip()]
    if not 0 < len(asked) <= fetch_pass.WANTS:
        raise KinetixError(
            f"{len(asked)} wants", fix=f'1 to {fetch_pass.WANTS}, e.g. "tin robot; alarm clock"'
        )
    folder = Path(edit).resolve()
    folder.mkdir(parents=True, exist_ok=True)
    got, notes = fetch_pass.gather(asked, kind, folder, max(1, min(take, 4)), attribution)
    pictures = fetch_pass.contact_sheet([file.hit for file in got])
    return Gathered(
        files=[
            f"#{n} {file.path.relative_to(folder).as_posix()}"
            + (f" ({file.width}x{file.height})" if file.width else "")
            + (f" ({file.hit.seconds:g} s)" if file.hit.seconds else "")
            for n, file in enumerate(got, 1)
        ],
        sheet=str(pictures) if pictures else "",
        notes=notes,
        seconds=round(time.perf_counter() - started, 3),
    )
