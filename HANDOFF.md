# HANDOFF (Last Updated: 2026-11-16 00:40)

- **Phase / Milestone:** M0, M1 done. M2 pivoted to the open edit contract (ADR-021) and its
  core is done; M3 core done incl. audio mux. Next: AE shader toolkit, then warm Chrome.
- **Active Goal:** Give agents a library of copy-pasteable, well-crafted GLSL snippets
  (directional blur from flow, halation, grain, impact invert, camera impulse) + recipes.

- **Environment Status:** `kinetix doctor` all tiers OK (torch 2.11.0+cu130 CUDA, hardware
  H.264 WebCodecs). System Chrome 157.0.8103.52 + Edge 157 present; HTML-in-Canvas on by
  default, no flag. Playwright's bundled Chromium is NOT installed (not needed: it lacks H.264).
  Whisper runs on CPU (ctranslate2 cannot load `cublas64_12.dll`). Test clip: `../wolf.mp4`.

- **Last Verified Command & Result:**
  - Full gate `ruff check` + `ruff format --check` + `ty check` + `pytest` -> clean, **52 passed** (60 s).
  - `bench/bench_html.py`: DOM upload 0.02 ms; dynamic DOM + encode 59 fps paced vs **200 fps**
    with `--disable-frame-rate-limit --disable-gpu-vsync`; 200/200 snapshots frame-exact;
    foreignObject fallback ~100 fps.
  - `bench/bench_plan.py ../wolf.mp4 20`: 20-min 60 fps edit planned in **0.22 s** (3 µs/frame).
  - `kinetix export examples/wolf`: 600 frames 1080p60 + AAC, 193 fps, 5.4 s; unchanged
    re-export **0.52 s, no browser**; one late keyframe change: 1 of 5 segments, 2.8 s.

- **Files Changed This Turn (paths + 5-word role):**
  - `src/kinetix/runtime/kinetix.js` — SDK, recorder, renderer, player, export hooks
  - `src/kinetix/runtime/template.html` — scaffold for `new-edit`
  - `src/kinetix/project.py` — hosts edit folders, builds proxies
  - `src/kinetix/export.py` — plan, dirty render, splice, audio mux
  - `src/kinetix/api.py`, `capabilities.py`, `cli.py`, `serve.py` — new_edit/render_frame, handlers
  - deleted: `timeline.py`, `edit.py`, `assets.py`, `engine/`, JSON examples + their tests
  - `examples/wolf/edit.html`, `tests/test_edit.py` — real edit; contract tests
  - `bench/bench_html.py`, `bench/bench_plan.py`, docs — spikes; ADR-020/021

- **Locked Invariants / Gotchas Discovered:**
  - HTML-in-Canvas upload size must be `ceil(getElementImageDefaultSize)`: a texture one pixel
    short makes `texElementSubImage2D` fail with GL_INVALID_VALUE and the layer silently
    vanishes. The runtime now checks `gl.getError()` after every upload and throws.
  - DOM snapshots refresh once per rendering update; without the two Chrome flags export of
    dynamic DOM is capped at ~60 fps.
  - GLSL grain: `fract(sin(...))` + `frame * c` offsets band diagonally; use the sin-free hash
    with a hashed frame offset (see template).
  - Segment key = hash of recorded commands; a comment-only edit re-renders nothing, but the
    browser still opens to plan (~1.7 s). Opaque canvases need `{ key }`.
  - Earlier: proxy frames carry their own SPS/PPS; NVENC intra needs `-tune ll`; NVDEC
    `-threads 1`; MCP surfaces only `ToolError`; always `uv run`.

- **Exact Next 1–3 Steps:**
  1. Spike then build `runtime/snippets/*.glsl` (directional blur along `flow_dir_deg`,
     halation, grain, impact invert, chromatic split) + `K.snippet(name)` to inline them;
     measure fps cost at 1080p; render-frame each and look; add recipes to SKILL.md.
  2. Warm Chrome: keep one browser/page per edit alive inside `kinetix mcp` / `preview` and
     reuse it for plan + export (target: one-change re-edit < 1 s; today 2.8 s).
  3. Then M4 roto (MatAnyone2 mattes as a `k.video` matte layer -> depth-sandwiched type),
     `kinetix lint-edit`, and the real benchmark vs HyperFrames on the same edit.

- **Open questions for the user:** none blocking. The JSON-timeline engine was deleted, not
  kept as a second path (git history has it at `f4561ae`).

- **Read On Demand:** `ARCHITECTURE.md` | `PLAN.md` | `DECISIONS.md` | `SKILL.md`
