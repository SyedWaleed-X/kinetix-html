"""Hear the duck (D1): the music's level in the export through a voice moment, in 0.2 s
steps, for two drafts side by side (each export minus its voice shot's own sound is not
separable, so this reads the whole mix; the words end before the tail it compares).

    uv run python bench/duck_levels.py bench/media/a9/c3-hits bench/media/a9/d1-duck
"""

import json
import subprocess
import sys
from pathlib import Path

import numpy as np

RATE = 48000


def pcm(path: Path) -> np.ndarray:
    cmd = ["ffmpeg", "-v", "error", "-i", str(path), "-ac", "1", "-ar", str(RATE)]
    cmd += ["-f", "f32le", "-"]
    return np.frombuffer(subprocess.run(cmd, capture_output=True, check=True).stdout, np.float32)


def main() -> None:
    edits = [Path(a) for a in sys.argv[1:]]
    voice = json.loads((edits[0] / "timeline.json").read_text(encoding="utf-8"))["voice"]
    mixes = [pcm(e / "out.mp4") for e in edits]
    print("edit s  " + "  ".join(f"{e.name:>10}" for e in edits) + "   (dBFS RMS)")
    t = voice["at"] - 0.4
    while t < voice["end"] + 0.6:
        i = round(t * RATE)
        row = [20 * np.log10(np.sqrt((m[i : i + RATE // 5] ** 2).mean()) + 1e-9) for m in mixes]
        print(f"{t:6.2f}  " + "  ".join(f"{v:10.1f}" for v in row))
        t += 0.2


if __name__ == "__main__":
    main()
