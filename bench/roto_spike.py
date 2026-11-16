"""Roto spike: SAM2.1 B+ point prompt -> first-frame mask -> MatAnyone2 alpha over a range.

Run: `uv run python bench/roto_spike.py <clip> <x> <y> [frames] [max_side]`
(x, y = a point on the subject in proxy pixels of frame 0; look at an inspect-frame first).

Answers before building `rotoscope`: does it work on this footage, how fast per frame,
what peak VRAM, and does the matte look clean? Writes a labelled sheet of the alpha
composited over red so edges are easy to judge.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import cv2
import numpy as np
import torch

from kinetix import cache, media, paths, proxy
from kinetix.media import FFMPEG_FIX
from kinetix.proc import require, run_bytes

sys.path[:0] = [str(paths.vendor_dir() / "MatAnyone2"), str(paths.vendor_dir() / "sam2")]


def decode(built: proxy.Proxy, frames: range) -> np.ndarray:
    offsets = json.loads(Path(built.index).read_text(encoding="utf-8"))
    size = Path(built.path).stat().st_size
    with Path(built.path).open("rb") as handle:
        handle.seek(offsets[frames.start])
        end = offsets[frames.stop] if frames.stop < len(offsets) else size
        data = handle.read(end - offsets[frames.start])
    ffmpeg = require("ffmpeg", fix=FFMPEG_FIX)
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-f", "h264", "-i", "pipe:0"]
    raw = run_bytes([*cmd, "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"], stdin=data)
    return np.frombuffer(raw, np.uint8).reshape(-1, built.height, built.width, 3)


def main() -> None:
    clip, x, y = Path(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3])
    count = int(sys.argv[4]) if len(sys.argv) > 4 else 120
    built = proxy.build_proxy(media.probe(clip))
    t0 = time.perf_counter()
    rgb = decode(built, range(0, min(count, built.frames)))
    report: dict[str, object] = {"frames": len(rgb), "size": f"{built.width}x{built.height}"}
    report["decode_s"] = round(time.perf_counter() - t0, 2)
    device = torch.device("cuda")

    # --- SAM2.1: one click -> first-frame mask -------------------------------------------
    from sam2.build_sam import build_sam2  # ty: ignore[import-not-found] - vendored, on sys.path at runtime
    from sam2.sam2_image_predictor import SAM2ImagePredictor  # ty: ignore[import-not-found] - vendored, on sys.path at runtime

    torch.cuda.reset_peak_memory_stats()
    t0 = time.perf_counter()
    weights = paths.models_dir() / "sam2.1_hiera_base_plus.pt"
    sam = build_sam2("configs/sam2.1/sam2.1_hiera_b+.yaml", str(weights), device=device)
    predictor = SAM2ImagePredictor(sam)
    with torch.inference_mode(), torch.autocast("cuda", dtype=torch.bfloat16):
        predictor.set_image(rgb[0])
        masks, scores, _ = predictor.predict(
            point_coords=np.array([[x, y]]), point_labels=np.array([1]), multimask_output=True
        )
    mask = masks[int(np.argmax(scores))].astype(np.uint8) * 255
    report["sam_s"] = round(time.perf_counter() - t0, 2)
    report["sam_score"] = round(float(scores.max()), 3)
    report["sam_peak_vram_mb"] = torch.cuda.max_memory_allocated() // 2**20
    del predictor, sam
    torch.cuda.empty_cache()

    # --- MatAnyone2: propagate alpha -------------------------------------------------------
    from hydra.core.global_hydra import GlobalHydra
    from matanyone2.inference.inference_core import InferenceCore  # ty: ignore[import-not-found] - vendored, on sys.path at runtime
    from matanyone2.utils.get_default_model import get_matanyone2_model  # ty: ignore[import-not-found] - vendored, on sys.path at runtime

    GlobalHydra.instance().clear()  # SAM2 initialised Hydra; MatAnyone2 initialises its own
    torch.cuda.reset_peak_memory_stats()
    t0 = time.perf_counter()
    model = get_matanyone2_model(str(paths.models_dir() / "matanyone2.pth"), device)
    core = InferenceCore(model, cfg=model.cfg)
    load_s = time.perf_counter() - t0
    alphas = []
    warmup = 10
    t0 = time.perf_counter()
    with torch.inference_mode(), torch.autocast("cuda", dtype=torch.float16):
        mask_t = torch.from_numpy(mask).float().to(device)
        for i in range(len(rgb) + warmup):
            k = max(0, i - warmup)
            image = torch.from_numpy(rgb[k]).permute(2, 0, 1).float().div(255).to(device)
            if i == 0:
                core.step(image, mask_t, objects=[1])
                prob = core.step(image, first_frame_pred=True)
            elif i <= warmup:
                prob = core.step(image, first_frame_pred=True)
            else:
                prob = core.step(image)
            if i >= warmup:
                alphas.append(
                    (core.output_prob_to_mask(prob).float().cpu().numpy() * 255).astype(np.uint8)
                )
    torch.cuda.synchronize()
    seconds = time.perf_counter() - t0
    report["matanyone_load_s"] = round(load_s, 2)
    report["matanyone_s"] = round(seconds, 2)
    report["matanyone_fps"] = round(len(alphas) / seconds, 1)
    report["matanyone_peak_vram_mb"] = torch.cuda.max_memory_allocated() // 2**20
    del core, model
    torch.cuda.empty_cache()

    # --- a sheet to judge edges: subject over red -----------------------------------------
    picks = [0, len(alphas) // 4, len(alphas) // 2, 3 * len(alphas) // 4, len(alphas) - 1]
    tiles = []
    for k in picks:
        a = alphas[k][..., None].astype(np.float32) / 255
        comp = rgb[k].astype(np.float32) * a + np.array([200, 30, 30], np.float32) * (1 - a)
        tile = cv2.resize(comp.astype(np.uint8), (540, 360), interpolation=cv2.INTER_AREA)
        cv2.putText(tile, f"{k}", (10, 340), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2)
        tiles.append(tile)
    sheet = cv2.cvtColor(np.concatenate(tiles, axis=1), cv2.COLOR_RGB2BGR)
    out = cache.folder("spike") / "roto_sheet.png"
    out.write_bytes(cv2.imencode(".png", sheet)[1].tobytes())
    report["sheet"] = str(out)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
