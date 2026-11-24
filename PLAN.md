# PLAN: v1.1 -> v2.0+, in one-session chunks

**Vision.** KinetixHTML is one engine with two equal doors: CLI + MCP for agents and the Studio
for people, over one data file and one patch log. Drop clips in a folder and an agent, or you,
makes an After-Effects-grade edit fast. Its sync is right by construction and its quality is
verified, not hoped. The editor is never the bottleneck.

Old plans (Phases A-E, V1.1.md) are kept word for word in `docs/archive/2026-11-24_pre-roadmap/`.
Why this plan looks the way it does: ADR-093..097 and `BENCHMARKS.md` "KX-COLD-20".

## What the measurements say (2026-11-24)
- **The render core is not the bottleneck.** It renders a heavy showcase at 85 fps, a one-change
  re-export takes ~1 s, and the encoder floor is 270-310 fps.
- **The bottlenecks are around the core:**
  1. **Agent tokens and round trips.** Showcase edits are ~1,500-1,600-line `edit.html` files
     (100K chars) plus make_plan.py plus hand-built tools. Nothing in `src/` reads their fields.
  2. **Signal truth.** Lyrics and beat grids needed hand-built aligners. Wrong words, late type
     and a drifting ring cost the user three review rounds on SHOWCASE45. A fresh agent
     rebuilt the same CTC aligner from scratch in KX-COLD-20 (9.2 min).
  3. **Pass throughput.** The GPU idles between passes, models load per call, flow runs on the CPU.
- **Fixed costs no one measured:**
  - an agent loads ~90-104K chars of docs before its first edit call;
  - `bench/mcp_call.py` costs 1.1 s per call (`import mcp`);
  - DECISIONS.md had grown to 164K chars with no index.
- **KX-COLD-20 v1, a fresh agent on a cold cache (BENCHMARKS.md):**
  - 27.7 active minutes, 75 % of them between tool calls.
  - 149K output tokens and 91 tool calls; 7 hand-built scripts (16.5K chars).
  - Words: median 2.3 / p90 9.4 frames off the user's truth. Cuts: p90 158 ms.
  - GPU busy 29 % of the run.
  - **The export was broken**: 1,270 frames timestamped into 0.83 s. The frame-count check
    passed, and `review` gave it lint 100.

## How we measure (outcome budgets, not proxies)
- **KX-COLD-20** (`bench/cold_edit/`): a frozen ~21 s lyric edit by a fresh agent on cold
  cache. Inputs are pinned by sha256, the song window and brief are fixed, and the scorer
  compares against the user-corrected truth.
- It reports wall time per stage, agent tokens, tool calls, sync error (frames/ms), lint, GPU
  busy %, and the hand-built code the agent needed.
- **Run it at every version milestone only.** Chunks prove themselves with micro-benches and
  known-answer tests.
- **Proxy budgets** (reply < 4K chars, tool list size, and the rest) are guards. A change may
  trade one away when KX-COLD-20 says the trade pays.

| Outcome (KX-COLD-20) | v1 baseline (2026-11-24) | v1.1 exit | v1.2 exit |
|---|---|---|---|
| Export plays at its true length (frames / fps) | **no**: 21.17 s timed as 0.83 s | yes, checked on every export | yes |
| Hand-built tools the agent wrote | 7 scripts, 16.5K chars | 0 | 0 |
| Lyric onset error vs truth, median / p90 / max | 2.3 / 9.4 / 31.6 frames | <= 1 / <= 3 / <= 6 frames | same |
| Cut to measured grid, median / p90 | 10 / 158 ms (1 of 2 drops hit) | <= 8 / <= 17 ms, all drops | same |
| Agent output tokens · tool calls · active wall | 149K · 91 · 27.7 min | <= 50K · <= 45 · <= 14 min | wall <= 9 min |
| Code the agent writes for standard looks | 10K-char edit.html + GLSL by hand | 0 lines of GLSL; plan <= 150 lines of data | same |
| GPU busy during the run | 29 % | - | >= 70 % in pass stages |

## The chunk protocol (every session)
1. **Read only what you need.** Read `HANDOFF.md`, then your chunk's card below, then the files
   under its **Read** line. Open other docs only when the card or a failing test sends you
   there.
2. **Branch** `v1.1/<chunk-id>` from the version branch. Never commit to `main` directly.
   Never push unless the user asks.
3. **Spike before building** when the card says so (`bench/<id>_spike.py`), on real footage,
   and report the numbers first.
4. **Refactor what you touch.** If the chunk edits a capability inside `api.py` (1,970 lines),
   first move it to its own module with no behaviour change and a green gate, then change it.
5. **Prove it.** Write known-answer tests, run the gate, then measure the card's bench target.
   Write the number where the card says.
6. **Write it down.** Add an ADR (3-6 lines), mark the card done with its numbers, overwrite
   HANDOFF.md, commit with the trailer, and merge into the version branch after a green gate.
7. **Context budget.** Near ~60 % of the context window, stop at a clean commit and hand off.
   Never start an L card: split it first.

Sizes: **S** = under 1 hour, **M** = one focused session, **L** = split before starting.
"Parallel-safe" = touches no file another open card touches.

## Version map
| Version | Theme | Exit gate |
|---|---|---|
| **v1.1** | Truth, Blocks, Diet: beats + lyrics you can trust, anchors, the AE core as blocks, agent-token diet | KX-COLD-20 v1.1 targets above, by a fresh agent |
| **v1.2** | Footage intelligence + fast passes: anime shot cuts, semantic shot search, GPU queue + residency, GPU flow, faster roto/depth, tracking as data | v1.2 targets + KX-LONG (20-min footage) cold passes <= 50 % of v1.1 |
| **v1.3** | Studio for people: module split, media bin + drag-drop, lanes, block browser + inspector, export suite + OTIO, live co-editing | a person completes the human-UX script with zero docs |
| **v2.0+** | Frontier: WebGPU compute, packs + registry, CRDT co-editing, taste model, director agent, 4K/HEVC/10-bit, long-form | each item its own spike + ADR |

Order inside v1.1, in waves:
1. **Wave 1:** V11-00 first: a broken export is a P0. Then V11-01, V11-08 and V11-09, in any
   order or in parallel.
2. **Wave 2:** V11-02 and V11-03, which use V11-01 to measure.
3. **Wave 3:** V11-04, which needs the formats from 02 and 03. V11-05 can start in wave 1:
   it touches only the runtime.
4. **Wave 4:** V11-06.
5. **Wave 5:** V11-07.
6. **Then:** V11-10, the milestone.

---

## v1.1: Truth, Blocks, Diet

### V11-00 Export integrity (CHUNK 1, P0) · S-M · DONE 2026-11-24 (ADR-098)
- **Result.**
  - Cause 1 (timing): Chrome 158's SPS lost VUI timing_info; ffmpeg applies `-framerate` only
    to the ~50 probed packets, then 1 tick each (moves with `-probesize`). Fixed by setts
    timestamps + durations: the repro muxes to 21.1667 s, 1,270 frames, one stts run.
  - Cause 2 (colour, found by the failing test_motion): the hardware encoder now writes
    full-range BT.709 (black Y=0, white 255, red 55), no colour VUI; tagged limited, darks
    crushed. Fixed by tagging the range `decoderConfig.colorSpace` reports.
  - `mp4.check_grid` (MP4 index, 11.3 ms for 36,000 frames vs 0.47 s `-count_packets`) on
    every splice and reuse, review `broken_timing` = 0, inspect_frames on recorded exports;
    a forced bad pts is refused naming frame 17. Watchdog 30 s, stage named (tested).
  - Gate: 316 passed in 1.9 min (5 formerly failing + 8 new). Grain bar 0.5 -> 0.45: Chrome
    158 keeps 0.487 (the old 0.569 was the wrong range tag stretching levels by 255/219).
  - wolf / MONSTERS spliced from their cached segments: payloads identical packet for packet,
    only timestamps differ (old: +1 tick jitter on 3,599/3,600 and 2,847/2,848 packets).
  - Bench: mux + check 0.449 -> 0.391 s (wolf, -13 %), 0.431 -> 0.342 s (MONSTERS, -21 %);
    20-min edit is disk-bound (21-41 s spread), fastest runs 21.30 s vs 20.95 s with setts.
    Warm one-change re-export 0.627 s (wolf, budget < 1.4 s). Canary: 60 frames, 2.000 s,
    1.8 s cold.
- **Why.**
  - KX-COLD-20's master was 1,270 frames timestamped into 0.83 s: frames 0-50 at 1/60 s, then
    +1 µs each. Players show ~51 frames.
  - `export` verifies the packet count only (`export.py:376-378`: raw H.264 `-framerate 60/1
    -c copy`), and `review` scored the file 100.
  - **Trigger: Chrome auto-updated to 158.0.8127.37 at 06:46 on 2026-11-24.** BENCHMARKS
    measured Chrome 152. SHOWCASE45's last export (00:45 that day) is fine; every export since
    is mistimed.
  - **The gate is red** since then: 303 passed, 5 failed, all export-exactness tests
    (`test_edit` x2, `test_motion`, `test_preview`, `test_review`, e.g. `assert 52 == 60`
    decoded frames). This session changed no src/ or tests/.
  - Any user whose Chrome auto-updates gets silently broken exports.
- **Repro, offline, no GPU.**
  - `../kinetix-work/kx-cold-20/runs/2026-11-24/mux-bug/out_v2_engine.mp4` (the engine's own
    output).
  - Extract the stream: `ffmpeg -i out_v2_engine.mp4 -map 0:v -c:v copy -bsf:v
    h264_mp4toannexb -f h264 stream.h264`.
  - Mux it with the engine's command: `ffmpeg -f h264 -framerate 60/1 -i stream.h264 -c copy
    x.mp4`. It reproduces 0.834 s.
  - Candidate fix (verified): add `-bsf:v "setts=ts=N/(60*TB)"` (generally
    `N*den/(num*TB)`), which gives 21.15 s and 1,270 frames decoded.
- **Do.**
  1. Root-cause why the parser drops the frame grid after frame 50.
     - Diff the SPS/VUI/SEI (`trace_headers` at `-v info`) of a Chrome 158 segment against a
       pre-update segment still in `.kinetix-cache/segments/` (files dated before
       2026-11-24 06:46).
     - Have `kinetix doctor` report the browser version, and run a 2-second export canary
       (frames + duration) at MCP-server start, so the next browser update is caught there
       instead of by a user.
  2. Make the muxer write explicit timestamps, plus the last frame's duration.
  3. The export check verifies: packet count, duration = frames/fps ± 1 frame, and every pts
     step = one frame. On failure: a `KinetixError` naming the first bad frame.
  4. Never reuse an `out.mp4` without that check.
  5. `review` adds a `broken-timing` finding that scores 0.
  6. Add the same check to `inspect_frames` on exports.
  7. A progress watchdog: an export that renders no new frame for 30 s fails, naming the
     stage it stalled in. An ae_showcase export sat stalled for 200 minutes until the user
     typed "Try again".
  8. Key segments by encoder identity (browser version + encoder config). The 9,314 cached
     segments were all made by Chrome <= 157, and a warm re-export after the update would
     splice old and new encoder output into one stream.
- **Read.** `export.py` (`finish`/splice, ~lines 340-420), `proc.py`, `tests/test_edit.py`
  (export tests).
- **Known answer.**
  - The repro stream muxes to 21.15-21.17 s.
  - A synthetic raw stream with a forced bad pts is refused with the frame named.
  - Every existing export test still passes, and the wolf/MONSTERS outputs are byte-identical
    or differ only in timestamps (say which).
- **Bench.** Mux time stays under +5 %. The warm one-change re-export stays < 1.4 s.

### V11-01 Sync truth in review (chunk 2) · M
- **Why.** The lint re-tracks beats from the exported mix (`api.py:1288`) and self-skips under
  a 0.75 pulse (`taste.py:71`). SHOWCASE45 scored 100 with its rhythm never judged, while the
  user heard type 0.5 s early. Measure what the user measures before fixing anything else.
- **Entry.** Gate green on the version branch.
- **Do.**
  1. Move `review`, `_judge` and their helpers out of `api.py` into `review.py` / `taste.py`,
     with no behaviour change.
  2. `review` uses the edit's own `timeline.json` `beats` / `words` / type moments when present.
     It falls back to the tracker and says so.
  3. New rules:
     - `type-on-word`: the first visible frame of each type moment vs its word's onset,
       within ±1 frame. Use the existing measureType samples.
     - `cut-on-grid`: each cut vs the nearest grid beat, in ms.
  4. The reply gains `sync: {words: {median, p90, worst}, cuts: {...}}` in frames and ms.
  5. Reuse `bench/cold_edit/score.py`'s word alignment (an order-preserving DP over
     normalised words, already self-tested) rather than writing a second matcher.
- **Read.**
  - `src/kinetix/taste.py`, `review.py`, and `api.py` only around `review` / `_judge` /
    `_lint_*` (grep).
  - `tests/test_lint.py`, `tests/test_review.py`.
  - `../kinetix-work/kx-cold-20/README.md`.
- **Touch.** taste.py, review.py, api.py (move-out only), exported.py if type samples need it,
  tests, bench/cold_edit/.
- **Known answer.**
  - A synthetic edit with type at word onset +0/+2/+5 frames: the rule passes, then flags
    exactly.
  - A synthetic grid with cuts at +0/+10/+40 ms: exact ms reported.
  - SHOWCASE45 (local truth, skip if absent): words median <= 1 frame.
- **Bench.** Review of the 60 s edit after one change: <= +10 % (2.30 s today). Reply < 4K.
- **Done.** Every review states sync numbers, and no rhythm rule self-skips on an edit that
  carries beats.

### V11-02 Lyrics you can trust · M (spike first)
- **Why.**
  - `captions(song=true)` gave wrong words and late onsets.
  - SOTA on sung vocals is ~40 ms median (Jamendo), with nothing published at 1 frame.
    Accuracy comes from known text plus a snap layer.
  - Qwen3-ForcedAligner is speech-only (README) and collapses on held notes.
- **Do.**
  1. `captions(src, song=true, text="...")` takes known lyrics, from the user or one web
     search, as plain lines.
  2. Pipeline:
     - stem VAD gives line anchors;
     - CTC forced alignment on the vocal stem (wav2vec2-large-960h-lv60-self, Apache-2.0;
       own the Viterbi, because torchaudio's `forced_align` is deprecated);
     - snap each word to the nearest vocal-stem onset within ±80 ms (spectral flux for
       consonants, pitch change for held vowels).
  3. Per word, write `onset`, `vowel` (the perceived hit: type lands here), `conf`, and a
     `check` list of low-confidence words in the reply.
  4. Words through `musicSegs` (spliced songs). The WORDS page gets "paste lyrics -> align".
- **Read.** `lyrics.py`, `words.py`, `api.py` `captions`, `tests/test_lyrics.py`, and
  `../kinetix-work/showcase45/tools/ctc_align.py`, the known-good prototype.
- **Touch.** lyrics.py (or a new align.py <= 300 lines), words.py, api.py (captions moves out
  first), studio_panels.js (paste box), tests, ADR for the wav2vec2 weights pin.
- **Known answer.**
  - Speech fixtures with known word times.
  - A synthetic held vowel with a known pitch onset.
  - Local truth (SHOWCASE45 corrected words): median <= 1 frame and p90 <= 3 frames, measured
    at the vowel.
- **Bench.** <= +12 s on the 81 s song cold; cached <= 0.1 s.

### V11-03 Beats you can trust · M (spike first)
- **Why.**
  - The tracker sits a median 27 ms off attacks, while the hand fit is within 1 ms.
  - Snapping weak beats grabs hi-hats.
  - There are no bars, sections or reliable drops. Beat This! is measured (ADR-091) but not
    adopted.
- **Do.** Write `beats`, `bars`, `drops` and `sections`, each with its confidence and method,
  into analysis and drafts' `timeline.json`. Pipeline:
  1. Beat This! seed: tempo and downbeats (MIT; no madmom DBN, its model files are NC).
  2. Onset envelope at 1 ms hop, on a drum stem where the spike shows it helps (SCNet /
     BS-RoFormer drums vs HPSS vs low-band flux).
  3. Parabolic peaks.
  4. A Huber fit of tempo + phase per section. Strong attacks anchor; weak beats are
     interpolated.
  5. Drops = a boundary + a low-band energy jump + an onset-density jump. Sections: spike
     SongFormer vs novelty, and check the licence first.
- **Read.** `ears.py`, the analysis part of `api.py`, `bench/tempo_spike2.py`,
  `bench/beat_this_spike.py`, `../kinetix-work/showcase45/tools/grid2.py`.
- **Touch.** ears.py (split out `beats.py`), director.py (consumes it), api.py (analysis moves
  out first), tests; ADRs for the new deps.
- **Known answer.**
  - Synthetic click tracks: tempo drift, swing, and hi-hats between beats.
  - The 168 BPM DnB, 93 phonk and 99 tracks keep the right tempo.
  - Local truth: grid vs SHOWCASE45 attacks, median <= 5 ms.
- **Bench.** <= 3 s per 81 s song with the model warm.

### V11-04 Anchors: musical time is the address space · M
- **Why.** Every bespoke edit copies seconds from lyrics and beats into code (make_plan.py in
  four edits). A corrected word or beat means re-timing by hand. The research agrees: address
  analysis by handle, never by copied timestamp.
- **Do.**
  1. Any time field in `timeline.json` may be an anchor, with an optional `+frames` /
     `+s` offset:
     - `{"beat": 33}`, `{"bar": 9, "beat": 2}`
     - `{"word": "L3.4"}` (line 3, word 4) or `{"word": 17}`
     - `{"drop": 1}`, `{"section": "chorus1"}`, `{"shot": "aot5#3"}`
  2. One pure resolver, `anchors.py`, shared by draft, patch, review and the Studio. It writes
     `.kinetix/resolved.json`, which the engine reads.
  3. A patch to words or beats re-times everything bound to them.
  4. Remove the four hard-coded 60 fps constants (director.py:38, timeline.py:189,
     words.py:93/99, draft.html:51).
- **Read.** `timeline.py`, `director.py` (`timeline_json`), `runtime/draft.html`, and the
  V11-02/03 output formats.
- **Known answer.**
  - Every anchor kind and offset resolves to the exact frame.
  - A missing anchor raises a `KinetixError` with a fix.
  - Patching a word onset moves its type by exactly that much, and nothing else changes
    (segment keys).

### V11-05 Blocks I: camera, light, buffers · L -> split 05a / 05b (spike first)
- **Why.**
  - MONSTERS → hype30 → ae_showcase each re-typed the same mechanisms (forensics,
    BENCHMARKS): camera drift and punch, grades and looks, finish passes, subject over type,
    ink frames, three whip implementations.
  - SHOWCASE45 copied ae_showcase's 100K-char engine and patched it with ~105K chars of
    string-replace scripts.
  - Speed: the heaviest showcase renders far below MONSTERS' 142 fps. Its costs are a
    290-line per-shot effect shader, a camera pass sampled across a 180° shutter, single-pass
    glow loops (no multi-pass bloom exists anywhere) and three.js layers. Blocks give each
    cost its own number.
  - Glow uses a dual-filter / mip-chain bloom, ~15x cheaper than a full-resolution blur (ARM
    measured 41.9 -> 2.8 ms). Under 1 ms on a 3060 is estimated, so measure it.
- **Do.**
  - `runtime/blocks/*.js` (ES modules, no build). Each block is
    `{id, params: JSON Schema with ranges + defaults, cost_ms_1080p, draw(s, p, ctx)}`, pure in
    the frame, seeded RNG only.
  - `K.block(id, params)` in the SDK. Post passes are fused per layer, as pmndrs EffectPass
    does.
  - A generated `blocks.json` gives one line per block for agents and the Studio.
  - 05a: `camera` (2.5D project, push/punch/shake/spin, Motion Tile mirror edges, auto
    velocity blur) and `grade` (lift/gain/tint/halation/grain).
  - 05b: `glow` (mip-chain, threshold fused into the first downsample, RGBA16F) and `echo`
    (frame-history buffer).
- **Read.**
  - `runtime/kinetix.js`, only `post`/`draw`/fbo code (grep).
  - SKILL.md section 2.
  - The forensics mechanism list (BENCHMARKS KX-COLD-20 section).
  - The camera/glow parts of `../kinetix-work/ae_showcase/edit.html` (grep by name).
- **Known answer.**
  - Frame hashes are equal across render orders.
  - Glow vs a reference Gaussian: PSNR >= 35 dB.
  - `project()` vs analytic positions.
- **Bench.**
  - Glow <= 1.5 ms/frame at 1080p (`bench_post.py`).
  - A draft's export fps does not drop.
  - The warm one-change re-export stays < 1 s.

### V11-06 Blocks II: transitions, type, overlays · L -> split 06a / 06b
- **Do.**
  - 06a, transitions as blocks: whip, katana slice, shockwave, ink, zoom-through, glitch
    slice, RGB split, flash cut, spin match, stutter. The cut lands at p = 0.5.
  - 06b, type: `slam`, `stack` (fast lyric runs build up), `ring3d` / `slab3d` (three.js),
    `fire` text. Each takes `behind: "matte"` and `anchor: {track}`.
  - 06b, overlays: matte `fire`, `ink`, `impact` frame.
- **Known answer.**
  - The transition at p = 0.5 equals the cut frame.
  - Type's first visible frame equals its anchor, exactly.
  - Hashes are seek-safe.

### V11-07 The showcase engine: an edit is data + blocks · L -> split
- **Do.**
  - `runtime/draft.html` becomes `engine.html`. It renders the full schema (cuts +
    transitions + camera + fx stacks + layers + sections + sfx) from blocks and anchors.
  - `draft(engine="showcase")` emits that schema from the signals: per cut, the transition is
    chosen by motion and beat strength, and no source second repeats within N s.
  - `new_edit(plan=...)` compiles a compact plan (sections, a shot per lyric line, moments)
    into `timeline.json`.
  - Escape hatch: edit-local `blocks/*.js`, so free-form code stays first class but scoped.
    A block reused by two edits is promoted.
  - Rewrite SKILL.md around blocks: a <= 4K card plus reference sections.
- **Done.**
  - ae_showcase's chorus re-expressed in <= 150 lines of data, frame-compared by eye.
  - KX-COLD-20 by a fresh agent with zero hand-written GLSL.

### V11-08 Agent diet · M · parallel-safe with 01 except `api.py` (coordinate)
- **Do.**
  1. A project `.mcp.json`, so Claude Code connects natively: no 1.1 s client spawn, and
     schemas in context. Keep the HTTP server for dogfooding.
  2. `bench/mcp_call.py --batch calls.json` and `--json` (full output).
  3. Every MCP error carries `{message, fix}`: a locked file names the file
     (`cache.py:114`), and unguarded `json.loads` in studio.py is fixed.
  4. The ingest reply drops under 4K (rows; details in a file).
  5. `captions` takes audio with `song=false`, and `analyze` takes audio-only files.
  6. Images sized for tokens: sheets <= 1,000 px wide by default, since a 1080p image costs
     ~2.7K tokens and a 448x252 one ~144.
  7. A deterministic tools/list order (cache-friendly).
  8. Spike `run_script`: an agent's Python against `kinetix.api` inside the warm server (the
     code-execution-with-MCP pattern). Adopt it only if KX-COLD-20's plan stage drops >= 2x.
  9. KX-COLD-20 friction, each item one fix:
     - `mcp_call.py --list` shows 100 chars and no arguments, so the agent wrote
       tool_docs.py. Add `--describe <tool>`.
     - Replies are cut at 4K, so the ingest reply lost 2 clips.
     - inspect_frames' 48-frame cap is undocumented: 3 errors.
     - `captions` refuses a vocal stem ("has no video stream").
     - `depth` returns no near/far values, so the agent guessed focus 0.18 -> 0.82.
     - Git Bash `/c/...` paths break Python libraries: normalise every path argument.
  10. Split the docs for editing agents. An editing job should need <= 10K chars (WORKFLOW +
      the playbook Card + an SDK card). AGENTS.md's engine-dev rules move behind a link.
- **Known answer.**
  - Error-mapping tests.
  - A 9-clip ingest reply < 4K.
  - Batch results equal sequential results.

### V11-09 Audio master + correctness fixes · S-M · parallel-safe
- True-peak limiter in the export mix (oversampled; linear gain + `alimiter` at 192 kHz),
  target -1 dBTP.
- `_glitch` np.roll wrap fix with an SFX_VERSION bump.
- `ears._KEPT` keyed by model name, not only device (`ears.py:314`): a second model size
  silently reuses the first.
- Dead code: `captions._s`, `director.WHIP_HALF_FRAMES`, the unrendered `/cuts/i/match`.
- Doc drift found by the audit (ARCHITECTURE "SSE", "patches.jsonl", kx_* counts).
- **Known answer.**
  - A sine at 0 dBFS through the mix lands <= -1.0 dBTP.
  - The glitch has no wrap discontinuity.
  - Loading two whisper sizes gives two models.

### V11-10 Milestone v1.1 · S
- Re-run KX-COLD-20 with a fresh agent, compare, and add the BENCHMARKS.md section.
- Write the ADR, merge into `main` (with the user's OK), and tag `v1.1.0`.

---

## v1.2: Footage intelligence + fast passes (compact cards; expand when started)
- **V12-01 Anime-grade shot cuts + virtual shots (S-M; low effort, parallel-safe: pull it
  into v1.1 when a session is free).**
  - TransNetV2 (MIT, `transnetv2-pytorch`) replaces the histogram detector (ClipShots F1 77.9
    vs histogram 19.8).
  - Our rule layer labels instead of dropping:
    - flash = a luma spike back within 3 frames;
    - insert = two cuts under 3 frames apart;
    - Twixtor blend = f(t) ≈ α·f(t−k) + (1−α)·f(t+k) with a low residual.
  - Spike OmniShotCut (MIT, NeurIPS 2026, trained partly on anime, labels dissolve/wipe) as a
    second pass.
  - Shots are ranges in `shots.jsonl`. Files only on request, into the edit folder.
  - Truth: ds120 (~6 cuts) and SHOWCASE45's 66 hand-verified shots.
  - Target: hard-cut recall >= 0.95, precision >= 0.9.
- **V12-02 Shot index and search (M).**
  - A SigLIP 2 index (Apache-2) built at ingest from 1-3 keyframes per shot, plus
    motion/face/palette.
  - Search by text ("titan burning") or lyric line -> top-k shots.
  - Hard queries (metaphor, Japanese): Qwen3-VL-Embedding-2B + its reranker on the top 30.
  - VLM names only for the shots picked. Captioning every shot costs ~100x more.
  - Target: a fitting shot in the top 5 for >= 80 % of lines (judged); < 60 ms per shot to
    index.
- **V12-03 GPU worker, residency, pipeline (M).**
  - One GPU-owner process with a queue grouped by model. Interactive jobs preempt at chunk
    edges.
  - Small nets stay resident: SAM2.1-S, VDA-S, RIFE, TransNetV2 and SigLIP-B are under 2 GB of
    weights together. Activations are the real budget: serialize heavy jobs.
  - Big models (Qwen ~4.5 GB, whisper ~1.6 GB) swap from pinned RAM (~0.3 s vs seconds from
    disk).
  - NVDEC -> GPU tensors (torchcodec CUDA) -> inference -> pinned copy -> CPU post. Overlap
    OFA, NVDEC and NVENC.
  - Target: GPU busy >= 70 % in pass stages; the second roto call pays no load.
- **V12-04 Slow motion by synthesis (M, spike).**
  - RIFE 4.25/4.26 (MIT; 4.25 improved anime) with ONNX -> TensorRT synthesizes the
    in-betweens. It replaces DIS warps for slow motion (est. 120-150 fps at 720p on a 3060).
    Skip held frames (anime on 2s/3s) first.
  - NVIDIA OFA (OpenCV CUDA `NvidiaOpticalFlow_2_0`) for motion energy and cut checks only:
    block matching fails on flat fills.
  - DIS stays as the CPU fallback.
  - Target: anime slow motion with no judder or doubling, judged by eye, at >= 60 fps 720p.
  - Never ship vs-mlrt (GPL-3).
- **V12-05 Roto + depth acceleration (M, spike).**
  - SAM2.1-small or EfficientTAM-S (A/B on our clips) with bf16 + `vos_optimized`, kept
    resident (est. 2-3x).
  - Anime alpha default: a binary mask + 1-2 px feather, or ToonOut (MIT BiRefNet, anime pixel
    accuracy 95.3 -> 99.5 %). MatAnyone2 (non-commercial, human-centric) becomes opt-in.
  - Depth: TensorRT on VDA-S's DINOv2-S encoder (est. 1.5-2x).
  - SAM 3 text prompts on one keyframe only (gated weights, ~3.5 GB, licence restrictions).
  - Target: roto >= 20 fps, depth >= 35 fps at 720p warm.
- **V12-06 Tracking as data (M).** Per-shot point/box tracks, cached (CoTracker-class or LK +
  mask centroid).
  - `anchor: {track}`; review checks drift <= 2 px on every frame.
  - Pins track in edit space for engines with camera moves.
- **V12-07 Who speaks + language (M).** Diarization with licence-clean weights; EN/JA
  automatically; romaji/translated captions.
- **V12-08 Milestone.** KX-COLD-20 plus KX-LONG (20-min footage: ingest, shots, search,
  passes).

## v1.3: Studio for people (compact cards)
Every feature gets a visible button, a GUIDES entry, a plain read-back and a refusal that
names what is missing.
- **V13-01 Studio module split (M).** `studio.html` (1,365 lines) becomes ES modules
  <= 400 lines each. Panels call a real API instead of fake key events. No behaviour change.
- **V13-02 Media bin (M).**
  - Drag-drop import into the edit's `clips/`: hardlink on the same volume, else copy. The
    source is never touched.
  - Thumbnails, durations, shot rows, search (V12-02), "Split & name".
- **V13-03 Lanes 2 (M).**
  - Track headers with lock/mute/eye.
  - Lanes: type/3D, an audio waveform with beats/bars/sections/drops, sfx, pins.
  - Zoom, snap, split and trim as buttons; a colour per clip type.
- **V13-04 Block browser + inspector (M).**
  - Thumbnail grids (from `variants`) for effects, transitions and type, generated from
    `blocks.json`.
  - Drop onto a cut or clip.
  - A selection-driven inspector with forms generated from each block's JSON Schema, plus
    keyframe toggles.
- **V13-05 Export suite (M).** One Export button at top right. Outputs:
  - MP4 (H.264 / HEVC)
  - matte (alpha MOV / PNG sequence)
  - mix and stems (WAV)
  - SRT / ASS
  - stills
  - **OTIO** (Resolve imports it, so a person can finish in Resolve)

  Each goes to a chosen folder.
- **V13-06 Live co-editing (M).**
  - An agent activity feed: each patch as a diff with a badge and one-click undo.
  - An "ask the agent" box that writes a pin; presence.
- **V13-07 Guides 2 (S).** A first-run tour, empty-state help, and a "how do I...?" search
  over GUIDES.
- **V13-08 Milestone.** The human-UX script (import -> split -> draft -> pin -> agent fixes ->
  export matte + SRT + MP4), run by a person with no docs.

## v2.0+: Frontier (each starts with a spike + ADR)
- **WebGPU effects path.**
  - Compute particles, fluids and flow-warps, with `importExternalTexture` zero-copy.
  - Must pass a parity test with WebGL2.
  - Not for bloom: measured per-pass costs show no fixed win.
- **Packs + registry.**
  - Block, look, sfx and type packs (manifest, previews, licence, version) and
    `kinetix add <pack>`.
  - A bridge so HyperFrames registry blocks (Apache-2.0, ~450) run as Kinetix blocks.
- **Co-editing at scale.** A CRDT (Yjs / Automerge) over `timeline.json` with the patch log
  as substrate, for many people + agents.
- **Taste model.** A critic learned from the user's pins and corrections, which pre-flags
  "the user would say this" in review.
- **Director agent.** A story brief becomes a plan with variants in one call, followed by a
  critic/editor loop.
- **Delivery.**
  - 4K60, 10-bit, HEVC, HDR, ProRes.
  - AV1 encode on hardware that has it (Ada+).
  - Long-form: 60-min projects, background renders.
- **Audio 2.** A stems-aware mix and ducking, sound-design blocks paired with visual blocks,
  and mastering presets.

## Not doing (and why)
- **React, Electron or any UI framework:** bloat; the Studio is plain modules.
- **Cloud rendering:** local is faster for this loop.
- **Preset templates:** blocks are parameterised functions, not templates.
- **A second render path for preview:** parity is tested (ADR-041).
- **VLM-naming every shot by default:** embeddings first; names only for picked shots.
- **Copyrighted media or lyrics in the repo:** truth fixtures stay in `../kinetix-work/`.

## Shipped (details: DECISIONS.md, `docs/archive/2026-11-24_pre-roadmap/PLAN.md`)
- **v1.0 (2026-11-22).**
  - Engine, cache, proxies, GPU export (dirty 1 s segments), the three doors, AI passes
    (roto, depth, flow, faces, whisper), the director, the lint, review/patch/undo/variants.
  - Studio B1-B5, click roto, sfx, fetch, reframe, style, takes, Home, the MIT launch.
- **V11-00 (2026-11-24).** Export integrity under Chrome 158: explicit timestamps, an
  index-checked frame grid, encoder-keyed segments, measured colour range, a canary (098).
- **E1-E1.6 (2026-11-23).**
  - Studio errors visible (087), tempo by grid fit (086), pins that follow the object (088).
  - Studio pages, panels, pin modes and the live pin watcher (089/090). Beat This! measured
    (091).
  - Lyrics of loud songs (092). WORKFLOW.md.
