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
import json
import threading
import time
from collections import OrderedDict
from collections.abc import Iterator
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any

import numpy as np

from kinetix import cache, media, paths, proxy, vendor
from kinetix.errors import KinetixError
from kinetix.proc import feed

ROTO_VERSION = 1  # part of the cache key: bump when the matte pipeline changes
ROTO_FIX = "uv sync --extra roto && uv run kinetix setup-vendor && uv run kinetix models --download"
WARMUP = 10  # MatAnyone2 settles its memory on the first frame this many times first
SAM_CONFIG = "configs/sam2.1/sam2.1_hiera_b+.yaml"
REPOS = ("MatAnyone2", "sam2")
MODEL_FILES = ("matanyone2.pth", "sam2.1_hiera_base_plus.pt")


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


# Clicks (C1): a person clicks on a frame in the Studio and sees SAM2's mask at once.
# Measured (bench/click_roto_spike.py, wolf.mp4, RTX 3060): loading SAM2.1 B+ 1.45 s (once),
# its image encoder 85-106 ms per new frame (1.0 s the very first time: cuDNN warm-up), the
# prompt decoder ~16 ms per click, the mask PNG 3 ms; 0.68 GB VRAM. So the model stays
# loaded while clicks come, each frame is encoded once (an LRU of embeddings), and a click
# runs only the decoder: ~20 ms on a frame seen before, ~120 ms on a new one.
CLICK_FRAMES = 8  # embeddings kept: a few MB each; a person moves between few frames
_clicks_lock = threading.Lock()  # the Studio serves requests on several threads
_clicker: list[Any] = []  # [SAM2ImagePredictor] while loaded (one model, ADR-024's rule)
# (proxy, frame) -> (SAM2 features, original size, RGB pixels), least recently used first
_embedded: OrderedDict[tuple[str, int], tuple[Any, Any, np.ndarray]] = OrderedDict()


def _predictor() -> Any:  # noqa: ANN401 - a vendored SAM2 object
    if _clicker:
        return _clicker[0]
    vendor.require_tier(REPOS, MODEL_FILES, ROTO_FIX)
    import torch
    from hydra import initialize_config_module
    from hydra.core.global_hydra import GlobalHydra
    from sam2.build_sam import build_sam2  # ty: ignore[import-not-found] - vendored, on sys.path at runtime
    from sam2.sam2_image_predictor import SAM2ImagePredictor  # ty: ignore[import-not-found] - vendored, on sys.path at runtime

    if not torch.cuda.is_available():
        raise KinetixError("click masks need a CUDA GPU here", fix="uv run kinetix doctor")
    GlobalHydra.instance().clear()
    initialize_config_module("sam2", version_base="1.2")
    weights = paths.models_dir() / "sam2.1_hiera_base_plus.pt"
    _clicker.append(SAM2ImagePredictor(build_sam2(SAM_CONFIG, str(weights), device="cuda")))
    return _clicker[0]


def _embedded_frame(src: Path, frame: int) -> tuple[Any, np.ndarray]:
    """The loaded predictor set to clip frame `frame` (encoded once, then from the LRU) and
    the frame's RGB pixels. Call with _clicks_lock held, inside inference_mode/autocast."""
    built = proxy.build_proxy(media.probe(src))
    if not 0 <= frame < built.frames:
        raise KinetixError(f"frame {frame} is outside the clip", fix=f"0..{built.frames - 1}")
    predictor = _predictor()
    key = (built.path, frame)
    if key in _embedded:
        _embedded.move_to_end(key)
        features, size, image = _embedded[key]
        predictor._features, predictor._orig_hw = features, size
        predictor._is_image_set = True
        return predictor, image
    image = next(proxy.rgb_blocks(built, frame, frame + 1))[0].copy()  # writable for torch
    predictor.set_image(image)
    _embedded[key] = (predictor._features, predictor._orig_hw, image)
    while len(_embedded) > CLICK_FRAMES:
        _embedded.popitem(last=False)
    return predictor, image


def click_frame(src: Path, frame: int) -> np.ndarray:
    """Clip frame `frame` of `src` as RGB, already encoded for clicks: the Studio shows this
    picture, so the first click on it runs only the prompt decoder."""
    import torch

    with _clicks_lock, torch.inference_mode(), torch.autocast("cuda", dtype=torch.bfloat16):
        return _embedded_frame(src, frame)[1]


def click_mask(
    src: Path,
    frame: int,
    include: list[tuple[float, float]],
    exclude: list[tuple[float, float]],
) -> tuple[np.ndarray, float]:
    """SAM2's mask (uint8 0/255, the proxy's size) and score for clicks on clip frame
    `frame` of `src`: exactly the mask `rotoscope` seeds from (tested), before baking.
    The model stays loaded between calls; `release_clicks` frees it."""
    if not include:
        raise KinetixError("no point on the subject", fix="click on the subject first")
    import torch

    with _clicks_lock, torch.inference_mode(), torch.autocast("cuda", dtype=torch.bfloat16):
        predictor, image = _embedded_frame(src, frame)
        height, width = image.shape[:2]
        coords = np.array([[x * width, y * height] for x, y in [*include, *exclude]])
        labels = np.array([1] * len(include) + [0] * len(exclude))
        masks, scores, _ = predictor.predict(
            point_coords=coords, point_labels=labels, multimask_output=True
        )
    best = int(np.argmax(scores))
    return masks[best].astype(np.uint8) * 255, float(scores[best])


def release_clicks() -> None:
    """Free the click model and its embeddings (before another model loads; on exit)."""
    with _clicks_lock:
        if not _clicker:
            return
        import torch

        _embedded.clear()
        _clicker.clear()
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
                    image = torch.from_numpy(frame.copy()).permute(2, 0, 1).float().div(255).cuda()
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

    vendor.require_tier(REPOS, MODEL_FILES, ROTO_FIX)
    release_clicks()  # one CUDA model at a time: a Studio's click model goes first
    import torch

    if not torch.cuda.is_available():
        raise KinetixError("rotoscoping needs a CUDA GPU here", fix="uv run kinetix doctor")
    torch.cuda.reset_peak_memory_stats()
    started = time.perf_counter()
    first = next(proxy.rgb_blocks(built, start, start + 1))[0]
    mask, score = _first_mask(first, include, exclude)
    stats: dict[str, Any] = {}
    with cache.atomic_output(out) as tmp:
        alphas = _alphas(proxy.rgb_blocks(built, start, end), mask, stats)
        result = feed(proxy.gray_video_command(built, tmp), alphas)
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
