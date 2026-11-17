"""A3: how big must a scrub proxy be? Size vs quality vs GOP, measured on real footage.

Run: `uv run python bench/bench_proxy_size.py bench/media/long/long20.mp4 [start_s] [seconds]`

Encodes a slice of the source the way `proxy.build_proxy` does (NVENC constqp, CFR),
varying height, QP and GOP length, and reports per variant: Mbit/s, GB per 20 minutes,
and quality against the source scaled to the same height (SSIM all, PSNR Y). The bar a
proxy must clear: it feeds a 12 Mbit/s export, so it should lose far less than that
export does (also measured: NVENC VBR 12 Mbit/s, GOP 60, at 1080p).
"""

from __future__ import annotations

import re
import sys
import tempfile
import time
from pathlib import Path

from kinetix.proc import require, run

SSIM = re.compile(r"SSIM .*All:([\d.]+)")
PSNR = re.compile(r"PSNR y:([\d.inf]+)")


def encode(
    src: str, start: float, seconds: float, out: Path, height: int, args: list[str]
) -> float:
    ffmpeg = require("ffmpeg", fix="install ffmpeg")
    cmd = [
        ffmpeg,
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-ss",
        str(start),
        "-t",
        str(seconds),
    ]
    cmd += ["-i", src, "-vf", f"scale=-2:{height}:flags=bicubic", "-an", *args, str(out)]
    t = time.perf_counter()
    result = run(cmd, timeout=1800.0)
    if not result.ok:
        raise SystemExit(result.stderr)
    return time.perf_counter() - t


def quality(
    src: str, start: float, seconds: float, encoded: Path, height: int
) -> tuple[float, float]:
    ffmpeg = require("ffmpeg", fix="install ffmpeg")
    graph = (
        f"[1:v]scale=-2:{height}:flags=bicubic,setpts=PTS-STARTPTS[ref];"
        "[0:v]setpts=PTS-STARTPTS,split[a][b];[ref]split[r1][r2];"
        "[a][r1]ssim;[b][r2]psnr"
    )
    cmd = [ffmpeg, "-hide_banner", "-i", str(encoded), "-ss", str(start), "-t", str(seconds)]
    cmd += ["-i", src, "-filter_complex", graph, "-f", "null", "-"]
    text = run(cmd, timeout=1800.0).stderr
    ssim, psnr = SSIM.search(text), PSNR.search(text)
    return (float(ssim[1]) if ssim else 0.0, float(psnr[1]) if psnr else 0.0)


def main() -> None:
    src = sys.argv[1]
    start = float(sys.argv[2]) if len(sys.argv) > 2 else 300.0
    seconds = float(sys.argv[3]) if len(sys.argv) > 3 else 60.0
    nvenc = ["-c:v", "h264_nvenc", "-preset", "p4", "-tune", "ll", "-rc", "constqp"]
    variants: list[tuple[str, int, list[str]]] = []
    for height in (1080, 720, 540):
        for qp in (20, 24, 28):
            variants.append(
                (f"{height}p intra qp{qp}", height, [*nvenc, "-qp", str(qp), "-g", "1", "-bf", "0"])
            )
    for gop in (4, 8, 16):
        variants.append(
            (f"1080p gop{gop} qp24", 1080, [*nvenc, "-qp", "24", "-g", str(gop), "-bf", "0"])
        )
    variants.append(
        (
            "1080p x264 intra crf20 vf",
            1080,
            ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-g", "1"],
        )
    )
    variants.append(
        (
            "EXPORT bar 12M gop60",
            1080,
            ["-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-b:v", "12M", "-g", "60"],
        )
    )
    print(
        f"{'variant':<28} {'Mbit/s':>7} {'GB/20min':>9} {'SSIM':>7} {'PSNR-Y':>7} {'enc s':>6}",
        flush=True,
    )
    with tempfile.TemporaryDirectory() as folder:
        for name, height, args in variants:
            out = Path(folder) / "v.mp4"
            took = encode(src, start, seconds, out, height, [*args, "-pix_fmt", "yuv420p"])
            mbps = out.stat().st_size * 8 / seconds / 1e6
            ssim, psnr = quality(src, start, seconds, out, height)
            print(
                f"{name:<28} {mbps:7.1f} {mbps * 1200 / 8 / 1000:9.2f} "
                f"{ssim:7.4f} {psnr:7.2f} {took:6.1f}",
                flush=True,
            )


if __name__ == "__main__":
    main()
