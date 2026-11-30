# BENCHMARKS

Measured on one machine (RTX 3060 12 GB, i5-13400F, 32 GB, Windows 11, Chrome 152), on
2026-11-18. Everything here is reproducible from this repo; numbers are wall time of each
tool's own CLI in a fresh process (what a person or an agent runs), Python/Node start-up
included.

## KX-COLD-20 v1: a fresh agent, a cold cache, a real lyric edit (2026-11-24)
This is the scoreboard every version is judged by (ADR-095; `bench/cold_edit/`).

**Setup.**
- **The agent:** fresh, with no prior context (Claude Opus 5.5 as a subagent).
- **The brief** (frozen): a ~21 s 1080p60 edit of "Let the World Burn", song 19.53-40.70 s,
  from 7 cold files (AoT S1E1 x2, Demon Slayer S4E8 x3, Mushoku Tensei AV1 720p60, the mp3).
  Two scripted user notes followed.
- **The run:** a fresh `KINETIX_HOME` and server; GPU sampled every 0.5 s and CPU every 1 s.
- **One run is one sample.** A usage limit paused the run for 5.6 h (server restarted, cache
  kept); the outage is excluded below.

| Stage | Wall (s) | In tools (s) | What happened |
|---|---|---|---|
| docs | 44 | 0 | Read 74K chars: AGENTS 17.1K, SKILL ~30K, PLAYBOOK ~16K, WORKFLOW 6.2K, HANDOFF 4.1K |
| plan | 56 | 0 | |
| inventory | 59 | 28 | `ingest` of 7 cold files: 28 s. The reply was 4,736 chars, and the client cut 2 clips |
| lyrics | 553 | 80 | `captions(song)` took 79 s cold (budget 38 s); its words collapsed and repeated the mishearing. The agent hand-built 4 scripts: whisper on the stem, a CTC aligner, a pitch/flux envelope, a BURN onset |
| beats | 59 | 1 | Hand-built attack grid: 0.6454 s, 3.8 ms median residual. The lint's beat rules self-skipped |
| shots | 24 | 0 | The detector missed 5 Twixtor cuts; DS(120) shows 1 shot where there are ~6 |
| roto / depth / flow | 33 / 10 / 6 | 32 / 8 / 4.5 | Roto ran at 6.5 fps (budget 8). Depth returned no values, so the focus was guessed |
| build | 79 | 7 | edit.html (10.1K) and make_plan.py (4.2K) by hand: `draft` has no lyric layer |
| review (3 rounds) | 265 | 62 | Lint went 82 -> 100 |
| export | 3 | 1 | **Broken timestamps** (below) |
| re-edit 1: BURN on the syllable, swap the weakest shot | ~240 | | 5 calls |
| re-edit 2: the user's lyric correction | ~240 | 11 | 6 calls; only the hand-built CTC re-ran |
| **Total active** | **1,664 (27.7 min)** | **223 (13 %)** | The gaps between calls were 1,243 s (75 %): the agent thinking and writing |

| Agent cost | |
|---|---|
| Assistant messages / tool calls / MCP calls | 85 / 91 / 29 (5 errors) |
| Output tokens / input tokens (of which cache reads) | 149K / 16.0M (15.5M) |
| Images looked at | 12 |
| Code written by hand | 7 scripts, 16.5K chars (make_plan 4.2K, beats 3.5K, ctc_align 3.1K, vocal_words 2.7K, tool_docs 1.1K, envelope 1.0K, burn_onset 0.9K), plus edit.html 10.1K |
| MCP reply chars / client start-up | 28.7K / ~32 s (1.1 s per call) |
| GPU busy (util > 10 %) / VRAM peak / CPU | 29 % of the run / 6.9 GB (lyrics) / 8 % average |

Quality was scored by `score.py` against the user-corrected truth from SHOWCASE45:

| Quality | KX-COLD-20 v1 | SHOWCASE45 (approved) |
|---|---|---|
| Word onsets, median / p90 / max (frames at 60 fps) | 2.31 / 9.38 / 31.6 (bias -1.9: early) | 0.12 / 0.24 / 0.30 |
| Words missing / extra | 1 / 1 | 0 extra (7 left out by choice) |
| Cuts vs the measured grid, median / p90 / max (ms) | 10 / 158 / 244 | 4.7 / 7.1 / 8.0 |
| Drops hit | 1 / 2 | 2 / 2 |
| Lint | 100, on a broken file | 88-100 |
| Plays at its true length | **no**: 1,270 frames timed into 0.83 s | yes |

**The export bug.**
- The engine's own outputs for this edit (v1 and v2) carry 1,270 packets with pts from 0 to
  0.8346 s. Frames 0-50 step 1/60 s; after that, each steps 1 µs.
- The packet-count check passed, and `review` scored the file 100.
- It reproduces offline from the stream alone: `ffmpeg -f h264 -framerate 60/1 -i stream.h264
  -c copy`. Adding `-bsf:v setts=ts=N/(60*TB)` fixes it: 21.15 s, all 1,270 frames decode.
- SHOWCASE45 and ae_showcase came out of the same ffmpeg 8.1 correct.
- **The trigger was Chrome itself.** It auto-updated to 158.0.8127.37 at 06:46 that morning,
  19 minutes before the run, so this run used Chrome 158. The sections below were measured on
  Chrome 152. Since the update the gate is red: 303 pass, and 5 export-exactness tests fail.
- The fix is PLAN V11-00.

**What it says.**
- The engine's stages were fast: only 13 % of the run was spent inside tools.
- The cost was the agent: it re-derived lyric and beat tools the engine lacks, wrote code for a
  lyric layer, and read 74K chars of docs.
- PLAN v1.1 (truth, anchors, blocks, diet) targets exactly that.

## Past showcase sessions (forensics of the Claude Code transcripts, 2026-11-24)
| Edit | Active min | Output tokens | Input tokens | MCP calls | Code written by hand |
|---|---|---|---|---|---|
| MONSTERS | 34 | 120.9K | 57.1M | 29 | edit.html 19.3K + make_plan 10.3K + 28.4K of shell patches |
| hype30 | 26 | 115.5K | 27.1M | 29 | edit.html 18.3K + make_plan 13.4K |
| ae_showcase | 59 | 261.2K | 48.9M | 44 | edit.html 40.3K + make_plan 10.7K + 82.2K of patch scripts |
| SHOWCASE45 | 78 | 317.5K | 86.8M | 45 | a copied 100K engine + ~105K of patch scripts + make_plan 59.3K + tools 80.7K; $28.69 |

- **Think time dominates.** In every MCP log, the agent's time between calls is 2-8x the tool
  time.
- **Mechanisms are re-typed.** MONSTERS → hype30 → ae_showcase each re-implemented the same
  things: plumbing, grade, finish pass, subject over type, ink frames, three different
  whips, kinetic type.
- **No multi-pass bloom exists.** Every "glow" is a single-pass loop.
- **A stalled export cost 200 minutes.** An ae_showcase export stalled and sat until the user
  typed "Try again" (V11-00 also adds a progress watchdog).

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

## Gemini hearing: lyrics shootout on the KX-COLD-20 song (2026-11-30, ADR-112)
`bench/gemini_lyrics_bench.py` (+ `--rescore`) against the KX-COLD-20 answer key (44 words,
song 19.53-40.70 s, 60 fps; local in `../kinetix-work/kx-cold-20/`). The key's onsets are
themselves CTC-aligned, and its own notes put truth noise at +-2 (high), +-4 (medium) and +-6
(low) frames. So "+-1 frame" can only be checked on the 9 high-confidence words.
Scoring: a word matches only if it is the same word within 1 s. `wer` counts a word more than
1 s off as wrong; `wer text` scores the words alone. Errors are |onset - truth| in frames at
60 fps. Bias < 0 means early. Free-tier key, gemini-api-cli 0.5.0 wire shape (Interactions
API, `store: false`).

**Models on the key (live `models.list`, 65 models).** Docs: gemini-2.5-flash and -pro shut
down 2026-12-01; omni-1.2-flash is video generation, not hearing.
- gemini-4-neon, -argon, -carbon and every Pro model: 429 "limit: 0 input tokens per minute
  on Free Tier" (Retry-After ~67 500 s).
- gemini-4-hydrogen, 3.8/3.7/3.6/3.5-flash and flash-latest: 503 "high demand"
  (Retry-After 30 s). Each failed 4 of 4 tries, 30 s apart, for both inputs.
- Only gemini-3.5-transcribe and gemini-3.5-flash-lite answered audio.

| Hearer (input) | timing | s | wer text | wer | median f | p90 f | max f | <= 1 f | bias f |
|---|---|---|---|---|---|---|---|---|---|
| Qwen3-ASR, local (stem) | Qwen3 aligner | 9.6 + 2.9 | **0.227** | 0.341 | 4.14 | 21.96 | 53.6 | 16 % | -3.5 |
| gemini-3.5-transcribe (mix) | its own | 4.5 | 0.523 | 0.568 | 8.85 | 28.27 | 46.4 | 4 % | -8.9 |
| gemini-3.5-transcribe (stem) | its own | 4.9 | 0.250 | 0.250 | 6.69 | **11.22** | **13.6** | 11 % | -6.6 |
| gemini-3.5-transcribe (stem) | Qwen3 aligner | 4.9 + 3.1 | 0.273 | 0.318 | 7.29 | 25.25 | 35.3 | 9 % | -6.5 |
| gemini-3.5-flash-lite (mix) | its own | 8.8 | 0.477 | 0.545 | 28.05 | 51.91 | 55.2 | 5 % | +28 |
| gemini-3.5-flash-lite (stem) | its own | 13.5 | **0.205** | 0.295 | 19.32 | 38.60 | 58.3 | 0 % | +19 |
| **gemini-3.5-transcribe (stem) + aligner, fused (shipped)** | both clocks, agree 0.15 s | 4.9 + 3.1 | 0.295 | 0.318 | **3.48** | **11.38** | 16.8 | 15 % | -3.4 |
| Qwen3-ASR + aligner, fused with Gemini's clock | both clocks | 9.6 + 2.9 + 4.9 | 0.227 | 0.295 | 3.54 | 13.14 | 19.4 | 18 % | -3.4 |

- **Gemini on the stem, not the mix:** WER 0.25 vs 0.52 (transcribe), 0.21 vs 0.48 (flash-lite).
- **Text is a tie** (one or two words of 44). Gemini's measurable gain is a second,
  independent clock. Qwen3-ForcedAligner is speech-only and slips whole sung segments by
  1-4 s. Fusing the two clocks halves p90 (22.0 -> 11.4 f) and the worst word (53.6 ->
  16.8 f). On the high-confidence words the median is 2.8 f (local 1.05).
- **Integrated door, measured end to end:** `kinetix captions <song> --song` reproduces the
  fused row exactly: 12.6 s cold with the stem cached (local 14.3 s), 0.1 s cached. No key
  bytes in the cache (grep).
- **Snap to vocal onsets** (librosa onset peaks, +-60 ms): raw 11 % -> 14 % within 1 f, p90
  unchanged; hybrid no better. **Bias shift** (the -7 f median): in-sample median 6.7 ->
  3.8 f, but a bias learned on the first half moves the second half only 7.0 -> 4.4 f. The
  bias is not a constant, so we do not ship one.
- **+-1 frame: not reached** by any method (best 25 % of words). The key's own noise is
  +-2-6 f. The path there is V11-02's CTC aligner on known text, with this clock as its
  slip guard.

## KinetixHTML's own budgets (regression guards; moved from AGENTS.md 2026-11-24)
Beat them, never silently lose them. AGENTS.md keeps the eight that matter most; the decisions
behind each number are in DECISIONS.md (ADR-042 review loop, ADR-044 proxies, ADR-045 GPU whisper).

| What | Budget | Now |
|---|---|---|
| One-change re-export, warm (MCP / watch) | < 1 s | 0.92-1.36 s (wolf, 1-2 segments, 2026-11-22: OVER at times; was 0.83 s) |
| Plan (hash) cost per frame | < 5 µs | 3.4 µs |
| Encode floor (fill-only 1080p, Chrome HW encoder) | ceiling, not a target | 270-310 fps |
| Render, simple 1080p edit, one tab | >= 150 fps | 177-245 fps |
| 20-min 1080p30 export, cold | < 300 s | 234 s |
| 20-min clip ingest, cold | < 90 s | 68.6 s |
| Proxies per 20-min 1080p clip (720p + 1080p) | < 2 GB | 1.86 GB |
| Look at frames of any video (`inspect_frames`) | < 1 s | 0.37 s |
| `review` after one change, 5-min edit, warm (`bench/bench_review.py`) | < 3 s | 2.30 s |
| `review` unchanged, 5-min edit | < 0.5 s | 0.27 s |
| Rotoscope / depth / flow pass at 720p | >= 8 / >= 20 / >= 15 fps | 10 / 22 / 19 fps (anime 2026-11-23: roto 8.4 warm, 6.2-6.6 incl. model load; depth 17 on 60-frame ranges: OVER) |
| Studio click -> SAM2 mask on screen (model loaded, `bench/click_roto_spike.py`) | < 150 ms | 30-82 ms |
| Synthesise one sound effect (`bench/sfx_spike.py`) | < 100 ms | 1.4-33 ms |
| Pin: track a point through its shot (Studio, ADR-088) | < 0.5 s | 0.16-0.20 s (starter draft, 1-2 s shots) |
| Tempo grid fit on top of librosa's tracker (ADR-086) | < 0.5 s | 0.02-0.2 s (10-125 s tracks) |
| Lyrics of a song, cold / cached (ADR-092, 81 s phonk) | < 60 s / < 0.5 s | 37.8 s / 0.05 s |
| Any capability response, any footage length | < 4K chars | ingest 1.5K (one clip); OVER: 5.35K for a 9-clip folder (2026-11-22) |
| Draft, warm (10 s montage / 60 s six clips; 9:16 reframed 60 s) | < 1 s | 0.15 / 0.33 s; 0.41 s |
| Draft, passes cold, ingest warm (10 s / 60 s six clips; `bench/bench_draft.py`) | < 10 s | 4.2 / 7.7 s |
| Agent session, 60 s edit: draft -> review -> 3 patches -> export, tool time (A9) | < 90 s | 64.9 s |
| First review after an MCP draft, 60 s edit, 10 s read (renders ahead, ADR-060) | < 15 s | 8.9 s |
| Tool list + instructions an agent loads (19 tools) | < 15K chars | 14.97K (descriptions + input schemas + instructions, 2026-11-22; 15.02K before takes by the same count) |
| Stock search / download, cached (`fetch`, through MCP) | < 1 s | 0.49 / ~0.8 s (cold = the provider: Openverse 0.5-9 s, Commons 0.8-1.5 s, Archive 1.2-5 s) |
| Full test suite, `-n 3` (a warm browser per worker; `cold` for CLI-path tests) | < 2.5 min (ADR-041) | 120 s wall incl. uv (308 tests, 2026-11-23: +lyrics GPU test); 92 s (305 tests); 107 s (295 tests, 2026-11-22); 82.9-95.7 s (294 tests; was 71-91 s at 286; serial 145-151 s; ADR-079) |
| Look at a fresh edit / the same edit again, warm session (`bench/bench_look.py`) | < 0.5 s | 0.29 / 0.17 s |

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
