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


def ffmpeg(*arguments: str) -> list[str]:
    """An ffmpeg command line that prints nothing but errors."""
    return [require("ffmpeg", fix=FFMPEG_FIX), "-v", "error", *arguments]


# r_frame_rate (the stream's base rate) and avg_frame_rate disagreeing by more than this
# means timestamps are irregular: the file is variable-frame-rate and needs a CFR conform.
_VFR_TOLERANCE = 0.005
_MAX_FPS_DENOMINATOR = 1001  # keeps NTSC rates exact (24000/1001) when snapping an average
# A VFR file's base rate above this is a timebase multiple (90000/1), not a capture rate.
_MAX_CAPTURE_FPS = 240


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
    # Display rotation from the file's display matrix (0/90/180/270, ffprobe's sign). width
    # and height above are DISPLAY size: a phone held upright reports 1080x1920 even though
    # its pixels are stored 1920x1080.
    rotation: int = 0
    # How the YUV samples encode colour, as WebCodecs names it (VideoColorSpaceInit): the
    # file's tags, else the players' convention for untagged video (BT.601 below 720 lines,
    # BT.709 from 720 up). Chrome decoded untagged SD as BT.709: pure green came out 216.
    color: tuple[str, str, str, bool] = ("bt709", "bt709", "bt709", False)  # matrix,
    #   primaries, transfer, full range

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

    def picture(self) -> VideoStream:
        """The video stream, or an error naming the file that has none."""
        if self.video is None:
            name = Path(self.path).name
            raise KinetixError(f"{name} has no video stream", fix="pass a video file")
        return self.video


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
    # VFR: conform to the capture rate (the base rate: a 30 fps phone clip with dropped
    # frames stays a 30 fps grid, drops held), not the average, which re-times EVERY frame
    # (measured: 30 fps with drops averaged to 23.6). A base rate that is a timebase
    # multiple (90000/1) is no capture rate: then the average is the best grid there is.
    if vfr and base and average and average <= base <= _MAX_CAPTURE_FPS:
        fps = base
    elif vfr and average:
        fps = average.limit_denominator(_MAX_FPS_DENOMINATOR)
    else:
        fps = nominal
    counted = str(stream.get("nb_frames") or "")
    rotation = _rotation(stream)
    width, height = int(stream.get("width") or 0), int(stream.get("height") or 0)
    if rotation in (90, 270):
        width, height = height, width
    return VideoStream(
        codec=str(stream.get("codec_name") or "unknown"),
        width=width,
        height=height,
        pix_fmt=str(stream.get("pix_fmt") or "unknown"),
        bit_depth=_bit_depth(stream),
        fps_num=fps.numerator,
        fps_den=fps.denominator,
        # A conformed VFR stream has duration x rate frames, not the decoded count.
        frames=round(duration_s * fps) if vfr or not counted.isdigit() else int(counted),
        vfr=vfr,
        rotation=rotation,
        color=_color(stream, min(width, height)),
    )


# ffprobe names -> WebCodecs names. Unknown values fall back to the matrix's own family.
_MATRIX = {
    "bt709": "bt709",
    "smpte170m": "smpte170m",
    "bt470bg": "bt470bg",
    "bt2020nc": "bt2020-ncl",
    "bt2020c": "bt2020-ncl",
    "gbr": "rgb",
}
_PRIMARIES = {
    "bt709": "bt709",
    "smpte170m": "smpte170m",
    "bt470bg": "bt470bg",
    "bt2020": "bt2020",
    "smpte432": "smpte432",
}
_TRANSFER = {
    "bt709": "bt709",
    "smpte170m": "smpte170m",
    "iec61966-2-1": "iec61966-2-1",
    "linear": "linear",
    "smpte2084": "pq",
    "arib-std-b67": "hlg",
    "bt2020-10": "bt709",
    "bt2020-12": "bt709",
}


def _color(stream: dict[str, Any], lines: int) -> tuple[str, str, str, bool]:
    """(matrix, primaries, transfer, full range) in WebCodecs terms."""
    sd = lines < 720
    matrix = _MATRIX.get(str(stream.get("color_space") or ""), "smpte170m" if sd else "bt709")
    family = {"bt2020-ncl": "bt2020", "rgb": "bt709"}.get(matrix, matrix)
    primaries = _PRIMARIES.get(str(stream.get("color_primaries") or ""), family)
    # No transfer tag: the matrix family's curve, in WebCodecs' names. bt470bg (PAL, JPEG) is a
    # matrix, not a transfer: its curve is BT.601's, "smpte170m" (a still photo's proxy failed
    # VideoDecoder.configure with transfer "bt470bg").
    fallback = {"bt2020": "bt709", "bt470bg": "smpte170m"}.get(family, family)
    transfer = _TRANSFER.get(str(stream.get("color_transfer") or ""), fallback)
    pix_fmt = str(stream.get("pix_fmt") or "")
    full = stream.get("color_range") == "pc" or pix_fmt.startswith("yuvj")
    return matrix, primaries, transfer, full


def _rotation(stream: dict[str, Any]) -> int:
    """0/90/180/270 from the display matrix side data (or the old `rotate` tag)."""
    for side in stream.get("side_data_list") or []:
        if "rotation" in side:
            return round(float(side["rotation"])) % 360 // 90 * 90
    tag = str((stream.get("tags") or {}).get("rotate") or "0")
    return round(float(tag)) % 360 // 90 * 90 if tag.lstrip("-").isdigit() else 0


def _is_footage(stream: dict[str, Any]) -> bool:
    # Cover art is exposed as a one-frame "video" stream; it is not footage.
    is_video = stream.get("codec_type") == "video"
    return is_video and not (stream.get("disposition") or {}).get("attached_pic")


# (resolved path, size, mtime_ns) -> MediaInfo. Every capability probes its inputs, often
# several times a call (a 10 s draft probed ~40 times: 2 s of ffprobe spawns, A9). Any
# change in size or mtime misses the memo, the same rule as the sha256 memo (ADR-016).
_probed: dict[tuple[str, int, int, int], MediaInfo] = {}


def probe(src: Path) -> MediaInfo:
    """Inspect a media file. Raises KinetixError if it is missing or undecodable."""
    if not src.is_file():
        raise KinetixError(f"no such file: {src}", fix="pass a path to an existing media file")
    state = (str(src.resolve()), *cache.file_state(src))
    known = _probed.get(state)
    if known is None:
        known = _probed[state] = _probe(src)
    return known


def _probe(src: Path) -> MediaInfo:
    ffprobe = require("ffprobe", fix=FFMPEG_FIX)
    shown = ["-print_format", "json", "-show_format", "-show_streams"]
    # Absolute: a relative "-x.mp4" would be read as an option (F-45).
    result = run([ffprobe, "-v", "error", *shown, str(src.resolve())])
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
