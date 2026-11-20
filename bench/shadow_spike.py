"""Spike (D2 follow-up): do vertical drafts crush near-black subjects, or is the source dark?

For every shot of one clip in a draft, compares the shot's first frames in the export with
the same source frame cropped to the shot's window (so both show the same picture): luma
p10 / p50 / p90 (0..255, full range) and the share of the picture below 24 (crushed).
Prints one row per shot and writes a side-by-side sheet (source crop | export).

    uv run python bench/shadow_spike.py bench/media/a9/d1-tall wolf.mp4
"""

import json
import sys
from pathlib import Path

import cv2
import numpy as np

from kinetix import director

H = 480
W = H * 9 // 16


def frame_at(video: Path, seconds: float) -> np.ndarray:
    capture = cv2.VideoCapture(str(video))
    capture.set(cv2.CAP_PROP_POS_MSEC, seconds * 1000)
    ok, image = capture.read()
    if not ok:
        raise SystemExit(f"no frame at {seconds} s in {video}")
    return image


def stats(image: np.ndarray) -> tuple[float, float, float, float]:
    luma = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY).astype(np.float32)
    p10, p50, p90 = np.percentile(luma, (10, 50, 90))
    return float(p10), float(p50), float(p90), float((luma < 24).mean())


def main() -> None:
    edit, clip = Path(sys.argv[1]), sys.argv[2]
    doc = json.loads((edit / "timeline.json").read_text(encoding="utf-8"))
    source = (edit / doc["clips"][clip][0]).resolve()
    tiles = []
    print("cut   at    | source p10 p50 p90 crushed | export p10 p50 p90 crushed")
    for i, cut in enumerate(doc["cuts"]):
        if cut["clip"] != clip:
            continue
        lead = 4  # edit frames into the shot: past a whip, before much plays
        stops = tuple((int(s[0]), float(s[1]), str(s[2])) for s in cut["speed"])
        src_s = cut["src"] + director.consumed_s(stops, lead)
        raw = frame_at(source, src_s)
        h, w = raw.shape[:2]
        crop_x = cut.get("crop", [[0, 0.5]])[0][1]
        width = round(h * 9 / 16)
        left = min(max(round(crop_x * w - width / 2), 0), w - width)
        raw = cv2.resize(raw[:, left : left + width], (W, H), interpolation=cv2.INTER_AREA)
        out = cv2.resize(frame_at(edit / "out.mp4", cut["at"] + lead / 60), (W, H))
        a, b = stats(raw), stats(out)
        print(
            f"#{i:<3} {cut['at']:5.2f} | {a[0]:6.0f} {a[1]:3.0f} {a[2]:3.0f} {a[3]:6.0%}  |"
            f" {b[0]:6.0f} {b[1]:3.0f} {b[2]:3.0f} {b[3]:6.0%}"
        )
        tiles.append(np.hstack([raw, out]))
    sheet = Path(__file__).parent / "media" / "reframe" / f"{edit.name}-shadows.png"
    rows = [np.hstack(tiles[k : k + 4]) for k in range(0, len(tiles) - len(tiles) % 4, 4)]
    cv2.imwrite(str(sheet), np.vstack(rows) if rows else tiles[0])
    print(sheet)


if __name__ == "__main__":
    main()
