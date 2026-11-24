"""V11-00 bench: the old mux (raw h264, -framerate only, then -count_packets) against the new
one (setts timestamps + durations, then the MP4-index grid check), on real cached segments.

Reports the median wall time of each over 5 runs and how the outputs differ: per packet,
the payload hash and the timestamps (`ffmpeg -c copy -f framemd5`). Video only: the audio
copy is the same command in both.

    uv run python bench/v11_00_mux.py <export memo .json> [...]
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
from kinetix.proc import feed, run

META = (
    "h264_metadata=colour_primaries=1:transfer_characteristics=1"
    ":matrix_coefficients=1:video_full_range_flag=0"
)


def old_mux(segments: list[str], fps: list[int], out: Path) -> int:
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "h264"]
    cmd += ["-framerate", f"{fps[0]}/{fps[1]}", "-i", "pipe:0", "-c", "copy", "-bsf:v", META]
    cmd += ["-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709"]
    cmd += ["-color_range", "tv", "-movflags", "+faststart", str(out)]
    done = feed(cmd, export._segment_bytes(segments))
    if not done.ok:
        raise SystemExit(f"mux failed: {done.error_line}")
    shown = ["-count_packets", "-show_entries", "stream=nb_read_packets", "-of", "csv=p=0"]
    probe = run(["ffprobe", "-v", "error", "-select_streams", "v:0", *shown, str(out)])
    return int(probe.stdout.strip().strip(","))


def new_mux(segments: list[str], fps: list[int], frames: int, out: Path) -> None:
    plan = {"info": {"fps": fps}, "segments": segments, "audio": [], "full_range": False}
    export._splice(out.with_name("edit.html"), plan, out)
    mp4.check_grid(out, frames, Fraction(fps[0], fps[1]), fix="-")


def packets(path: Path) -> list[tuple[str, str]]:
    """(timestamps, payload hash) per video packet."""
    cmd = ["ffmpeg", "-v", "error", "-i", str(path), "-map", "0:v", "-c", "copy"]
    lines = run([*cmd, "-f", "framemd5", "-"], timeout=600.0).stdout.splitlines()
    rows = [[f.strip() for f in ln.split(",")] for ln in lines if ln and not ln.startswith("#")]
    return [(",".join(r[1:4]), r[5]) for r in rows]


def bench(memo: Path) -> None:
    saved = json.loads(memo.read_text(encoding="utf-8"))
    segments, fps, frames = saved["segments"], saved["info"]["fps"], saved["info"]["frames"]
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        old_t, new_t = [], []
        for i in range(5):
            started = time.perf_counter()
            counted = old_mux(segments, fps, folder / f"old{i}.mp4")
            old_t.append(time.perf_counter() - started)
            started = time.perf_counter()
            new_mux(segments, fps, frames, folder / f"new{i}.mp4")
            new_t.append(time.perf_counter() - started)
        old, new = folder / "old4.mp4", folder / "new4.mp4"
        a, b = packets(old), packets(new)
        same_bytes = old.read_bytes() == new.read_bytes()
        same_payload = [p for _, p in a] == [p for _, p in b]
        moved = sum(x != y for (x, _), (y, _) in zip(a, b, strict=True))
        old_s = mp4.video_timing(old)
        print(
            f"{memo.name[:8]} {len(segments)} segments, {frames} frames @ {fps[0]}/{fps[1]}: "
            f"old {statistics.median(old_t):.3f} s (counted {counted}), "
            f"new {statistics.median(new_t):.3f} s "
            f"({100 * (statistics.median(new_t) / statistics.median(old_t) - 1):+.1f} %); "
            f"byte-identical={same_bytes}, payloads identical={same_payload}, "
            f"packets with other timestamps={moved}/{len(a)}, "
            f"old last frame {1000 * old_s.last / old_s.timescale:.3f} ms"
        )


if __name__ == "__main__":
    for name in sys.argv[1:]:
        bench(Path(name))
