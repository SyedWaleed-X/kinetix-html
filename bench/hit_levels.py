"""Hear the hits (taste, ADR-066): the export minus its music leaves the effects; report each
drop's impact level (dBFS RMS over the 0.25 s after it) next to its hit from timeline.json.

    uv run python bench/hit_levels.py bench/media/a9/c3-hits
"""

import json
import subprocess
import sys
from pathlib import Path

import numpy as np

RATE = 48000


def pcm(path: Path) -> np.ndarray:
    cmd = [
        "ffmpeg",
        "-v",
        "error",
        "-i",
        str(path),
        "-ac",
        "1",
        "-ar",
        str(RATE),
        "-f",
        "f32le",
        "-",
    ]
    return np.frombuffer(subprocess.run(cmd, capture_output=True, check=True).stdout, np.float32)


def main() -> None:
    edit = Path(sys.argv[1])
    doc = json.loads((edit / "timeline.json").read_text(encoding="utf-8"))
    mix, music = pcm(edit / "out.mp4"), pcm((edit / doc["music"]).resolve())
    n = min(len(mix), len(music))
    effects = mix[:n] - music[:n]  # the music plays at gain 1 outside the voice moment
    hits = {c["at"]: c.get("hit") for c in doc["cuts"] if c["drop"]}
    for drop in doc["drops"]:
        i = round(drop * RATE)
        level = 20 * np.log10(np.sqrt((effects[i : i + RATE // 4] ** 2).mean()) + 1e-9)
        print(f"drop {drop:6.2f} s  hit {hits.get(drop)!s:5}  impact {level:6.1f} dBFS")


if __name__ == "__main__":
    main()
