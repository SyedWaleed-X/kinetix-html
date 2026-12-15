"""Scrub proxy: a raw H.264 stream with a keyframe every PROXY_GOP frames and an index.

Format (ADR-019, ADR-044):
  <key>.h264      Annex B elementary stream; every frame opens with an access unit
                  delimiter, every keyframe is an IDR carrying its own SPS/PPS, no B-frames
  <key>.idx.json  {"offsets": byte offset of each frame, "keys": frames that are keyframes}
  <key>.m4a       the source's audio, if it has any
So "give me frame k" is the bytes from the keyframe at or before k through k (one Range
request), decoded in order: at most PROXY_GOP - 1 extra decodes, no container to demux.
Until ADR-044 every frame was a keyframe: 5-7x the bytes for the same picture. The stream
is conformed to constant frame rate: frame index <-> time is exact (frame k is at k / fps).
"""

from __future__ import annotations

import bisect
import functools
import itertools
import json
import mmap
import re
import time
from collections.abc import Generator, Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass, replace
from pathlib import Path

import numpy as np

from kinetix import cache, hardware
from kinetix.errors import KinetixError
from kinetix.media import FFMPEG_FIX, MediaInfo
from kinetix.proc import require, run, run_bytes

PROXY_VERSION = 6  # bump when the format or encode settings change: part of the cache key
# 6: short GOPs (hardware.PROXY_GOP) with AUD-delimited frames; the index lists keyframes.
# 5: rotated sources (phones held upright) are decoded in software so ffmpeg applies their
# display rotation; with CUDA frames it silently could not, and the proxy came out sideways.
# The motion thumb: every frame at THUMB size, grayscale, written by the same ffmpeg pass that
# builds the proxy. The motion/cut pass used to decode the proxy again: on a 20-minute 1080p
# clip that decode was 112 of 185 s of ingest, with the CPU already saturated by one ffmpeg
# (bench/eyes_parallel_spike.py: 1-8 parallel chunks all ~400 fps). Reading the thumb takes
# 4.3 s for the same 36006 frames, finds the same cuts and impacts, and adds no measurable
# time to the proxy build (51.5 vs 50.8 s; lossless x264, 137 MB).
THUMB = (160, 90)
_ENCODE_TIMEOUT_S = 3600.0
# NAL headers after a 3-byte start code: the low 5 bits are the type (the top bits are
# nal_ref_idc, which encoders set differently). An access unit delimiter (type 9) opens
# every frame (inserted by the encode), so AUD positions ARE the frame index; an SPS
# (type 7) inside a frame marks a keyframe that can start decoding.
_AUD = re.compile(rb"\x00\x00\x01[\x09\x29\x49\x69]")
_SPS = re.compile(rb"\x00\x00\x01[\x07\x27\x47\x67]")


@dataclass(frozen=True, slots=True)
class Proxy:
    path: str  # the .h264 stream
    index: str  # the .idx.json frame offsets
    thumb: str  # the motion thumb: THUMB-size lossless grayscale MP4, same frames
    audio: str  # the .m4a, or "" when the source has no audio
    codec: str  # WebCodecs codec string, e.g. avc1.4D401F
    width: int
    height: int
    fps_num: int
    fps_den: int
    frames: int
    encoder: str
    decode: str  # "gpu" | "software"
    seconds: float  # wall time of the encode that built it
    speed_x: float  # multiple of realtime
    note: str  # why a fallback was taken; empty on the fast path
    cache_hit: bool


@functools.cache
def _detected_encoder(ffmpeg: str) -> hardware.EncoderSpec:
    spec = hardware.detect_encoder(ffmpeg)
    if spec is None:
        raise KinetixError("no working H.264 encoder", fix="uv run kinetix doctor")
    return spec


def _even(value: int) -> int:
    return value - value % 2  # 4:2:0 chroma needs even dimensions


def _command(
    ffmpeg: str,
    info: MediaInfo,
    spec: hardware.EncoderSpec,
    size: tuple[int, int],
    outputs: tuple[Path, Path, Path],
    *,
    gpu_decode: bool,
) -> list[str]:
    video = info.video
    if video is None:
        raise KinetixError(f"{Path(info.path).name} has no video stream")
    width, height = size
    thumb_w, thumb_h = THUMB
    stream, thumb, audio = outputs
    head = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y"]
    # CFR conform on both video outputs: duplicates/drops frames so VFR sources land on an
    # exact frame grid, the same grid for the proxy and its thumb.
    cfr = ["-fps_mode", "cfr", "-r", f"{video.fps_num}/{video.fps_den}"]
    if gpu_decode:
        # -threads 1: the hardware decodes, so CPU frame threads add nothing, but each one
        # reserves NVDEC surfaces. On a 16-thread CPU a 1080p H.264 stream asks for 39 > the
        # 32-surface limit and cuvidCreateDecoder fails with CUDA_ERROR_INVALID_VALUE.
        head += ["-hwaccel", "cuda", "-hwaccel_output_format", "cuda", "-threads", "1"]
        # Frames stay in VRAM from NVDEC through scale_cuda into NVENC; only the tiny thumb
        # is downloaded.
        graph = (
            f"[0:v:0]split=2[a][b];[a]scale_cuda={width}:{height}:format=nv12[p];"
            f"[b]scale_cuda={thumb_w}:{thumb_h}:format=nv12,hwdownload,format=nv12,format=gray[t]"
        )
        encode = ["-c:v", spec.name, *spec.proxy_args]  # no -pix_fmt: CUDA nv12 surfaces
    else:
        graph = (
            f"[0:v:0]split=2[a][b];[a]scale={width}:{height}:flags=bicubic[p];"
            f"[b]scale={thumb_w}:{thumb_h}:flags=area,format=gray[t]"
        )
        encode = spec.proxy_ffmpeg_args()
    head += ["-i", info.path, "-filter_complex", graph]
    aud = ["-bsf:v", "h264_metadata=aud=insert"]
    head += ["-map", "[p]", *encode, *cfr, *aud, "-f", "h264", str(stream)]
    lossless = ["-c:v", "libx264", "-preset", "ultrafast", "-qp", "0"]
    head += ["-map", "[t]", *lossless, *cfr, str(thumb)]
    if info.audio is not None:
        head += ["-map", "0:a:0", "-vn", "-c:a", "aac", "-b:a", "160k", str(audio)]
    return head


@dataclass(frozen=True, slots=True)
class FrameIndex:
    offsets: list[int]  # byte offset of each frame
    keys: list[int]  # frames that start decoding (IDR + SPS/PPS), ascending, keys[0] == 0
    size: int  # stream bytes

    def key_before(self, frame: int) -> int:
        """The keyframe at or before ``frame``: where decoding it must start."""
        return self.keys[bisect.bisect_right(self.keys, frame) - 1]

    def end(self, frame: int) -> int:
        """Byte just past ``frame``."""
        return self.offsets[frame + 1] if frame + 1 < len(self.offsets) else self.size


def _start(data: mmap.mmap | bytes, match: re.Match[bytes]) -> int:
    # A 4-byte start code (00 00 00 01) is the 3-byte one with a leading zero.
    at = match.start()
    return at - 1 if at > 0 and data[at - 1] == 0 else at


def scan(stream: Path) -> tuple[FrameIndex, str]:
    """(frame index, WebCodecs codec string) of a proxy stream: frames from AUDs, keyframes
    from the SPS each one carries."""
    with (
        stream.open("rb") as handle,
        mmap.mmap(handle.fileno(), 0, access=mmap.ACCESS_READ) as data,
    ):
        offsets = [_start(data, m) for m in _AUD.finditer(data)]
        sps = list(_SPS.finditer(data))
        if not offsets or not sps:
            raise KinetixError(f"{stream.name}: no AUD/SPS found; not a proxy stream")
        # profile_idc, constraint flags, level_idc: the three bytes after the SPS header.
        profile = data[sps[0].end() : sps[0].end() + 3].hex().upper()
        size = len(data)
    # The frame an SPS sits in: the last AUD at or before it.
    keys = sorted({bisect.bisect_right(offsets, m.start()) - 1 for m in sps})
    return FrameIndex(offsets, keys, size), f"avc1.{profile}"


def read_index(proxy: Proxy) -> FrameIndex:
    saved = json.loads(Path(proxy.index).read_text(encoding="utf-8"))
    return FrameIndex(saved["offsets"], saved["keys"], Path(proxy.path).stat().st_size)


def decodable(proxy: Proxy, first: int, last: int) -> tuple[bytes, int]:
    """Bytes that decode frames ``first``..``last`` - 1: from the keyframe at or before
    ``first``. Returns (bytes, frames to drop from the front of the decode)."""
    index = read_index(proxy)
    key = index.key_before(first)
    with Path(proxy.path).open("rb") as handle:
        handle.seek(index.offsets[key])
        return handle.read(index.end(last - 1) - index.offsets[key]), first - key


def _key(info: MediaInfo, height: int, forced: str) -> str:
    video = info.video
    if video is None:
        raise KinetixError(f"{Path(info.path).name} has no video stream")
    return cache.key_of(
        "proxy", PROXY_VERSION, info.sha256, _even(min(height, video.height)), forced
    )


def _damage(stream: Path, index: Path, thumb: Path, meta: Path) -> str:
    """Why a cached proxy cannot be trusted ("" when it can). A crash or a full disk can
    leave a truncated stream: served as-is, an export "succeeded" over frames that were no
    longer there. The stream must reach past its last indexed frame start."""
    try:
        offsets: list[int] = json.loads(index.read_text(encoding="utf-8"))["offsets"]
        json.loads(meta.read_text(encoding="utf-8"))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return f"unreadable index or metadata ({type(exc).__name__})"
    size = stream.stat().st_size
    if not offsets or size <= offsets[-1]:
        return (
            f"stream is {size} bytes, its last frame starts at byte {offsets[-1] if offsets else 0}"
        )
    if thumb.stat().st_size == 0:
        return "empty motion thumb"
    return ""


def cached_proxy(info: MediaInfo, *, height: int = 720) -> Proxy | None:
    """The proxy for ``info`` if one is already built, without building it."""
    key = _key(info, height, "")
    paths = [cache.entry("proxy", key, s) for s in (".h264", ".idx.json", ".thumb.mp4")]
    meta = cache.entry("proxy", key, ".json")
    if all(p.is_file() for p in paths) and meta.is_file() and not _damage(*paths, meta):
        return replace(Proxy(**json.loads(meta.read_text(encoding="utf-8"))), cache_hit=True)
    return None


# Proxies being built right now, by name: a page waiting on one is making progress, not
# stalled (a 17-minute 1080p60 source took > 3 min; the 180 s ready deadline killed it and
# left a 2 GB temp behind: cold podcast agent, 2026-12-15).
BUILDING: dict[str, str] = {}


@contextmanager
def _building(key: str, what: str) -> Generator[None]:
    BUILDING[key] = what
    try:
        yield
    finally:
        BUILDING.pop(key, None)


def build_proxy(
    info: MediaInfo, *, height: int = 720, encoder: hardware.EncoderSpec | None = None
) -> Proxy:
    """Build (or fetch from cache) the short-GOP CFR proxy for ``info``.

    ``encoder`` overrides hardware detection; it exists so the CPU fallback can be tested
    on a machine that has a GPU.
    """
    video = info.video
    if video is None:
        raise KinetixError(f"{Path(info.path).name} has no video stream")
    target_h = _even(min(height, video.height))
    target_w = _even(round(video.width * target_h / video.height))
    key = _key(info, height, encoder.name if encoder else "")
    stream = cache.entry("proxy", key, ".h264")
    index, audio = cache.entry("proxy", key, ".idx.json"), cache.entry("proxy", key, ".m4a")
    thumb = cache.entry("proxy", key, ".thumb.mp4")
    meta = cache.entry("proxy", key, ".json")
    with cache.lock(f"proxy:{key}"):
        damaged = ""
        if stream.is_file() and index.is_file() and thumb.is_file() and meta.is_file():
            damaged = _damage(stream, index, thumb, meta)
            if not damaged:
                return replace(
                    Proxy(**json.loads(meta.read_text(encoding="utf-8"))), cache_hit=True
                )

        # A build killed mid-way (its process ended) leaves temps no one will rename: we hold
        # this key's lock, so every temp of it is an orphan.
        for orphan in cache.folder("proxy").glob(f".{key}.*.tmp*"):
            orphan.unlink(missing_ok=True)
        minutes = info.duration_s / 60
        what = f"a {target_h}p proxy of {Path(info.path).name} ({minutes:.1f} min)"
        ffmpeg = require("ffmpeg", fix=FFMPEG_FIX)
        spec = encoder or _detected_encoder(ffmpeg)
        note, decode = "", "software"
        started = time.perf_counter()
        with (
            _building(key, what),
            cache.atomic_output(stream) as tmp_stream,
            cache.atomic_output(thumb) as tmp_thumb,
            cache.atomic_output(audio) as tmp_audio,
        ):
            outputs = (tmp_stream, tmp_thumb, tmp_audio)
            result = None
            if video.rotation:
                note = (
                    f"rotated {video.rotation} deg: software decode, so the display rotation is "
                    "applied (CUDA frames cannot be rotated on the way in)"
                )
            elif spec.kind == "nvenc":
                command = _command(
                    ffmpeg, info, spec, (target_w, target_h), outputs, gpu_decode=True
                )
                result, decode = run(command, timeout=_ENCODE_TIMEOUT_S), "gpu"
                if not result.ok:
                    # Expected for streams NVDEC cannot decode (e.g. 10-bit H.264, common in anime).
                    note = f"GPU decode unavailable ({result.error_line}); used software decode"
                    result, decode = None, "software"
            if result is None:
                command = _command(
                    ffmpeg, info, spec, (target_w, target_h), outputs, gpu_decode=False
                )
                result = run(command, timeout=_ENCODE_TIMEOUT_S)
            if not result.ok:
                raise KinetixError(f"proxy encode failed: {result.error_line}")
            seconds = time.perf_counter() - started
            frame_index, codec = scan(tmp_stream)
            offsets = frame_index.offsets
            if info.audio is None:
                tmp_audio.touch()  # atomic_output renames its temp; an empty file marks "no audio"
        if abs(len(offsets) - video.frames) > max(2, video.frames // 100):
            # A count far from the source's means frames are not delimited (no AUDs).
            stream.unlink(missing_ok=True)
            raise KinetixError(
                f"proxy has {len(offsets)} indexable frames, source has {video.frames}",
                fix="uv run kinetix doctor",
            )
        if frame_index.keys[0] != 0:
            stream.unlink(missing_ok=True)
            raise KinetixError("proxy does not start with a keyframe", fix="uv run kinetix doctor")
        gaps = [b - a for a, b in itertools.pairwise([*frame_index.keys, len(offsets)])]
        if max(gaps) > 4 * hardware.PROXY_GOP:
            # Still correct (decoding starts at the key before a frame); only seeks get slower.
            sparse = f"keyframes up to {max(gaps)} frames apart (expected {hardware.PROXY_GOP})"
            note = f"{note}; {sparse}" if note else sparse
        with cache.atomic_output(index) as tmp_index:
            saved = {"offsets": offsets, "keys": frame_index.keys}
            tmp_index.write_text(json.dumps(saved, separators=(",", ":")), encoding="utf-8")
        proxy = Proxy(
            path=str(stream),
            index=str(index),
            thumb=str(thumb),
            audio=str(audio) if info.audio is not None else "",
            codec=codec,
            width=target_w,
            height=target_h,
            fps_num=video.fps_num,
            fps_den=video.fps_den,
            frames=len(offsets),
            encoder=spec.name,
            decode=decode,
            seconds=round(seconds, 3),
            speed_x=round(info.duration_s / seconds, 1) if seconds > 0 else 0.0,
            note=note,
            cache_hit=False,
        )
        with cache.atomic_output(meta) as tmp_meta:
            tmp_meta.write_text(json.dumps(asdict(proxy), indent=2), encoding="utf-8")
        if damaged:  # said once, by the call that rebuilt it; later cache hits are healthy
            rebuilt = f"cached proxy was damaged ({damaged}): rebuilt"
            return replace(proxy, note=f"{rebuilt}; {note}" if note else rebuilt)
        return proxy


def rgb_blocks(proxy: Proxy, start: int, end: int, block: int = 48) -> Iterator[np.ndarray]:
    """RGB frames start..end-1 as (n, h, w, 3) uint8 arrays, ``block`` at a time. A block is
    one contiguous byte range from its keyframe and one ffmpeg call (the frames before
    ``first`` are dropped); 48 frames of 1080x720 RGB is ~110 MB, so RAM stays flat."""
    ffmpeg = require("ffmpeg", fix=FFMPEG_FIX)
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-f", "h264", "-i", "pipe:0"]
    cmd += ["-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"]
    for first in range(start, end, block):
        last = min(first + block, end)
        data, skip = decodable(proxy, first, last)
        raw = run_bytes(cmd, stdin=data, timeout=600.0)
        frames = np.frombuffer(raw, np.uint8).reshape(-1, proxy.height, proxy.width, 3)
        yield frames[skip:]


def half_gray(proxy: Proxy, start: int, end: int) -> np.ndarray:
    """Luma of frames start..end-1 at half the proxy size, (n, h/2, w/2) uint8, in ONE
    single-threaded ffmpeg call (callers run several at once). ffmpeg reduces it on the way
    out: the RGB pipe + numpy luma + resize path decoded 93 frames/s across 8 threads."""
    ffmpeg = require("ffmpeg", fix=FFMPEG_FIX)
    w, h = proxy.width // 2, proxy.height // 2
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-threads", "1", "-f", "h264"]
    cmd += ["-i", "pipe:0", "-vf", f"scale={w}:{h}:flags=area,format=gray"]
    cmd += ["-f", "rawvideo", "-pix_fmt", "gray", "pipe:1"]
    data, skip = decodable(proxy, start, end)
    raw = run_bytes(cmd, stdin=data, timeout=600.0)
    return np.frombuffer(raw, np.uint8).reshape(-1, h, w)[skip:]


def gray_video_command(proxy: Proxy, out: Path) -> list[str]:
    """ffmpeg reading raw gray frames (proxy size) on stdin into a derived all-intra MP4.

    Mattes and depth are smooth gray images where block noise shows up as a buzzing edge,
    so libx264 runs near-lossless (qp 4); CPU encode is far faster than the model feeding it.
    """
    ffmpeg = require("ffmpeg", fix=FFMPEG_FIX)
    rate = f"{proxy.fps_num}/{proxy.fps_den}"
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "gray"]
    cmd += ["-s", f"{proxy.width}x{proxy.height}", "-r", rate, "-i", "pipe:0"]
    cmd += ["-c:v", "libx264", "-preset", "veryfast", "-qp", "4", "-g", "1", "-pix_fmt", "yuv420p"]
    return [*cmd, str(out)]
