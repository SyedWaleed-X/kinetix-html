"""Spike: Depth-Anything-V2-Small (transformers) on real footage — speed, VRAM, flicker.

    uv run python bench/depth_spike.py ../wolf.mp4 [start] [end] [short_side]

Flicker = mean |d_t - d_(t-1)| of per-frame-normalised depth, divided by the same measure on
the image luma: ~1 means depth changes as much as the picture does; >> 1 means it shimmers.
Writes a side-by-side strip of a few depth frames to the scratch dir given by KINETIX_SPIKE_OUT.
"""

import os
import sys
import time
from pathlib import Path

import numpy as np
import torch
from transformers import AutoModelForDepthEstimation

from kinetix import media, paths, proxy
from kinetix.proxy import rgb_blocks as _blocks

MODEL = "depth-anything/Depth-Anything-V2-Small-hf"
MEAN = torch.tensor([0.485, 0.456, 0.406]).view(1, 3, 1, 1)
STD = torch.tensor([0.229, 0.224, 0.225]).view(1, 3, 1, 1)


def _shimmer(v: np.ndarray) -> float:
    """Mean |second difference| over time: ~0 for steady motion, large for frame noise."""
    return float(np.abs(v[2:] - 2 * v[1:-1] + v[:-2]).mean())


def _smooth(x: np.ndarray, r: int) -> np.ndarray:
    pad = np.pad(x, r, mode="edge")
    return np.convolve(pad, np.ones(2 * r + 1) / (2 * r + 1), mode="valid")


def main() -> None:
    src = Path(sys.argv[1])
    start = int(sys.argv[2]) if len(sys.argv) > 2 else 0
    end = int(sys.argv[3]) if len(sys.argv) > 3 else 240
    short = int(sys.argv[4]) if len(sys.argv) > 4 else 518
    built = proxy.build_proxy(media.probe(src))
    t0 = time.perf_counter()
    model = (
        AutoModelForDepthEstimation.from_pretrained(
            MODEL, cache_dir=paths.models_dir() / "hf", torch_dtype=torch.float16
        )
        .cuda()
        .eval()
    )
    print(f"load {time.perf_counter() - t0:.1f}s")
    scale = short / min(built.width, built.height)
    h = round(built.height * scale / 14) * 14
    w = round(built.width * scale / 14) * 14
    torch.cuda.reset_peak_memory_stats()
    depths: list[np.ndarray] = []
    lumas: list[np.ndarray] = []
    n = 0
    t0 = time.perf_counter()
    with torch.inference_mode():
        for block in _blocks(built, start, end):
            x = torch.from_numpy(block).cuda().permute(0, 3, 1, 2).float().div(255)
            for i in range(0, x.shape[0], 8):
                b = torch.nn.functional.interpolate(x[i : i + 8], (h, w), mode="bilinear")
                b = ((b - MEAN.cuda()) / STD.cuda()).half()
                d = model(pixel_values=b).predicted_depth.float()  # (B, h, w) disparity
                depths.extend(d.cpu().numpy())
                # Same baseline as vda_spike.py: plain 0..1 luma at the model's resolution.
                lum = torch.nn.functional.interpolate(x[i : i + 8], (h, w), mode="bilinear")
                lumas.extend(lum.mean(1).cpu().numpy())
                n += d.shape[0]
    torch.cuda.synchronize()
    dt = time.perf_counter() - t0
    print(
        f"{n} frames at {w}x{h}: {n / dt:.1f} fps, peak VRAM "
        f"{torch.cuda.max_memory_allocated() // 2**20} MB"
    )
    raw = np.stack(depths)
    lo = np.percentile(raw.reshape(n, -1), 2, axis=1)
    hi = np.percentile(raw.reshape(n, -1), 98, axis=1)
    sl = _shimmer(np.stack(lumas))
    print(f"raw range lo {lo.min():.2f}..{lo.max():.2f}  hi {hi.min():.2f}..{hi.max():.2f}")
    schemes = {
        "per-frame": (lo, hi),
        "smooth15": (_smooth(lo, 15), _smooth(hi, 15)),
        "global": (np.full(n, lo.min()), np.full(n, hi.max())),
    }
    for name, (a, b) in schemes.items():
        v = np.clip((raw - a[:, None, None]) / (b - a + 1e-6)[:, None, None], 0, 1)
        print(f"{name:10s} shimmer ratio {_shimmer(v) / sl:.2f}")
        depths = list(v)
    out = os.environ.get("KINETIX_SPIKE_OUT")
    if out:
        import cv2

        picks = np.linspace(0, n - 1, 6).astype(int)
        strip = np.concatenate([(depths[p] * 255).astype(np.uint8) for p in picks], axis=1)
        cv2.imwrite(str(Path(out) / "depth_strip.png"), strip)
        np.save(Path(out) / "depths.npy", np.stack(depths[:: max(1, n // 60)]).astype(np.float16))


if __name__ == "__main__":
    main()
