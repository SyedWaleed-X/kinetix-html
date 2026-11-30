"""Depth: a temporally steady depth video for a range of a clip (white = near).

    proxy frames -> Video-Depth-Anything-Small, 32-frame windows streamed shot by shot
    -> disparity aligned window to window -> steady 0..1 range -> gray all-intra MP4

Why this model (bench/depth_spike.py vs bench/vda_spike.py, wolf.mp4 0-240, RTX 3060): per-frame
Depth-Anything-V2-Small shimmers at 2.0x the picture's own frame-to-frame change (second
difference, so steady motion does not count); Video-Depth-Anything-Small at 0.8x. Depth that
crawls makes depth fog and focus pulls crawl, so steadiness wins over per-frame speed.

The upstream ``infer_video_depth`` holds the whole clip in RAM and resizes on the CPU; this is
the same windowing (overlap of keyframes, least-squares scale/shift onto the previous window,
an 8-frame cross-fade) streamed with GPU preprocessing, so RAM is flat for 20-minute clips.
Windows restart at every shot cut: depth continuity across a cut is meaningless and the
previous shot's keyframes would only pull the new shot's scale the wrong way.
"""

from __future__ import annotations

import gc
import itertools
import json
import time
from collections import deque
from collections.abc import Callable, Iterator
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol

import numpy as np

from kinetix import cache, media, paths, proxy, vendor
from kinetix.errors import KinetixError
from kinetix.media import FFMPEG_FIX
from kinetix.proc import feed, require, run_bytes

if TYPE_CHECKING:
    import torch

DEPTH_VERSION = 1  # part of the cache key: bump when the depth pipeline changes
DEPTH_FIX = (
    "uv sync --extra roto && uv run kinetix setup-vendor && uv run kinetix models --download"
)
REPOS = ("VideoDepthAnything",)
MODEL_FILES = ("video_depth_anything_vits.pth",)
INPUT = 518  # model short side (upstream default); a multiple of the 14 px ViT patch
WINDOW = 32  # frames per forward pass: the temporal head is trained on 32
OVERLAP = 10  # leading slots of each window refilled with the previous window's keyframes
KEYFRAMES = (0, 12, 24, 25, 26, 27, 28, 29, 30, 31)  # 0 = shot anchor, 12 = scale ref, 24.. = tail
BLEND = 8  # trailing frames cross-faded between consecutive windows
RANGE_RADIUS = 15  # frames each side over which the 2nd/98th percentile range is averaged
LEVEL_SAMPLES = 8  # frames whose depth levels the reply lists (evenly spaced in the range)
LEVEL_WIDTH = 160  # px: a percentile does not need the full picture
MEAN = (0.485, 0.456, 0.406)
STD = (0.229, 0.224, 0.225)


@dataclass(frozen=True, slots=True)
class Level:
    """Depth values (0..1, 1 = near) of one frame of the depth video, read back from the
    file: a focus or fog value is chosen from these, not guessed (KX-COLD-20 guessed 0.18,
    then 0.82)."""

    frame: int  # clip frame
    far: float  # 10th percentile: the background
    mid: float  # median
    near: float  # 90th percentile: the closest things
    center: float  # median of the middle third of the picture: usually the subject


@dataclass(frozen=True, slots=True)
class Depth:
    path: str  # grayscale MP4, white = near. Frame k is clip frame `start + k`.
    start: int  # clip frames, [start, end)
    end: int
    frames: int
    width: int
    height: int
    fps_num: int
    fps_den: int
    shots: int  # windows restart at each cut inside the range
    model_width: int
    model_height: int
    seconds: float
    processing_fps: float
    peak_vram_mb: int
    cache_hit: bool
    # Sampled from the written video, cached or fresh. focus = levels[i].center keeps the
    # subject sharp; fog between far and mid hazes the background only.
    levels: list[Level] = field(default_factory=list)


def model_size(width: int, height: int) -> tuple[int, int]:
    """Model input (w, h): short side INPUT, multiples of 14. Upstream shrinks frames wider
    than 16:9 so a 32-frame window still fits in memory; same rule here."""
    ratio = max(width, height) / min(width, height)
    short = INPUT if ratio <= 1.78 else round(INPUT * 1.777 / ratio / 14) * 14
    long = round(short * ratio / 14) * 14
    return (long, short) if width >= height else (short, long)


def shot_spans(start: int, end: int, cuts: list[int]) -> list[tuple[int, int]]:
    """[start, end) split at every cut strictly inside it."""
    bounds = [start, *sorted(c for c in cuts if start < c < end), end]
    return list(itertools.pairwise(bounds))


def _scale_shift(pred: torch.Tensor, target: torch.Tensor) -> tuple[float, float]:
    """Least squares s, t minimising |s * pred + t - target|^2 over every pixel."""
    p, t = pred.double().flatten(), target.double().flatten()
    a00, a01, n = (p * p).sum(), p.sum(), float(p.numel())
    b0, b1 = (p * t).sum(), t.sum()
    det = a00 * n - a01 * a01
    if float(det) == 0.0:  # a flat (blank) frame has no scale to fit: keep the window as is
        return 1.0, 0.0
    return float((n * b0 - a01 * b1) / det), float((a00 * b1 - a01 * b0) / det)


def _prepared(blocks: Iterator[np.ndarray], size: tuple[int, int]) -> Iterator[torch.Tensor]:
    """Proxy RGB blocks -> normalised (3, h, w) CUDA tensors at the model size, one per frame."""
    import torch
    import torch.nn.functional as F

    mean = torch.tensor(MEAN, device="cuda").view(1, 3, 1, 1)
    std = torch.tensor(STD, device="cuda").view(1, 3, 1, 1)
    width, height = size
    for block in blocks:
        rgb = torch.from_numpy(block.copy()).cuda().permute(0, 3, 1, 2).float().div_(255)
        small = F.interpolate(rgb, (height, width), mode="bilinear", antialias=True)
        yield from (small - mean) / std


def _padded[T](items: Iterator[T]) -> Iterator[T]:
    """``items``, then its last item forever: windows past a shot's end are padded with the
    shot's last frame (upstream does the same)."""
    last: T | None = None
    for last in items:
        yield last
    if last is None:
        return
    while True:
        yield last


def _shot_depth(
    model: torch.nn.Module, frames: Iterator[torch.Tensor], count: int
) -> Iterator[torch.Tensor]:
    """Aligned disparity (h, w) for each of ``count`` frames of one shot, in order."""
    import torch

    source = _padded(frames)

    def take(n: int) -> list[torch.Tensor]:
        return list(itertools.islice(source, n))

    weights = torch.linspace(0, 1, BLEND).tolist()
    pending: deque[torch.Tensor] = deque()  # aligned; the last BLEND may still be cross-faded
    emitted, window_start = 0, 0
    keys: torch.Tensor | None = None
    anchor: torch.Tensor | None = None  # the shot's first frame, the scale every window keeps
    reference: torch.Tensor | None = None  # aligned depth of the previous window's slot 12
    while True:
        new = take(WINDOW if keys is None else WINDOW - OVERLAP)
        window = torch.stack(new if keys is None else [*keys, *new])
        with torch.autocast("cuda", dtype=torch.float16, enabled=window.is_cuda):
            raw = model(window[None])[0].float()
        if anchor is None or reference is None:
            aligned = raw
            anchor = raw[0]
            pending.extend(aligned)
        else:
            scale, shift = _scale_shift(raw[:2], torch.stack([anchor, reference]))
            aligned = (raw * scale + shift).clamp_min(0)
            tail = [pending.pop() for _ in range(BLEND)][::-1]
            overlap = aligned[OVERLAP - BLEND : OVERLAP]
            faded = zip(tail, overlap, weights, strict=True)
            pending.extend(a * (1 - w) + b * w for a, b, w in faded)
            pending.extend(aligned[OVERLAP:])
        reference = aligned[12]
        keys = window[list(KEYFRAMES)]
        window_start += WINDOW - OVERLAP
        if window_start >= count:
            break
        while len(pending) > BLEND:
            yield pending.popleft()
            emitted += 1
    while pending and emitted < count:
        yield pending.popleft()
        emitted += 1


def _steady(depths: Iterator[torch.Tensor]) -> Iterator[torch.Tensor]:
    """0..1 depth (1 = near) using the 2nd..98th percentile range averaged over +-RANGE_RADIUS
    frames: per-frame ranges pump as the subject approaches; a shot-wide range would need a
    second pass. Needs RANGE_RADIUS frames of lookahead (a small ring buffer)."""
    import torch

    buffer: deque[torch.Tensor] = deque()
    lows: list[float] = []
    highs: list[float] = []
    quantiles: torch.Tensor | None = None

    def scaled(i: int) -> torch.Tensor:
        a, b = max(0, i - RANGE_RADIUS), i + RANGE_RADIUS + 1
        low = sum(lows[a:b]) / len(lows[a:b])
        high = sum(highs[a:b]) / len(highs[a:b])
        return ((buffer.popleft() - low) / max(high - low, 1e-6)).clamp_(0, 1)

    done = 0
    for d in depths:
        if quantiles is None:
            quantiles = torch.tensor([0.02, 0.98], device=d.device)
        low, high = torch.quantile(d[::4, ::4].flatten(), quantiles).tolist()
        lows.append(low)
        highs.append(high)
        buffer.append(d)
        if len(lows) - done > RANGE_RADIUS:
            yield scaled(done)
            done += 1
    while buffer:
        yield scaled(done)
        done += 1


def _gray_frames(
    model: torch.nn.Module,
    built: proxy.Proxy,
    spans: list[tuple[int, int]],
    size: tuple[int, int],
    stats: dict[str, Any],
) -> Iterator[bytes]:
    import torch
    import torch.nn.functional as F

    started = time.perf_counter()
    count = 0
    with torch.inference_mode():
        for a, b in spans:
            frames = _prepared(proxy.rgb_blocks(built, a, b), size)
            for d in _steady(_shot_depth(model, frames, b - a)):
                full = F.interpolate(d[None, None], (built.height, built.width), mode="bilinear")
                yield full[0, 0].mul(255).round().byte().cpu().numpy().tobytes()
                count += 1
    stats["processing_fps"] = count / max(time.perf_counter() - started, 1e-6)
    stats["peak_vram_mb"] = torch.cuda.max_memory_allocated() // 2**20


class _Attention(Protocol):
    """The attributes of the vendored DINOv2 ``Attention`` that its forward uses."""

    qkv: Callable[[torch.Tensor], torch.Tensor]
    proj: Callable[[torch.Tensor], torch.Tensor]
    num_heads: int
    scale: float


def _fused_attention(self: _Attention, x: torch.Tensor) -> torch.Tensor:
    """DINOv2 ``Attention.forward`` with torch's fused kernel instead of an explicit
    (N x N) score matrix: same math, but a 32-frame window at 784x518 materialised ~1.6 GB
    of scores per layer without xformers (measured 7.1 GB peak, 11 fps)."""
    import torch.nn.functional as F

    b, n, c = x.shape
    qkv = self.qkv(x).reshape(b, n, 3, self.num_heads, c // self.num_heads).permute(2, 0, 3, 1, 4)
    out = F.scaled_dot_product_attention(qkv[0], qkv[1], qkv[2], scale=self.scale)
    return self.proj(out.transpose(1, 2).reshape(b, n, c))


def _load_model() -> torch.nn.Module:
    import torch
    from video_depth_anything.dinov2_layers.attention import Attention  # ty: ignore[import-not-found] - vendored, on sys.path at runtime
    from video_depth_anything.video_depth import VideoDepthAnything  # ty: ignore[import-not-found] - vendored, on sys.path at runtime

    Attention.forward = _fused_attention  # MemEffAttention falls back to this without xformers

    # The Small checkpoint's architecture (upstream run.py model_configs["vits"]).
    model = VideoDepthAnything(encoder="vits", features=64, out_channels=[48, 96, 192, 384])
    weights = paths.models_dir() / MODEL_FILES[0]
    model.load_state_dict(torch.load(weights, map_location="cpu", weights_only=True), strict=True)
    return model.cuda().eval()


def levels(video: Path, start: int, frames: int, size: tuple[int, int]) -> list[Level]:
    """Far/mid/near/center depth of LEVEL_SAMPLES frames of a depth video whose frame k is
    clip frame ``start + k``: one ffmpeg call decodes them, small and gray."""
    picks = sorted({round(i * (frames - 1) / max(LEVEL_SAMPLES - 1, 1)) for i in range(
        min(LEVEL_SAMPLES, frames))})  # fmt: skip
    width = LEVEL_WIDTH
    height = max(2, round(width * size[1] / size[0] / 2) * 2)
    chosen = "+".join(rf"eq(n\,{k})" for k in picks)  # a filtergraph comma, escaped
    ffmpeg = require("ffmpeg", fix=FFMPEG_FIX)
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-i", str(video), "-vf",
           f"select={chosen},scale={width}:{height}:flags=area", "-fps_mode", "passthrough",
           "-f", "rawvideo", "-pix_fmt", "gray", "pipe:1"]  # fmt: skip
    raw = run_bytes(cmd, timeout=120.0)
    if len(raw) != len(picks) * width * height:
        raise KinetixError(f"decoded {len(raw)} bytes of {video.name}, wanted {len(picks)} frames")
    grays = np.frombuffer(raw, np.uint8).reshape(len(picks), height, width)
    found: list[Level] = []
    for k, gray in zip(picks, grays, strict=True):
        far, mid, near = np.quantile(gray, (0.1, 0.5, 0.9))
        box = gray[height // 3 : 2 * height // 3, width // 3 : 2 * width // 3]
        values = (float(far), float(mid), float(near), float(np.median(box)))
        found.append(Level(start + k, *(round(v / 255, 2) for v in values)))
    return found


def depth(src: Path, start: int, end: int, cuts: list[int]) -> Depth:
    """Depth video for clip frames [start, end) of ``src``; ``cuts`` from the analysis."""
    info = media.probe(src)
    if info.video is None:
        raise KinetixError(f"{src.name} has no video stream", fix="pass a video file")
    built = proxy.build_proxy(info)
    end = built.frames if end <= 0 else min(end, built.frames)
    if not 0 <= start < end:
        raise KinetixError(
            f"empty range {start}..{end}", fix=f"use 0 <= start < end <= {built.frames}"
        )
    spans = shot_spans(start, end, cuts)
    size = model_size(built.width, built.height)
    manifest = vendor.load_manifest()
    weights = [m.sha256 for m in manifest.models if m.file in MODEL_FILES]
    key = cache.key_of("depth", DEPTH_VERSION, info.sha256, built.height, spans, size, weights)
    out, meta = cache.entry("depth", key, ".mp4"), cache.entry("depth", key, ".json")
    if out.is_file() and meta.is_file():
        saved = json.loads(meta.read_text(encoding="utf-8"))
        saved.pop("levels", None)  # always read back from the video itself
        found = levels(out, start, end - start, (built.width, built.height))
        return replace(Depth(**saved, cache_hit=False), cache_hit=True, levels=found)

    vendor.require_tier(REPOS, MODEL_FILES, DEPTH_FIX)
    import torch

    if not torch.cuda.is_available():
        raise KinetixError("the depth pass needs a CUDA GPU here", fix="uv run kinetix doctor")
    torch.cuda.reset_peak_memory_stats()
    started = time.perf_counter()
    model = _load_model()
    stats: dict[str, Any] = {}
    try:
        with cache.atomic_output(out) as tmp:
            grays = _gray_frames(model, built, spans, size, stats)
            result = feed(proxy.gray_video_command(built, tmp), grays)
            if not result.ok:
                raise KinetixError(f"depth encode failed: {result.error_line}")
    finally:
        del model
        gc.collect()
        torch.cuda.empty_cache()
    result_depth = Depth(
        path=str(out),
        start=start,
        end=end,
        frames=end - start,
        width=built.width,
        height=built.height,
        fps_num=built.fps_num,
        fps_den=built.fps_den,
        shots=len(spans),
        model_width=size[0],
        model_height=size[1],
        seconds=round(time.perf_counter() - started, 2),
        processing_fps=round(float(stats.get("processing_fps", 0.0)), 1),
        peak_vram_mb=int(stats.get("peak_vram_mb", 0)),
        cache_hit=False,
    )
    with cache.atomic_output(meta) as tmp_meta:
        saved = {k: v for k, v in asdict(result_depth).items() if k != "cache_hit"}
        tmp_meta.write_text(json.dumps(saved), encoding="utf-8")
    found = levels(out, start, end - start, (built.width, built.height))
    return replace(result_depth, levels=found)
