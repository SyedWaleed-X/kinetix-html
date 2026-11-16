"""The capability functions. This module IS the product surface.

Each function: primitives in, frozen dataclass out, no printing, idempotent through the
content-addressed cache. `kinetix.capabilities` turns each one into both a CLI command and
an MCP tool, so the docstrings below are what humans read in `--help` and what agents read
as tool descriptions. Write them for someone who has never seen the code.
"""

from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass, replace
from fractions import Fraction
from pathlib import Path
from typing import Any

from kinetix import cache, depth, ears, eyes, media, project, roto, sheet
from kinetix import export as export_pass
from kinetix import proxy as proxy_pass
from kinetix.depth import Depth
from kinetix.errors import KinetixError
from kinetix.export import Export
from kinetix.eyes import Shot
from kinetix.media import FFMPEG_FIX, MediaInfo
from kinetix.proc import require, run_bytes
from kinetix.proxy import Proxy
from kinetix.roto import Matte

ANALYZER_VERSION = 3  # bump when eyes/ears output changes: it is part of the cache key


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
        # Every proxy frame is self-contained, so exactness is free: hand ffmpeg the bytes
        # of that one frame. No seeking, so no off-by-one from timestamp rounding.
        cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-f", "h264", "-i", "pipe:0"]
        png = run_bytes(
            [*cmd, "-frames:v", "1", "-f", "image2pipe", "-c:v", "png", "pipe:1"],
            stdin=proxy_pass.frame_bytes(proxy, frame),
            timeout=60.0,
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


@dataclass(frozen=True, slots=True)
class RenderedFrame:
    path: str
    frame: int
    time_s: float
    width: int
    height: int
    html_mode: str  # how DOM layers were rasterised: "html-in-canvas" or "foreignObject"


def new_edit(folder: str) -> NewEdit:
    """Create a new edit project: a folder with an edit.html you write freely in HTML, CSS,
    JS and GLSL against the Kinetix SDK. Read SKILL.md for the SDK.
    """
    path = project.create(Path(folder))
    return NewEdit(
        path=str(path),
        preview=f"uv run kinetix preview {folder}",
        export=f"uv run kinetix export {folder}",
    )


def export(edit: str, out: str = "", bitrate_mbps: float = 12.0) -> Export:
    """Render an edit (folder or edit.html) to MP4 on the GPU, with its audio. Only segments
    whose draw commands changed since the last export re-render; the rest is spliced from
    cache, so re-exporting after a small change is fast.
    """
    source = project.locate(Path(edit))
    target = Path(out) if out else source.parent / "out.mp4"
    return export_pass.export(source, target, bitrate=round(bitrate_mbps * 1_000_000))


def render_frame(edit: str, frame: int) -> RenderedFrame:
    """Render one frame of an edit to a PNG and return its path, so you can look at your
    own work before exporting.
    """
    source = project.locate(Path(edit))
    path, info = export_pass.render_frame(source, frame)
    return RenderedFrame(
        path=str(path),
        frame=frame,
        time_s=round(frame * info["fps"][1] / info["fps"][0], 4),
        width=info["width"],
        height=info["height"],
        html_mode=str(info["htmlMode"]),
    )


# --- seeing footage: contact sheets and whole-folder ingest -------------------------------

VIDEO_SUFFIXES = frozenset({".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v"})
AUDIO_SUFFIXES = frozenset({".mp3", ".wav", ".m4a", ".flac", ".ogg", ".aac", ".opus"})
AUDIO_GRID = Fraction(100)  # audio-only analysis runs on a 10 ms grid, reported in seconds


@dataclass(frozen=True, slots=True)
class FrameSheet:
    path: str  # one PNG: the frames in a labelled grid (frame number + time)
    frames: list[int]
    columns: int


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
    shot_starts: list[int]  # clip frames where each shot begins
    impacts: list[int]  # clip frames of the strongest visual hits
    tempo_bpm: float | None
    beats_s: list[float]  # seconds: comparable across clips with different frame rates
    drops_s: list[float]  # seconds where the energy jumps
    sheet: str  # contact sheet PNG of the clip ("" for audio)
    analysis: str  # full analysis JSON (per-frame motion, energy, words, ...)


@dataclass(frozen=True, slots=True)
class Ingest:
    folder: str
    clips: list[ClipSummary]
    seconds: float
    notes: list[str]


def inspect_frames(src: str, frames: str, columns: int = 6) -> FrameSheet:
    """Look at many frames at once: one labelled grid image. frames: '12,40-60:5,90' (ranges
    inclusive, optional step, max 48). Works on any video, including an exported edit, so
    you can check motion and timing around a hit, not just single stills.
    """
    proxy = preview_proxy(src)
    chosen = sheet.parse_frames(frames, proxy.frames)
    rate = proxy.fps_num / proxy.fps_den
    labels = [f"{k}  {k / rate:.2f}s" for k in chosen]
    path = sheet.build(proxy, chosen, labels, columns=columns)
    return FrameSheet(path=str(path), frames=chosen, columns=columns)


def _audio_summary(source: Path, name: str, notes: list[str]) -> ClipSummary:
    info = media.probe(source)
    full: dict[str, Any] | None = None
    key = cache.key_of("audio-analysis", ANALYZER_VERSION, info.sha256)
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
            "onsets_s": [b / AUDIO_GRID.numerator for b in heard.onset_frames],
            "drops_s": [b / AUDIO_GRID.numerator for b in heard.drop_frames],
            "energy": heard.energy,
        }
        with cache.atomic_output(out) as tmp:
            tmp.write_text(json.dumps(full, separators=(",", ":")), encoding="utf-8")
    else:
        notes.append(f"{name}: audio tier not installed, beats skipped (fix: {ears.AUDIO_FIX})")
    return ClipSummary(
        name=name,
        kind="audio",
        duration_s=round(info.duration_s, 3),
        fps_num=0,
        fps_den=1,
        frames=0,
        width=0,
        height=0,
        shot_starts=[],
        impacts=[],
        tempo_bpm=full["tempo_bpm"] if full else None,
        beats_s=[round(b, 3) for b in full["beats_s"]] if full else [],
        drops_s=[round(b, 3) for b in full["drops_s"]] if full else [],
        sheet="",
        analysis=str(out) if full else "",
    )


def _video_summary(source: Path, name: str, words: bool) -> ClipSummary:
    result = analyze(str(source), words=words)
    proxy = preview_proxy(str(source))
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
        shot_starts=[shot.start for shot in result.shots],
        impacts=result.impacts[:12],
        tempo_bpm=result.tempo_bpm,
        beats_s=[round(b / rate, 3) for b in result.beat_frames],
        drops_s=[round(d / rate, 3) for d in result.drop_frames],
        sheet=str(sheet.build(proxy, picks, labels)),
        analysis=result.path,
    )


def ingest(folder: str, words: bool = False) -> Ingest:
    """Drop clips in a folder, then call this once: every video and audio file in it is
    probed, proxied and analysed (cached), and you get one overview — per clip: shots,
    impacts, tempo, beats and drops in seconds, and a contact sheet PNG to look at.
    """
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
                _video_summary(file, name, words)
                if has_video
                else _audio_summary(file, name, notes)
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
    """Cut a subject out of a clip: click it, get an alpha matte video for a range. include /
    exclude: points on / off the subject in frame `start`, 'x,y;x,y' as 0..1 fractions (read
    them off an inspect-frame image). start/end are clip frames (end 0 = to the end). Slow
    (~8 fps at 720p) but cached. out: also copy the matte there (e.g. next to edit.html).
    In the edit: k.video(matte) and sample it with `textures: { matte: [m, f - start] }`.
    """
    matte = roto.rotoscope(
        Path(src), start, end, roto.parse_points(include), roto.parse_points(exclude)
    )
    return replace(matte, path=_copied(matte.path, out)) if out else matte


def depth_pass(src: str, start: int = 0, end: int = 0, out: str = "") -> Depth:
    """Depth video for a range of a clip: white = near, black = far, steady over time (no
    per-frame shimmer) and reset at every shot cut. start/end are clip frames (end 0 = to
    the end). ~22 fps at 720p, cached. out: also copy it there (e.g. next to edit.html).
    In the edit: k.video(depth) and sample it with `textures: { depth: [d, f - start] }`;
    use it for depth fog, focus pulls (blur by distance from a focus depth), or splitting
    the frame into near/far layers for parallax.
    """
    analysis = analyze(src)
    cuts = [shot.start for shot in analysis.shots[1:]]
    result = depth.depth(Path(src), start, end, cuts)
    return replace(result, path=_copied(result.path, out)) if out else result


def _copied(path: str, out: str) -> str:
    """Copy a cached asset next to the edit, which keeps the edit folder portable."""
    target = Path(out)
    with cache.atomic_output(target) as tmp:
        tmp.write_bytes(Path(path).read_bytes())
    return str(target.resolve())
