# HANDOFF (Last Updated: 2026-11-15 19:00)

- **Phase / Milestone:** M0 + M1 complete. M2/M3 walking skeleton works end to end
  (TIMELINE -> WebGL2 engine -> live player -> WebCodecs export -> dirty-segment re-export).
  Next: widen M2 (video layers, text, effects, `lint-edit`).
- **Active Goal:** Add frame-exact video layers over the all-intra proxy, keeping every new
  layer type inside the already-tested preview == export pipeline (ADR-018).

- **Environment Status:** `uv sync --extra all` done. `kinetix doctor`: all five tiers OK
  (torch 2.11.0+cu130 CUDA on RTX 3060, hardware H.264 WebCodecs in headless Chrome 157).
  Whisper runs on CPU: ctranslate2 cannot load `cublas64_12.dll` (reported in `notes`).

- **Last Verified Command & Result:**
  - `uv run pytest tests/test_m2.py` -> 15 passed (5.1 s). Full suite last ran at 42 passed
    BEFORE the M2 files were added; **full gate (ruff, ty, whole pytest) NOT re-run after M2**
    — run it first thing.
  - `uv run python bench/bench_export.py`: WebCodecs hardware 271 fps @1080p (600/600 frames
    decode), software 74 fps, readPixels 185 fps, CDP screenshot JPEG 17 fps / PNG 2.2 fps.
  - `kinetix export examples/hello.json`: 360 frames 1080p60 at 222 fps, 4.6 s total;
    ffprobe h264 High, 3 I + 357 P, no B-frames. Unchanged re-export 0.17 s (0 segments).
    One-keyframe edit: 1 of 3 segments re-rendered, 2.5 s (about 2 s is Chrome start-up).

- **Files Changed This Turn (paths + 5-word role):**
  - `src/kinetix/engine/engine.js` — deterministic WebGL2 compositor + player
  - `src/kinetix/engine/shaders/grain_field.glsl` — first shader, header-declared uniforms
  - `src/kinetix/timeline.py` — strict validation, segment dirty-state
  - `src/kinetix/edit.py` — builds single self-contained edit.html
  - `src/kinetix/export.py` — segment plan, render, byte-splice
  - `src/kinetix/serve.py`, `browser.py` — PUT sink, shared page opener
  - `bench/bench_export.py`, `bench/export_spike.html` — export-path benchmark
  - `DECISIONS.md` — ADR-002/008 measured, ADR-017/018 added

- **Locked Invariants / Gotchas Discovered:**
  - Each segment uses a fresh `VideoEncoder` => independent Annex B stream; splice = byte
    concat + `ffmpeg -f h264 -framerate n/d -c copy`. Mediabunny is no longer needed.
  - Segment cache key hashes only the keyframes bracketing the segment (`timeline._bracketing`),
    plus engine + shader source hash. Never widen it without a test.
  - Shader `.glsl` first line `// uniforms: a b` is the single source for engine and validator.
  - NVENC all-intra needs `-tune ll`; NVDEC needs `-threads 1` before `-i`.
  - MCP SDK v2: only `ToolError` messages reach the agent.

- **Exact Next 1–3 Steps:**
  1. Run the full gate; fix anything in the new M2 files; update `PLAN.md` checkboxes,
     `ARCHITECTURE.md` (export path, module table) and `SKILL.md` (build_edit/export rows,
     `export` subsumes `segment_reedit`); commit.
  2. Video layers: emit the proxy also as Annex B + frame byte-offset index so the page
     fetches one frame by Range and decodes it with `VideoDecoder` (no demuxer); add asset
     hashes to the segment key; export test with a real clip.
  3. Sub-1 s dirty re-edit needs a warm browser (keep Chrome alive in the MCP server /
     preview process); then `kinetix lint-edit` (ADR-015), text layers, audio mux.

- **Read On Demand:** `ARCHITECTURE.md` | `PLAN.md` | `DECISIONS.md` | `SKILL.md`
