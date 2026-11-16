# HANDOFF (Last Updated: 2026-11-16 07:30)

- **Phase / Milestone:** M0-M3 done (open contract, toolkit, ingest, warm < 1 s re-edits).
  M4 roto done (type behind the subject); next: depth pass, then long-video speed.
- **Active Goal:** Agent drops clips in a folder -> `ingest` -> writes a bespoke edit.html ->
  looks at its frames -> exports fast. Rotoscoping works; next: a cached depth pass
  (DA-V2-Small) for depth fog / parallax, then parallel rendering for 20-minute videos.

- **Environment Status:** `kinetix doctor` all tiers OK (torch 2.11.0+cu130 CUDA, hardware
  H.264 WebCodecs, Chrome 157 with HTML-in-Canvas). Whisper runs on CPU (ctranslate2 cannot
  load `cublas64_12.dll`). Test media: `../wolf.mp4`; `examples/montage/clips/` (gitignored:
  wolf.mp4, example_dance.mp4, example_bunny.mp4 from Sammie-Roto-2/examples, music.m4a =
  wolf's audio).

- **Last Verified Command & Result:**
  - Full gate `ruff check` + `ruff format --check` + `ty check` + `pytest` -> clean, **87 passed**
    (incl. a real SAM2 + MatAnyone2 run).
  - `kinetix rotoscope ../wolf.mp4 "0.44,0.35;0.42,0.68;0.62,0.52" --start 70 --end 215`:
    145 frames in 29 s (8.4 fps, 1.1 GB peak VRAM, SAM score 0.96); cached afterwards.
  - `bench/bench_reedit.py examples/wolf 2 1 0.5`: one keyframe changed -> warm **0.83 s** at
    1 s segments (2 s: 2.02 s; 0.5 s: 0.98 s); cold one-shot ~2-3 s. MP4 +6% at 1 s.
  - `kinetix ingest <4 files>`: 11.5 s cold, 0.56 s cached; music file and video agree on
    drops within one frame (0.75, 3.05, 4.25, 7.55 s).
  - `kinetix export examples/montage`: 600 frames + music, 130 fps (3 decoders), 7.5 s cold;
    moving the title re-rendered 2 of 10 segments.

- **Files Changed This Turn (paths + 5-word role):**
  - `src/kinetix/roto.py` — SAM2 clicks -> MatAnyone2 matte
  - `src/kinetix/runtime/kinetix.js` — extra textures, texOf sampler
  - `src/kinetix/api.py`, `capabilities.py` — rotoscope capability with out
  - `src/kinetix/paths.py`, `tests/conftest.py` — KINETIX_VENDOR_DIR override
  - `examples/wolf/edit.html` — title behind the rotoscoped wolf
  - `vendor.toml`, `pyproject.toml` — sam2 pin; imageio, iopath
  - `tests/test_roto.py`, `bench/roto_spike.py` — roto + texture tests; spike
  - (earlier this session: session.py, sheet.py, ingest, montage example)

- **Locked Invariants / Gotchas Discovered:**
  - Playwright sync API is thread-bound; MCP runs tools on worker threads -> all browser work
    goes through `Session.run` (dedicated thread). `export`/`render_frame` dispatch themselves.
  - The page fetches assets in parallel and the server is threaded: cache writes use unique
    temp names, `cache.lock(key)` per key, and a bounded retry for Windows sharing violations.
  - SAM2 and MatAnyone2 both configure the global Hydra singleton: `roto` resets it before
    each model. Vendored imports carry `# ty: ignore[import-not-found]`.
  - Never put backticks in comments inside the runtime's GLSL template strings (broke every
    edit once); `test_runtime_is_valid_javascript` runs `node --check`.
  - Drop detection runs on a fixed 20 Hz grid (energy is peak-normalised; finer grids have
    sharper peaks and missed drops). ANALYZER_VERSION is 3.
  - Writing text files from Python on Windows turns LF into CRLF: restore edits with git, not
    `write_text` round-trips, when a benchmark mutates an example.
  - Earlier: `texc()` for neighbourhood sampling; proxy frames carry SPS/PPS; NVENC intra
    `-tune ll`; NVDEC `-threads 1`; MCP surfaces only `ToolError`; always `uv run`.

- **Exact Next 1–3 Steps:**
  1. Depth: spike Depth-Anything-V2-Small (transformers) on wolf frames: fps, VRAM, flicker;
     then `depth(src, start, end)` -> cached gray depth MP4 (same contract as mattes) and
     recipes (depth fog, focus pull, parallax by depth layers).
  2. Long videos: render segments in 2-3 pages in parallel; test ingest + export on a
     20-minute clip end to end; measure.
  3. Matte quality (re-seed for objects entering later), then `lint-edit` and the real
     benchmark against HyperFrames.

- **Open questions for the user:** none blocking.

- **Read On Demand:** `ARCHITECTURE.md` | `PLAN.md` | `DECISIONS.md` | `SKILL.md`
