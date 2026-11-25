# KinetixHTML: Agent Rules

KinetixHTML is a local-first video editor where **an edit is code and data**: an `edit.html`
(HTML/CSS/JS/GLSL, rendered frame-exact on the GPU) reading `timeline.json`, fed by cached AI
passes.

**North star:** drop clips in a folder and an agent, or a person, makes an After-Effects-grade
edit fast. Its sync is right by construction and its quality is verified, not hoped. The
editor is never the bottleneck. Every decision should raise UX, DX and AX together.

## Start of every session
1. Read `HANDOFF.md`.
2. Pick the path for this session:
   - Engine work: read your chunk's card in `PLAN.md` (the protocol is at its top) and only
     the files that card lists.
   - A job done WITH the editor (an edit, lyrics, split, roto): read `WORKFLOW.md` and write
     your plan before the first tool call.
3. Everything else is on demand:

| Doc | Read when | Update when |
|---|---|---|
| `HANDOFF.md` | always, first | every turn (overwrite, <= 60 lines) |
| `PLAN.md` | engine work: the protocol + your card only | a card starts, lands or moves |
| `WORKFLOW.md` | before any job done with the editor | a stage, recipe or folder rule changes |
| `EDIT_PLAYBOOK.md` | its Card before making or judging an edit; sections on demand | a craft rule earns or loses its place |
| `SKILL.md` | writing edit code (SDK, bans) | SDK or taste rules change |
| `ARCHITECTURE.md` | before touching a module you don't know | data flow, module or format changes |
| `DECISIONS.md` | its index (top) before relitigating anything | a decision, dependency or pin changes |
| `BENCHMARKS.md` | before claiming speed; the full budget table | a budget or render-path number changes |
| `resources.md` | before any network fetch | a provider, rule or licence fact changes |
| `docs/archive/` | history: earlier plans and docs, word for word | before restructuring a doc (copy it there first) |

## Commands
- **Install:** `uv sync`. AI tiers: `uv sync --extra roto|audio|all`. GPU whisper on Windows:
  `uv run kinetix models --download`.
- **People:** `uv run kinetix studio`, or `KinetixStudio.bat` / `.command`.
- **Health:** `uv run kinetix doctor [--quick] [--json]`. Capabilities: `uv run kinetix --help`.
- **Vendor and weights:** `uv run kinetix setup-vendor`, then
  `uv run kinetix models --from <dir>` or `--download`.
- **Gate:** `uv run ruff check . && uv run ruff format --check . && uv run ty check && uv run pytest -n 3`
  (~2 min; real GPU and browser tests). For one test, drop `-n 3`.
- **Dogfood as an agent:** start `uv run kinetix mcp --http --port 8765`, then call
  `uv run python bench/mcp_call.py <tool> '<json>'`.
  - Each call pays a 1.1 s client start (V11-08 removes it).
  - Restart the server after code changes.
- **Cold agent benchmark (milestones only):** `bench/cold_edit/README.md` (KX-COLD-20).

## The bar: god-tier is the floor
- **Best tool first, not the first tool that runs.**
  - Inventory what is already here: this editor, `models/`, `~/.cache/huggingface`,
    `.kinetix-cache/`, installed libraries. Pick by measured quality for this job.
  - If something clearly better is one download away, get it (`resources.md`) and say so.
  - When two tools disagree, run both and reconcile against known truth.
- **Verify every claim with a measurement or a picture, at every step.**
  - Hits come from the audio, words from the vocal stem, loudness from the file.
  - Look at every frame of anything tracked or timed to a word, using full-size frames for
    positions.
  - Run `review` after each build. An unmeasured number is a guess: label it.
- **Masterclass, not bloat.** The simplest correct approach, done exactly.
- **The user's ear and eye outrank every model.** When they say a word or a timing is wrong,
  they are right: find out why the tool missed it and fix the method.

## Measured invariants (stronger rules: each is checked by a test or by `review`)
- **Determinism.** A frame is a pure function of (frame, code, cached assets). The same frame
  gives the same pixels in any render order.
- **Sync.**
  - Type is visible on its word's vowel onset, ±1 frame.
  - Cuts land within ±1 frame of the edit's measured grid.
  - Words on screen are the confirmed lyrics, never unchecked ASR.
  - `review` reports all three (V11-01).
- **Source safety.**
  - Never write into a user's source folders (their footage drives).
  - Derived media goes to the cache or the edit folder (ADR-094).
  - Originals are never moved, renamed, re-encoded or deleted.
- **Bounded context.**
  - Capability replies stay under 4K chars.
  - The docs an agent must read before its first editing call stay under 30K chars.
  - Images are sized for tokens: a 1080p image costs ~2.7K tokens.
- **Speed claims carry numbers.** The budgets are regression guards: beat them, never lose
  them silently. A rule that only guards a proxy (tool-list size, file length) may be traded
  when KX-COLD-20 shows the trade pays: fewer tokens or less time per edit.

| Key budget (full table: `BENCHMARKS.md`) | Budget | Now |
|---|---|---|
| One-change re-export, warm | < 1 s | 0.63 s (wolf, Chrome 158, V11-00) |
| Render, simple 1080p edit, one tab | >= 150 fps | 177-245 fps |
| `review` after one change, 5-min edit, warm | < 3 s | 2.30 s |
| Draft, warm (60 s, six clips) | < 1 s | 0.33 s |
| Lyrics of an 81 s song, cold / cached | < 60 s / < 0.5 s | 37.8 s / 0.05 s |
| Rotoscope / depth / flow at 720p | >= 8 / >= 20 / >= 15 fps | 6.2-10 / 17-22 / 19 fps |
| Any capability reply | < 4K chars | ingest of 7-9 clips 4.7-5.4K: OVER |
| Full test suite, `-n 3` | < 2.5 min, all green | 1.9 min, 316 green (Chrome 158, V11-00) |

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
8. Gate green, then docs/ADR, then `HANDOFF.md`, then commit with the attribution trailer.

## Engineering principles (each one paid for by a measured bug or win)
- **Never do work twice.** Decode once, hash once, cache every derived asset by content,
  re-render only dirty segments, skip the browser when nothing changed.
- **Pipelines, not round trips.** Keep decoders fed ahead, one encoder per run, stream bytes,
  overlap independent passes. The GPU should not wait for the agent, and the agent should
  not wait for the GPU.
- **Bounded everything.** RAM (stream in blocks), VRAM (log the peak per pass), responses
  (windows, caps, `truncated`), per-frame work (O(1) or O(log n)).
- **Hardware has small pools.** Close every `VideoFrame`; NVDEC with `-threads 1`; one encoder
  per tab.
- **Own the inputs to get determinism.** The runtime owns time, randomness and animation
  seeking (ADR-027).
- **Right structure for the job, named in code**: a content-addressed cache, `bisect` over
  sorted starts, `heapq` for top-k, rationals for time.
- **Refactor what you touch.** Split a god module (`api.py`, `kinetix.js` `edit()`,
  `studio.html`) along the seam you are changing, with no behaviour change first.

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
  Preview and export share one render path: scrubbing equals export frame for frame.
- **Colour:** sources decode in their own colour space (untagged: BT.601 below 720 lines,
  BT.709 above). Exports are tagged BT.709, in the range the encoder reports writing
  (Chrome 158 hardware: full; software and older builds: limited).

## Serving and hardware (do not relitigate)
- **Serving:** edits are served on `http://127.0.0.1:<port>`, never `file://`.
- **Export browser:** system Chrome/Edge, because bundled Chromium has no H.264 encoder.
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
- No flaky windows: diff directory listings. Long commands run in the background with a
  monitor; never pipe them through `tail`.

## Taste and creative licence
- `SKILL.md` bans and `EDIT_PLAYBOOK.md` §15 are requirements. The lint enforces the
  measurable ones. When it flags what a viewer would not notice, fix the rule with a
  measurement, not the edit.
- Be bold where it is a real visual win and the lyric, story or beat motivates it: type behind
  the subject, rack focus, flow blur, impact frames, 3D type. Per-shot gimmicks are banned;
  signature moments are welcome.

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

## Safety
- Never modify or delete anything outside this project folder and `../kinetix-work/`.
  External checkpoint folders and the user's footage drives are read-only.
- Never kill processes this project did not start.
- Never commit copyrighted media or lyrics.
- AI-tier model licences are non-commercial (ADR-006). Libraries in `[libs]` are MIT or the
  GSAP standard licence.

## END-OF-TURN HANDOFF RULE (MANDATORY)
At the end of **every** turn, overwrite `HANDOFF.md` in place using its fixed schema (<= 60
lines, no history) so a fresh session resumes with zero guesswork. Update `PLAN.md` when a
card's state changes.

An editing job done for the user keeps its state in its edit folder's `README.md`; HANDOFF.md
gets one line pointing there. A benchmark run touches neither.
