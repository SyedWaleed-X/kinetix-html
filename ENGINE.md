# KinetixHTML: Engine Rules

Read this before engine work (changing `src/`, `runtime/`, tests or benchmarks), after
`AGENTS.md` and before your PLAN.md card. An editing job does not need it. Moved here
verbatim from AGENTS.md on 2026-11-30 (V11-08); the old AGENTS.md is in
`docs/archive/2026-11-30_pre-diet/`.

## The twelve laws (each has a probe that can fail it; details: ARCHITECTURE.md "Laws")
Every law was paid for on 2026-11-25 by a real green light that was lying (PLAN.md ledger).
1. **Judge the artefact, not the process.** A pass, score or "done" comes from decoding the
   delivered file. (A GPU reset gave black video and `review` scored it 100.)
2. **Identity is the whole closure.** A cache key covers every input that can reach the output,
   or the thing is not cached. (Swap a PNG: the export kept the old one.)
3. **Purity is proven, not promised.** Render a frame two ways and compare bytes. (An impure
   scene exported 98 where `render_frames` showed the agent 2.)
4. **Correct or loud; never quietly wrong.** An unknown option, uniform, blend, tag or codec
   raises and names itself. Nothing degrades in silence.
5. **One writer, one log, one clock.** Every change to an edit goes through one locked,
   revisioned log. Sound is the master clock. (Two doors patching at once lost 50 of 100 edits.)
6. **Mechanical sympathy: know which unit is idle.** Compile once and keep it; never block the
   frame on the GPU; batch by state; move handles, not bytes. (28-40 s of a
   71 s showcase render was shader compilation, repeated in every fresh browser.)
7. **Data before code, one deep door.** Plain arrays, pure functions, small interfaces that hide
   a lot. A change that adds an interface should delete one.
8. **Bounded by construction.** Every wait has a deadline, every pool a cap, every cache a
   budget, every reply a size, every queue backpressure.
9. **Loopback is a public address.** Token, Host check, declared files only. An edit.html is
   untrusted code.
10. **A human's latency is a frame budget.** Input to pixel < 100 ms, playback at real time, and
    what you see and hear is what exports.
11. **Tokens are frames.** Cost = context x turns: batch calls, return pictures inline, hand
    back diffs and handles, keep state in files. Never clone an engine to change a number.
12. **Anti-fragile tests.** An escaped bug leaves behind a known-answer test, a mutation that
    test kills, and (if the world can change under us) a canary.

## Measured invariants (stronger rules: each is checked by a test or by `review`)
- **Determinism.** A frame is a pure function of (frame, code, cached assets): the same pixels
  in any render order, in a warm or a cold page. Probed on every export (ADR-109).
- **Sync, source safety, bounded context:** AGENTS.md "Invariants" (read by every agent).
- **Speed claims carry numbers.** The budgets are regression guards: beat them, never lose
  them silently. A rule that only guards a proxy (tool-list size, file length) may be traded
  when KX-COLD-20 shows the trade pays: fewer tokens or less time per edit.

| Key budget (full table: `BENCHMARKS.md`) | Budget | Now |
|---|---|---|
| One-change re-export, warm | < 1 s | 0.98 s (wolf, V11-12; main 0.85 s the same hour: the purity probe is 0.12 s of it) |
| Render, simple 1080p edit, one tab | >= 150 fps | 177-245 fps |
| Render, showcase edit, fresh browser (what a user gets) | >= 80 fps | 64 fps ae_showcase; ~44 fps the first time ever: OVER (shader-bound, V12-20) |
| Studio playback of a showcase edit | 60 fps | 4-29 fps: OVER (F-31) |
| Lyrics of an 81 s song, cold / cached | < 60 s / < 0.5 s | 37.8 s / 0.05 s |
| Any capability reply | < 4K chars | ingest of 10 clips 1.8K (V11-08; was 6.1K) |
| Full test suite, `-n 3` | < 2.5 min, all green | 2.6 min, 455 green (V11-13, 157 s; main 160 s the same day): OVER; mutants 78 of 78 |

## How we work (this loop produced every win so far)
1. **Understand.** Read the code. Search primary sources for fast-moving APIs: WebCodecs, MCP,
   SAM/MatAnyone, torch wheels, GSAP. Never guess a signature.
2. **Spike and measure** on real footage (`../wolf.mp4`, `bench/media/long/`) before building
   anything performance-critical. Spikes live in `bench/`.
3. **Find the real bottleneck.** Read `ms_per_frame`, switch parts off, repeat on fresh pages.
   GPU clocks swing ±20 %.
4. **Build the smallest real thing** behind the capability registry.
5. **Test against known truth**: synthetic clips with known cuts, beats and words; frame
   hashes; byte-level checks. Tolerances come from measured noise.
6. **Dogfood through MCP and the CLI** as an agent would. A confusing error or a 50K-char
   reply is a bug.
7. **Look at frames** and judge taste like an editor.
8. Gate green, then docs/ADR, then `HANDOFF.md`, then commit. Commits carry no co-author trailer: the user is the sole author.

## Engineering habits (measured wins worth repeating)
- **Never do work twice**: decode once, hash once, cache by content, re-render only dirty
  segments, skip the browser when nothing changed.
- **Pipelines, not round trips**: decoders fed ahead, one encoder per run, bytes streamed,
  independent passes overlapped. Neither the GPU nor the agent waits for the other.
- **Hardware has small pools**: close every `VideoFrame`; NVDEC with `-threads 1`.
- **Own the inputs to get determinism** (ADR-027): time, randomness, animation seeking.
- **Right structure, named in code**: content-addressed cache, `bisect`, `heapq`, rationals.
- **Refactor what you touch**, along the seam you are changing, with no behaviour change first.

## One capability, three doors (people and agents are both first-class)
- Every capability is ONE pure typed function in `kinetix.api`, registered once in
  `kinetix.capabilities`. That generates the CLI command (`--json` = stable output) and the
  MCP tool. Never hand-write a CLI-only or MCP-only feature.
- Primitives in, a frozen dataclass out, no printing, idempotent via the cache. Errors are
  `KinetixError(message, fix=...)`. The fix is a command or an exact line, never prose.
- **The docstring IS the agent's documentation**: when to use it, its cost, how to use the
  result, in ~6 lines with units and ranges. A new tool or field must pay for itself in agent
  tokens or time (merge it into an existing tool when it can). Replies stay small however
  long the footage is. Commands we hand back must paste-run (quote paths).

## Code: no slop (concrete bans)
- Python 3.12, ruff + ty clean. Flat modules of small pure functions and frozen dataclasses.
- **Banned structure:**
  - `Manager`/`Factory`/`Strategy`/`Handler`/`Helper`/`Utils` classes, one-method classes,
    inheritance for reuse;
  - "just in case" config objects, speculative parameters, wrappers that only rename a call;
  - `dict[str, Any]` across module boundaries.
- **Banned error handling:** `except Exception`, bare `except`, `pass` in a handler, `None`
  meaning "failed", retries without a reported reason. A fallback must say what it fell back
  from.
- **Comments explain WHY:** invariants, units, math, races, the bug that forced the line.
- **Zero hardcoded paths** (`kinetix.paths`, `KINETIX_HOME`, `KINETIX_MODELS_DIR`,
  `KINETIX_VENDOR_DIR`). Never assume Windows, NVIDIA or a drive letter. Subprocesses only
  through `kinetix.proc`. A new dependency or pin needs an ADR.

## Runtime invariants (`runtime/kinetix.js`)
- **Per frame:** record draw commands, then prepare (decode, DOM snapshot), then execute on
  one WebGL2 canvas. A segment's cache key is the hash of its frames' commands (ADR-021).
- **The runtime owns time (ADR-027).** It loads before any library; CSS/WAAPI/GSAP are seeked;
  `performance.now`, `Date.now`, rAF and `Math.random` are virtual. If natural web code
  breaks, fix the runtime.
- **Decode** is lookahead, with stale frames closed on arrival.
- **Export:** one encoder per run, an IDR per 1 s segment, byte concat + `ffmpeg -c copy`
  with explicit timestamps; every frame's slot checked from the MP4 index (ADR-098).
  Preview and export share one render path, so scrubbing equals export for a pure edit in
  Chrome >= 157. Other browsers fall back to foreignObject (F-32); sound has two paths (F-24).
- **Colour:** sources decode in their own colour space (untagged: BT.601 below 720 lines,
  BT.709 above). Exports are tagged BT.709, in the range the encoder reports writing
  (Chrome 158 hardware: full; software and older builds: limited).

## Serving and hardware (do not relitigate)
- **Serving:** edits are served on `http://127.0.0.1:<port>`, never `file://`.
- **Export browser:** system Chrome/Edge, because bundled Chromium has no H.264 encoder. The
  user's default browser may be neither (here: Opera).
- **Device choice is a real probe**, never assumed:
  - encoders: NVENC -> VideoToolbox -> QSV -> AMF -> libx264;
  - decode: GPU first, software on failure (reported);
  - Torch: CUDA -> MPS -> CPU.
- **Heavy AI** runs once as a cached pass on targeted ranges, never per frame in a render.
- **VRAM:** one CUDA model at a time in 12 GB until V12-03 lands measured residency. Log the
  peak VRAM per pass.

## Testing rules
- Every new capability or runtime behaviour lands with a test that checks a known answer, not
  "it ran". Browser and GPU tests are `@pytest.mark.slow` and still run in the gate.
- Truth that comes from copyrighted media (songs, anime) stays local in `../kinetix-work/`;
  tests that need it skip when it is absent.
- A test must be able to fail: when it guards a formula, break the formula once and watch it
  go red. Coverage is not evidence; a killed mutation is.
- No flaky windows: diff directory listings. Long commands run in the background with a
  monitor; never pipe them through `tail`.

## Environment gotchas (this machine)
- `python` on PATH is LibreOffice's, and `uv` is Sammie-Roto-2's: always `uv run`. Windows
  Python cannot open `/c/...` paths: pass `C:/...`.
- Python on Windows writes CRLF. Patch files with `read_bytes`/`write_bytes` or the edit
  tools, and match after `.replace("\r\n", "\n")`.
- Nested-quote shell heredocs break: write scripts to the scratchpad. There is no `bc`: use
  awk or Python.
- Agent shells set `PYTHONDONTWRITEBYTECODE=1`. After `uv sync`, run
  `uv run python -m compileall -q -j 0 .venv/Lib/site-packages src` once.
- ctranslate2 loads cuBLAS by bare name: `vendor.load_runtime` preloads it. The system CUDA is
  13.3; torch is cu130.
- No backticks in comments inside GLSL template strings. SAM2 and MatAnyone2 share Hydra:
  `roto` resets it.
- Open files lock exports on Windows (WinError 5): export to a new path. A folder that is any
  process's working directory cannot be renamed ("resource busy").
- **Chrome auto-updates silently, and the encoder is Chrome's.** The 158 update (2026-11-24)
  dropped VUI timing and switched to full-range colour. Every export reply names the build,
  `doctor` and the MCP server's start run a 2 s export canary: suspect the browser first
  when export tests fail with no src change.
- `import mcp` costs ~1.0 s per process.
