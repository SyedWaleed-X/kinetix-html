"""The research meter's own part: cuts against a cue's exact grid, with no tracker in between."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import numpy as np

_SPEC = importlib.util.spec_from_file_location(
    "edit_meter", Path(__file__).parent.parent / "bench" / "edit_meter.py"
)
assert _SPEC and _SPEC.loader
meter = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(meter)


def test_a_music_cue_is_judged_on_its_own_exact_grid() -> None:
    frames = np.zeros((300, 54, 96), np.float32)
    planned = [1.875, 3.75, 4.3]  # 128 BPM: beats 4 and 8; 4.3 s is off it
    got = meter.sync("no-file-is-read.mp4", frames, 60.0, planned, bpm=128.0)
    assert (got["bpm"], got["cuts_judged"], got["on_beat_within_1f"]) == (128.0, 3, 2)
    assert got["off_cuts_s"] == [4.3]
