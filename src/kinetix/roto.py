"""Rotoscoping: a few clicks on one frame -> an alpha matte video for a range of a clip.

    SAM2.1 B+ (clicks -> first-frame mask) -> MatAnyone2 (mask -> alpha, frame by frame)
    -> grayscale all-intra MP4 in the cache, frame k = clip frame start + k

Measured on wolf.mp4 (bench/roto_spike.py, RTX 3060): MatAnyone2 8.6 fps at 1080x720,
1.1 GB peak VRAM; SAM2 0.7 GB. So this is a cached pass over a targeted range, never a
per-frame step of rendering (AGENTS.md speed invariant). Frames stream from the proxy in
blocks and alpha streams into the encoder, so RAM stays flat however long the range is.
Models are loaded one at a time and released before returning.
"""

from __future__ import annotations

import gc
import importlib.util
import json
import sys
import time
from collections.abc import Iterator
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any

import numpy as np

from kinetix import cache, media, paths, proxy, vendor
from kinetix.errors import KinetixError
from kinetix.media import FFMPEG_FIX
from kinetix.proc import feed, require, run_bytes

ROTO_VERSION = 1  # part of the cache key: bump when the matte pipeline changes
ROTO_FIX = "uv sync --extra roto && uv run kinetix setup-vendor && uv run kinetix models --download"
BLOCK = 48  # frames decoded per ffmpeg call: bounds RAM at ~110 MB for 1080x720 RGB
WARMUP = 10  # MatAnyone2 settles its memory on the first frame this many times first
SAM_CONFIG = "configs/sam2.1/sam2.1_hiera_b+.yaml"


@dataclass(frozen=True, slots=True)
class Matte:
    path: str  # grayscale MP4: white = subject. Frame k is clip frame `start + k`.
    start: int  # clip frames, [start, end)
    end: int
    frames: int
    width: int
    height: int
    fps_num: int
    fps_den: int
    sam_score: float  # SAM2's confidence in the first-frame mask (0..1); < 0.8 deserves a look
    seconds: float
    processing_fps: float
    peak_vram_mb: int
    cache_hit: bool


def parse_points(text: str) -> list[tuple[float, float]]:
    """'0.48,0.56;0.3,0.5' -> [(0.48, 0.56), (0.3, 0.5)], normalised 0..1 frame coordinates."""
    points: list[tuple[float, float]] = []
    for part in (p.strip() for p in text.split(";") if p.strip()):
        try:
            x, y = (float(v) for v in part.split(","))
        except ValueError as exc:
            raise KinetixError(f"bad point {part!r}", fix="use 'x,y;x,y' with 0..1 values") from exc
        if not (0 <= x <= 1 and 0 <= y <= 1):
            raise KinetixError(f"point {part!r} is outside the frame", fix="use 0..1 coordinates")
        points.append((x, y))
    return points


def _require_tier() -> None:
    if importlib.util.find_spec("torch") is None:
        raise KinetixError("the roto tier is not installed", fix=ROTO_FIX)
    manifest = vendor.load_manifest()
    for name in ("MatAnyone2", "sam2"):
        repo = next(r for r in manifest.repos if r.name == name)
        if vendor.repo_head(repo) != repo.sha:
            raise KinetixError(
                f"vendor/{name} is missing or not at its pinned commit", fix=ROTO_FIX
            )
    for model in manifest.models:
        if not vendor.model_present(model):
            raise KinetixError(f"model {model.file} is missing", fix=ROTO_FIX)
    for repo_dir in ("MatAnyone2", "sam2"):
        path = str(paths.vendor_dir() / repo_dir)
        if path not in sys.path:
            sys.path.insert(0, path)


def _blocks(built: proxy.Proxy, start: int, end: int) -> Iterator[np.ndarray]:
    """RGB frames start..end-1 of the proxy, BLOCK at a time. Every proxy frame is
    self-contained, so a block is one contiguous byte range and one ffmpeg call."""
    offsets: list[int] = json.loads(Path(built.index).read_text(encoding="utf-8"))
    size = Path(built.path).stat().st_size
    ffmpeg = require("ffmpeg", fix=FFMPEG_FIX)
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-f", "h264", "-i", "pipe:0"]
    cmd += ["-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"]
    with Path(built.path).open("rb") as handle:
        for first in range(start, end, BLOCK):
            last = min(first + BLOCK, end)
            handle.seek(offsets[first])
            data = handle.read((offsets[last] if last < len(offsets) else size) - offsets[first])
            raw = run_bytes(cmd, stdin=data, timeout=600.0)
            yield np.frombuffer(raw, np.uint8).reshape(-1, built.height, built.width, 3)


def _first_mask(
    frame: np.ndarray, include: list[tuple[float, float]], exclude: list[tuple[float, float]]
) -> tuple[np.ndarray, float]:
    import torch
    from hydra import initialize_config_module
    from hydra.core.global_hydra import GlobalHydra
    from sam2.build_sam import build_sam2  # ty: ignore[import-not-found] - vendored, on sys.path at runtime
    from sam2.sam2_image_predictor import SAM2ImagePredictor  # ty: ignore[import-not-found] - vendored, on sys.path at runtime

    # SAM2 and MatAnyone2 each configure the process-wide Hydra singleton their own way;
    # reset it to SAM2's before every use so the order of calls never matters.
    GlobalHydra.instance().clear()
    initialize_config_module("sam2", version_base="1.2")
    height, width = frame.shape[:2]
    weights = paths.models_dir() / "sam2.1_hiera_base_plus.pt"
    model = build_sam2(SAM_CONFIG, str(weights), device="cuda")
    try:
        predictor = SAM2ImagePredictor(model)
        coords = np.array([[x * width, y * height] for x, y in [*include, *exclude]])
        labels = np.array([1] * len(include) + [0] * len(exclude))
        with torch.inference_mode(), torch.autocast("cuda", dtype=torch.bfloat16):
            predictor.set_image(frame.copy())  # writable: torchvision warns on read-only arrays
            masks, scores, _ = predictor.predict(
                point_coords=coords, point_labels=labels, multimask_output=True
            )
        best = int(np.argmax(scores))
        return masks[best].astype(np.uint8) * 255, float(scores[best])
    finally:
        del model
        gc.collect()
        torch.cuda.empty_cache()


def _alphas(
    blocks: Iterator[np.ndarray], mask: np.ndarray, stats: dict[str, Any]
) -> Iterator[bytes]:
    """MatAnyone2 alpha (gray bytes) for every frame the blocks yield, in order."""
    import torch
    from hydra.core.global_hydra import GlobalHydra
    from matanyone2.inference.inference_core import InferenceCore  # ty: ignore[import-not-found] - vendored, on sys.path at runtime
    from matanyone2.utils.get_default_model import get_matanyone2_model  # ty: ignore[import-not-found] - vendored, on sys.path at runtime

    GlobalHydra.instance().clear()
    model = get_matanyone2_model(str(paths.models_dir() / "matanyone2.pth"), torch.device("cuda"))
    core = InferenceCore(model, cfg=model.cfg)
    started = time.perf_counter()
    count = 0
    try:
        with torch.inference_mode(), torch.autocast("cuda", dtype=torch.float16):
            target = torch.from_numpy(mask).float().cuda()
            for block in blocks:
                for frame in block:
                    image = torch.from_numpy(frame).permute(2, 0, 1).float().div(255).cuda()
                    if count == 0:
                        # The first frame is repeated WARMUP times so the memory settles
                        # on the mask before it has to track motion (MatAnyone2's recipe).
                        core.step(image, target, objects=[1])
                        for _ in range(WARMUP):
                            prob = core.step(image, first_frame_pred=True)
                    else:
                        prob = core.step(image)
                    alpha = core.output_prob_to_mask(prob).float().clamp(0, 1).mul(255)
                    yield alpha.round().byte().cpu().numpy().tobytes()
                    count += 1
        stats["processing_fps"] = count / max(time.perf_counter() - started, 1e-6)
        stats["peak_vram_mb"] = torch.cuda.max_memory_allocated() // 2**20
    finally:
        del core, model
        gc.collect()
        torch.cuda.empty_cache()


def rotoscope(
    src: Path,
    start: int,
    end: int,
    include: list[tuple[float, float]],
    exclude: list[tuple[float, float]],
) -> Matte:
    """Alpha matte for clip frames [start, end) of ``src``, seeded by clicks on frame ``start``."""
    info = media.probe(src)
    if info.video is None:
        raise KinetixError(f"{src.name} has no video stream", fix="pass a video file")
    built = proxy.build_proxy(info)
    end = built.frames if end <= 0 else min(end, built.frames)
    if not 0 <= start < end:
        raise KinetixError(
            f"empty range {start}..{end}", fix=f"use 0 <= start < end <= {built.frames}"
        )
    if not include:
        raise KinetixError(
            "no points on the subject", fix="pass include='x,y' (0..1) on the subject"
        )
    manifest = vendor.load_manifest()
    weights = [m.sha256 for m in manifest.models]
    key = cache.key_of("matte", ROTO_VERSION, info.sha256, start, end, include, exclude, weights)
    out, meta = cache.entry("mattes", key, ".mp4"), cache.entry("mattes", key, ".json")
    if out.is_file() and meta.is_file():
        saved = json.loads(meta.read_text(encoding="utf-8"))
        return replace(Matte(**saved, cache_hit=False), cache_hit=True)

    _require_tier()
    import torch

    if not torch.cuda.is_available():
        raise KinetixError("rotoscoping needs a CUDA GPU here", fix="uv run kinetix doctor")
    torch.cuda.reset_peak_memory_stats()
    started = time.perf_counter()
    first = next(_blocks(built, start, start + 1))[0]
    mask, score = _first_mask(first, include, exclude)
    stats: dict[str, Any] = {}
    ffmpeg = require("ffmpeg", fix=FFMPEG_FIX)
    rate = f"{built.fps_num}/{built.fps_den}"
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "gray"]
    cmd += ["-s", f"{built.width}x{built.height}", "-r", rate, "-i", "pipe:0"]
    # libx264 at near-lossless quality: mattes are smooth gray images where block noise on
    # the edge shows up as a buzzing outline. CPU encode is far faster than the 8 fps matting.
    cmd += ["-c:v", "libx264", "-preset", "veryfast", "-qp", "4", "-g", "1", "-pix_fmt", "yuv420p"]
    with cache.atomic_output(out) as tmp:
        result = feed([*cmd, str(tmp)], _alphas(_blocks(built, start, end), mask, stats))
        if not result.ok:
            raise KinetixError(f"matte encode failed: {result.error_line}")
    matte = Matte(
        path=str(out),
        start=start,
        end=end,
        frames=end - start,
        width=built.width,
        height=built.height,
        fps_num=built.fps_num,
        fps_den=built.fps_den,
        sam_score=round(score, 3),
        seconds=round(time.perf_counter() - started, 2),
        processing_fps=round(float(stats.get("processing_fps", 0.0)), 1),
        peak_vram_mb=int(stats.get("peak_vram_mb", 0)),
        cache_hit=False,
    )
    with cache.atomic_output(meta) as tmp_meta:
        saved = {k: v for k, v in asdict(matte).items() if k != "cache_hit"}
        tmp_meta.write_text(json.dumps(saved), encoding="utf-8")
    return matte
