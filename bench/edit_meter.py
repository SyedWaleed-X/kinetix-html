"""Energy meter for a finished edit: the numbers lint 100 never looked at (truth-bench 2026-12-02).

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

Floors (EDIT_PLAYBOOK Card 2) come ONLY from external, popular references (2 AoT AMV shorts,
578K and 893K views, measured 2026-12-02 then deleted; numbers only). Our own past edits
(MONSTERS, SHOWCASE45, truth-bench) were all rejected by the user and are never a yardstick.
n = 2 is thin: these are "not dead" floors, not a quality bar. Add references the user picks.
--genre calm uses the calm lyric reference's events floor; ad / talk / story are PROVISIONAL
floors for genres with no reference measured yet (labelled as such in the output).

SOUND (all genres): integrated loudness -16.5..-11 LUFS (streams normalise to ~-14) and true peak
<= -1 dBTP, else `mix_too_loud` / `mix_too_quiet` / `true_peak_over_-1dB` / `no_sound`.

EVERY SECOND (all genres, PLAYBOOK Card 11): per second, `activity` = the 98th percentile of how
far any pixel moved from the second's first frame (0..255, 96x54 grey: a word appearing or
sparks in a corner count, a global mean would miss them) and `events`. Calibrated 2026-12-14 on
frozen seconds (hospital s3: 4, s6: 30) vs every second of examples/ash (>= 92):
- dead: activity < 40 and no event. Two dead seconds in a row fail `dead_seconds`.
- hook: second 0 needs activity >= 90 or an event, else `no_hook` (a viewer scrolls on).
- flat: 3+ seconds in a row under 70 with no event fail `flat_stretch`.
--intent EDIT_PLAN.md reads its per-second table (rows whose first cell is a second "4" or a
range "4-6") and fails `unplanned_seconds` for any second no row covers; a row whose intent
starts with "hold" excuses that second from dead/flat (a chosen stillness, named).
repeats: a second whose picture returns to one shown >= 3 s earlier after the edit cut away
fails `repeated_shots` unless its plan row names the return (callback / again / back ...).
--watch sheet.png writes the export at 4 fps, 2 s per row, every row labelled with its second,
activity and intent: look at it, second by second, against your intent sheet.
"""

import argparse
import io
import itertools
import json
import re
import subprocess
import sys
from pathlib import Path

import numpy as np

W, H = 96, 54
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
# a plan table row: | 4 | ... | or | 4-6 s | ... | (seconds; a range is [a, b))
ROW = re.compile(r"\s*\|\s*(\d+(?:\.\d+)?)(?:\s*[-\u2013]\s*(\d+(?:\.\d+)?))?\s*s?\s*\|(.*)")
HEAD = re.compile(r"\s*\|\s*([A-Za-z][^|]*)\|")  # a header row: its first cell is a word
SECONDS_HEAD = re.compile(r"(?i)s|secs?|seconds?|time|t \(s\)|second \(s\)")
DEAD, FLAT, HOOK = 40.0, 70.0, 90.0  # activity thresholds (see EVERY SECOND)


def decode(path: str) -> tuple[np.ndarray, float]:
    probe = subprocess.run(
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
            path,
        ],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    num, den = probe.split("/")
    fps = float(num) / float(den)
    raw = subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-i",
            path,
            "-vf",
            f"scale={W}:{H},format=gray",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "gray",
            "-",
        ],
        capture_output=True,
        check=True,
    ).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, H, W).astype(np.float32), fps


def jumps(frames: np.ndarray) -> np.ndarray:
    """Per frame step (len n-1): does the picture jump? A global jump (a cut, a flash: the mean
    change spikes) OR a structural one: >= 30 % of the 6x8 px blocks change by > 20 levels and
    that share is twice its neighbours' (a cut between two shots of one palette keeps the mean:
    a paper-and-ink fight measured 7 of 47 real cuts on the mean, 33 with blocks; unchanged on
    5 other exports, 2026-12-14)."""
    d = np.abs(np.diff(frames, axis=0))
    mean = d.mean(axis=(1, 2))
    blocks = d.reshape(-1, H // 6, 6, W // 8, 8).mean(axis=(2, 4))
    share = (blocks > 20).mean(axis=(1, 2))
    near = np.maximum(np.r_[0.0, share[:-1]], np.r_[share[1:], 0.0])
    return (mean > np.median(mean) * 6 + 8) | ((share > 0.3) & (share > 2.0 * near + 0.05))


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


def per_second(frames: np.ndarray, fps: float) -> list[dict]:
    """Each whole second: activity (p98 of each pixel's largest move from the second's first
    frame) and events (picture jumps, the same detector as events_per_s)."""
    jump = jumps(frames)
    rows = []
    for sec in range(int(len(frames) // fps)):
        a, b = round(sec * fps), round((sec + 1) * fps)
        seg = frames[a:b]
        act = float(np.percentile(np.abs(seg - seg[0]).max(axis=0), 98))
        rows.append({"s": sec, "activity": round(act), "events": int(jump[a : b - 1].sum())})
    return rows


def read_intent(path: str) -> dict[int, str]:
    """Seconds -> intent from a JSON list [{s, intent}] / {"s": intent}, or a markdown file's
    table rows whose first cell is a second ("4") or an inclusive-exclusive range ("4-6")."""
    text = Path(path).read_text(encoding="utf-8")
    out: dict[int, str] = {}
    if path.endswith(".json"):
        data = json.loads(text)
        items = data.items() if isinstance(data, dict) else [(r["s"], r["intent"]) for r in data]
        return {int(float(k)): str(v) for k, v in items}
    ends: dict[int, str] = {}
    inside = False  # only the seconds table: its header's first cell is s / sec / seconds / time
    for line in text.splitlines():
        head = HEAD.match(line)
        if head:
            inside = bool(SECONDS_HEAD.fullmatch(head.group(1).strip()))
            continue
        if not line.strip().startswith("|"):
            inside = False
            continue
        m = ROW.match(line)
        if not inside or not m:
            continue
        a = float(m.group(1))
        b = float(m.group(2)) if m.group(2) else a  # one second: the max() below
        said = " ".join(c.strip() for c in m.group(3).split("|") if c.strip())
        for sec in range(int(a), max(int(a) + 1, int(np.ceil(b)))):
            out.setdefault(sec, said)
        if m.group(2) and "." not in m.group(1) + m.group(2):  # 3.5-5 is a time, not seconds
            ends[int(b)] = said
    # "4-5" then "6-7" means 4, 5, 6, 7 to the person who wrote it: a range's last second
    # belongs to it when no other row starts there (a cold agent's plan failed on 5 and 7)
    for sec, said in ends.items():
        out.setdefault(sec, said)
    return out


REPEAT, AWAY = 0.4, 1.0  # thumbnail distances: "the same picture" / "somewhere else"
# "same": a film in one room (a clock, a stage) says so in its plan and is not padding
CALLBACK = re.compile(r"\b(callback|again|back|return|returns|repeat|reprise|echo|same)\b", re.I)


def thumbs(frames: np.ndarray, fps: float) -> list[np.ndarray]:
    """Each whole second's middle frame as a 24x14, mean 0, std 1 thumbnail."""
    import cv2

    out = []
    for sec in range(int(len(frames) // fps)):
        im = frames[int((sec + 0.5) * fps)]
        # without its letterbox: the bars are most of a dark frame's contrast, so two
        # different shots read as one (an AMV's 0:07, 0:40 and 0:47, 2026-12-15)
        rows = np.flatnonzero(im.max(axis=1) > 24)
        if rows.size and rows[-1] - rows[0] > H // 3:
            im = im[rows[0] : rows[-1] + 1]
        im = cv2.resize(im, (24, 14), interpolation=cv2.INTER_AREA)
        out.append((im - im.mean()) / (im.std() + 1e-6))
    return out


def repeats(thumb: list[np.ndarray], intent: dict[int, str] | None) -> list[list[int]]:
    """[second, earlier second] where the picture returns to one already shown after cutting
    AWAY from it (a continuing shot is not a repeat). Calibrated 2026-12-14: a travel
    montage's re-used photos 0.31-0.39 vs different night streets >= 1.0. A plan row that says
    so ("callback", "again", "back"...) excuses it: a return is a choice, not padding."""

    def dist(a: int, b: int) -> float:
        return float(np.mean((thumb[a] - thumb[b]) ** 2))

    found = []
    for sec in range(len(thumb)):
        if intent and CALLBACK.search(intent.get(sec, "")):
            continue
        for early in range(sec - 2):
            if dist(sec, early) < REPEAT and any(
                dist(sec, mid) > AWAY and dist(early, mid) > AWAY for mid in range(early + 1, sec)
            ):
                found.append([sec, early])
                break
    return found


def judge_seconds(rows: list[dict], intent: dict[int, str] | None) -> dict:
    """Dead, flat and unplanned seconds and the hook, from per_second rows (pure)."""
    held = {s for s, why in (intent or {}).items() if why.lower().startswith("hold")}
    quiet = [
        r["s"] for r in rows if r["events"] == 0 and r["activity"] < DEAD and r["s"] not in held
    ]
    low = [r["s"] for r in rows if r["events"] == 0 and r["activity"] < FLAT and r["s"] not in held]

    def runs(secs: list[int], n: int) -> list[list[int]]:
        out, cur = [], []
        for x in secs:
            cur = [*cur, x] if cur and x == cur[-1] + 1 else [x]
            if len(cur) == n:
                out.append([cur[0], cur[-1] + 1])
            elif len(cur) > n:
                out[-1][1] = cur[-1] + 1
        return out

    first = rows[0] if rows else {"activity": 0, "events": 0}
    rep = {
        "dead_s": quiet,
        "dead_runs": runs(quiet, 2),
        "flat_runs": runs(low, 3),
        "hook": bool(first["events"] or first["activity"] >= HOOK),
    }
    if intent is not None:
        rep["unplanned_s"] = [r["s"] for r in rows if r["s"] not in intent]
    return rep


def watch_sheet(video: str, out: str, rows: list[dict], intent: dict[int, str] | None) -> list[str]:
    """The export at 4 fps, 8 frames (2 s) per row, 15 rows (30 s) per sheet, each row
    labelled: second, activity, intent. Returns the sheet paths."""
    import cv2

    size = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
         "stream=width,height", "-of", "csv=p=0", video],
        capture_output=True, text=True, check=True,
    ).stdout.strip().split(",")  # fmt: skip
    # a vertical export gets tall tiles: squeezed into 16:9 cells it could not be judged
    # (a 9:16 podcast clip, 2026-12-15)
    tw, th = (240, 136) if int(size[0]) >= int(size[1]) else (136, 240)
    fit = f"fps=4,scale={tw}:{th}:force_original_aspect_ratio=decrease,pad={tw}:{th}:-1:-1"
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", video, "-vf", fit, "-f", "rawvideo",
         "-pix_fmt", "bgr24", "-"],
        capture_output=True, check=True,
    ).stdout  # fmt: skip
    shots = np.frombuffer(raw, np.uint8).reshape(-1, th, tw, 3)
    label_h, per_row, per_sheet = 22, 8, 15
    paths = []
    by_s = {r["s"]: r for r in rows}
    for k, start in enumerate(range(0, len(shots), per_row * per_sheet)):
        chunk = shots[start : start + per_row * per_sheet]
        n_rows = -(-len(chunk) // per_row)
        sheet = np.zeros((n_rows * (th + label_h), per_row * tw, 3), np.uint8)
        for i, img in enumerate(chunk):
            r, c = divmod(i, per_row)
            y = r * (th + label_h) + label_h
            sheet[y : y + th, c * tw : (c + 1) * tw] = img
        for r in range(n_rows):
            y = r * (th + label_h) + 16
            for half in (0, 1):
                sec = (start // 4) + r * 2 + half
                row = by_s.get(sec)
                said = (intent or {}).get(sec, "-" if intent is None else "NO INTENT")
                act = f"a{row['activity']} e{row['events']}" if row else ""
                text = f"{sec}s {act} {said}"[: 62 if tw > th else 34]
                cv2.putText(sheet, text, (half * 4 * tw + 4, y), cv2.FONT_HERSHEY_SIMPLEX, 0.45,
                            (0, 230, 255), 1, cv2.LINE_AA)  # fmt: skip
        path = out if k == 0 else str(Path(out).with_name(f"{Path(out).stem}_{k + 1}.png"))
        cv2.imwrite(path, sheet)
        paths.append(path)
    return paths


LOUD = (-16.5, -11.0)  # integrated LUFS that streams leave alone (YouTube/Spotify ~-14)
PEAK_DBTP = -1.0  # true peak ceiling: above it AAC encoding and phone speakers clip


def loudness_of(report: str) -> dict:
    """Integrated loudness, range and true peak from ffmpeg's ebur128 summary (pure)."""

    def last(label: str) -> float | None:
        found = re.findall(rf"{label}:\s+(-?[\d.]+|-inf)", report)
        return None if not found or found[-1] == "-inf" else float(found[-1])

    return {"lufs": last("I"), "lra": last("LRA"), "true_peak_db": last("Peak")}


def loudness(video: str) -> dict:
    """The export's mix measured (EBU R128 via ffmpeg, ~0.2 s): nothing judged the sound before
    (a cold stickman mix left at -9.7 LUFS with 0 dB peaks, 2026-12-14)."""
    done = subprocess.run(
        ["ffmpeg", "-hide_banner", "-nostats", "-i", video, "-vn", "-af", "ebur128=peak=true",
         "-f", "null", "-"],
        capture_output=True, text=True, check=False,
    )  # fmt: skip
    if "Integrated loudness" not in done.stderr:
        return {"lufs": None, "lra": None, "true_peak_db": None, "note": "no audio stream"}
    return loudness_of(done.stderr)


def loudness_fix(loud: dict, target: float = -14.0) -> str:
    """What to change when the mix misses LOUD: one gain for every track, in dB and as the
    number k.audio's `gain` multiplies by. A podcast export came out at -18.6 LUFS and the agent
    reached for ffmpeg after the export instead (2026-12-15): the fix belongs in the edit."""
    if loud["lufs"] is None or LOUD[0] <= loud["lufs"] <= LOUD[1]:
        return ""
    db = target - loud["lufs"]
    return (f"multiply every k.audio gain by {10 ** (db / 20):.2f} ({db:+.1f} dB), export again: "
            "the mix's limiter (-1.5 dBFS) holds the peaks")  # fmt: skip


def judge_loudness(loud: dict) -> list[str]:
    if loud["lufs"] is None:
        return ["no_sound"]
    bad = []
    if loud["lufs"] > LOUD[1]:
        bad.append("mix_too_loud")
    if loud["lufs"] < LOUD[0]:
        bad.append("mix_too_quiet")
    if loud["true_peak_db"] is not None and loud["true_peak_db"] > PEAK_DBTP:
        bad.append("true_peak_over_-1dB")
    return bad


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
    ap.add_argument("--intent", help="EDIT_PLAN.md (its per-second table) or intent.json")
    ap.add_argument("--watch", help="write 4 fps sheets labelled per second to this .png")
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
    frames, fps = decode(a.video)
    sections = [float(x) for x in a.sections.split(",") if x.strip()]
    rep = energy(frames, fps, sections)
    floors = {"hype": FLOORS, "calm": CALM}.get(a.genre) or PROVISIONAL[a.genre]
    if a.genre in PROVISIONAL:
        rep["floors_note"] = f"{a.genre} floors are provisional (no reference measured yet)"
    rep["floors_failed"] = [k for k, v in floors.items() if rep[k] < v]
    rows = per_second(frames, fps)
    intent = read_intent(a.intent) if a.intent else None
    secs = judge_seconds(rows, intent)
    secs["repeats"] = repeats(thumbs(frames, fps), intent)
    rep["every_second"] = secs
    rep["floors_failed"] += [k for k, bad in (("dead_seconds", secs["dead_runs"]),
                             ("flat_stretch", secs["flat_runs"]), ("no_hook", not secs["hook"]),
                             ("unplanned_seconds", secs.get("unplanned_s")),
                             ("repeated_shots", secs["repeats"])) if bad]  # fmt: skip
    if a.watch:
        rep["watch"] = watch_sheet(a.video, a.watch, rows, intent)
    rep["loudness"] = loudness(a.video)
    rep["floors_failed"] += judge_loudness(rep["loudness"])
    if fix := loudness_fix(rep["loudness"]):
        rep["loudness"]["fix"] = fix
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
    print(f"{'activity per second':22} {' '.join(str(r['activity']) for r in rows)}")


if __name__ == "__main__":
    main()
