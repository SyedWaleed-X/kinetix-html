# HANDOFF (Last Updated: 2026-11-16 23:40)

- **Phase / Milestone:** M0-M3 done (open contract, toolkit, ingest, warm < 1 s re-edits).
  M4 roto + depth done (type behind the subject; rack focus + depth fog). Next: long videos.
- **Active Goal:** Agent drops clips in a folder -> `ingest` -> writes a bespoke edit.html ->
  looks at its frames -> exports fast. Cached AI passes: `rotoscope` (mattes), `depth`.
  Next: parallel segment rendering + a real 20-minute clip end to end.

- **Environment Status:** `kinetix doctor` all tiers OK (torch 2.11.0+cu130 CUDA, hardware
  H.264 WebCodecs, Chrome 157 with HTML-in-Canvas). Vendor now also pins
  VideoDepthAnything @ 4f5ae231 + `video_depth_anything_vits.pth` (downloaded, sha256-checked).
  Whisper runs on CPU (ctranslate2 cannot load `cublas64_12.dll`). Test media: `../wolf.mp4`;
  `examples/montage/clips/` (gitignored). `examples/wolf/wolf.{matte,depth}.mp4` are
  gitignored; regenerate with the commands in the edit's comments.

- **Last Verified Command & Result:**
  - Full gate `ruff check` + `ruff format --check` + `ty check` + `pytest` -> clean, **103 passed**
    (incl. real SAM2 + MatAnyone2 and Video-Depth-Anything runs).
  - `kinetix depth ../wolf.mp4 --out examples/wolf/wolf.depth.mp4`: 241 frames in 17.8 s,
    **22 fps, 3.5 GB peak VRAM**, shimmer 1.06x the picture's (DA-V2-Small: 2.03x).
  - `kinetix export examples/wolf` (rack focus + fog + matte, 3 decoders): 600 frames 1080p60
    at **94.7 fps**, 8.6 s cold.
  - Fused attention vs vendored attention: max abs diff 1e-7 (11 -> 22 fps, 7.1 -> 3.5 GB).

- **Files Changed This Turn (paths + 5-word role):**
  - `src/kinetix/depth.py` — streamed VDA windows, per-shot depth
  - `src/kinetix/runtime/glsl/depth.glsl` — kx_focus, kx_depthfog, kx_coc, kx_depth
  - `src/kinetix/api.py`, `capabilities.py` — `depth` capability (api.depth_pass)
  - `src/kinetix/proxy.py` — rgb_blocks, gray_video_command (shared, from roto)
  - `src/kinetix/vendor.py` — require_tier(repos, models, fix) shared
  - `src/kinetix/roto.py` — uses shared helpers; writable frames
  - `src/kinetix/cli.py` — escape Rich markup in help/errors
  - `examples/wolf/edit.html` — rack focus to wolf, depth fog
  - `vendor.toml`, `pyproject.toml`, `uv.lock` — VDA pin, weights, easydict
  - `tests/test_depth.py`, `tests/test_toolkit.py` — fake-model windowing, GLSL compile
  - `bench/depth_spike.py`, `bench/vda_spike.py` — DA-V2 vs VDA measurements
  - docs: SKILL (depth row, recipe), ARCHITECTURE, PLAN, DECISIONS ADR-025

- **Locked Invariants / Gotchas Discovered:**
  - Depth is normalised per shot over +-15 frames: values compare within a shot only.
  - Per-pixel 2.5D parallax warps ghost silhouettes (soft depth edge vs sharp image edge),
    even with a fixed-point inverse: rejected; parallax = move matte-cut layers.
  - DoF must gather over the full max radius with per-tap reach (scatter-as-gather);
    gathering within the pixel's own radius draws a bright rim round blurred dark subjects.
  - Vendored VDA attention is monkeypatched to `F.scaled_dot_product_attention` at load
    (no xformers on Windows). VDA's repo has a top-level `utils` package on sys.path.
  - Typer/Rich parse `[...]` in docstrings as markup: CLI help is escaped centrally.
  - Running code from a fresh clone in the scratchpad is refused: vendor via `vendor.toml`.
  - Earlier: Session thread for all browser work; cache locks + unique temps; Hydra reset in
    roto; no backticks in runtime GLSL comments; 20 Hz drop grid; LF/CRLF via git restore.

- **Exact Next 1–3 Steps:**
  1. Long videos: render segments in 2-3 pages in parallel (measure 1 vs 2 vs 3 pages);
     then ingest + export a real 20-minute clip end to end; measure every stage.
  2. Matte quality: re-seed for objects entering later (SAM2 video predictor or keyframe
     re-clicks); layer parallax recipe from mattes.
  3. `lint-edit` taste linter, then the real benchmark against HyperFrames (ADR-002).

- **Open questions for the user:** none blocking.

- **Read On Demand:** `ARCHITECTURE.md` | `PLAN.md` | `DECISIONS.md` | `SKILL.md`
