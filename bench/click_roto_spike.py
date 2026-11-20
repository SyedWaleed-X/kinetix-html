"""C1 spike: can a click on a Studio frame show SAM2's mask in < 150 ms?

Run: `uv run python bench/click_roto_spike.py [video] [frame ...]` (default ../wolf.mp4,
frames 0 60 120). One process, SAM2.1 B+ loaded once. Per frame: the image encoder once
(set_image), then single clicks, then a click plus a negative click (prompt decoder only),
each repeated; plus the mask -> PNG cost a page would pay. Prints JSON (ms, MB).
"""

from __future__ import annotations

import gc
import json
import statistics
import sys
import time
from pathlib import Path

import cv2
import numpy as np

from kinetix import media, paths, proxy, roto, vendor


def ms(t0: float) -> float:
    return round((time.perf_counter() - t0) * 1e3, 1)


def main() -> None:
    src = Path(sys.argv[1] if len(sys.argv) > 1 else "../wolf.mp4").resolve()
    frames = [int(f) for f in sys.argv[2:]] or [0, 60, 120]
    vendor.require_tier(roto.REPOS, roto.MODEL_FILES, roto.ROTO_FIX)  # repos on sys.path
    import torch
    from hydra import initialize_config_module
    from hydra.core.global_hydra import GlobalHydra
    from sam2.build_sam import build_sam2  # ty: ignore[import-not-found] - vendored, on sys.path at runtime
    from sam2.sam2_image_predictor import SAM2ImagePredictor  # ty: ignore[import-not-found] - vendored, on sys.path at runtime

    built = proxy.build_proxy(media.probe(src))
    t0 = time.perf_counter()
    GlobalHydra.instance().clear()
    initialize_config_module("sam2", version_base="1.2")
    model = build_sam2(
        "configs/sam2.1/sam2.1_hiera_b+.yaml",
        str(paths.models_dir() / "sam2.1_hiera_base_plus.pt"),
        device="cuda",
    )
    predictor = SAM2ImagePredictor(model)
    load_ms = ms(t0)
    rows = []
    rng = np.random.default_rng(7)
    with torch.inference_mode(), torch.autocast("cuda", dtype=torch.bfloat16):
        for f in frames:
            image = next(proxy.rgb_blocks(built, f, f + 1))[0].copy()
            h, w = image.shape[:2]
            t0 = time.perf_counter()
            predictor.set_image(image)
            torch.cuda.synchronize()
            encode = ms(t0)
            clicks, pairs, pngs, scores = [], [], [], []
            for _ in range(8):
                x, y = rng.uniform(0.3, 0.7) * w, rng.uniform(0.3, 0.7) * h
                t0 = time.perf_counter()
                masks, score, _ = predictor.predict(
                    point_coords=np.array([[x, y]]),
                    point_labels=np.array([1]),
                    multimask_output=True,
                )
                best = masks[int(np.argmax(score))]
                clicks.append(ms(t0))
                scores.append(float(score.max()))
                t0 = time.perf_counter()
                masks, score, _ = predictor.predict(
                    point_coords=np.array([[x, y], [w * 0.1, h * 0.1]]),
                    point_labels=np.array([1, 0]),
                    multimask_output=False,
                )
                pairs.append(ms(t0))
                t0 = time.perf_counter()
                ok, png = cv2.imencode(".png", best.astype(np.uint8) * 255)
                if not ok:
                    raise SystemExit("mask PNG encode failed")
                pngs.append(ms(t0))
            rows.append(
                {
                    "frame": f,
                    "size": [w, h],
                    "encode_ms": encode,
                    "click_ms_median": statistics.median(clicks[1:]),
                    "click_ms_first": clicks[0],
                    "click_plus_negative_ms": statistics.median(pairs[1:]),
                    "mask_png_ms": statistics.median(pngs),
                    "png_kb": round(len(png) / 1024, 1),
                    "best_score_median": round(statistics.median(scores), 3),
                }
            )
    out = {
        "load_ms": load_ms,
        "peak_vram_mb": torch.cuda.max_memory_allocated() // 2**20,
        "frames": rows,
    }
    del predictor, model
    gc.collect()
    torch.cuda.empty_cache()
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
