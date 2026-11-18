"""Spike: does flow survive storage? The flow pass's MP4 is re-proxied (NVENC, GOP 8) like
any k.video before the browser decodes it. Score the warp three ways on known truth:

    uv run python bench/flow_roundtrip.py bench/media/truth50/park_joy.mp4 [frames]

  float  - DIS flow straight from memory (the ceiling)
  stored - the flow pass's MP4, decoded (qp 4 libx264)
  served - that MP4 after the edit-side proxy encode (what the runtime samples)
Pairs are (k, k+2) of a 50/60 fps clip so frame k+1 is the truth for t = 0.5; the flow pass
runs on a half-rate copy (every other frame) so its consecutive pairs are exactly these.
"""

import sys
import tempfile
from pathlib import Path

import cv2
import numpy as np

from kinetix import flow, media, proxy
from kinetix.errors import KinetixError
from kinetix.proc import run

sys.path.insert(0, str(Path(__file__).parent))
from flow_spike import frames_of, luma, score, warp


def decoded(path: str, count: int) -> list[np.ndarray]:
    built = proxy.build_proxy(media.probe(Path(path)))
    return [
        rgb[..., 0]
        for block in proxy.rgb_blocks(built, 0, min(count, built.frames))
        for rgb in block
    ]


def main() -> None:
    src = Path(sys.argv[1])
    count = int(sys.argv[2]) if len(sys.argv) > 2 else 81
    full = frames_of(src, count)
    with tempfile.TemporaryDirectory() as tmp:
        half = Path(tmp) / f"{src.stem}_half.mp4"
        every_other = ["-vf", "select='not(mod(n,2))',setpts=N/25/TB", "-r", "25"]
        cmd = ["ffmpeg", "-v", "error", "-y", "-i", str(src), *every_other]
        cmd += ["-frames:v", str(count // 2), "-c:v", "libx264", "-crf", "6", str(half)]
        r = run(cmd, timeout=300)
        if not r.ok:
            raise KinetixError(f"half-rate copy failed: {r.error_line}")
        made = flow.flow(half, 0, 0, [])
        speed = f"{made.processing_fps} pairs/s, max {made.max_motion_px} px"
        print(f"flow pass: {made.frames} pairs, {speed}")
        stored = _read_gray(made.path)
        served = decoded(made.path, made.frames)
    dis = cv2.DISOpticalFlow.create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
    rows: dict[str, list[tuple[float, float, float]]] = {}
    code_err: dict[str, list[float]] = {"stored": [], "served": []}
    for j in range(min(len(stored), len(served), (len(full) - 1) // 2)):
        a, truth, b = full[2 * j], full[2 * j + 1], full[2 * j + 2]
        moving = np.abs(luma(a) - luma(b)) > 12 / 255
        if moving.mean() < 0.002:
            continue
        h, w = a.shape[0] // 2, a.shape[1] // 2
        ga = cv2.resize((luma(a) * 255).astype(np.uint8), (w, h), interpolation=cv2.INTER_AREA)
        gb = cv2.resize((luma(b) * 255).astype(np.uint8), (w, h), interpolation=cv2.INTER_AREA)
        f01_exact = dis.calc(ga, gb, None)  # ty: ignore[no-matching-overload]
        f10_exact = dis.calc(gb, ga, None)  # ty: ignore[no-matching-overload]
        exact = flow.pack(f01_exact, f10_exact)
        for name, codes in (("codes", exact), ("stored", stored[j]), ("served", served[j])):
            f01, f10 = flow.unpack(codes)
            out = warp(a, b, f01, f10, 0.5)
            rows.setdefault(name, []).append(score(out, truth, moving))
            if name in code_err:
                code_err[name].append(float(np.abs(codes.astype(np.int16) - exact).mean()))
        out = 0.5 * a + 0.5 * b
        rows.setdefault("blend", []).append(score(out, truth, moving))
    print(f"{'flow':8} {'PSNR':>6} {'moving':>7} {'SSIM':>6}   (n = {len(rows['blend'])})")
    for name, r_ in rows.items():
        m = np.array(r_).mean(0)
        print(f"{name:8} {m[0]:6.2f} {m[1]:7.2f} {m[2]:6.4f}")
    for name, e in code_err.items():
        print(f"mean |code error| {name}: {np.mean(e):.2f}")


def _read_gray(path: str) -> list[np.ndarray]:
    cap = cv2.VideoCapture(path)
    out = []
    while True:
        ok, bgr = cap.read()
        if not ok:
            return out
        out.append(bgr[..., 1])


if __name__ == "__main__":
    main()
