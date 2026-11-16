# HANDOFF (Last Updated: 2026-11-16 02:10)

- **Phase / Milestone:** M0, M1 done. M2 open contract + GLSL toolkit done (ADR-021/022).
  M3 core done incl. audio. Next: warm Chrome (sub-second re-edits), then M4 roto.
- **Active Goal:** Keep one Chrome page per edit alive inside `kinetix mcp` / `preview` so a
  one-change re-export is < 1 s end to end (today ~2.8 s, ~2 s of it is browser start-up).

- **Environment Status:** `kinetix doctor` all tiers OK (torch 2.11.0+cu130 CUDA, hardware
  H.264 WebCodecs). Chrome 157.0.8103.52 + Edge 157; HTML-in-Canvas on by default.
  Playwright's bundled Chromium not installed (not needed). Whisper runs on CPU
  (ctranslate2 cannot load `cublas64_12.dll`). Test clip: `../wolf.mp4`.

- **Last Verified Command & Result:**
  - Full gate `ruff check` + `ruff format --check` + `ty check` + `pytest` -> clean, **57 passed** (44 s).
  - `bench/bench_post.py ../wolf.mp4`: baseline 198 fps; dirblur 196, zoomblur 200, chroma 200,
    halation 205, grade+vignette+grain 200, ink+halftone 211, speedlines 209, 5-effect chain
    203 (1080p60 + HW encode). Shading is free; decode/encode is the ceiling.
  - `kinetix export examples/wolf` (rebuilt on the toolkit): 600 frames + AAC, 194 fps, 5.1 s;
    a CSS + timing tweak re-rendered 4 of 5 segments (segment 0 untouched, correctly).

- **Files Changed This Turn (paths + 5-word role):**
  - `src/kinetix/runtime/glsl/*.glsl` — 11 effect files, `kx_*` functions
  - `src/kinetix/runtime/kinetix.js` — auto-include, texc, pulse/shake, mount fix
  - `src/kinetix/project.py` — serves runtime + typed GLSL library
  - `examples/wolf/edit.html` — rebuilt on toolkit, velocity motion blur
  - `tests/test_toolkit.py` — compile-all, includes, helpers, regression
  - `bench/bench_post.py` — per-effect cost + frames to inspect
  - `SKILL.md`, `PLAN.md`, `DECISIONS.md`, `ARCHITECTURE.md` — toolkit docs, ADR-022

- **Locked Invariants / Gotchas Discovered:**
  - Sampling past the picture edge returns transparent -> dark/cyan borders. Shaders that
    sample around a pixel must use `texc()` (clamped); the toolkit does.
  - A script-only edit page runs before `<body>` exists: the runtime mounts on
    DOMContentLoaded and `ready` waits for it plus `document.fonts.ready`.
  - `K.shake` default speed 0.18 (~11 Hz at 60 fps); 0.35 measured 7.3 px/frame jumps = jitter.
  - HTML-in-Canvas: texture size = `ceil(getElementImageDefaultSize)` or the upload fails silently.
  - Earlier: proxy frames carry their own SPS/PPS; NVENC intra `-tune ll`; NVDEC `-threads 1`;
    MCP surfaces only `ToolError`; always `uv run`; write patch scripts with Write, not heredocs.

- **Exact Next 1–3 Steps:**
  1. Warm Chrome: a small session object (one browser, one page per edit, reloaded when the
     edit's fingerprint changes) owned by `kinetix mcp` and `preview`; `export`/`render_frame`
     use it when present. Spike first: time reload+plan+1 dirty segment on the warm page.
  2. M4 roto: `kinetix rotoscope <clip> --range a:b --prompt box|text` -> cached matte proxy
     (SAM2.1 B+ mask -> MatAnyone2), exposed as `k.video(matte)`; depth-sandwiched type in the
     wolf example. Unload CUDA models between stages; log peak VRAM.
  3. `kinetix lint-edit` over recorded commands + analysis (ADR-015); real benchmark vs HyperFrames.

- **Open questions for the user:** none blocking.

- **Read On Demand:** `ARCHITECTURE.md` | `PLAN.md` | `DECISIONS.md` | `SKILL.md`
