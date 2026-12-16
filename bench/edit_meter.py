"""Energy meter: compare any two finished videos, a reference included (truth-bench 2026-12-02).

`kinetix review` already watches every second of an edit and its loudness (`kinetix.watch`); this
is the research tool for what review leaves out: energy floors, word coverage, a second tracker.

    uv run python bench/edit_meter.py out.mp4                       # energy profile
    uv run python bench/edit_meter.py out.mp4 --sections 0,6.1,16.4,27.1
    uv run python bench/edit_meter.py out.mp4 --words aligned.json --shown words_on_screen.json
    uv run python bench/edit_meter.py ref.mp4 --json                # measure a reference

Measures the decoded file (96x54 grey, so any fps or size compares):
- events/s: frames whose picture jumps (cuts, flashes, impact frames, type slams);
- motion: median and p90 of the mean absolute luma change per frame inside shots,
  scaled to 30 fps (x fps/30) so 60 fps and 30 fps files compare; per section and peak 1 s;
- luma: the darkest and brightest 1 s means (0..255), i.e. does the edit ever go dark or bright.
With --sync it runs Beat This! on the file's own audio and judges every cut against it
(>= 85 % within 1 frame of a beat or half-beat, else "cuts_on_beat" fails).
With --words (aligned lyrics: a list of lines with words [{text, onset_s}], or a flat list of
{text, onset_s}) and --shown (what the edit puts on screen: [{w, t, out}] in edit seconds),
it checks COVERAGE: every sung word inside the edit shows within 1 frame of its onset and
stays >= 0.3 s. --offset is the song second at edit 0.

Floors (EDIT_PLAYBOOK §17) come ONLY from external, popular references (2 AoT AMV shorts,
578K and 893K views, measured 2026-12-02 then deleted; numbers only). Our own past edits
(MONSTERS, SHOWCASE45, truth-bench) were all rejected by the user and are never a yardstick.
n = 2 is thin: these are "not dead" floors, not a quality bar. Add references the user picks.
--genre calm uses the calm lyric reference's events floor; ad / talk / story are PROVISIONAL
floors for genres with no reference measured yet (labelled as such in the output).
"""

import argparse
import io
import itertools
import json
import subprocess
import sys
from pathlib import Path

import numpy as np

from kinetix.watch import decode, jumps

FLOORS = {  # hype / AMV. Reference A (hype) | B (calm lyric) | truth-bench (rejected)
    "events_per_s": 2.5,  # A 2.96 | B 1.59 | truth-bench 1.14
    "motion_peak_1s": 12.0,  # A 27.4 | B 12.8 | truth-bench 4.8
    "luma_span": 130.0,  # A 172 | B 132 | truth-bench 95
}
CALM = {**FLOORS, "events_per_s": 1.5}
# PROVISIONAL (no external reference measured yet; replace when one is): ad / brand / photos,
# talk = podcast / interview / explainer, story = animation and short narrative.
PROVISIONAL = {
    "ad": {"events_per_s": 1.0, "motion_peak_1s": 6.0, "luma_span": 90.0},
    "talk": {"events_per_s": 0.5, "motion_peak_1s": 4.0, "luma_span": 60.0},
    "story": {"events_per_s": 1.5, "motion_peak_1s": 10.0, "luma_span": 110.0},
}


def energy(frames: np.ndarray, fps: float, sections: list[float]) -> dict:
    d = np.abs(np.diff(frames, axis=0)).mean(axis=(1, 2))
    jump = jumps(frames)
    scale = fps / 30.0
    inside = d[~jump] * scale
    n = len(frames)
    secs = int(n // fps)
    per_s = []
    for s in range(secs):
        a, b = int(s * fps), int((s + 1) * fps)
        m = ~jump[a:b]
        per_s.append(float(d[a:b][m].mean() * scale) if m.any() else 0.0)
    luma = [float(frames[int(s * fps) : int((s + 1) * fps)].mean()) for s in range(secs)]
    out = {
        "seconds": round(n / fps, 2),
        "events_per_s": round(int(jump.sum()) / (n / fps), 2),
        "motion_median": round(float(np.median(inside)), 2),
        "motion_p90": round(float(np.percentile(inside, 90)), 2),
        "motion_peak_1s": round(max(per_s), 2) if per_s else 0.0,
        "luma_min_1s": round(min(luma), 1) if luma else 0.0,
        "luma_max_1s": round(max(luma), 1) if luma else 0.0,
        "motion_per_s": [round(v, 1) for v in per_s],
    }
    out["luma_span"] = round(out["luma_max_1s"] - out["luma_min_1s"], 1)
    if sections:
        edges = [*sections, n / fps]
        rows = []
        for a, b in itertools.pairwise(edges):
            ia, ib = int(a * fps), max(int(a * fps) + 1, int(b * fps) - 1)
            m = ~jump[ia:ib]
            ev = int(jump[ia:ib].sum()) / max(b - a, 1e-6)
            mo = float(np.median(d[ia:ib][m]) * scale) if m.any() else 0.0
            row = {"from": a, "to": round(b, 2), "events_per_s": round(ev, 2)}
            rows.append({**row, "motion_median": round(mo, 2)})
        out["sections"] = rows
        last = rows[-1]["motion_median"]
        out["last_section_is_peak"] = all(last >= r["motion_median"] for r in rows[:-1])
    return out


def flat_words(data: list[dict]) -> list[tuple[str, float]]:
    words = []
    for item in data:
        if "words" in item:
            words += [(w["text"], float(w["onset_s"])) for w in item["words"]]
        elif "onset_s" in item:
            words.append((item["text"], float(item["onset_s"])))
    return words


def norm(s: str) -> str:
    return "".join(ch for ch in s.lower() if ch.isalnum())


def coverage(
    sung: list[tuple[str, float]], shown: list[dict], offset: float, length: float, fps: float
) -> dict:
    used: set[int] = set()
    missing, late, short = [], [], []
    count = 0
    for text, onset in sung:
        t = onset - offset
        if t < 0 or t > length:
            continue
        count += 1
        best = None
        for i, s in enumerate(shown):
            if i not in used and norm(s["w"]) == norm(text) and abs(float(s["t"]) - t) < 0.25:
                best = i
                break
        if best is None:
            missing.append([round(t, 2), text])
            continue
        used.add(best)
        s = shown[best]
        if abs(float(s["t"]) - t) * fps > 1.0 + 1e-6:
            late.append([round(t, 2), text, round((float(s["t"]) - t) * fps, 1)])
        if float(s["out"]) - float(s["t"]) < 0.3:
            short.append([round(t, 2), text, round(float(s["out"]) - float(s["t"]), 2)])
    ok = count - len(missing) - len(short)
    return {
        "sung": count,
        "readable": ok,
        "missing": missing,
        "short_lt_0.3s": short,
        "off_onset_frames": late,
    }


def sync(
    video: str, frames: np.ndarray, fps: float, planned: list[float] | None = None, bpm: float = 0.0
) -> dict:
    """Cuts of the decoded file vs Beat This! run on the file's OWN audio (an independent tracker,
    not the edit's grid: a hand-fit grid half a beat out of phase once passed every check).
    A cut = a picture jump; it counts as on the beat within 1 frame of a beat or a half-beat.
    Pairs of jumps 2-5 frames apart are one insert (pre-lap): only the later jump is judged."""
    import tempfile

    if bpm:  # a music: cue: beat i is at i * 60 / bpm by construction (a tracker heard 128 as 130)
        return on_grid(np.arange(0, len(frames) / fps, 60 / bpm), frames, fps, planned, "known bpm")
    from beat_this.inference import File2Beats

    with tempfile.TemporaryDirectory() as tmp:
        wav = str(Path(tmp) / "a.wav")
        subprocess.run(
            ["ffmpeg", "-v", "error", "-y", "-i", video, "-vn", "-ac", "1", "-ar", "44100", wav],
            check=True,
        )
        dev = "cuda" if __import__("torch").cuda.is_available() else "cpu"
        beats, _downs = File2Beats(checkpoint_path="final0", device=dev, dbn=False)(wav)
    tracker = "beat_this final0 on the export's audio"
    return on_grid(np.asarray(beats), frames, fps, planned, tracker)


def on_grid(
    b: np.ndarray, frames: np.ndarray, fps: float, planned: list[float] | None, tracker: str
) -> dict:
    """Cuts (planned, else the file's picture jumps) against beats `b` and their halves."""
    grid = np.sort(np.r_[b, (b[1:] + b[:-1]) / 2])
    d = np.abs(np.diff(frames, axis=0)).mean(axis=(1, 2))
    raw = list(np.where(d > np.median(d) * 6 + 8)[0] + 1)
    jumps = [j for i, j in enumerate(raw) if i == 0 or j - raw[i - 1] > 1]  # flash decay = 1 event
    thr = np.median(d) * 6 + 8
    n = len(frames)
    # a cut changes the picture for good; a flash or a type slam comes back within 3 frames
    jumps = [
        j
        for j in jumps
        if np.abs(frames[min(j + 3, n - 1)] - frames[max(j - 1, 0)]).mean() > thr * 0.6
    ]
    judged = [
        j for i, j in enumerate(jumps) if not (i + 1 < len(jumps) and 2 <= jumps[i + 1] - j <= 5)
    ]
    # the engine renders cuts frame-exact: with a cut list, judge it instead of pixel jumps
    if planned:
        fr = [round(t * fps) for t in planned]
        judged = [f for i, f in enumerate(fr) if not (i + 1 < len(fr) and 2 <= fr[i + 1] - f <= 5)]
    off = (
        np.array([(grid - j / fps)[np.argmin(np.abs(grid - j / fps))] * 1000 for j in judged])
        if judged
        else np.zeros(0)
    )
    on = int((np.abs(off) <= 1000 / fps + 1).sum())
    return {
        "tracker": tracker,
        "bpm": round(float(60 / np.median(np.diff(b))), 2) if len(b) > 2 else 0.0,
        "cuts_judged": len(judged),
        "on_beat_within_1f": on,
        "on_beat_share": round(on / max(1, len(judged)), 3),
        "median_abs_ms": round(float(np.median(np.abs(off))), 1) if len(off) else 0.0,
        "off_cuts_s": [
            round(j / fps, 3) for j, o in zip(judged, off, strict=True) if abs(o) > 1000 / fps + 1
        ][:20],
    }


def main() -> None:
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("--sections", default="", help="section starts (edit s), e.g. 0,6.1")
    ap.add_argument("--words", help="aligned lyrics json: [{text, onset_s}] or [{words: [...]}]")
    ap.add_argument("--shown", help="words on screen json [{w,t,out}]")
    ap.add_argument("--offset", type=float, default=0.0, help="song second at edit 0")
    ap.add_argument("--genre", choices=["hype", "calm", "ad", "talk", "story"], default="hype")
    ap.add_argument(
        "--sync", action="store_true", help="cuts vs Beat This! on the export (GPU, ~3 s)"
    )
    ap.add_argument("--bpm", type=float, default=0.0, help="--sync on a music: cue: its exact bpm")
    ap.add_argument(
        "--cuts",
        help='timeline.json, or for a bespoke edit {"cuts": [{"at": seconds}]}: judge these cuts',
    )
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    frames, fps = decode(Path(a.video))
    sections = [float(x) for x in a.sections.split(",") if x.strip()]
    rep = energy(frames, fps, sections)
    floors = {"hype": FLOORS, "calm": CALM}.get(a.genre) or PROVISIONAL[a.genre]
    if a.genre in PROVISIONAL:
        rep["floors_note"] = f"{a.genre} floors are provisional (no reference measured yet)"
    rep["floors_failed"] = [k for k, v in floors.items() if rep[k] < v]
    if sections and not rep["last_section_is_peak"]:
        rep["floors_failed"].append("last_section_is_peak")
    if a.words and a.shown:
        sung = flat_words(json.loads(Path(a.words).read_text(encoding="utf-8")))
        shown = json.loads(Path(a.shown).read_text(encoding="utf-8"))
        rep["coverage"] = coverage(sung, shown, a.offset, rep["seconds"], fps)
    if a.sync:
        planned = None
        if a.cuts:
            planned = [
                float(c["at"]) for c in json.loads(Path(a.cuts).read_text(encoding="utf-8"))["cuts"]
            ][1:]
        rep["sync"] = sync(a.video, frames, fps, planned, a.bpm)
        if rep["sync"]["on_beat_share"] < 0.85:
            rep["floors_failed"].append("cuts_on_beat")
    if a.json:
        print(json.dumps(rep))
        return
    per_s = rep.pop("motion_per_s")
    for k, v in rep.items():
        print(f"{k:22} {v}")
    print(f"{'motion per second':22} {' '.join(f'{v:.0f}' for v in per_s)}")


if __name__ == "__main__":
    main()
