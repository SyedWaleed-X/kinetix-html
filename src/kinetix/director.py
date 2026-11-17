"""Director: analysis in, a first-draft edit out. Pure planning + one HTML writer.

The draft is a starting point an agent refines by looking, not a template: the cut list is
plain data at the top of the generated edit.html, the engine below it is ordinary SDK code.

Pacing follows the craft rules in SKILL.md, as numbers:
  - cuts land on beats; every drop is a cut (the hit lands on new footage)
  - a calm build before the first drop, fast runs after drops, a breath (~2 bars) of longer
    shots before each later drop: contrast first, effects second
  - shot lengths come from varied cycles, never more than three equal lengths in a row
  - calm sections get calm footage and runs get motion (motion curve, prefix sums: O(1)
    per candidate window); a cut on a drop starts on a real visual impact when one exists
  - no shot repeats a source range already used; the same clip twice in a row is avoided
"""

from __future__ import annotations

import bisect
import html
import itertools
import json
import math
from dataclasses import dataclass
from fractions import Fraction

import numpy as np

EDIT_FPS = 60
BEATS_PER_BAR = 4
# Shot lengths in beats per section, cycled. Varied on purpose (SKILL: BAN equal lengths).
CYCLES: dict[str, tuple[int, ...]] = {
    "build": (8, 4, 8, 6),
    "run": (4, 2, 2, 4, 1, 1, 2, 3),
    "breath": (6, 8),
}
# How much motion a section wants, on each clip's own 0..1 scale (95th percentile = 1).
WANTED_MOTION = {"build": 0.3, "breath": 0.2, "run": 0.8, "drop": 1.0}
MIN_SHOT_S = 0.25
FALLBACK_PERIOD_S = 0.5  # 120 BPM when the music has no usable beat grid


@dataclass(frozen=True, slots=True)
class Footage:
    name: str  # path relative to the ingested folder
    fps: Fraction
    frames: int
    shots: tuple[tuple[int, int], ...]  # [start, end) frames
    impacts: tuple[int, ...]
    motion: tuple[float, ...]  # per frame, 0..1


@dataclass(frozen=True, slots=True)
class Music:
    name: str  # path relative to the ingested folder: the edit's audio bed
    duration_s: float
    beats_s: tuple[float, ...]
    drops_s: tuple[float, ...]


@dataclass(frozen=True, slots=True)
class Cut:
    at_s: float  # edit time the shot starts
    length_s: float
    clip: str
    src_s: float  # source time shown at at_s
    section: str  # build | run | breath
    on_drop: bool


@dataclass(frozen=True, slots=True)
class Plan:
    duration_s: float
    cuts: tuple[Cut, ...]
    drops_s: tuple[float, ...]
    big_drop_s: float  # colour floods in and the title lands here (0 = no contrast plan)


def _grid(music: Music, length: float) -> list[float]:
    beats = sorted(b for b in music.beats_s if 0 <= b < length)
    if len(beats) < 4:
        return [i * FALLBACK_PERIOD_S for i in range(math.ceil(length / FALLBACK_PERIOD_S))]
    period = float(np.median(np.diff(beats)))
    # Extend the grid back to 0 and forward to the end, so every section has beats to cut on.
    before = [beats[0] - period * i for i in range(1, int(beats[0] / period) + 1)][::-1]
    after = [beats[-1] + period * i for i in range(1, int((length - beats[-1]) / period) + 1)]
    return [b for b in (*before, *beats, *after) if 0 <= b < length]


def _section(t: float, drops: list[float], bar_s: float) -> str:
    """build before the first drop; run after a drop; a breath just before the next drop,
    two bars at most and never more than a third of the gap: close drops (a 10 s piece with
    four) keep their runs instead of breathing through them."""
    if not drops or t < drops[0] - 1e-6:
        return "build"
    previous = max(d for d in drops if d <= t + 1e-6)
    following = [d for d in drops if d > t + 1e-6]
    if following:
        breath = min(2 * bar_s, (following[0] - previous) / 3)
        if following[0] - t <= breath:
            return "breath"
    return "run"


def cut_times(music: Music, length: float) -> list[tuple[float, str]]:
    """(start, section) for every shot: cuts on beats, every drop a cut, varied lengths."""
    grid = _grid(music, length)
    period = float(np.median(np.diff(grid))) if len(grid) > 1 else FALLBACK_PERIOD_S
    drops = [d for d in music.drops_s if MIN_SHOT_S < d < length - MIN_SHOT_S]
    bar_s = BEATS_PER_BAR * period
    cycles = {name: itertools.cycle(cycle) for name, cycle in CYCLES.items()}
    starts: list[tuple[float, str]] = []
    t = 0.0
    while t < length - MIN_SHOT_S:
        section = _section(t, drops, bar_s)
        starts.append((t, section))
        index = bisect.bisect_left(grid, t + 1e-6)
        step = next(cycles[section])
        nxt = grid[index + step - 1] if index + step - 1 < len(grid) else length
        upcoming = [d for d in drops if t + 1e-6 < d < nxt]
        if upcoming:
            nxt = upcoming[0]  # the hit lands on new footage
        if nxt - t < MIN_SHOT_S:
            nxt = min(length, t + period)
        t = nxt
    # A last sliver is folded into the shot before it: the edit ends on a hold, not a flash.
    if len(starts) > 1 and length - starts[-1][0] < 2 * MIN_SHOT_S:
        starts.pop()
    return starts


def _normalised_motion(footage: Footage) -> np.ndarray:
    motion = np.asarray(footage.motion, dtype=np.float64)
    if motion.size == 0:
        return motion
    scale = float(np.percentile(motion, 95)) or 1.0
    return np.clip(motion / scale, 0.0, 1.0)


def _pick(
    footage: list[Footage],
    curves: dict[str, np.ndarray],
    sums: dict[str, np.ndarray],
    used: dict[str, list[tuple[int, int]]],
    length_s: float,
    want: float,
    on_drop: bool,
    previous: str,
) -> tuple[str, float]:
    """Best (clip, source seconds) for a shot of ``length_s``. Scores every window inside
    a single shot of every clip: motion close to what the section wants, an impact on the
    cut for drops, minus overlap with ranges already used and repeating the last clip."""
    best: tuple[float, str, int] = (-math.inf, footage[0].name, 0)
    for clip in footage:
        frames = curves[clip.name].size
        window = max(1, math.ceil(length_s * clip.fps))
        prefix = sums[clip.name]
        for s0, s1 in clip.shots or ((0, frames),):
            last = max(s0, min(s1, frames) - window)
            starts = set(range(s0, last + 1, max(1, window // 4)))
            if on_drop:
                starts |= {i - 2 for i in clip.impacts if s0 <= i - 2 <= last}
            for start in starts:
                end = min(start + window, frames)
                mean = (prefix[end] - prefix[start]) / max(end - start, 1)
                score = -abs(mean - want)
                if on_drop and any(start <= i <= start + 3 for i in clip.impacts):
                    score += 0.5
                overlap = sum(max(0, min(end, b) - max(start, a)) for a, b in used[clip.name])
                score -= overlap / window
                if clip.name == previous and len(footage) > 1:
                    score -= 0.3
                score -= 0.03 * len(used[clip.name])  # spread the footage around
                if end - start < window:
                    score -= 0.5  # too short: the last frame would hold
                if score > best[0]:
                    best = (score, clip.name, start)
    _, name, start = best
    clip = next(c for c in footage if c.name == name)
    used[name].append((start, start + max(1, math.ceil(length_s * clip.fps))))
    return name, start / float(clip.fps)


def plan(footage: list[Footage], music: Music, seconds: float = 0.0) -> Plan:
    """The draft: cut times from the music, footage for each from the analysis."""
    length = min(music.duration_s, seconds) if seconds > 0 else music.duration_s
    starts = cut_times(music, length)
    drops = [d for d in music.drops_s if d < length]
    curves = {c.name: _normalised_motion(c) for c in footage}
    sums = {name: np.concatenate(([0.0], np.cumsum(curve))) for name, curve in curves.items()}
    used: dict[str, list[tuple[int, int]]] = {c.name: [] for c in footage}
    cuts: list[Cut] = []
    previous = ""
    for i, (at, section) in enumerate(starts):
        end = starts[i + 1][0] if i + 1 < len(starts) else length
        on_drop = any(abs(at - d) < 1e-6 for d in drops)
        want = WANTED_MOTION["drop" if on_drop else section]
        clip, src = _pick(footage, curves, sums, used, end - at, want, on_drop, previous)
        cuts.append(Cut(round(at, 4), round(end - at, 4), clip, round(src, 4), section, on_drop))
        previous = clip
    big = drops[1] if len(drops) > 1 else (drops[0] if drops else 0.0)
    return Plan(round(length, 4), tuple(cuts), tuple(round(d, 4) for d in drops), round(big, 4))


def render_html(
    plan: Plan, clips: dict[str, tuple[str, Fraction]], music_src: str, title: str
) -> str:
    """The draft edit.html. ``clips``: name -> (src relative to the edit, fps)."""
    data = {
        "frames": math.ceil(plan.duration_s * EDIT_FPS),
        "cuts": [
            {
                "at": c.at_s,
                "len": c.length_s,
                "clip": c.clip,
                "src": c.src_s,
                "section": c.section,
                "drop": c.on_drop,
            }
            for c in plan.cuts
        ],
        "drops": list(plan.drops_s),
        "big": plan.big_drop_s,
        "clips": {
            name: [src, fps.numerator, fps.denominator] for name, (src, fps) in clips.items()
        },
        "music": music_src,
    }
    letters = "".join(
        f"<span>{html.escape(ch)}</span>" if ch != " " else '<span class="gap"></span>'
        for ch in title.upper()
    )
    return TEMPLATE.replace("__DATA__", json.dumps(data, indent=1)).replace("__LETTERS__", letters)


TEMPLATE = """<!doctype html>
<html lang="en">
<meta charset="utf-8">
<title>draft</title>
<!--
  First draft from `kinetix draft`: cuts on the music's beats, every drop a cut, a calm
  build, fast runs, a breath before later drops; monochrome until the big drop, where
  colour floods in and the title lands. Everything below is yours to change: the cut list
  is data (edit seconds, clip, source seconds), the engine is plain Kinetix SDK code.
  Look at it: kinetix export <this folder>, then inspect-frames out.mp4 around the drops.
-->
<style>
  #title { width: 1700px; font: 900 132px/1 "Archivo", sans-serif; font-stretch: 112%;
    letter-spacing: -0.01em; color: #f4f0e8; white-space: nowrap; }
  #title span { display: inline-block; }
  #title .gap { width: 0.3em; }
</style>
<div id="title">__LETTERS__</div>
<script src="/kinetix.js"></script>
<script src="/lib/gsap.min.js"></script>
<script>
  const DRAFT = __DATA__;

  const K = Kinetix;
  const FPS = 60;
  const k = K.edit({ size: [1920, 1080], fps: FPS, frames: DRAFT.frames });
  const at = (seconds) => Math.round(seconds * FPS);
  const clips = Object.fromEntries(
    Object.entries(DRAFT.clips).map(([name, [src]]) => [name, k.video(src)]));
  const clipFps = (name) => DRAFT.clips[name][1] / DRAFT.clips[name][2];
  k.audio(DRAFT.music);
  const DROPS = DRAFT.drops.map(at);
  const BIG = at(DRAFT.big);

  const footage = k.shader(`
    uniform float sat;    // 0 = monochrome
    uniform float whip;   // signed horizontal smear just after a cut in a run
    uniform float punch;  // zoom punch on drops
    vec4 pixel(vec2 uv) {
      vec4 c = abs(whip) > 0.01 ? kx_dirblur(uv, vec2(whip * 0.14, 0.0)) : tex(uv);
      if (punch > 0.01) c = mix(c, kx_zoomblur(uv, vec2(0.5, 0.45), punch * 0.15), punch);
      return vec4(kx_grade(c.rgb, vec3(0.0), vec3(1.0), vec3(1.0), sat), 1.0);
    }`);
  // The contrast plan: no colour until the big drop, then a fast flood that settles.
  const saturation = (f) => (BIG > 0
    ? K.key(f, [[0, 0], [BIG, 0], [BIG + 8, 1.3, 'outExpo'], [BIG + 70, 1.05, 'inOutCubic']]) : 1);

  DRAFT.cuts.forEach((cut, i) => {
    k.scene(`${i} ${cut.section} ${cut.clip}`, at(cut.at), at(cut.at + cut.len), (s) => {
      const f = s.globalFrame;
      const [dx, dy] = K.shake(f, 12 * K.pulse(f, DROPS, 14, 2), 3);
      const scale = cut.drop ? K.key(s.frame, [[0, 1.14], [10, 1.03, 'outExpo']])
        : cut.section === 'run' ? 1.03 + 0.05 * s.progress : 1.0 + 0.04 * s.progress;
      s.draw(clips[cut.clip], {
        start: Math.round(cut.src * clipFps(cut.clip)), x: 960 + dx, y: 540 + dy, scale,
        shader: footage,
        uniforms: {
          sat: saturation(f),
          whip: cut.section === 'run' && i ? (i % 2 ? 1 : -1) * K.pulse(s.frame, [0], 6, 2) : 0,
          punch: K.pulse(f, DROPS, 20),
        },
      });
    });
  });

  // Title: letters rise in from the centre two frames after the big drop's ink frames,
  // lower third, then leave upward. GSAP, frame-exact (the runtime owns its clock).
  const title = k.html('#title');
  const letters = [...document.querySelectorAll('#title span')];
  const landing = (BIG + 2) / FPS;
  gsap.timeline({ delay: landing })
    .from(letters, { y: 110, opacity: 0, filter: 'blur(12px)', duration: 0.7, ease: 'expo.out',
      stagger: { each: 0.035, from: 'center' } })
    .from('#title', { fontStretch: '75%', duration: 1.6, ease: 'power3.out' }, 0)
    .to(letters, { y: -70, opacity: 0, duration: 0.45, ease: 'power2.in',
      stagger: { each: 0.025, from: 'edges' } }, 2.4);
  const titleEnd = Math.min(DRAFT.frames, BIG + 2 + at(3.2));
  k.scene('title', BIG + 2, titleEnd, (s) => s.draw(title, { y: 860 }));

  // Finish over everything: ink frames on the big drop, one negative frame on the others,
  // warm halation, contrast, vignette, grain.
  const finish = k.shader(`
    uniform float ink;
    uniform float flash;
    vec4 pixel(vec2 uv) {
      vec3 c = tex(uv).rgb;
      c += kx_halation(uv, 0.85, 34.0, vec3(1.0, 0.5, 0.3)) * 0.45;
      c = kx_contrast(c, 0.18);
      c = kx_vignette(c, uv, 0.32, 0.7);
      c = kx_ink(c, 0.5, 0.02, ink);
      c = kx_invert(c, flash);
      return vec4(kx_grain(c, 0.04), 1.0);
    }`);
  k.scene('finish', 0, DRAFT.frames, (s) => {
    const f = s.frame;
    const inked = BIG > 0 && (f === BIG || f === BIG + 1);
    const flash = DROPS.some((d) => d !== BIG && f === d);
    s.post(finish, { ink: inked ? 1 : 0, flash: flash ? 1 : 0 });
  });
</script>
</html>
"""
