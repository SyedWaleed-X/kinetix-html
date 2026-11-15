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
    intra_args: tuple[str, ...]  # all-intra encodes (scrub proxies): every frame a keyframe

    def ffmpeg_args(self) -> list[str]:
        return ["-c:v", self.name, *self.quality_args, "-pix_fmt", "yuv420p"]

    def intra_ffmpeg_args(self) -> list[str]:
        return ["-c:v", self.name, *self.intra_args, "-pix_fmt", "yuv420p"]


_INTRA_GOP = ("-g", "1", "-bf", "0")

# Priority order. First candidate that passes a smoke encode wins.
CANDIDATES: tuple[EncoderSpec, ...] = (
    EncoderSpec(
        "h264_nvenc",
        "nvenc",
        "NVIDIA NVENC",
        ("-preset", "p5", "-tune", "hq", "-rc", "vbr", "-cq", "19", "-b:v", "0"),
        # NVENC rejects `-g 1` under `-tune hq` ("Gop Length should be greater than number of
        # B frames + 1") even with -bf 0; the low-latency tune has no B-frame/lookahead
        # machinery, so a GOP of one is accepted. constqp: intra frames need no rate control.
        (*("-preset", "p4", "-tune", "ll", "-rc", "constqp", "-qp", "20"), *_INTRA_GOP),
    ),
    EncoderSpec(
        "h264_videotoolbox",
        "videotoolbox",
        "Apple VideoToolbox",
        ("-q:v", "60"),
        ("-q:v", "60", *_INTRA_GOP),
    ),
    EncoderSpec(
        "h264_qsv",
        "qsv",
        "Intel Quick Sync",
        ("-global_quality", "20"),
        ("-global_quality", "20", *_INTRA_GOP),
    ),
    EncoderSpec(
        "h264_amf",
        "amf",
        "AMD AMF",
        ("-quality", "quality", "-rc", "cqp", "-qp_i", "19", "-qp_p", "19"),
        ("-quality", "speed", "-rc", "cqp", "-qp_i", "20", *_INTRA_GOP),
    ),
    EncoderSpec(
        "libx264",
        "cpu",
        "CPU libx264",
        ("-preset", "veryfast", "-crf", "18"),
        ("-preset", "veryfast", "-crf", "18", *_INTRA_GOP),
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
    for args in (spec.ffmpeg_args(), spec.intra_ffmpeg_args()):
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
