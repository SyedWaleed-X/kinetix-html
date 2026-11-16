"""Spike: Video-Depth-Anything-Small on the same frames as depth_spike.py — speed, VRAM, shimmer.

uv run python bench/vda_spike.py ../wolf.mp4 [start] [end]
"""

import sys
import time
from pathlib import Path

import numpy as np
import torch

from kinetix import media, paths, proxy
from kinetix.proxy import rgb_blocks as _blocks

sys.path.insert(0, str(paths.vendor_dir() / "VideoDepthAnything"))
sys.path.insert(0, str(Path(__file__).parent))
from depth_spike import _shimmer
from video_depth_anything.video_depth import VideoDepthAnything  # ty: ignore[import-not-found]


def main() -> None:
    src = Path(sys.argv[1])
    start = int(sys.argv[2]) if len(sys.argv) > 2 else 0
    end = int(sys.argv[3]) if len(sys.argv) > 3 else 240
    built = proxy.build_proxy(media.probe(src))
    model = VideoDepthAnything(encoder="vits", features=64, out_channels=[48, 96, 192, 384])
    weights = paths.models_dir() / "video_depth_anything_vits.pth"
    model.load_state_dict(torch.load(weights, map_location="cpu"), strict=True)
    model = model.cuda().eval()
    frames = np.concatenate(list(_blocks(built, start, end)))
    torch.cuda.reset_peak_memory_stats()
    t0 = time.perf_counter()
    depth, _ = model.infer_video_depth(frames, 30, input_size=518, device="cuda")
    torch.cuda.synchronize()
    dt = time.perf_counter() - t0
    n = depth.shape[0]
    vram = torch.cuda.max_memory_allocated() // 2**20
    print(f"{n} frames: {n / dt:.1f} fps, peak VRAM {vram} MB")
    import cv2

    lo, hi = np.percentile(depth, 2), np.percentile(depth, 98)
    v = np.clip((depth - lo) / (hi - lo), 0, 1)
    small = np.stack([cv2.resize(f, (784, 518)) for f in v])
    lum = np.stack([cv2.resize(f, (784, 518)).mean(-1) / 255.0 for f in frames])
    print(f"global shimmer ratio {_shimmer(small) / _shimmer(lum):.2f}")


if __name__ == "__main__":
    main()
