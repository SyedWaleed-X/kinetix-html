"""Score a cold-benchmark edit against truth.json (song-time answer key). Standard library only.

    python score.py <edit folder> [--truth truth.json] [--json out.json]
                    [--music-from 19.53] [--scene 0.3] [--max-seconds N]

Input: <edit folder>/declared.json
    {"musicFrom": 19.53, "fps": 60,
     "cuts": [edit seconds, ...],                    # every hard cut (transition midpoints)
     "words": [{"text": "BURN", "at": 6.33}, ...],   # first visible frame of each sung word, edit s
     "musicSegs": [{"from", "at", "to"}, ...]}       # optional, only for a spliced music edit
If declared.json is missing, cuts come from <edit folder>/out.mp4 via ffmpeg's scene score
(select='gt(scene,T)'); musicFrom then defaults to the truth window start, and words are not scored.

Everything is mapped to song time (song = musicFrom + edit t) and compared with truth.json:
  cuts   signed distance to the nearest point of grid + half_beats (ms, + = late); beats-only too
  words  matched to the truth words in order (time-aware alignment, same normalised text or an alt);
         onset error in frames at the truth fps (60), + = late; truth onsets are clamped to the window
  drops  the nearest cut to each truth drop
Summary: median, p90 and max of the absolute errors, plus the signed median (bias).
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import statistics
import subprocess
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
# Alignment costs (seconds-equivalent): a 2 s timing error costs as much as a miss + an extra.
MISS, EXTRA = 1.0, 1.0


def norm(text: str) -> str:
    """Lower-case letters and digits only, so case and any apostrophe style compare equal."""
    return re.sub(r"[^a-z0-9]", "", text.lower())


def pct(xs: list[float], p: float) -> float:
    s = sorted(xs)
    if not s:
        return float("nan")
    k = (len(s) - 1) * p / 100
    lo, hi = int(k), min(int(k) + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (k - lo)


def stats(xs: list[float]) -> dict:
    a = [abs(x) for x in xs]
    if not a:
        return {"n": 0}
    return {
        "n": len(a),
        "median_abs": statistics.median(a),
        "p90_abs": pct(a, 90),
        "max_abs": max(a),
        "signed_median": statistics.median(xs),
    }


def to_song(t: float, decl: dict) -> float:
    segs = decl.get("musicSegs")
    if segs:
        for sg in segs:
            if sg["at"] - 1e-6 <= t < sg["to"] + 1e-6:
                return sg["from"] + (t - sg["at"])
    return decl["musicFrom"] + t


# ---------------------------------------------------------------- fallback: cuts from out.mp4
def detect_cuts(video: Path, scene: float, max_seconds: float | None) -> tuple[list[float], float]:
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        sys.exit("declared.json is missing and ffmpeg/ffprobe are not on PATH")
    pr = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=r_frame_rate",
            "-of",
            "csv=p=0",
            str(video),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    num, den = pr.stdout.strip().split("/")
    fps = float(num) / float(den)
    cmd = ["ffmpeg", "-hide_banner", "-nostats", "-threads", "2"]
    if max_seconds:
        cmd += ["-t", str(max_seconds)]
    cmd += [
        "-i",
        str(video),
        "-an",
        "-vf",
        f"scale=480:-2,select='gt(scene,{scene})',showinfo",
        "-f",
        "null",
        "-",
    ]
    r = subprocess.run(cmd, capture_output=True, text=True)
    raw = [float(m.group(1)) for m in re.finditer(r"pts_time:([0-9.]+)", r.stderr)]
    cuts: list[float] = []
    for t in raw:  # a cut often scores on 2-3 adjacent frames (blur, flash): keep the first
        if not cuts or t - cuts[-1] > 0.1:
            cuts.append(t)
    return cuts, fps


# ---------------------------------------------------------------- word alignment
def align_words(truth: list[dict], decl: list[dict]) -> list[tuple[int | None, int | None]]:
    """Order-preserving alignment minimising sum(|dt|) + MISS per unmatched required truth word +
    EXTRA per unmatched declared word. Optional truth words cost nothing to skip."""
    n, m = len(truth), len(decl)
    toks = [{norm(w["text"])} | {norm(a) for a in w.get("alts", [])} for w in truth]
    INF = float("inf")
    cost = [[INF] * (m + 1) for _ in range(n + 1)]
    move = [[None] * (m + 1) for _ in range(n + 1)]
    cost[0][0] = 0.0
    for i in range(n + 1):
        for j in range(m + 1):
            c = cost[i][j]
            if c == INF:
                continue
            if i < n:  # truth word not shown
                skip = 0.0 if truth[i].get("optional") else MISS
                if c + skip < cost[i + 1][j]:
                    cost[i + 1][j], move[i + 1][j] = c + skip, "t"
            if j < m and c + EXTRA < cost[i][j + 1]:  # declared word with no truth partner
                cost[i][j + 1], move[i][j + 1] = c + EXTRA, "d"
            if i < n and j < m and decl[j]["norm"] in toks[i]:
                d = c + abs(decl[j]["song"] - truth[i]["target"])
                if d < cost[i + 1][j + 1]:
                    cost[i + 1][j + 1], move[i + 1][j + 1] = d, "m"
    pairs, i, j = [], n, m
    while i or j:
        mv = move[i][j]
        if mv == "m":
            pairs.append((i - 1, j - 1))
            i, j = i - 1, j - 1
        elif mv == "t":
            pairs.append((i - 1, None))
            i -= 1
        else:
            pairs.append((None, j - 1))
            j -= 1
    return pairs[::-1]


def main() -> None:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("edit", type=Path)
    ap.add_argument("--truth", type=Path, default=HERE / "truth.json")
    ap.add_argument("--json", type=Path, help="also write the results here")
    ap.add_argument(
        "--music-from",
        type=float,
        help="fallback only: song second at edit 0 (default: truth window start)",
    )
    ap.add_argument(
        "--scene",
        type=float,
        default=0.12,
        help="fallback only: ffmpeg scene threshold (hard cuts in these anime edits score 0.13-0.28)",
    )
    ap.add_argument(
        "--max-seconds", type=float, help="fallback only: decode at most this much video"
    )
    a = ap.parse_args()

    T = json.loads(a.truth.read_text(encoding="utf-8"))
    W0, W1, FPS = T["window"]["from"], T["window"]["to"], T.get("fps", 60)
    frame = 1.0 / FPS
    dpath = a.edit / "declared.json"
    decl: dict[str, Any]  # declared.json as written by the agent: checked field by field below
    if dpath.exists():
        decl = json.loads(dpath.read_text(encoding="utf-8"))
        source = f"declared.json (musicFrom {decl['musicFrom']}, fps {decl.get('fps', FPS)})"
    else:
        video = a.edit / "out.mp4"
        if not video.exists():
            sys.exit(f"neither {dpath} nor {video} exists")
        cuts, vfps = detect_cuts(video, a.scene, a.max_seconds)
        mf = a.music_from if a.music_from is not None else W0
        decl = {"musicFrom": mf, "fps": vfps, "cuts": cuts, "words": []}
        source = (
            f"FALLBACK: ffmpeg scene > {a.scene} on {video.name} ({len(cuts)} detections, {vfps:.3f} fps); "
            f"musicFrom assumed {mf}; flashes and fast transitions can read as cuts; words not scored"
        )
    print(
        f"truth  {a.truth}\nedit   {a.edit}\nsource {source}\nwindow song {W0}-{W1} s, scored at {FPS} fps\n"
    )

    # ---- cuts
    beats = sorted(T["grid"] + T.get("grid_context", []))
    full = sorted(T["grid"] + T.get("half_beats", []) + T.get("grid_context", []))
    half = set(T.get("half_beats", []))
    efps = decl.get("fps", FPS)
    cut_rows, cut_err, beat_err, ignored = [], [], [], []
    for t in sorted(decl.get("cuts", [])):
        s = to_song(t, decl)
        if s < W0 + 0.5 / efps or s > W1 - 0.5 / efps:
            ignored.append(round(t, 4))
            continue
        g = min(full, key=lambda x: abs(x - s))
        b = min(beats, key=lambda x: abs(x - s))
        d, db = (s - g) * 1000, (s - b) * 1000
        cut_err.append(d)
        beat_err.append(db)
        cut_rows.append(
            {
                "edit": round(t, 4),
                "song": round(s, 4),
                "nearest": g,
                "kind": "half" if g in half else "beat",
                "ms": round(d, 1),
                "beat_only_ms": round(db, 1),
            }
        )
    print(f"CUTS ({len(cut_rows)} in window; ignored at the edges / outside: {ignored})")
    print("   edit s    song s   nearest  kind    ms   beat-only ms")
    for r in cut_rows:
        flag = (
            ""
            if abs(r["ms"]) <= 1000 * frame + 0.5
            else ("  <- off" if abs(r["ms"]) > 50 else "  ~")
        )
        print(
            f"  {r['edit']:7.3f}  {r['song']:7.3f}  {r['nearest']:7.3f}  {r['kind']:4s} {r['ms']:+7.1f}  {r['beat_only_ms']:+8.1f}{flag}"
        )
    on1 = sum(abs(x) <= 1000 * frame + 0.5 for x in cut_err)
    print(
        f"  within 1 frame ({1000 * frame:.1f} ms): {on1}/{len(cut_err)}; within 50 ms: {sum(abs(x) <= 50 for x in cut_err)}/{len(cut_err)}"
    )

    # ---- drops
    print("\nDROPS (nearest cut)")
    drops: list[dict[str, Any]] = []
    songcuts = [r["song"] for r in cut_rows]
    for dp in T.get("drops", []):
        if songcuts:
            c = min(songcuts, key=lambda x: abs(x - dp))
            ms = (c - dp) * 1000
            drops.append(
                {"drop": dp, "cut": c, "ms": round(ms, 1), "hit": abs(ms) <= 1000 * frame + 0.5}
            )
            print(
                f"  {dp:7.3f}: nearest cut {c:7.3f} ({ms:+.1f} ms) {'HIT' if abs(ms) <= 1000 * frame + 0.5 else 'miss'}"
            )
        else:
            drops.append({"drop": dp, "cut": None, "ms": None, "hit": False})
            print(f"  {dp:7.3f}: no cuts")

    # ---- words
    tw = [dict(w, target=min(max(w["onset_s"], W0), W1)) for w in T["words"]]
    dw: list[dict[str, Any]] = []
    for w in decl.get("words", []):
        for tok in str(w["text"]).split():  # a multi-word item shares its time
            n = norm(tok)
            if n:
                dw.append({"text": tok, "norm": n, "at": w["at"], "song": to_song(w["at"], decl)})
    dw = [w for w in dw if W0 - 0.5 <= w["song"] <= W1 + 0.5]
    dw.sort(key=lambda w: w["song"])
    word_rows, word_err, missing, extra = [], [], [], []
    if not dw:
        print("\nWORDS: none declared; not scored")
    else:
        for i, j in align_words(tw, dw):
            if i is not None and j is not None:
                e = (dw[j]["song"] - tw[i]["target"]) * FPS
                word_err.append(e)
                word_rows.append(
                    {
                        "text": tw[i]["text"],
                        "shown": dw[j]["text"],
                        "truth": tw[i]["onset_s"],
                        "at_song": round(dw[j]["song"], 3),
                        "frames": round(e, 2),
                        "confidence": tw[i].get("confidence"),
                    }
                )
            elif i is not None:
                if not tw[i].get("optional"):
                    missing.append(f"{tw[i]['text']}@{tw[i]['onset_s']}")
            elif j is not None:
                extra.append(f"{dw[j]['text']}@{dw[j]['song']:.3f}")
        print(
            f"\nWORDS ({len(word_rows)} matched of {sum(not w.get('optional') for w in tw)} required truth words)"
        )
        print("  word      shown     truth s  shown s   frames  truth conf")
        for r in word_rows:
            print(
                f"  {r['text']:8s}  {r['shown']:8s}  {r['truth']:7.3f}  {r['at_song']:7.3f}  {r['frames']:+6.2f}  {r['confidence']}"
            )
        print(f"  missing ({len(missing)}): {' '.join(missing) or '-'}")
        print(f"  extra   ({len(extra)}): {' '.join(extra) or '-'}")

    # ---- summary
    cs, bs, ws = stats(cut_err), stats(beat_err), stats(word_err)
    print("\nSUMMARY")
    if cs["n"]:
        print(
            f"  cuts vs grid+half (ms):  n {cs['n']}  median {cs['median_abs']:.1f}  p90 {cs['p90_abs']:.1f}  max {cs['max_abs']:.1f}  bias {cs['signed_median']:+.1f}"
        )
        print(
            f"  cuts vs beats only (ms): n {bs['n']}  median {bs['median_abs']:.1f}  p90 {bs['p90_abs']:.1f}  max {bs['max_abs']:.1f}"
        )
    if ws["n"]:
        print(
            f"  word onsets (frames):    n {ws['n']}  median {ws['median_abs']:.2f}  p90 {ws['p90_abs']:.2f}  max {ws['max_abs']:.2f}  bias {ws['signed_median']:+.2f}"
        )
    print(
        f"  words missing {len(missing)}, extra {len(extra)}; drops hit {sum(d['hit'] for d in drops)}/{len(drops)}"
    )
    if a.json:
        a.json.write_text(
            json.dumps(
                {
                    "source": source,
                    "cuts": cut_rows,
                    "cuts_ignored": ignored,
                    "drops": drops,
                    "words": word_rows,
                    "missing": missing,
                    "extra": extra,
                    "summary": {"cuts_ms": cs, "cuts_beats_only_ms": bs, "words_frames": ws},
                },
                indent=1,
            )
        )
        print(f"  wrote {a.json}")


if __name__ == "__main__":
    main()
