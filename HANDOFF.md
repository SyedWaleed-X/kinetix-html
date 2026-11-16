# HANDOFF (Last Updated: 2026-11-16 05:00)

- **Phase / Milestone:** M0, M1 done. M2 open contract + GLSL toolkit + ingest done.
  M3 done incl. warm session (< 1 s re-edits). Next: M4 roto + depth, then long-video speed.
- **Active Goal:** Agent drops clips in a folder -> `ingest` -> writes a bespoke edit.html ->
  looks at its frames -> exports fast. Next capability: rotoscoped subject mattes so type
  and HTML can sit behind people/animals.

- **Environment Status:** `kinetix doctor` all tiers OK (torch 2.11.0+cu130 CUDA, hardware
  H.264 WebCodecs, Chrome 157 with HTML-in-Canvas). Whisper runs on CPU (ctranslate2 cannot
  load `cublas64_12.dll`). Test media: `../wolf.mp4`; `examples/montage/clips/` (gitignored:
  wolf.mp4, example_dance.mp4, example_bunny.mp4 from Sammie-Roto-2/examples, music.m4a =
  wolf's audio).

- **Last Verified Command & Result:**
  - Full gate `ruff check` + `ruff format --check` + `ty check` + `pytest` -> clean, **77 passed** (50 s).
  - `bench/bench_reedit.py examples/wolf 2 1 0.5`: one keyframe changed -> warm **0.83 s** at
    1 s segments (2 s: 2.02 s; 0.5 s: 0.98 s); cold one-shot ~2-3 s. MP4 +6% at 1 s.
  - `kinetix ingest <4 files>`: 11.5 s cold, 0.56 s cached; music file and video agree on
    drops within one frame (0.75, 3.05, 4.25, 7.55 s).
  - `kinetix export examples/montage`: 600 frames + music, 130 fps (3 decoders), 7.5 s cold;
    moving the title re-rendered 2 of 10 segments.

- **Files Changed This Turn (paths + 5-word role):**
  - `src/kinetix/session.py` — warm Chrome on one thread
  - `src/kinetix/export.py` — session use, audio cache, streamed splice
  - `src/kinetix/sheet.py` — contact sheets from proxy frames
  - `src/kinetix/api.py` — ingest, inspect_frames, audio-only analysis
  - `src/kinetix/cache.py`, `proxy.py`, `serve.py` — race fixes, sink subfolders
  - `src/kinetix/cli.py`, `mcp_server.py`, `ears.py` — watch, warm MCP, drop grid
  - `examples/montage/edit.html` — 3-clip beat-cut montage example
  - `tests/test_session.py`, `tests/test_ingest.py`, `bench/bench_{warm,reedit}.py`

- **Locked Invariants / Gotchas Discovered:**
  - Playwright sync API is thread-bound; MCP runs tools on worker threads -> all browser work
    goes through `Session.run` (dedicated thread). `export`/`render_frame` dispatch themselves.
  - The page fetches assets in parallel and the server is threaded: cache writes use unique
    temp names, `cache.lock(key)` per key, and a bounded retry for Windows sharing violations.
  - Drop detection runs on a fixed 20 Hz grid (energy is peak-normalised; finer grids have
    sharper peaks and missed drops). ANALYZER_VERSION is 3.
  - Writing text files from Python on Windows turns LF into CRLF: restore edits with git, not
    `write_text` round-trips, when a benchmark mutates an example.
  - Earlier: `texc()` for neighbourhood sampling; proxy frames carry SPS/PPS; NVENC intra
    `-tune ll`; NVDEC `-threads 1`; MCP surfaces only `ToolError`; always `uv run`.

- **Exact Next 1–3 Steps:**
  1. M4 spike: SAM2.1 B+ box/point prompt on one wolf/dance frame -> MatAnyone2 over a 5 s
     range in the `roto` venv; time it, log peak VRAM, look at the matte. Then capability
     `rotoscope(src, range, prompt)` -> cached all-intra matte proxy usable as `k.video()`, and
     a GLSL `kx_matte` helper; put the wolf title *behind* the wolf.
  2. Depth (DA-V2-Small) as a second cached pass -> depth fog / parallax helpers.
  3. Long videos: parallel segment rendering across 2-3 pages; test ingest/export on a
     20-minute clip; then `lint-edit` and the HyperFrames benchmark.

- **Open questions for the user:** none blocking.

- **Read On Demand:** `ARCHITECTURE.md` | `PLAN.md` | `DECISIONS.md` | `SKILL.md`
