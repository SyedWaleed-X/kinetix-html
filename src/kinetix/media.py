"""ffprobe -> typed MediaInfo. Frame rates stay rational; floats appear only for display."""

from __future__ import annotations

import json
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import Any

from kinetix import cache
from kinetix.errors import KinetixError
from kinetix.proc import require, run

FFMPEG_FIX = "install ffmpeg, then check with: uv run kinetix doctor"
# r_frame_rate (the stream's base rate) and avg_frame_rate disagreeing by more than this
# means timestamps are irregular: the file is variable-frame-rate and needs a CFR conform.
_VFR_TOLERANCE = 0.005
_MAX_FPS_DENOMINATOR = 1001  # keeps NTSC rates exact (24000/1001) when snapping an average


@dataclass(frozen=True, slots=True)
class VideoStream:
    codec: str
    width: int
    height: int
    pix_fmt: str
    bit_depth: int
    fps_num: int
    fps_den: int
    frames: int
    vfr: bool

    @property
    def fps(self) -> Fraction:
        return Fraction(self.fps_num, self.fps_den)


@dataclass(frozen=True, slots=True)
class AudioStream:
    codec: str
    sample_rate: int
    channels: int


@dataclass(frozen=True, slots=True)
class MediaInfo:
    path: str
    sha256: str
    container: str
    duration_s: float
    size_bytes: int
    video: VideoStream | None
    audio: AudioStream | None


def _rate(text: object) -> Fraction | None:
    if not isinstance(text, str) or text in ("0/0", "N/A", ""):
        return None
    rate = Fraction(text)
    return rate if rate > 0 else None


def _bit_depth(stream: dict[str, Any]) -> int:
    raw = str(stream.get("bits_per_raw_sample") or "")
    if raw.isdigit() and int(raw) > 0:
        return int(raw)
    pix_fmt = str(stream.get("pix_fmt") or "")
    return next((depth for depth in (16, 12, 10) if f"p{depth}" in pix_fmt), 8)


def _video(stream: dict[str, Any], duration_s: float) -> VideoStream:
    base, average = _rate(stream.get("r_frame_rate")), _rate(stream.get("avg_frame_rate"))
    nominal = base or average
    if nominal is None:
        raise KinetixError("video stream reports no frame rate")
    vfr = bool(base and average and abs(base - average) / base > _VFR_TOLERANCE)
    # For VFR the base rate is often a meaningless timebase multiple; the average is what a
    # constant-frame-rate conform should target.
    fps = average.limit_denominator(_MAX_FPS_DENOMINATOR) if vfr and average else nominal
    counted = str(stream.get("nb_frames") or "")
    return VideoStream(
        codec=str(stream.get("codec_name") or "unknown"),
        width=int(stream.get("width") or 0),
        height=int(stream.get("height") or 0),
        pix_fmt=str(stream.get("pix_fmt") or "unknown"),
        bit_depth=_bit_depth(stream),
        fps_num=fps.numerator,
        fps_den=fps.denominator,
        frames=int(counted) if counted.isdigit() else round(duration_s * fps),
        vfr=vfr,
    )


def _is_footage(stream: dict[str, Any]) -> bool:
    # Cover art is exposed as a one-frame "video" stream; it is not footage.
    is_video = stream.get("codec_type") == "video"
    return is_video and not (stream.get("disposition") or {}).get("attached_pic")


def probe(src: Path) -> MediaInfo:
    """Inspect a media file. Raises KinetixError if it is missing or undecodable."""
    if not src.is_file():
        raise KinetixError(f"no such file: {src}", fix="pass a path to an existing media file")
    ffprobe = require("ffprobe", fix=FFMPEG_FIX)
    shown = ["-print_format", "json", "-show_format", "-show_streams"]
    result = run([ffprobe, "-v", "error", *shown, str(src)])
    if not result.ok:
        raise KinetixError(f"ffprobe cannot read {src.name}: {result.error_line}")
    data: dict[str, Any] = json.loads(result.stdout)
    fmt: dict[str, Any] = data.get("format", {})
    streams: list[dict[str, Any]] = data.get("streams", [])
    duration_s = float(fmt.get("duration") or 0.0)
    video = next((s for s in streams if _is_footage(s)), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    return MediaInfo(
        path=str(src.resolve()),
        sha256=cache.file_sha256(src),
        container=str(fmt.get("format_name") or "unknown"),
        duration_s=duration_s,
        size_bytes=int(fmt.get("size") or src.stat().st_size),
        video=_video(video, duration_s) if video else None,
        audio=AudioStream(
            codec=str(audio.get("codec_name") or "unknown"),
            sample_rate=int(audio.get("sample_rate") or 0),
            channels=int(audio.get("channels") or 0),
        )
        if audio
        else None,
    )
