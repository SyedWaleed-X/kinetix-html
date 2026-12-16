"""Blind, side-by-side judging of finished films: the only score that counts as evidence.

The session that builds a fix must not score it (2026-12-15: its own scores could not be checked).
This makes packets a fresh judge can read without knowing which film is new, what was fixed or
which agent made it, and ruined copies that prove the judge can see at all.

    python bench/blind.py pair  <packet dir> --keys <key dir> --ask "coffee ad, 15s" a.mp4 b.mp4
    python bench/blind.py ruin  <in.mp4> <out.mp4> --how dead|repeat|shuffle|washed|late
    python bench/blind.py score <key dir> <answers dir>      # answers/<packet>.json from judges

A packet holds `left_*.jpg` / `right_*.jpg` (4 fps, 2 fps past 45 s; time printed UNDER each frame
so nothing is hidden), a sound picture per side, and `ask.txt`. The side order is random and kept
only in the key dir, which a judge is never given. `judge.md` is a judge's whole instruction.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import random
import subprocess
from pathlib import Path

import cv2
import numpy as np


def ffmpeg(film: str, *rest: str) -> bytes:
    command = ["ffmpeg", "-v", "error", "-y", "-i", film, *rest]
    return subprocess.run(command, capture_output=True, check=True).stdout


def probe(path: str) -> tuple[int, int, float]:
    shown = ["-show_entries", "stream=width,height:format=duration", "-of", "json"]
    command = ["ffprobe", "-v", "error", "-select_streams", "v:0", *shown, path]
    info = json.loads(subprocess.run(command, capture_output=True, text=True, check=True).stdout)
    stream = info["streams"][0]
    return stream["width"], stream["height"], float(info["format"]["duration"])


def sheets(film: str, out: Path, side: str) -> int:
    width, height, seconds = probe(film)
    rate = 4 if seconds <= 45 else 2
    wide = width >= height
    cols, rows = (4, 6) if wide else (8, 4)
    tile_w = 390 if wide else 195
    tile_h = round(tile_w * height / width / 2) * 2
    scaled = f"fps={rate},scale={tile_w}:{tile_h}"
    raw = ffmpeg(film, "-vf", scaled, "-f", "rawvideo", "-pix_fmt", "bgr24", "-")
    frames = np.frombuffer(raw, np.uint8).reshape(-1, tile_h, tile_w, 3)
    per, strip = cols * rows, 18
    for n, at in enumerate(range(0, len(frames), per)):
        part = frames[at : at + per]
        used = -(-len(part) // cols)
        page = np.full((used * (tile_h + strip), cols * tile_w, 3), 24, np.uint8)
        for i, frame in enumerate(part):
            y, x = (i // cols) * (tile_h + strip), (i % cols) * tile_w
            page[y : y + tile_h, x : x + tile_w] = frame
            spot = (x + 4, y + tile_h + 14)
            label = f"{(at + i) / rate:.2f}s"
            cv2.putText(page, label, spot, cv2.FONT_HERSHEY_SIMPLEX, 0.45, (210,) * 3, 1, 16)
        cv2.imwrite(str(out / f"{side}_{n:02d}.jpg"), page, [cv2.IMWRITE_JPEG_QUALITY, 86])
    return len(frames)


def sound(film: str, out: Path, side: str) -> None:
    _, _, seconds = probe(film)
    picture = out / f"{side}_sound.png"
    image = np.zeros((260, 1400, 3), np.uint8)  # no sound at all: a black strip says so
    with contextlib.suppress(subprocess.CalledProcessError):
        look = "showspectrumpic=s=1400x260:legend=0:scale=log:fscale=log"
        ffmpeg(film, "-lavfi", look, str(picture))
        drawn = cv2.imread(str(picture))
        image = image if drawn is None else drawn.astype(np.uint8)
    raw = ffmpeg(film, "-vf", "scale=64:36", "-f", "rawvideo", "-pix_fmt", "gray", "-")
    small = np.frombuffer(raw, np.uint8).reshape(-1, 36, 64).astype(np.float32)
    change = np.abs(np.diff(small, axis=0)).mean((1, 2))
    axis = np.full((40, 1400, 3), 24, np.uint8)
    for i in np.flatnonzero(change > 25):
        x = int((i + 1) / len(small) * 1399)
        axis[:12, x] = 255
    for s in range(int(seconds) + 1):
        if seconds <= 45 or s % 5 == 0:
            spot = (int(s / seconds * 1399), 32)
            cv2.putText(axis, str(s), spot, cv2.FONT_HERSHEY_SIMPLEX, 0.42, (210,) * 3, 1, 16)
    cv2.imwrite(str(picture), np.vstack([image, axis]))


def pair(packet: Path, keys: Path, ask: str, films: list[str], label: str) -> None:
    if packet.resolve() in keys.resolve().parents or packet.resolve() == keys.resolve():
        raise SystemExit("the key dir must not sit inside the packet: a judge reads the packet")
    packet.mkdir(parents=True, exist_ok=True)
    keys.mkdir(parents=True, exist_ok=True)
    order = [0, 1]
    random.SystemRandom().shuffle(order)
    sides = {"left": films[order[0]], "right": films[order[1]]}
    for side, film in sides.items():
        sheets(film, packet, side)
        sound(film, packet, side)
    (packet / "ask.txt").write_text(ask + "\n", encoding="utf-8")
    key = {"first": films[0], "second": films[1], "label": label, **sides}
    (keys / f"{packet.name}.json").write_text(json.dumps(key, indent=1), encoding="utf-8")


def ruin(film: str, out: str, how: str) -> None:
    """A copy of the same length with one honest flaw: what a judge must be able to see."""
    _, _, t = probe(film)
    video: str
    audio = "[0:a]anull[a]"
    if how == "dead":  # a 20 % stretch in the middle stands still
        a, d = t * 0.4, t * 0.2
        video = (
            f"[0:v]split=3[x][y][z];[x]trim=0:{a},setpts=PTS-STARTPTS[p];"
            f"[y]trim={a}:{a + 0.1},setpts=PTS-STARTPTS,tpad=stop_mode=clone:stop_duration={d},"
            f"trim=0:{d}[q];[z]trim={a + d},setpts=PTS-STARTPTS[r];[p][q][r]concat=n=3[v]"
        )
    elif how == "repeat":  # the last third shows the first third's pictures again
        a = t * 2 / 3
        video = (
            f"[0:v]split=2[x][y];[x]trim=0:{a},setpts=PTS-STARTPTS[p];"
            f"[y]trim=0:{t - a},setpts=PTS-STARTPTS[q];[p][q]concat=n=2[v]"
        )
    elif how == "shuffle":  # fifths out of order: the story is gone, every shot is still good
        order, f = [3, 0, 4, 2, 1], t / 5
        cuts = "".join(
            f"[s{i}]trim={k * f}:{(k + 1) * f},setpts=PTS-STARTPTS[c{i}];"
            for i, k in enumerate(order)
        )
        heads = "".join(f"[s{i}]" for i in range(5))
        tails = "".join(f"[c{i}]" for i in range(5))
        video = f"[0:v]split=5{heads};{cuts}{tails}concat=n=5[v]"
    elif how == "washed":  # lifted blacks, no contrast, half the colour
        video = "[0:v]eq=contrast=0.55:brightness=0.12:saturation=0.45[v]"
    elif how == "late":  # the sound 400 ms behind its picture
        video = "[0:v]null[v]"
        audio = f"[0:a]adelay=400:all=1,atrim=0:{t}[a]"
    else:
        raise SystemExit(f"unknown flaw {how!r}")
    streams = ["-filter_complex", f"{video};{audio}", "-map", "[v]", "-map", "[a]", "-t", str(t)]
    coded = ["-c:v", "libx264", "-crf", "16", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "256k"]
    ffmpeg(film, *streams, *coded, out)


def score(keys: Path, answers: Path) -> dict:
    rows = []
    for path in sorted(answers.glob("*.json")):
        packet = path.stem.split("__")[0]  # several judges per packet: <packet>__<judge>.json
        key = json.loads((keys / f"{packet}.json").read_text(encoding="utf-8"))
        said = json.loads(path.read_text(encoding="utf-8"))
        first_side = "left" if key["left"] == key["first"] else "right"
        other = "right" if first_side == "left" else "left"
        rows.append(
            {
                "packet": path.stem,
                "label": key["label"],
                "first_wins": said["winner"] == first_side,
                "sure": said["sure"],
                "first": said[first_side]["score"],
                "second": said[other]["score"],
                "side_chosen": said["winner"],
                "why": said["why"],
            }
        )
    return {
        "first_won": len([r for r in rows if r["first_wins"]]),
        "of": len(rows),
        "chose_left": len([r for r in rows if r["side_chosen"] == "left"]),
        "rows": rows,
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("pair")
    p.add_argument("packet", type=Path)
    p.add_argument("films", nargs=2)
    p.add_argument("--keys", type=Path, required=True)
    p.add_argument("--ask", required=True)
    p.add_argument("--label", default="")
    r = sub.add_parser("ruin")
    r.add_argument("film")
    r.add_argument("out")
    r.add_argument("--how", required=True)
    s = sub.add_parser("score")
    s.add_argument("keys", type=Path)
    s.add_argument("answers", type=Path)
    a = ap.parse_args()
    if a.cmd == "pair":
        pair(a.packet, a.keys, a.ask, a.films, a.label)
        print(a.packet.resolve().as_posix())
    elif a.cmd == "ruin":
        ruin(a.film, a.out, a.how)
    else:
        print(json.dumps(score(a.keys, a.answers), indent=1))


if __name__ == "__main__":
    main()
