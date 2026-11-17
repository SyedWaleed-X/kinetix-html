"""Hardware detection: pick the fastest H.264 encoder that *actually works* here.

Order: NVENC -> VideoToolbox -> Quick Sync -> AMF -> CPU libx264. An encoder being
compiled into ffmpeg proves nothing (no GPU, old driver), so each candidate must pass
a real 6-frame encode before it is selected.
"""

from __future__ import annotations

from dataclasses import dataclass

from kinetix.proc import run, which

SMOKE_SOURCE = "testsrc2=size=256x256:rate=30:duration=0.2"


@dataclass(frozen=True, slots=True)
class EncoderSpec:
    name: str  # ffmpeg encoder name
    kind: str  # nvenc | videotoolbox | qsv | amf | cpu
    label: str
    quality_args: tuple[str, ...]  # delivery encodes (long GOP)
    proxy_args: tuple[str, ...]  # scrub proxies: short GOP (PROXY_GOP), no B-frames

    def ffmpeg_args(self) -> list[str]:
        return ["-c:v", self.name, *self.quality_args, "-pix_fmt", "yuv420p"]

    def proxy_ffmpeg_args(self) -> list[str]:
        return ["-c:v", self.name, *self.proxy_args, "-pix_fmt", "yuv420p"]


# Proxies: a keyframe every 8 frames, no B-frames (decode order = display order, so frame
# k is the k-th decoded). Measured (bench/bench_proxy_size.py, ADR-044): all-intra QP 20 was
# 6.9 GB per 20 minutes of 1080p; GOP 8 is 0.8-2.0 GB at >= 46.9 dB PSNR on three sources,
# and random seeks cost at most 7 extra decodes.
PROXY_GOP = 8
_PROXY_GOP = ("-g", str(PROXY_GOP), "-bf", "0")

# Priority order. First candidate that passes a smoke encode wins.
CANDIDATES: tuple[EncoderSpec, ...] = (
    EncoderSpec(
        "h264_nvenc",
        "nvenc",
        "NVIDIA NVENC",
        ("-preset", "p5", "-tune", "hq", "-rc", "vbr", "-cq", "19", "-b:v", "0"),
        # The low-latency tune: no B-frame or lookahead machinery (all-intra under `-tune hq`
        # was rejected). constqp: a proxy needs even quality, not a bitrate. QP 22, not 24:
        # proxy loss stacks on the export's, so keep ~1 dB of margin over the measured bar.
        (*("-preset", "p4", "-tune", "ll", "-rc", "constqp", "-qp", "22"), *_PROXY_GOP),
    ),
    EncoderSpec(
        "h264_videotoolbox",
        "videotoolbox",
        "Apple VideoToolbox",
        ("-q:v", "60"),
        ("-q:v", "60", *_PROXY_GOP),
    ),
    EncoderSpec(
        "h264_qsv",
        "qsv",
        "Intel Quick Sync",
        ("-global_quality", "20"),
        ("-global_quality", "20", *_PROXY_GOP),
    ),
    EncoderSpec(
        "h264_amf",
        "amf",
        "AMD AMF",
        ("-quality", "quality", "-rc", "cqp", "-qp_i", "19", "-qp_p", "19"),
        ("-quality", "speed", "-rc", "cqp", "-qp_i", "20", "-qp_p", "22", *_PROXY_GOP),
    ),
    EncoderSpec(
        "libx264",
        "cpu",
        "CPU libx264",
        ("-preset", "veryfast", "-crf", "18"),
        ("-preset", "veryfast", "-crf", "18", *_PROXY_GOP),
    ),
)


@dataclass(frozen=True, slots=True)
class EncoderProbe:
    spec: EncoderSpec
    listed: bool  # compiled into this ffmpeg build
    works: bool  # passed a real encode
    reason: str  # why it failed, empty when it works


@dataclass(frozen=True, slots=True)
class GpuInfo:
    name: str
    vram_mb: int
    driver: str


def _listing(ffmpeg: str, flag: str) -> set[str]:
    """Names from `ffmpeg -encoders|-decoders|-filters` (second whitespace column)."""
    result = run([ffmpeg, "-hide_banner", flag])
    names: set[str] = set()
    for line in result.stdout.splitlines():
        parts = line.split()
        if len(parts) >= 2:
            names.add(parts[1])
    return names


def listed_encoders(ffmpeg: str) -> set[str]:
    return _listing(ffmpeg, "-encoders")


def listed_decoders(ffmpeg: str) -> set[str]:
    return _listing(ffmpeg, "-decoders")


def listed_filters(ffmpeg: str) -> set[str]:
    return _listing(ffmpeg, "-filters")


def smoke_encode(ffmpeg: str, spec: EncoderSpec) -> tuple[bool, str]:
    """Encode a few synthetic frames to the null muxer. Returns (works, failure_reason)."""
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", SMOKE_SOURCE]
    # Both argument sets must work: an encoder that can deliver but not build proxies
    # (or the reverse) would fail later, mid-job, instead of here.
    for args in (spec.ffmpeg_args(), spec.proxy_ffmpeg_args()):
        result = run([*cmd, *args, "-f", "null", "-"], timeout=20.0)
        if not result.ok:
            return False, result.error_line
    return True, ""


def probe_encoders(ffmpeg: str) -> list[EncoderProbe]:
    listed = listed_encoders(ffmpeg)
    probes: list[EncoderProbe] = []
    for spec in CANDIDATES:
        if spec.name not in listed:
            probes.append(EncoderProbe(spec, False, False, "not compiled into this ffmpeg"))
            continue
        works, reason = smoke_encode(ffmpeg, spec)
        probes.append(EncoderProbe(spec, True, works, reason))
    return probes


def pick_encoder(probes: list[EncoderProbe]) -> EncoderSpec | None:
    """First working encoder in priority order, or None if even libx264 fails."""
    return next((p.spec for p in probes if p.works), None)


def detect_encoder(ffmpeg: str | None = None) -> EncoderSpec | None:
    binary = ffmpeg or which("ffmpeg")
    return pick_encoder(probe_encoders(binary)) if binary else None


def nvidia_gpus() -> list[GpuInfo]:
    """GPUs reported by nvidia-smi; empty list when there is no NVIDIA stack."""
    smi = which("nvidia-smi")
    if not smi:
        return []
    query = "--query-gpu=name,memory.total,driver_version"
    result = run([smi, query, "--format=csv,noheader,nounits"], timeout=10.0)
    gpus: list[GpuInfo] = []
    for line in result.stdout.splitlines() if result.ok else []:
        fields = [f.strip() for f in line.split(",")]
        if len(fields) == 3 and fields[1].isdigit():
            gpus.append(GpuInfo(fields[0], int(fields[1]), fields[2]))
    return gpus
