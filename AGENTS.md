# KinetixHTML — Agent Rules

Local-first, open-source, single-HTML, After-Effects-grade video editor + AI roto/VFX studio
+ zero-PNG GPU exporter. **Start every session by reading `HANDOFF.md`.** Read
`ARCHITECTURE.md`, `PLAN.md`, `DECISIONS.md` on demand; read `SKILL.md` before making any edit.

Make the best decisions that will elevate all three: the user experience (UX), developer experience (DX), and agent experience (AX) always, without breaking anything

## Commands
- Install: `uv sync` (core, seconds) · AI tiers: `uv sync --extra roto|audio|all`
- Health: `uv run kinetix doctor` (`--quick`, `--json`) · Capabilities: `uv run kinetix --help`
- Vendor: `uv run kinetix setup-vendor` · Weights: `uv run kinetix models --from <dir>`
- Gate: `uv run ruff check . && uv run ruff format --check . && uv run ty check && uv run pytest`

## One capability, three doors (humans + agents are both first-class)
- Every capability (`probe`, `preview_proxy`, `analyze`, `ingest`, `inspect_frame(s)`,
  `new_edit`, `render_frame`, `export` — dirty segments only — then `rotoscope`, `depth`)
  is ONE pure typed function in `kinetix.api`, registered once in
  `kinetix.capabilities`. The registry generates both the CLI command (`--json` = stable
  machine output) and the MCP tool (`kinetix mcp`, stdio + Streamable HTTP). Never hand-write
  a CLI-only or MCP-only feature; never let the two outputs differ.
- Capability functions: primitives in, frozen dataclass out, no printing, no global state,
  idempotent via the content-addressed cache. Errors are `KinetixError` with a `fix` line.

## Code: no slop (concrete bans)
- Python 3.12, ruff + ty clean. Flat modules of small pure functions and frozen dataclasses.
- BANNED: `Manager`/`Factory`/`Strategy`/`Handler`/`Helper`/`Utils` classes, one-method
  classes, inheritance for reuse, config objects passed "just in case", speculative
  parameters, wrappers that only rename a call, `dict[str, Any]` across module boundaries.
- BANNED: `except Exception`, bare `except`, `pass` in a handler, returning `None` to mean
  "failed", retry loops without a reported reason. A fallback must say what it fell back from.
- Right structure for the job, named in the code: content-addressed SHA-256 cache (derived
  assets), interval tree / sorted starts + `bisect` (layers active at frame f), `heapq`
  (top-k peaks, event scheduling), ring buffer (decoded-frame window), rationals for time.
  If a list scan is O(n) per frame at 60 fps, it is the wrong structure.
- Comments explain WHY: invariants, units, math, races, the bug that forced the line.
  Never narrate what the next line does. No banner comments, no changelog comments.
- Zero hardcoded paths (`kinetix.paths`, `KINETIX_HOME`, `KINETIX_MODELS_DIR`). Never assume
  Windows, NVIDIA or a drive letter. Subprocesses only through `kinetix.proc`.
- Only `uv` in this project's `.venv`. New dependency or pin bump => an ADR in `DECISIONS.md`.

## Taste: we create beauty, not slop
- `SKILL.md` holds the visual/editing craft rules and bans. They are requirements, not
  suggestions; the M2 `kinetix lint-edit` taste linter enforces the measurable ones
  (off-beat cuts, uniform easing, opacity-only entrances, banned palettes).

## Speed invariant
- Heavy AI (SAM, MatAnyone2, depth, Whisper, librosa) runs **once** as a cached asset pass on
  targeted clip intervals — never inside per-frame HTML rendering or export.
- One CUDA model resident at a time: `del model; gc.collect(); torch.cuda.empty_cache()`
  between stages. Budget 12 GB VRAM; log peak VRAM per pass.
- Frames never round-trip through PNG in preview or export (`inspect_frame` is the one
  deliberate exception: it exists so agents can look at a frame).

## Determinism invariant
- An edit is open code (HTML/CSS/JS/GLSL) against `runtime/kinetix.js`; no preset schema.
  The runtime owns time (ADR-027): CSS/WAAPI/GSAP are seeked, rAF/now/Date/random are
  virtual, so authors write ordinary web motion. It records draw commands, then renders
  them: same frame => same pixels; a segment's key is the hash of its commands (ADR-021).
- Live preview and export call the same render path. No second code path.
- Export segments are independent Annex B streams: only segments whose commands changed
  re-render; the rest is byte-concatenated and muxed with `ffmpeg -c copy`.

## Serving invariant (do not relitigate)
- An edit folder is **served by the tiny loopback server in `kinetix.serve`
  (`http://127.0.0.1:<port>`) — never `file://`.** WebCodecs, SharedArrayBuffer
  and `fetch()` need a secure context; `file://` burns hours on CORS/secure-context errors.
- Export drives system Chrome/Edge (`channel="chrome"`): bundled Chromium has no H.264 encoder.

## Hardware fallbacks
- Encoder chosen by a real probe encode: NVENC -> VideoToolbox -> QSV -> AMF -> libx264.
  Decode: GPU first, software on failure (reported). Torch: CUDA -> MPS -> CPU.

## Verification & search rule
- Search primary sources before using an unfamiliar or fast-moving API (WebCodecs,
  MCP SDK, SAM 3.x, torch wheels). Do not guess signatures.
- A milestone passes only with `pytest` green + real `ffprobe` evidence + a measured timing.
  Report numbers, not adjectives. Say plainly what was not run or not verified.
- Speed claims against other tools need our own benchmark on the same clip (M5), not vibes.
- **Spike before building:** anything performance-critical or architecturally new gets a small
  measured benchmark on real footage first (`bench/`, `wolf.mp4`). Build only on numbers.

## Creative license
- The editor is never the bottleneck: if the web code a model writes naturally (GSAP, CSS,
  WAAPI, three.js, Lottie, canvas) does not just work frame-exact and fast, that is a runtime bug.
- Be ambitious where it is a real visual win: depth-sandwiched type, optical-flow directional
  blur, impact frames, beat-bound uniforms, halation + grain, a live scrubber in `edit.html`.
- Constraint: every effect is a pure function of (frame, the edit's code, cached assets).

## Safety
- Never modify or delete anything outside this project folder; external checkpoint folders
  are read-only sources. AI-tier model licenses are non-commercial (`DECISIONS.md` ADR-006).

## END-OF-TURN HANDOFF RULE (MANDATORY)
At the end of **every** turn/task, overwrite `HANDOFF.md` in place using its fixed schema
(hard cap 80 lines, no history, no appending) so a brand-new or compacted session resumes
with zero guesswork. Update `PLAN.md` checkboxes when a milestone state changes.
