"""One media file understood: the picture (`eyes`) and the sound (`ears`) analysed together,
cached by content, and the bounded summary an editor cuts from."""

from __future__ import annotations

import json
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from fractions import Fraction
from pathlib import Path
from typing import Any

import numpy as np

from kinetix import cache, ears, eyes, media
from kinetix import proxy as proxies
from kinetix.errors import KinetixError
from kinetix.eyes import Shot
from kinetix.media import MediaInfo
from kinetix.timeline import EDIT_FPS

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
    """See `api.analyze`. Passes overlap where they are independent."""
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
        proxy = proxies.build_proxy(info, height=height)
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
AUDIO_FPS = EDIT_FPS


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


def cuts(src: str) -> list[int]:
    """The clip's own cuts: passes that follow a picture from frame to frame restart there."""
    return [shot.start for shot in analyze(src).shots[1:]]
