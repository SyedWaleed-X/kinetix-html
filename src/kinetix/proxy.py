"""All-intra scrub proxy: every frame is a keyframe, so any frame is one independent decode.

This is what makes scrubbing and frame-exact `seekFrame(f)` cheap: no GOP to walk, no
async `<video>` seek to wait on. The proxy is also conformed to constant frame rate so
frame index <-> timestamp is exact arithmetic (frame k is at k / fps).
"""

from __future__ import annotations

import functools
import json
import time
from dataclasses import asdict, dataclass, replace
from pathlib import Path

from kinetix import cache, hardware
from kinetix.errors import KinetixError
from kinetix.media import FFMPEG_FIX, MediaInfo
from kinetix.proc import require, run

PROXY_VERSION = 2  # bump when encode settings change: it is part of the cache key
_ENCODE_TIMEOUT_S = 3600.0


@dataclass(frozen=True, slots=True)
class Proxy:
    path: str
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
def _encoder(ffmpeg: str) -> hardware.EncoderSpec:
    spec = hardware.detect_encoder(ffmpeg)
    if spec is None:
        raise KinetixError("no working H.264 encoder", fix="uv run kinetix doctor")
    return spec


def _even(value: int) -> int:
    return value - value % 2  # 4:2:0 chroma needs even dimensions


def _command(
    ffmpeg: str, info: MediaInfo, height: int, out: Path, *, gpu_decode: bool
) -> list[str]:
    video = info.video
    if video is None:
        raise KinetixError(f"{Path(info.path).name} has no video stream")
    spec = _encoder(ffmpeg)
    head = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y"]
    if gpu_decode:
        # Frames stay in VRAM from NVDEC through scale_cuda into NVENC: no CPU copies.
        # -threads 1: the hardware decodes, so CPU frame threads add nothing, but each one
        # reserves NVDEC surfaces. On a 16-thread CPU a 1080p H.264 stream asks for 39 > the
        # 32-surface limit and cuvidCreateDecoder fails with CUDA_ERROR_INVALID_VALUE.
        head += ["-hwaccel", "cuda", "-hwaccel_output_format", "cuda", "-threads", "1"]
        head += ["-i", info.path]
        head += ["-vf", f"scale_cuda=-2:{height}:format=nv12", "-c:v", spec.name]
        head += list(spec.intra_args)  # no -pix_fmt: frames are CUDA surfaces, already nv12
    else:
        head += ["-i", info.path, "-vf", f"scale=-2:{height}:flags=bicubic"]
        head += spec.intra_ffmpeg_args()
    return [
        *head,
        *("-map", "0:v:0", "-map", "0:a:0?", "-sn", "-dn"),
        # CFR conform: duplicates/drops frames so VFR sources land on an exact frame grid.
        *("-fps_mode", "cfr", "-r", f"{video.fps_num}/{video.fps_den}"),
        *("-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart"),
        str(out),
    ]


def _measure(ffprobe: str, path: Path) -> tuple[int, int, int]:
    shown = "stream=width,height,nb_read_packets"
    cmd = [ffprobe, "-v", "error", "-select_streams", "v:0", "-count_packets"]
    result = run([*cmd, "-show_entries", shown, "-of", "json", str(path)], timeout=300.0)
    if not result.ok:
        raise KinetixError(f"proxy verification failed: {result.error_line}")
    stream = json.loads(result.stdout)["streams"][0]
    return int(stream["width"]), int(stream["height"]), int(stream["nb_read_packets"])


def build_proxy(info: MediaInfo, *, height: int = 720) -> Proxy:
    """Build (or fetch from cache) the all-intra CFR proxy for ``info``."""
    video = info.video
    if video is None:
        raise KinetixError(f"{Path(info.path).name} has no video stream")
    target = _even(min(height, video.height))
    key = cache.key_of("proxy", PROXY_VERSION, info.sha256, target)
    out, meta = cache.entry("proxy", key, ".mp4"), cache.entry("proxy", key, ".json")
    if out.is_file() and meta.is_file():
        return replace(Proxy(**json.loads(meta.read_text(encoding="utf-8"))), cache_hit=True)

    ffmpeg = require("ffmpeg", fix=FFMPEG_FIX)
    ffprobe = require("ffprobe", fix=FFMPEG_FIX)
    spec = _encoder(ffmpeg)
    note, decode = "", "software"
    started = time.perf_counter()
    with cache.atomic_output(out) as tmp:
        result = None
        if spec.kind == "nvenc":
            result = run(
                _command(ffmpeg, info, target, tmp, gpu_decode=True), timeout=_ENCODE_TIMEOUT_S
            )
            decode = "gpu"
            if not result.ok:
                # Expected for streams NVDEC cannot decode (e.g. 10-bit H.264, common in anime).
                note = f"GPU decode unavailable ({result.error_line}); used software decode"
                result, decode = None, "software"
        if result is None:
            result = run(
                _command(ffmpeg, info, target, tmp, gpu_decode=False), timeout=_ENCODE_TIMEOUT_S
            )
        if not result.ok:
            raise KinetixError(f"proxy encode failed: {result.error_line}")
        seconds = time.perf_counter() - started
        width, out_height, frames = _measure(ffprobe, tmp)
    proxy = Proxy(
        path=str(out),
        width=width,
        height=out_height,
        fps_num=video.fps_num,
        fps_den=video.fps_den,
        frames=frames,
        encoder=spec.name,
        decode=decode,
        seconds=round(seconds, 3),
        speed_x=round(info.duration_s / seconds, 1) if seconds > 0 else 0.0,
        note=note,
        cache_hit=False,
    )
    with cache.atomic_output(meta) as tmp_meta:
        tmp_meta.write_text(json.dumps(asdict(proxy), indent=2), encoding="utf-8")
    return proxy
