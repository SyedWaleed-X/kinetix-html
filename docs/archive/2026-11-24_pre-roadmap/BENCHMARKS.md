# BENCHMARKS

Measured on one machine (RTX 3060 12 GB, i5-13400F, 32 GB, Windows 11, Chrome 152), on
2026-11-18. Everything here is reproducible from this repo; numbers are wall time of each
tool's own CLI in a fresh process (what a person or an agent runs), Python/Node start-up
included.

## Head to head: KinetixHTML vs HyperFrames vs Remotion

**The composition** (`bench/rivals/make.py` writes it for all three from one spec): a
1920x1080 30 fps clip played frame for frame, graded `saturate(1.25) contrast(1.1)` (CSS
semantics; KinetixHTML runs the same matrix and formula in GLSL), a 120 px Archivo title
that rises in over the first second and fades over the last, and a progress bar whose width
changes on every frame (DOM that must be re-captured each frame). Output: 1920x1080, 30
fps, H.264 at 12 Mbit/s. Same clip, same font file, same local GSAP.

**Versions** (pinned in `bench/rivals/*/package.json` + lockfiles; installed with
`npm install --ignore-scripts`; telemetry off): HyperFrames 0.9.9 (render with `--gpu`,
its NVENC path, workers `auto` = 6), Remotion 4.0.540 (`npx remotion render`, defaults,
bundled chrome-headless-shell), KinetixHTML at this commit (`kinetix export`). The pins are
the newest releases at least two weeks old; HyperFrames ships several releases a day
(0.9.65 on the test day), so rerun `bench/rivals/run.py` with newer pins before quoting.

| 10 s (300 frames) | cold | warm (same render again) | full re-render | one change (fade 30 -> 45 frames) |
|---|---|---|---|---|
| **KinetixHTML** | **9.8 s** | **0.9 s** (cached: nothing changed) | **3.9 s** | **2.9 s** (1 of 10 segments) |
| HyperFrames 0.9.9 | 24.7 s | 22.0 s | 22.0 s | 27.9 s |
| Remotion 4.0.540 | 55.5 s | 44.2 s | 44.2 s | 43.9 s |

| 60 s (1800 frames) | cold | warm | full re-render | one change |
|---|---|---|---|---|
| **KinetixHTML** | **19.2 s** | **1.0 s** (cached) | **13.2-13.6 s** | **3.1 s** (2 of 60 segments) |
| HyperFrames 0.9.9 | 134.2 s | 122.4 s | 122.4 s | 123.3 s |
| Remotion 4.0.540 | 261.7 s | 244.3 s | 244.3 s | 240.6 s |

- **cold**: each tool's caches cleared first (KinetixHTML: a fresh cache folder, so the
  1080p proxy of the clip is built inside the measurement; HyperFrames: its frame-extract
  and temp folders; Remotion: its webpack cache and temp). Browser binaries already installed.
- **full re-render** is the like-for-like rendering speed: KinetixHTML with its segment
  cache cleared (proxy kept); for the rivals it equals "warm" (neither caches rendered
  frames). Like for like, KinetixHTML renders 5.6-9x faster than HyperFrames and 11-18x
  faster than Remotion here (~212 fps at 10 s, ~176 fps at 60 s including the per-frame
  DOM re-capture of the progress bar).
- **one change** is where the architecture shows: KinetixHTML re-renders only the 1 s
  segments whose draw commands changed (ADR-017/021); the others render every frame again.
- **Correctness, all runs, all tools**: every output has exactly the declared frame count,
  and a 12-bit frame counter burned into the clip reads back as the frame index on **every
  frame** (frame-exact video: 100 % for all three, cold, warm and changed). The pictures
  agree: mean absolute difference vs KinetixHTML 0.56-0.57 (HyperFrames) and 0.70-0.74
  (Remotion) levels of 255, every 30th frame. Raw numbers: `bench/rivals/results.json`.

**Rerun after A4/A5** (flow warp in `tex()`, `motionBlur`, 2026-11-18, KinetixHTML only:
the rivals are pinned and unchanged; `BENCH_TOOLS=kinetix uv run python bench/rivals/run.py
10 60` -> `bench/rivals/results.kinetix.json`): 10 s cold 9.7 s, warm 0.8 s, one change
2.8 s; 60 s cold 20.4 s, warm 1.1 s, one change 3.1 s; frame-exact on every frame. Same as
above within run-to-run noise: the new shader branches cost nothing when unused.

**Rerun on v1.0.0** (2026-11-22, KinetixHTML only, same command): 10 s cold 10.8 s, warm
1.1 s, one change 3.2 s; 60 s cold 20.1 s, warm 1.2 s, one change 3.4 s; frame-exact on
every frame. Full re-render of the 60 s composition (segment cache cleared, proxy kept, two
runs): 13.6 s and 12.8 s (160-171 fps). 3-10 % slower than the 2026-11-18 runs on cold and
one-change; within the ±20 % GPU-clock swing this machine shows, but not identical.

Honest caveats: one machine, Windows (HyperFrames reports `screenshot capture` here;
BeginFrame capture on Linux may be faster); Remotion encodes with x264 on the CPU (no
NVENC option on Windows), at its default concurrency; KinetixHTML encodes with Chrome's
hardware WebCodecs encoder. Bitrates land within 11.2-14.2 Mbit/s for all three.

## Stress (`bench/stress_spike.py`)

| Check | Result |
|---|---|
| 9:16 (1080x1920) end to end | OK: 1080x1920, 60/60 frames, 140 fps |
| 640x360 | OK: 60/60 frames, 227 fps |
| odd size (1279x721) | refused (H.264 4:2:0); the error names the fix: `use size: [1278,720] or [1280,722]` |
| offline, `/lib` and fonts missing | `new_edit`: one note, "23 pinned files unavailable (...)" + `uv run kinetix setup-vendor`; an edit using GSAP fails with "/lib/gsap.min.js is not on this machine" and the same fix |
| hard kill mid-render / mid-proxy-build, via `uv run` and via the venv launcher | 0 of 11-14 started processes (Chrome, Node driver, ffmpeg) alive 5 s later, in all four |

## D2 flagship session: one agent, MCP only (`bench/media/d2/session.jsonl`)

A 60 s 9:16 music edit of the A9 folder (wolf, bunny, dance, pan, talk + music), every step a
tool call through `bench/mcp_call.py` against one warm `kinetix mcp --http` server:
styled draft (`style=example_dance.mp4`, ramps, drops, sfx, captions on the talking clip),
the wolf walk-in moved under the big drop with the title BEHIND it (`rotoscope`, 52 frames),
a rack focus through fog on another wolf shot (`depth`, 73 frames), a whoosh and a
slam-to-slow ramp patched in, `variants` to diagnose a ring, export. Lint 100 at every review.

| Call | Seconds | Reply chars |
|---|---|---|
| draft (9:16, style) | 2.16 | 3421 |
| review (first: full export) | 34.56 | 1919 |
| inspect_frames (pick roto clicks) | 0.17 | 189 |
| rotoscope (SAM 0.94, 7.6 fps, 1.1 GB) | 18.95 | 297 |
| depth (19.9 fps, 3.1 GB) | 4.75 | 325 |
| patch (8 ops, one call) | 0.09 | 337 |
| review (2 of 60 s re-rendered) | 8.55 | 1874 |
| render_frames (12 frames) | 1.74 | 243 |
| variants x3 (2 values x 1-2 frames) | 1.08-2.43 | 188-197 |
| review (full: engine file replaced mid-session) | 33.71 | 1864 |
| export | 0.15 | 396 |
| inspect_frames (the MP4) | 0.71 | 224 |

Tool time 110.5 s over 14 calls; without the forced full re-review (a code fix landed
mid-session, so the edit's engine changed) ~85 s. Wall time (676 s) includes writing and
testing that fix, so it is not an agent's think time.

## Stress test: a 50 s anime edit, one agent, MCP only (2026-11-22)

Nine Demon Slayer S4E08 clips (47 s of 1080p23.976 footage, not in the repo) and a CC0 track
from Openverse, cut into a 50 s 1080p60 edit through `bench/mcp_call.py` against one warm
`kinetix mcp --http` server: draft (three takes), a 30-cut re-cut as one `patch`, a rotoscoped
title, a depth rack focus, flow slow motion on every clip, a custom red-ink GLSL effect, a
spoken line, procedural SFX. Lint 100 (its beat rules skipped: the mix has no steady pulse).

| Call | Seconds |
|---|---|
| ingest 9 clips, cold (reply 5.35K chars: over the 4K budget) | 13.1 |
| fetch: search / download (Openverse, cold) | 9-13 / 16-22 |
| draft, takes=3, 48 s | 21.7 |
| rotoscope 60 frames (SAM 0.62, 6.2 fps incl. model load, 1.3 GB) | 21.2 |
| depth 62 frames (16.9 fps, 3.6 GB) | 4.8 |
| flow, 9 whole clips (1,133 frames) | 41 total |
| patch: 10 ops (30 cuts, sfx, voice, title, flows, depth) | 0.006 |
| review, first (full export) / after a 6-op patch | 16.8 / 3.9 |
| full re-render, 3,000 frames | 13.4 (240 fps) |
| one value changed, re-export | 1.21 (1 of 50 segments) |

Found on the way: real-time shots (speed exactly 1) after a draft's first shot all showed
their clip's last frame (fixed in `draft.html`, test added); `patch` does not extend /flows
when a cut is re-timed; `analyze` refuses an audio-only file. Warm one-change re-export on
the wolf example (`bench/bench_reedit.py examples/wolf 1`): 0.92-1.36 s (1-2 segments),
not the 0.83 s recorded before.

## MONSTERS: a 47 s bespoke edit, one agent, MCP only (2026-11-23)

The v1.0 anime edit was a draft refined by patches, and it looked like one. MONSTERS
(`examples/monsters`) is the other end: 15 clips (6 Attack on Titan S1E1 + the 9 Demon Slayer
clips, 129 s of 1080p23.976), a CC0 168 BPM drum and bass track, and an engine written for
this edit (~330 lines of HTML/CSS/JS/GLSL) driven by a plan (69 cuts in beats, 17 type
moments, 60 synthesised sounds). Every pass and look went through `bench/mcp_call.py`.

| Call | Seconds | Note |
|---|---|---|
| ingest 6 AoT clips, cold | 13.7 | reply 3.76K chars |
| fetch: music search (Openverse / Commons) | 0.5-14 per query | Openverse audio is mostly short samples: 8 queries to find 5 full tracks |
| fetch: download 5 candidate tracks | 1.9-38.9 | |
| flow, 6 AoT clips (1,977 frames) | 46.9 total | 2.8-16.5 per clip |
| rotoscope Colossal Titan, 118 frames: first try / redo | 55.3 / 19.0 | first: SAM 0.89 but the white skull was lost; redo with skull clicks: 8.4 fps warm |
| depth, 60 frames | 4.5 | 17 fps |
| review: first (full) / after fixes / after a move of the media | 38.6 / 14-24 / 5.2 | score 74 -> 94 -> 92 -> 100 |
| export, full re-render of 2,848 frames | 21.8 | 142 fps; ms/frame: wait 4.3, video 1.3, dom 1.05 |
| patch one word's tilt + export | 0.1 + 2.3 | 2 of 48 segments (was 11 of 48, 6.2 s, before hidden type left the DOM) |

What the lint caught and how each was fixed: type over a face (PRAY over a titan's face;
"Silence." over Muzan's chin) -> moved; type at 1.1-2.9:1 (white over a flooded sunlit city,
red over near-black) -> a Gaussian falloff under each type box (the subject redrawn over the
type keeps full brightness, so it pops) and a brighter red. Not caught: the beat rules were
skipped ("0.34 of onsets on the beat grid"): the ears call the 168 BPM track 112 BPM (a 3:2
octave error); cuts are on the grid by construction (make_plan.py), not by lint.
Loudness: -13.9 LUFS integrated, the limiter's -0.1 dBFS ceiling on the biggest hits.

## KinetixHTML's own budgets

The regression guards (re-export, review loop, ingest, 20-minute export, proxies, suite)
live in `AGENTS.md` with their current values; the design decisions behind each number
are in `DECISIONS.md` (ADR-042 review loop, ADR-044 proxies, ADR-045 GPU whisper).

## Reproduce

```
uv run python bench/rivals/make.py 10            # writes the three compositions
cd bench/rivals/remotion && npm ci --ignore-scripts && npx remotion browser ensure
cd bench/rivals/hyperframes && npm ci --ignore-scripts
uv run python bench/rivals/run.py 10 60          # ~25 min; writes results.json
uv run python bench/stress_spike.py
```
The test clip is made from the 20-minute bench source with a burned-in frame counter; the
ffmpeg line is in `bench/rivals/README.md`.
