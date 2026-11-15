"""The capability functions. This module IS the product surface.

Each function: primitives in, frozen dataclass out, no printing, idempotent through the
content-addressed cache. `kinetix.capabilities` turns each one into both a CLI command and
an MCP tool, so the docstrings below are what humans read in `--help` and what agents read
as tool descriptions. Write them for someone who has never seen the code.
"""

from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from kinetix import cache, ears, edit, eyes, media
from kinetix import export as export_pass
from kinetix import timeline as timeline_model
from kinetix import proxy as proxy_pass
from kinetix.errors import KinetixError
from kinetix.export import Export
from kinetix.eyes import Shot
from kinetix.media import FFMPEG_FIX, MediaInfo
from kinetix.proc import require, run
from kinetix.proxy import Proxy

ANALYZER_VERSION = 1  # bump when eyes/ears output changes: it is part of the cache key


@dataclass(frozen=True, slots=True)
class Analysis:
    """Summary an editor needs to make cut decisions. Per-frame curves live in ``path``."""

    path: str  # full analysis.json: adds per-frame `motion`, `energy`, `onset_frames`, `words`
    proxy: str
    fps_num: int
    fps_den: int
    frames: int
    duration_s: float
    shots: list[Shot]
    impacts: list[int]
    tempo_bpm: float | None
    beat_frames: list[int]
    drop_frames: list[int]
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
    """Inspect a media file: codec, size, exact rational fps, frame count, VFR flag, audio."""
    return media.probe(Path(src))


def preview_proxy(src: str, height: int = 720) -> Proxy:
    """Build the all-intra constant-frame-rate scrub proxy (every frame a keyframe). Cached."""
    return proxy_pass.build_proxy(media.probe(Path(src)), height=height)


def _summary(full: dict[str, Any], path: Path, seconds: float, *, cache_hit: bool) -> Analysis:
    audio: dict[str, Any] = full.get("audio") or {}
    return Analysis(
        path=str(path),
        proxy=str(full["proxy"]["path"]),
        fps_num=int(full["fps"][0]),
        fps_den=int(full["fps"][1]),
        frames=int(full["frames"]),
        duration_s=float(full["duration_s"]),
        shots=[Shot(**shot) for shot in full["shots"]],
        impacts=list(full["impacts"]),
        tempo_bpm=audio.get("tempo_bpm"),
        beat_frames=list(audio.get("beat_frames", [])),
        drop_frames=list(audio.get("drop_frames", [])),
        word_count=len(full.get("words") or []),
        notes=list(full["notes"]),
        seconds=round(seconds, 3),
        cache_hit=cache_hit,
    )


def analyze(src: str, words: bool = False, height: int = 720) -> Analysis:
    """Analyse footage once: shots/cuts, motion, optical-flow direction, impact frames, tempo,
    beats, energy drops, optional word timestamps (words=True). All positions are frame indices.
    """
    started = time.perf_counter()
    info = media.probe(Path(src))
    if info.video is None:
        raise KinetixError(f"{Path(src).name} has no video stream", fix="pass a video file")
    # ears.available() is in the key: installing the audio tier later must not be answered
    # by a cached, audio-less analysis.
    key = cache.key_of("analysis", ANALYZER_VERSION, info.sha256, height, words, ears.available())
    out = cache.entry("analysis", key, ".json")
    if out.is_file():
        full = json.loads(out.read_text(encoding="utf-8"))
        return _summary(full, out, time.perf_counter() - started, cache_hit=True)

    proxy = proxy_pass.build_proxy(info, height=height)
    fps = info.video.fps
    seen = eyes.observe(Path(proxy.path), fps)
    notes = [proxy.note] if proxy.note else []
    heard, transcript = None, None
    if info.audio is None:
        notes.append("no audio stream: beats/energy skipped")
    elif not ears.available():
        notes.append(f"audio tier not installed: beats/energy skipped (fix: {ears.AUDIO_FIX})")
    else:
        heard = ears.listen(Path(src), fps, seen.frames)
        if words:
            transcript = ears.transcribe(Path(src), fps)
            if transcript.note:
                notes.append(f"whisper ran on {transcript.device} ({transcript.note})")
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
        "audio": asdict(heard) if heard else None,
        "words": [asdict(word) for word in transcript.words] if transcript else None,
        "notes": notes,
    }
    with cache.atomic_output(out) as tmp:
        tmp.write_text(json.dumps(full, separators=(",", ":")), encoding="utf-8")
    return _summary(full, out, time.perf_counter() - started, cache_hit=False)


def inspect_frame(src: str, frame: int, height: int = 720) -> FrameImage:
    """Write one exact frame as a PNG and return its path, so you can look before you cut."""
    proxy = preview_proxy(src, height)
    if not 0 <= frame < proxy.frames:
        raise KinetixError(
            f"frame {frame} is outside 0..{proxy.frames - 1}", fix="use a frame index in range"
        )
    out = cache.entry("inspect", cache.key_of("inspect", proxy.path, frame), ".png")
    if not out.is_file():
        ffmpeg = require("ffmpeg", fix=FFMPEG_FIX)
        # Seek a quarter-frame BEFORE the target. ffmpeg drops frames with pts < seek time,
        # so seeking exactly to k/fps can lose frame k to float rounding, and seeking past it
        # returns k+1. A quarter frame early always leaves frame k as the first one kept.
        seek_s = max(frame - 0.25, 0.0) * proxy.fps_den / proxy.fps_num
        cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{seek_s:.6f}"]
        with cache.atomic_output(out) as tmp:
            result = run([*cmd, "-i", proxy.path, "-frames:v", "1", str(tmp)], timeout=60.0)
            if not result.ok:
                raise KinetixError(f"frame extract failed: {result.error_line}")
    return FrameImage(
        path=str(out),
        frame=frame,
        time_s=round(frame * proxy.fps_den / proxy.fps_num, 4),
        width=proxy.width,
        height=proxy.height,
    )


@dataclass(frozen=True, slots=True)
class EditFile:
    path: str
    frames: int
    fps_num: int
    fps_den: int
    width: int
    height: int
    layers: int
    preview: str  # the command that serves it; edit.html must not be opened via file://


def build_edit(timeline: str, out: str = "") -> EditFile:
    """Validate a TIMELINE .json and build the single self-contained edit.html (engine + live
    player). Default output: edit.html next to the timeline.
    """
    source = Path(timeline)
    model = timeline_model.load(source)
    target = Path(out) if out else source.with_name("edit.html")
    with cache.atomic_output(target) as tmp:
        tmp.write_text(edit.build(model), encoding="utf-8")
    return EditFile(
        path=str(target.resolve()),
        frames=model.frames,
        fps_num=model.fps.numerator,
        fps_den=model.fps.denominator,
        width=model.width,
        height=model.height,
        layers=len(model.layers),
        preview=f"uv run kinetix preview {source}",
    )


def export(timeline: str, out: str = "", bitrate_mbps: float = 12.0) -> Export:
    """Render a TIMELINE .json to MP4 on the GPU (WebGL2 -> WebCodecs H.264). Only segments
    whose pixels changed since the last export are re-rendered; the rest is spliced from
    cache, so re-exporting after a small edit takes about a second.
    """
    source = Path(timeline)
    model = timeline_model.load(source)
    target = Path(out) if out else source.with_suffix(".mp4")
    return export_pass.export(model, target, bitrate=round(bitrate_mbps * 1_000_000))
