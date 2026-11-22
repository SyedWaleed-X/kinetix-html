"""MONSTERS: writes plan.json next to this file (cuts, type, sound) on a 168 BPM grid.

Times are in beats k (one beat = 60/168 s; edit 0 = 34.15 s into the track, 8 bars before
its first drop). The engine (edit.html) turns beats into frames. Checks the craft rules
the lint enforces (no 4 equal shot lengths in a row) and that every shot stays inside its
clip, so a bad plan fails here, not in a render.
"""

import json
from itertools import pairwise
from pathlib import Path
from typing import Any

# A speed: one number, or [[shot frame, speed, ease], ...] stops (the engine's k.ramp).
Speed = float | list[list[Any]]

BPM = 168
BEAT = 60 / BPM
FPS = 60
CLIPS = {  # seconds of usable picture (black tails cut off)
    "aot15": 5.5,
    "aot27": 3.3,
    "aot4": 3.5,
    "aot5": 10.0,
    "aot53": 23.6,
    "aot54": 36.3,
    "ds100": 6.5,
    "ds120": 5.8,
    "ds31": 6.7,
    "ds32": 3.0,
    "ds33": 2.58,
    "ds37": 1.25,
    "ds65": 5.3,
    "ds86": 9.8,
    "ds98": 6.0,
}


def hang(slow: float, hold: int, out: int, fast: float) -> list:
    """Snap to slow motion on the hit, hold, then accelerate out (frames in the shot)."""
    return [[0, slow, "linear"], [hold, slow, "linear"], [out, fast, "inCubic"]]


# (beat, clip, src s, speed, transition in, extras)
C = [
    # INTRO: cold, letterboxed, slow. The music builds; it dips at beat 22 (the breath).
    (0, "aot5", 0.0, 0.5, "cut", {"push": 0.07}),
    (8, "aot53", 0.3, 0.6, "luma", {}),
    (14, "aot53", 4.9, 0.6, "cut", {}),
    (20, "ds31", 1.2, 0.6, "cut", {}),
    (24, "aot54", 17.6, 0.5, "luma", {}),
    (27, "ds33", 0.0, 1.0, "cut", {}),  # Muzan: "黙れ" (Silence.)
    (30.5, "aot4", 0.0, 1.0, "cut", {"push": 0.12}),
    # ACT 1, titans: the drop. TITAN behind the Colossal Titan.
    (
        32,
        "aot5",
        1.6,
        hang(0.3, 40, 128, 1.1),
        "zoom",
        {"hit": 1.0, "kiai": [0.5, 0.35], "matte": ["mattes/aot5.matte.mp4", 0]},
    ),
    (38, "aot54", 0.0, hang(0.45, 20, 43, 1.2), "flash", {"hit": 0.7}),
    (40, "aot54", 2.5, 1.0, "whip:270", {}),
    (41.5, "aot53", 14.7, 1.0, "cut", {}),
    (42, "aot53", 9.0, 1.2, "cut", {}),
    (43, "aot54", 5.4, 1.3, "whip:0", {}),
    (44, "aot53", 16.6, 1.0, "cut", {}),
    (46, "aot54", 14.6, 1.0, "slash", {}),
    (48, "aot54", 21.9, hang(0.35, 25, 64, 1.2), "glitch", {"hit": 0.75}),
    (51, "aot54", 26.2, 1.0, "cut", {}),
    (52.5, "aot53", 19.3, 1.0, "cut", {}),
    (53.5, "aot15", 0.2, 0.7, "cut", {"depth": ["depth/aot15.depth.mp4", 0]}),
    (56, "aot5", 5.3, 1.4, "zoom", {}),
    (58, "aot54", 0.6, 0.6, "flash", {"hit": 0.6}),
    (59.5, "aot53", 9.6, 1.3, "cut", {}),
    (60.5, "aot4", 1.2, 1.0, "cut", {}),
    (61.5, "aot54", 3.3, 1.5, "cut", {}),
    (62.5, "aot53", 14.9, 1.0, "cut", {}),
    # ACT 2, demons: DEMON behind Muzan, red ink.
    (
        64,
        "ds86",
        5.84,
        hang(0.3, 40, 86, 1.3),
        "glitch",
        {"hit": 1.0, "kiai": [0.72, 0.3], "matte": ["mattes/ds86.matte.mp4", 140]},
    ),
    (68, "ds100", 0.0, hang(0.35, 15, 43, 1.3), "zoom", {"hit": 0.6}),
    (70, "ds98", 0.0, 1.0, "whip:200", {}),
    (71.5, "ds32", 0.4, 1.0, "cut", {}),
    (72, "ds120", 4.4, hang(0.3, 20, 64, 1.1), "flash", {"hit": 0.8, "kiai": [0.5, 0.55]}),
    (75, "ds37", 0.0, 1.0, "cut", {}),
    (76, "ds100", 4.3, 1.0, "luma", {}),
    (78, "ds86", 7.3, hang(0.45, 20, 53, 1.1), "cut", {"hit": 0.7}),
    (80.5, "ds65", 1.0, 1.0, "whip:0", {}),
    (82, "ds120", 1.3, 1.0, "cut", {}),
    (83.5, "ds120", 3.6, 1.0, "cut", {}),
    (84, "ds98", 3.2, 1.0, "cut", {}),
    (85, "ds100", 1.6, 0.8, "cut", {}),
    (86, "ds86", 3.0, hang(0.3, 15, 64, 1.0), "cut", {"hit": 0.85}),
    (89, "ds100", 5.2, 1.0, "slash", {}),
    (90.5, "ds31", 3.8, 1.0, "cut", {}),
    (92, "ds65", 0.1, 1.0, "cut", {}),
    # eye to eye: titan world / demon world, a strobe of matched close-ups
    (93, "aot4", 0.5, 1.0, "cut", {}),
    (93.5, "ds37", 0.4, 1.0, "cut", {}),
    (94, "aot4", 1.6, 1.0, "cut", {}),
    (94.5, "ds32", 1.6, 1.0, "cut", {}),
    (95.5, "aot53", 9.9, 1.0, "cut", {}),
    # ACT 3, both: the climax, then MONSTERS behind the Colossal, then on black.
    (96, "aot53", 11.6, hang(0.3, 30, 64, 1.2), "flash", {"hit": 1.0, "kiai": [0.6, 0.5]}),
    (99, "ds86", 8.7, 0.8, "whip:180", {"hit": 0.6}),
    (101, "aot53", 15.2, 1.0, "cut", {}),
    (102, "ds100", 5.5, 1.0, "cut", {}),
    (103.5, "aot54", 3.8, 1.4, "whip:270", {}),
    (105, "ds98", 4.8, 1.0, "cut", {}),
    (106, "aot53", 17.4, 1.0, "cut", {}),
    (106.5, "ds120", 5.0, 1.0, "cut", {}),
    (107, "aot54", 15.3, 1.0, "cut", {}),
    (108, "ds65", 2.9, 0.8, "zoom", {"hit": 0.7}),
    (112, "aot53", 0.0, 0.8, "luma", {}),
    (115, "ds86", 3.6, 1.0, "cut", {}),
    (116, "aot54", 0.3, 0.6, "flash", {"hit": 0.7}),
    (118, "ds33", 1.2, 1.0, "cut", {}),
    (119, "aot4", 2.2, 1.0, "cut", {}),
    (119.5, "ds37", 0.7, 1.0, "cut", {}),
    (120, "aot54", 4.4, 1.5, "whip:90", {}),
    (121.5, "ds100", 2.4, 1.0, "cut", {}),
    (122, "aot53", 9.3, 1.4, "cut", {}),
    (123, "ds31", 2.4, 1.0, "cut", {}),
    (124, "aot5", 2.8, 0.35, "zoom", {"matte": ["mattes/aot5.matte.mp4", 0]}),
    (128, None, 0.0, 1.0, "cut", {"hit": 1.0}),  # black: the last slam
]
END_BEAT = 128 + 1.75 / BEAT  # 1.75 s of the final title after the last hit


def ease(name: str, x: float) -> float:
    return x**3 if name == "inCubic" else x


def source_seconds(speed: Speed, frames: int) -> float:
    """Seconds of source a shot plays (the k.ramp integral, numerically)."""
    if not isinstance(speed, list):
        return speed * frames / FPS
    total = 0.0
    for f in range(frames):
        v = speed[-1][1]
        for (f0, v0, _), (f1, v1, e) in pairwise(speed):
            if f0 <= f < f1:
                v = v0 + (v1 - v0) * ease(e, (f - f0) / (f1 - f0))
                break
        total += v / FPS
    return total


def frame(beat: float) -> int:
    return round(beat * BEAT * FPS)


cuts, problems = [], []
for n, (beat, clip, src, speed, into, extra) in enumerate(C):
    end = C[n + 1][0] if n + 1 < len(C) else END_BEAT
    length = frame(end) - frame(beat)
    if clip:
        used = source_seconds(speed, length)
        if src + used > CLIPS[clip] + 0.05:
            problems.append(f"#{n} {clip} plays to {src + used:.2f} s of {CLIPS[clip]}")
    cuts.append(
        {
            "beat": beat,
            "at": frame(beat),
            "clip": clip and f"{clip}.mp4",
            "src": src,
            "speed": speed if isinstance(speed, list) else [[0, speed, "linear"]],
            "in": into,
            **extra,
        }
    )
lengths = [C[n + 1][0] - C[n][0] for n in range(len(C) - 1)]
for n in range(len(lengths) - 3):
    if len(set(lengths[n : n + 4])) == 1:
        problems.append(f"4 equal shots from #{n}: {lengths[n]} beats")

# Type: one entry per moment (beats); the engine owns each style's motion.
TYPE: list[dict[str, Any]] = [
    {"style": "mono", "text": "SHIGANSHINA  ·  YEAR 845", "from": 1, "to": 7},
    {
        "style": "whisper",
        "text": "they don't think.",
        "from": 9,
        "to": 13.5,
        "side": "left",
        "ink": True,
    },
    {
        "style": "whisper",
        "text": "they don't feel.",
        "from": 15,
        "to": 19.5,
        "side": "right",
        "ink": True,
    },
    {"style": "whisper", "text": "they only *hunger.*", "from": 20.5, "to": 23.6, "side": "left"},
    {"style": "voice", "text": "Silence.", "from": 27.6, "to": 30.4},
    {"style": "slam", "text": "TITAN", "from": 32, "to": 38, "behind": True},
    {"style": "flash", "text": "RUN", "from": 44, "to": 46, "tilt": -4},
    {"style": "flash", "text": "HIDE", "from": 46, "to": 48, "tilt": 3, "outline": True},
    {"style": "flash", "text": "PRAY", "from": 48, "to": 51, "tilt": -2, "pos": [90, 560]},
    {"style": "decode", "text": "DEMON", "from": 64, "to": 68, "behind": True},
    {"style": "stack", "text": "KILL THEM ALL", "from": 84, "to": 89},
    {"style": "tag", "text": "01 — TITAN", "from": 93, "to": 93.5},
    {"style": "tag", "text": "02 — DEMON", "from": 93.5, "to": 94},
    {"style": "tag", "text": "01 — TITAN", "from": 94, "to": 94.5},
    {"style": "tag", "text": "02 — DEMON", "from": 94.5, "to": 95.5},
    {"style": "build", "text": "MONSTERS", "from": 124, "to": 128, "behind": True},
    {"style": "final", "text": "MONSTERS", "from": 128, "to": END_BEAT},
]

# Sound design (edit seconds): every hit, every move, every word has a sound.
S = []


def at(beat: float) -> float:
    return round(beat * BEAT, 4)


S += [{"src": "sfx:riser?seconds=2.86&seed=4", "at": at(32) - 2.86, "gain": 0.5}]
for b, big in ((32, 1.0), (64, 0.9), (96, 1.0), (128, 1.0)):
    S += [
        {"src": "sfx:reverse?seconds=0.8&seed=2", "at": at(b) - 0.8, "gain": 0.45 * big},
        {
            "src": f"sfx:braam?seconds={3.0 if b == 128 else 2.4}&seed={b}",
            "at": at(b),
            "gain": 0.7 * big,
        },
        {"src": "sfx:sub?seconds=2.2&seed=1", "at": at(b), "gain": 0.8 * big},
        {"src": f"sfx:impact?seconds=1.4&seed={b}", "at": at(b), "gain": 0.7 * big},
    ]
for c in cuts:
    b, into, hit = c["beat"], c["in"], c.get("hit", 0)
    if hit and b not in (32, 64, 96, 128):
        S.append(
            {
                "src": f"sfx:impact?seconds=0.9&seed={int(b)}",
                "at": at(b),
                "gain": round(0.25 + 0.4 * hit, 2),
            }
        )
    if into.startswith("whip") or into in ("zoom", "slash"):
        S.append({"src": f"sfx:whoosh?seconds=0.5&seed={int(b)}", "at": at(b) - 0.25, "gain": 0.4})
    if into == "glitch":
        S.append({"src": f"sfx:glitch?seconds=0.25&seed={int(b)}", "at": at(b) - 0.06, "gain": 0.3})
for t in TYPE:
    if t["style"] in ("flash", "stack"):
        for i, _ in enumerate(t["text"].split()):
            S.append(
                {
                    "src": f"sfx:glitch?seconds=0.12&seed={i + int(t['from'])}",
                    "at": at(t["from"] + i),
                    "gain": 0.22,
                }
            )
    if t["style"] in ("slam", "decode", "final"):
        S.append(
            {
                "src": f"sfx:shing?seconds=1.6&seed={int(t['from'])}",
                "at": at(t["from"]),
                "gain": 0.35,
            }
        )
    if t["style"] == "build":
        for i in range(len(t["text"])):
            S.append(
                {
                    "src": f"sfx:impact?seconds=0.3&seed={40 + i}",
                    "at": at(t["from"] + i / 2),
                    "gain": 0.12 + 0.03 * i,
                }
            )
S.sort(key=lambda e: e["at"])

plan = {
    "bpm": BPM,
    "offset": 34.15,
    "frames": frame(END_BEAT),
    "cuts": cuts,
    "type": TYPE,
    "sfx": S,
    "voice": {"clip": "ds33.mp4", "beat": 27, "from": 0.0, "until": 30.5},
}
Path(__file__).with_name("plan.json").write_text(
    json.dumps(plan, indent=1, ensure_ascii=False), "utf-8"
)
print(f"{len(cuts)} cuts, {len(S)} sounds, {plan['frames']} frames ({plan['frames'] / FPS:.2f} s)")
print("\n".join(problems) or "plan OK")
