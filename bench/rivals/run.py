"""Head-to-head: KinetixHTML vs HyperFrames vs Remotion on one composition (BENCHMARKS.md).

Run: `uv run python bench/rivals/run.py [seconds ...]`   (default: 10 60)

Per length, per tool, as each tool's own CLI (a fresh process, what a user or agent runs):
  cold    the tool's caches cleared first (each tool's temp/cache dirs are pointed inside
          bench/rivals/, so clearing never touches anything outside this project)
  warm    the same render again
  change  the title's fade-out lengthened 30 -> 45 frames (touches the last 1.5 s only)
Each output is checked: frame count, and the 12-bit counter burned into the clip's
top-left corner, read on EVERY frame, must equal the frame index (frame-exact video).
Pictures are compared across tools (mean absolute difference, 0-255, every 30th frame at
480x270 gray) to show the three render the same thing. Results: bench/rivals/results.json.

Subprocesses go through `subprocess` here, not kinetix.proc: each run needs its own
environment (cache and temp dirs), which the product's runner deliberately does not take.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
NPX = shutil.which("npx") or "npx"
UV = shutil.which("uv") or "uv"


def env_with(**extra: str) -> dict[str, str]:
    env = dict(os.environ)
    env.update(extra)
    return env


def local_tmp(name: str) -> dict[str, str]:
    tmp = HERE / name / ".cache" / "tmp"
    tmp.mkdir(parents=True, exist_ok=True)
    return {"TEMP": str(tmp), "TMP": str(tmp)}


def kinetix_home() -> Path:
    home = HERE / "kinetix-home"
    home.mkdir(exist_ok=True)
    shutil.copyfile(ROOT / "vendor.toml", home / "vendor.toml")
    return home


@dataclass(frozen=True, slots=True)
class Tool:
    cmd: list[str]
    cwd: Path
    env: Callable[[], dict[str, str]]
    caches: list[Path]  # what "cold" clears (all inside bench/rivals/)
    out: Path


TOOLS = {
    "kinetix": Tool(
        cmd=[UV, "run", "kinetix", "export", str(HERE / "kinetix"), "--json"],
        cwd=ROOT,
        env=lambda: env_with(
            KINETIX_HOME=str(kinetix_home()),
            KINETIX_MODELS_DIR=str(ROOT / "models"),
            KINETIX_VENDOR_DIR=str(ROOT / "vendor"),
        ),
        caches=[HERE / "kinetix-home" / ".kinetix-cache"],
        out=HERE / "kinetix" / "out.mp4",
    ),
    "hyperframes": Tool(
        cmd=[
            NPX,
            "--no-install",
            "hyperframes",
            "render",
            "--output",
            "../out/out.mp4",
            "--fps",
            "30",
            "--video-bitrate",
            "12M",
            "--gpu",
        ],
        cwd=HERE / "hyperframes" / "proj",
        env=lambda: env_with(HYPERFRAMES_NO_TELEMETRY="1", **local_tmp("hyperframes")),
        caches=[HERE / "hyperframes" / ".cache", HERE / "hyperframes" / "proj" / ".hyperframes"],
        out=HERE / "hyperframes" / "out" / "out.mp4",
    ),
    "remotion": Tool(
        cmd=[
            NPX,
            "--no-install",
            "remotion",
            "render",
            "src/index.ts",
            "Bench",
            "out/out.mp4",
            "--codec",
            "h264",
            "--video-bitrate",
            "12M",
            "--log",
            "error",
        ],
        cwd=HERE / "remotion",
        env=lambda: env_with(**local_tmp("remotion")),
        caches=[HERE / "remotion" / ".cache", HERE / "remotion" / "node_modules" / ".cache"],
        out=HERE / "remotion" / "out" / "out.mp4",
    ),
}


def render(name: str) -> float:
    tool = TOOLS[name]
    tool.out.parent.mkdir(parents=True, exist_ok=True)
    tool.out.unlink(missing_ok=True)
    started = time.perf_counter()
    done = subprocess.run(
        tool.cmd, cwd=tool.cwd, env=tool.env(), capture_output=True, text=True,
        encoding="utf-8", errors="replace", timeout=3600, check=False,
    )  # fmt: skip
    took = time.perf_counter() - started
    if done.returncode != 0 or not tool.out.is_file():
        tail = (done.stderr or done.stdout)[-800:]
        raise SystemExit(f"{name} failed ({done.returncode}): {tail}")
    return took


def gray(path: Path, vf: str, size: int) -> np.ndarray:
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(path), "-vf", vf, "-f", "rawvideo",
         "-pix_fmt", "gray", "pipe:1"], capture_output=True, check=True, timeout=600,
    ).stdout  # fmt: skip
    return np.frombuffer(raw, np.uint8).reshape(-1, size)


def counters(path: Path) -> np.ndarray:
    """The burned-in frame number on every frame: 12 blocks of 48x48, bit i at x = 48 i."""
    blocks = gray(path, "crop=576:48:0:0,scale=12:1:flags=area", 12)
    bits = (blocks > 128).astype(np.int64)
    return (bits * (1 << np.arange(12))).sum(axis=1)


def check(path: Path, frames: int) -> dict[str, object]:
    shown = counters(path)
    wrong = [(int(i), int(n)) for i, n in enumerate(shown) if n != i]
    return {
        "frames": len(shown),
        "frames_ok": len(shown) == frames,
        "exact": round(1 - len(wrong) / max(len(shown), 1), 4),
        "first_wrong": wrong[:5],
        "mbit_s": round(path.stat().st_size * 8 / (frames / 30) / 1e6, 2),
    }


def thumbs(path: Path) -> np.ndarray:
    return gray(path, "select='not(mod(n\\,30))',scale=480:270:flags=area", 480 * 270)


# BENCH_TOOLS=kinetix reruns only the named tools (e.g. after a KinetixHTML render-path
# change: the rivals are pinned, their numbers stand) into results.<names>.json.
ONLY = [t for t in os.environ.get("BENCH_TOOLS", "").split(",") if t] or list(TOOLS)
CHOSEN = {name: TOOLS[name] for name in ONLY}


def run_length(seconds: int) -> dict[str, object]:
    frames = seconds * 30
    make = [UV, "run", "python", str(HERE / "make.py"), str(seconds)]
    subprocess.run([*make, "30"], cwd=ROOT, check=True, capture_output=True)
    result: dict[str, object] = {"seconds": seconds, "frames": frames, "tools": {}}
    tools: dict[str, dict[str, object]] = {}
    for name, tool in CHOSEN.items():
        for cache in tool.caches:
            shutil.rmtree(cache, ignore_errors=True)
        cold = render(name)
        quality = check(tool.out, frames)
        warm = render(name)
        tools[name] = {"cold_s": round(cold, 1), "warm_s": round(warm, 1), **quality}
        print(
            f"{seconds:>3} s {name:<12} cold {cold:6.1f} s  warm {warm:6.1f} s  {quality}",
            flush=True,
        )
    pictures = {name: thumbs(tool.out) for name, tool in CHOSEN.items()}
    for name in CHOSEN:
        diff = np.abs(pictures[name].astype(np.int16) - pictures["kinetix"].astype(np.int16))
        tools[name]["vs_kinetix_mad"] = round(float(diff.mean()), 2)
    subprocess.run([*make, "45"], cwd=ROOT, check=True, capture_output=True)
    for name, tool in CHOSEN.items():
        change = render(name)
        tools[name]["change_s"] = round(change, 1)
        tools[name]["change_exact"] = check(tool.out, frames)["exact"]
        print(f"{seconds:>3} s {name:<12} one change {change:6.1f} s", flush=True)
    result["tools"] = tools
    return result


def main() -> None:
    lengths = [int(x) for x in sys.argv[1:]] or [10, 60]
    done: list[dict[str, object]] = []
    for seconds in lengths:
        done.append(run_length(seconds))
        results = {"machine": "RTX 3060 12 GB, i5-13400F, Windows 11", "lengths": done}
        out = "results.json" if len(CHOSEN) == len(TOOLS) else f"results.{'.'.join(CHOSEN)}.json"
        (HERE / out).write_bytes(json.dumps(results, indent=1).encode())
    subprocess.run([UV, "run", "python", str(HERE / "make.py"), "10"], cwd=ROOT, check=True)


if __name__ == "__main__":
    main()
