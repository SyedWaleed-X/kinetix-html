# HANDOFF (Last Updated: 2026-11-17 03:10)

- **Phase / Milestone:** M0-M4 done (open contract, toolkit, ingest, warm re-edits, roto,
  depth). Long footage verified end to end on a real 20-minute clip via MCP (ADR-026).
- **Active Goal:** Agent drops clips in a folder -> `ingest` -> writes a bespoke edit.html ->
  looks at its frames -> exports fast, at any length. Next: matte quality, lint-edit,
  the HyperFrames benchmark, then parallel ingest of many clips.

- **Environment Status:** `kinetix doctor` all tiers OK (torch 2.11.0+cu130, hardware H.264
  WebCodecs, Chrome 157). Whisper on CPU (no `cublas64_12.dll`). Test media: `../wolf.mp4`;
  `examples/montage/clips/` and `bench/media/` (both gitignored). Long clip: rebuild with the
  two ffmpeg commands in ADR-026's context (3 test clips + music, looped to 1200 s, 1080p30).
  Dogfood loop: `uv run kinetix mcp --http --port 8765` then `bench/mcp_call.py <tool> '<json>'`
  (restart the server after code changes: it keeps running the old code).

- **Last Verified Command & Result:**
  - Via MCP on the 20-min clip: cold `ingest` **75.6 s** (was 185), response 1.5K chars (was
    54K); windowed `analyze` 0.1 s / 2.1K chars; `export` of a 36000-frame 1080p30 edit
    **259 s, 149.5 fps** (was 612 s / 64.7), 1200.000 s output with audio, frames checked by
    sheet; `inspect_frames` on the export 0.37 s (was 58 s).
  - `bench/bench_parallel.py` (30 s slice): 1 tab 181 fps, 2-3 tabs ~198 fps -> rejected.
  - Full gate: ruff/ty clean, **115 passed in 76 s** (slowest: real depth run 17 s, roto 8 s).
    A 20-min hang was a decoder bug the suite caught (see gotchas), not a slow suite.

- **Files Changed This Turn (paths + 5-word role):**
  - `src/kinetix/proxy.py` — motion thumb output; cached_proxy lookup
  - `src/kinetix/eyes.py` — reads thumb, not proxy
  - `src/kinetix/api.py` — windowed analyze; ears overlap; seek inspect
  - `src/kinetix/sheet.py` — tiles from proxy or seeking
  - `src/kinetix/project.py` — proxy height follows edit height
  - `src/kinetix/runtime/kinetix.js` — lookahead decode; one encoder/run
  - `src/kinetix/mcp_server.py` — compact text; current agent instructions
  - `tests/test_m1.py`, `test_edit.py`, `test_ingest.py` — thumb, seek, segments, windows
  - `bench/mcp_call.py`, `bench_parallel.py`, `eyes_parallel_spike.py` — dogfood + spikes
  - docs: DECISIONS ADR-026, PLAN M3, SKILL loop, ARCHITECTURE

- **Locked Invariants / Gotchas Discovered:**
  - Any capability response must stay bounded for 20-minute footage: window + cap 400 +
    `truncated`, counts for the whole clip. Measure response size via MCP for new tools.
  - Every export segment must open AUD, SPS, PPS, IDR (one encoder per run forces an IDR
    per segment; `test_export_is_frame_exact...` checks real files).
  - Decode is lookahead: never reintroduce a per-frame `flush()`. Outputs below the requested
    frame are closed on arrival and forward jumps skip straight to k (every proxy frame is an
    IDR): held VideoFrames exhaust the hardware pool and then `flush()` never returns.
  - Seeking a CFR file: aim a quarter frame early (`sheet.seek_time`). VFR -> build the proxy.
  - A long-lived MCP server runs the code it started with; restart it to test changes.
  - Earlier: Session thread for browser work; cache locks; Hydra reset; no backticks in GLSL
    comments; 20 Hz drop grid; depth per shot +-15 frames; scatter-as-gather DoF.

- **Exact Next 1–3 Steps:**
  1. Matte quality: re-seed for objects entering later (SAM2 video predictor or keyframe
     re-clicks); a layer-parallax recipe from mattes; test via MCP `rotoscope`.
  2. `lint-edit` taste linter (ADR-015) as a capability; then the real HyperFrames benchmark
     (ADR-002) on the same clip.
  3. Ingest of many clips: spike 1 vs 2 workers (NVENC is one chip; overlap CPU passes).

- **Open questions for the user:** none blocking.

- **Read On Demand:** `ARCHITECTURE.md` | `PLAN.md` | `DECISIONS.md` | `SKILL.md`
