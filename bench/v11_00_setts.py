"""V11-00: what setts itself costs in the mux, alternating the order (disk cache bias), and
what the index check costs, on one export memo's real segments.

    uv run python bench/v11_00_setts.py <export memo .json> [rounds]
"""

from __future__ import annotations

import json
import statistics
import sys
import tempfile
import time
from fractions import Fraction
from pathlib import Path

from kinetix import export, mp4
from kinetix.proc import feed

META = (
    "h264_metadata=colour_primaries=1:transfer_characteristics=1"
    ":matrix_coefficients=1:video_full_range_flag=0"
)


def mux(segments: list[str], fps: list[int], out: Path, setts: bool) -> float:
    chain = META
    if setts:
        num, den = fps
        chain = f"setts=ts=N*{den}/({num}*TB):duration={den}/({num}*TB),{META}"
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "h264"]
    cmd += ["-framerate", f"{fps[0]}/{fps[1]}", "-i", "pipe:0", "-c", "copy", "-bsf:v", chain]
    cmd += ["-movflags", "+faststart", str(out)]
    started = time.perf_counter()
    done = feed(cmd, export._segment_bytes(segments))
    if not done.ok:
        raise SystemExit(f"mux failed: {done.error_line}")
    return time.perf_counter() - started


def main(memo: Path, rounds: int) -> None:
    saved = json.loads(memo.read_text(encoding="utf-8"))
    segments, fps, frames = saved["segments"], saved["info"]["fps"], saved["info"]["frames"]
    times: dict[bool, list[float]] = {False: [], True: []}
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "out.mp4"
        for i in range(rounds):
            for setts in (i % 2 == 0, i % 2 == 1):  # alternate which one runs first
                times[setts].append(mux(segments, fps, out, setts))
        started = time.perf_counter()
        mp4.check_grid(out, frames, Fraction(fps[0], fps[1]), fix="-")
        check = time.perf_counter() - started
    plain, timed = statistics.median(times[False]), statistics.median(times[True])
    print(
        f"{len(segments)} segments: mux {plain:.3f} s, with setts {timed:.3f} s "
        f"({100 * (timed / plain - 1):+.1f} %), runs {times}; index check {1000 * check:.1f} ms"
    )


if __name__ == "__main__":
    main(Path(sys.argv[1]), int(sys.argv[2]) if len(sys.argv) > 2 else 4)
