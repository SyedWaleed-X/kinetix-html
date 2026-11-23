# KinetixHTML — Agent Rules

KinetixHTML is a local-first video editor where **an edit is code**: an `edit.html` in
HTML/CSS/JS/GLSL, rendered frame-exact on the GPU, with cached AI passes (analysis, roto,
depth) feeding it. The north star: **drop clips in a folder and an AI makes an
After-Effects-grade edit, fast — and the editor is never the bottleneck.** Anything a model
can imagine in web code should just work, frame-exact, at hundreds of fps.

Make every decision raise all three: user experience (UX), developer experience (DX) and
agent experience (AX), without breaking anything.

## Start of every session
1. Read `HANDOFF.md` (where things stand, next steps, gotchas). 2. For any job done WITH the
editor (an edit, splitting clips, lyrics, roto...), read `WORKFLOW.md` and write your plan
for this request before the first tool call. 3. Read the doc you need:

| Doc | Read when | Update when |
|---|---|---|
| `HANDOFF.md` | always, first | **every turn** (overwrite, fixed schema, <= 80 lines) |
| `WORKFLOW.md` | before any job done with the editor | a stage, recipe or folder rule changes |
| `EDIT_PLAYBOOK.md` | before making or judging an edit (sections per WORKFLOW) | a craft rule earns or loses its place |
| `SKILL.md` | before writing or judging any edit | SDK / craft / taste rules change |
| `ARCHITECTURE.md` | before touching a module you don't know | data flow, module, format changes |
| `PLAN.md` | choosing what to build next | a roadmap item starts, lands or moves |
| `DECISIONS.md` | before relitigating anything | a decision, dependency or pin changes (ADR) |
| `resources.md` | before any network fetch (stock, SFX) | a provider, rule or licence fact changes |
| `BENCHMARKS.md` | before claiming speed vs other tools | a render-path change: rerun `bench/rivals/run.py` |

## Commands
- Install: `uv sync` (core, seconds) · AI tiers: `uv sync --extra roto|audio|all` · GPU
  whisper on Windows: `uv run kinetix models --download` (pinned CUDA 12 cuBLAS)
- People: `uv run kinetix studio` (no edit: the Home; or double-click `KinetixStudio.bat`/`.command`)
- Health: `uv run kinetix doctor` (`--quick`, `--json`) · Capabilities: `uv run kinetix --help`
- Vendor: `uv run kinetix setup-vendor` (pinned repos + web libs) · Weights:
  `uv run kinetix models --from <dir>` or `--download`
- Gate: `uv run ruff check . && uv run ruff format --check . && uv run ty check && uv run pytest -n 3`
  (~1.5 min, 3 workers, real GPU and browser tests included; ADR-079. One test or `-k`: drop
  `-n 3`. `pytest --durations=10` when it feels slow)
- Dogfood as an agent: `uv run kinetix mcp --http --port 8765` (long-lived, warm browser),
  then `uv run python bench/mcp_call.py <tool> '<json args>'` (`--list` for tools). Restart
  the server after any code change: it keeps running the code it started with.

## The bar: god-tier is the floor (SHOWCASE45 cost three review rounds by missing it)
The minimum for any job is the best result this machine can produce, verified. Everything
the user imagines goes on top of that floor; it is never a substitute for it.
- **Best tool first, not the first tool that runs.** Before each stage, inventory what is
  already here: this editor's capabilities, cached models (`models/`, `~/.cache/huggingface`,
  `.kinetix-cache/`), installed libraries. Pick by measured quality for this job. If something
  clearly better is one download away, get it (`resources.md` rules) and say so. When two tools
  disagree, run both and reconcile (a median, or the one with known truth).
  Example: song lyrics from `captions(song=true)` alone were wrong and 0.5 s off. whisper
  large-v3-turbo (already cached) plus a wav2vec2 CTC aligner fixed them in minutes.
- **Verify every claim with a measurement or a picture, at every step, not at the end.**
  Measure: hits from the audio, words from the vocal stem, loudness from the file. Look at
  every frame of anything tracked or timed to a word (full-size frames for positions). Run
  `review` after each build, not once before delivery. A number you did not measure is a guess:
  label it as one.
- **Masterclass, not bloat.** The best approach is usually the simplest correct one, done
  exactly: fewer, better effects; one tool that is right over three that are close.
- **The user's ear and eye outrank every model.** When they say a word or a timing is wrong,
  they are right; find out why the tool missed it and fix the method, not just the instance.

## How we work (this loop produced every win so far)
1. **Understand**: read the code; search primary sources for fast-moving APIs (WebCodecs,
   MCP SDK, SAM/MatAnyone, torch wheels, GSAP). Never guess a signature.
2. **Spike and measure** on real footage (`../wolf.mp4`, `bench/media/long/` 20-min clip)
   before building anything performance-critical or new. Write the spike in `bench/`.
3. **Find the real bottleneck**: read `ms_per_frame` from an export, then switch parts off
   (no shader, no video, 720 vs 1080, 1 vs N workers). Repeat runs on fresh pages: GPU
   boost clocks swing results ±20% (`bench/bench_encode.py` repeats by default). Two "obvious" fixes (parallel decode chunks, parallel export tabs) were
   measured and rejected; the real fixes were elsewhere (ADR-026).
4. **Build the smallest real thing**, behind the existing capability registry.
5. **Test against known truth**: synthetic clips with known cuts/beats, frame hashes,
   byte-level segment checks, position-per-frame. Tolerances come from measured noise.
6. **Dogfood through MCP and the CLI** exactly as an agent would, on long footage too.
   Measure response size and wall time; a confusing error or a 50K-character reply is a bug.
7. **Look at frames** (`inspect-frames`, `render-frames`) and judge taste like an editor.
8. Gate green -> docs/ADR -> `HANDOFF.md` -> commit with the attribution trailer.

all can always be better, faster.

## Engineering principles (each one paid for by a measured bug or win)
- **Never do work twice.** Decode once (the proxy pass also writes the motion thumb: eyes
  112 s -> 4 s), hash once (sha256 memo), cache every derived asset by content, skip the
  browser when nothing changed, cache the audio mix, re-render only dirty segments.
- **Pipelines, not round trips.** Keep decoders fed ahead (lookahead decode), keep one
  encoder per run (not per segment: 88 -> 181 fps), stream bytes instead of buffering
  (proxy blocks, feed to ffmpeg stdin), overlap independent passes (ears during proxy).
- **Bounded everything**: RAM (stream in blocks), VRAM (one model resident, freed after),
  responses (windows + 400-item cap + `truncated`), per-frame work (O(1) or O(log n)).
- **Hardware has small pools.** Close every `VideoFrame` the timeline passed (held frames
  hung the decoder); NVDEC with `-threads 1`; one encoder per tab.
- **Own the inputs to get determinism**: the runtime owns time, randomness and animation
  seeking (ADR-027), so a frame is a function of (frame, code, cached assets).
- **Exactness is tested, never assumed**: frame-exact video, segments that open AUD/SPS/
  PPS/IDR, seek-vs-proxy equality across cuts, pixel hashes across render orders.
- **Right structure for the job, named in code**: content-addressed cache, `bisect` over
  sorted starts, `heapq` for top-k, ring buffers, rationals for time. An O(n) scan per frame
  at 60 fps is the wrong structure.

## Performance budgets (regression guards — measured; beat them, never silently lose them)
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

## One capability, three doors (humans and agents are both first-class)
- Every capability (`probe`, `analyze`, `ingest`, `inspect_frames`, `rotoscope`, `depth`,
  `flow`, `draft`, `match_cuts`, `new_edit`, `render_frames`, `export`, `review`, `patch`,
  `undo`, `variants`, `captions`, `faces`, `fetch`: 19, ADR-056/065) is ONE
  pure typed function in `kinetix.api`, registered once in `kinetix.capabilities`, which
  generates the CLI command (`--json` = stable output) and the MCP tool. Never hand-write a
  CLI-only or MCP-only feature.
- Primitives in, frozen dataclass out, no printing, idempotent via the cache. Errors are
  `KinetixError(message, fix=...)`; the fix is a command or an exact line, never prose.
- **AX rules**: the docstring IS the agent's documentation: when to use it, what it costs,
  how to use the result, in ~6 lines (units and ranges included). A new tool must earn its
  place in every agent's context: merge it into an existing one when it can (ADR-056).
  Responses stay small however long the footage. Commands we hand back must paste-run
  (quote paths). Keep `mcp_server.INSTRUCTIONS` describing the real
  workflow. A likely mistake gets a specific fix (e.g. "gsap is not defined" -> the script tag).

## Code: no slop (concrete bans)
- Python 3.12, ruff + ty clean. Flat modules of small pure functions and frozen dataclasses.
- BANNED: `Manager`/`Factory`/`Strategy`/`Handler`/`Helper`/`Utils` classes, one-method
  classes, inheritance for reuse, config objects passed "just in case", speculative
  parameters, wrappers that only rename a call, `dict[str, Any]` across module boundaries.
- BANNED: `except Exception`, bare `except`, `pass` in a handler, returning `None` to mean
  "failed", retry loops without a reported reason. A fallback must say what it fell back from.
- Comments explain WHY (invariants, units, math, races, the measurement or bug that forced
  the line). Never narrate the next line. No banner or changelog comments.
- Zero hardcoded paths (`kinetix.paths`, `KINETIX_HOME`, `KINETIX_MODELS_DIR`,
  `KINETIX_VENDOR_DIR`). Never assume Windows, NVIDIA or a drive letter. Subprocesses only
  through `kinetix.proc`. Only `uv` in this project's `.venv`. New dependency or pin => ADR.

## Runtime invariants (`runtime/kinetix.js`)
- An edit is open code; no preset schema. Per frame: record draw commands -> prepare
  (decode, DOM snapshot) -> execute on one WebGL2 canvas. Same frame => same pixels; a
  segment's cache key is the hash of its frames' commands (ADR-021).
- The runtime owns time (ADR-027): it loads before any library; CSS/WAAPI/GSAP are seeked;
  `performance.now`/`Date.now`/rAF/`Math.random` are virtual; rAF never runs while
  planning and runs in order when rendering. If natural web code breaks, fix the runtime.
- Video decode is lookahead with stale frames closed on arrival; never a per-frame flush.
- Export: one encoder per run, an IDR per 1 s segment; segments are byte-concatenated and
  muxed with `ffmpeg -c copy`; the frame count is verified on every export.
- Live preview and export share one render path, and scrubbing equals export frame for frame
  (tests/test_preview.py). rAF state cannot run backwards: the player reloads and replays,
  `seekFrame` refuses. Edits render from proxies at least as tall as their output.
- Colour: sources decode with their own colour space (untagged: BT.601 below 720 lines,
  BT.709 above, passed to VideoDecoder); exports are tagged BT.709 limited (what Chrome's
  encoder produces). Never leave a stream for players to guess.

## Serving and hardware (do not relitigate)
- Edits are served by `kinetix.serve` on `http://127.0.0.1:<port>`, never `file://`
  (WebCodecs/SharedArrayBuffer need a secure context). Export uses system Chrome/Edge
  (`channel="chrome"`): bundled Chromium has no H.264 encoder.
- Encoder by real probe encode: NVENC -> VideoToolbox -> QSV -> AMF -> libx264. Decode GPU
  first, software on failure (reported). Torch: CUDA -> MPS -> CPU. One CUDA model at a
  time; log peak VRAM per pass; budget 12 GB.
- Heavy AI runs once as a cached pass on targeted ranges, never per frame in render/export.

## Testing rules
- Every new capability or runtime behaviour lands with a test that checks a known answer
  (not "it ran"). Browser/GPU tests are `@pytest.mark.slow` and still run in the gate.
- No flaky windows: diff directory listings, never "files newer than t-1 s".
- Long commands run in the background with a monitor; never pipe test output through
  `tail` (it buffers and hides progress and hangs). A test that runs for minutes is hung:
  find it (`-vv`, `--durations`), don't wait it out.

## Taste and creative license
- `SKILL.md` holds the craft rules and bans; they are requirements. The lint enforces
  the measurable ones on the exported MP4 (ADR-031, run by `review`): run it on every edit, and
  when it flags something a viewer would not, fix the rule with a measurement, not the
  edit. Look at frames before calling anything done.
- Be ambitious where it is a real visual win: type behind the subject, rack focus, optical-
  flow blur, impact frames, beat-bound motion, GSAP/CSS kinetic type, shader particles.

## Environment gotchas (this machine)
- `python` on PATH is LibreOffice's and `uv` is Sammie-Roto-2's: always `uv run`.
- Writing text from Python on Windows turns LF into CRLF: patch with `read_bytes`/
  `write_bytes` or the edit tools; restore example files with git after benchmarks.
- Complex shell heredocs with nested quotes break: write the script to the scratchpad.
- Many working-tree files are CRLF (git stores LF): a patch script must match after
  `.replace("\r\n", "\n")` and write LF back.
- Agent shells set `PYTHONDONTWRITEBYTECODE=1`: no .pyc is ever written, and every process
  recompiles torch/librosa (~10-15 s; suite 159 -> 123 s once fixed). After `uv sync`, run
  `uv run python -m compileall -q -j 0 .venv/Lib/site-packages src` once.
- ctranslate2 loads cuBLAS by bare name: `vendor.load_runtime` preloads it (PATH and
  `add_dll_directory` are not enough). The system CUDA here is 13.3; torch is cu130.
- Never put backticks in comments inside the runtime's GLSL template strings (`node --check`
  runs in the tests). SAM2 and MatAnyone2 share Hydra: `roto` resets it before each model.

## Safety
- Never modify or delete anything outside this project folder; external checkpoint folders
  are read-only sources. Never kill processes this project did not start.
- AI-tier model licenses are non-commercial (ADR-006); libraries in `[libs]` are MIT or the
  GSAP standard license (free incl. commercial).

## END-OF-TURN HANDOFF RULE (MANDATORY)
At the end of **every** turn/task, overwrite `HANDOFF.md` in place using its fixed schema
(hard cap 80 lines, no history, no appending) so a brand-new or compacted session resumes
with zero guesswork. Update `PLAN.md` when a roadmap item's state changes.
all can always be better, faster.