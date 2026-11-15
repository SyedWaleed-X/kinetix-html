# HANDOFF (Last Updated: 2026-11-15 20:30)

- **Phase / Milestone:** M0, M1 done. M2 in progress (engine + video layers + player work);
  M3 core done (export + dirty segments). Next: effects/text, warm browser, audio.
- **Active Goal:** Make edits look good: post-pass effects (directional blur, halation, grain,
  impact frame) and text layers, each landing with an export test (ADR-018).

- **Environment Status:** `uv sync --extra all` done; `kinetix doctor` all five tiers OK
  (torch 2.11.0+cu130 CUDA, hardware H.264 WebCodecs in headless Chrome 157).
  Whisper runs on CPU: ctranslate2 cannot load `cublas64_12.dll` (reported in `notes`).
  Test clip from the user: `../wolf.mp4` (1080x720, 24 fps, 10 s, AAC audio).

- **Last Verified Command & Result:**
  - `uv run ruff check . && uv run ruff format --check . && uv run ty check && uv run pytest`
    -> clean, **65 passed** (28 s).
  - `kinetix export examples/wolf.json`: 600 frames 1080p60 with a video layer at
    **197 fps**, 6.5 s total; ffprobe h264 1920x1080 60/1, 600 frames, no B-frames.
    Unchanged re-export **0.22 s**; one-keyframe edit re-rendered 1 of 5 segments in 2.7 s.
  - `bench/bench_video.py ../wolf.mp4`: random frame 4.5 ms, in-order decode 1556 fps,
    decode+draw+encode 285 fps; `<video>` tag seek 4.0 ms on the same proxy.
  - Live player in a real browser (`kinetix preview examples/wolf.json`): 8 ms per random
    seek, 213 fps sequential, cross-origin isolated.
  - 60 s 1080p -> proxy in ~3 s (about 20x realtime, NVDEC -> NVENC).

- **Files Changed This Turn (paths + 5-word role):**
  - `src/kinetix/proxy.py` — Annex B proxy + frame index
  - `src/kinetix/assets.py` — timeline assets to page manifest
  - `src/kinetix/engine/engine.js` — video layers, async prepare, player
  - `src/kinetix/timeline.py` — assets + video layer validation
  - `src/kinetix/export.py`, `edit.py`, `serve.py` — asset keys, manifest, mounts
  - `bench/bench_video.py`, `bench/video_spike.html` — video decode benchmark
  - `tests/test_video_layers.py` — frame-exact rate-conversion tests
  - `examples/wolf.json` — real-footage example edit

- **Locked Invariants / Gotchas Discovered:**
  - Every proxy frame must carry its own SPS/PPS: without it a mid-stream frame hangs the
    hardware `VideoDecoder` forever (no error). NVENC and libx264 raw output both do this;
    `frame_offsets` + the frame-count check enforce it.
  - `VideoDecoder` has one output slot here: decode -> `flush()` -> frame, serialised per
    asset. Do not add a lookahead queue without re-running the benchmark.
  - Playwright cannot register a bare builtin (`list.append`) as an event handler.
  - Patch scripts containing odd quote patterns break Git Bash heredocs: write the script
    with the Write tool, then run it.
  - Earlier ones still hold: NVENC all-intra needs `-tune ll`; NVDEC needs `-threads 1`;
    MCP only surfaces `ToolError`; always `uv run`, never bare `python`.

- **Exact Next 1–3 Steps:**
  1. Spike first, then build: post-pass effects via framebuffer ping-pong (measure fps cost
     of a 2-pass blur at 1080p), then `directionalBlur`, `halation`, `grain`, `impact`; add
     `effects` to TIMELINE + segment key; export test per effect.
  2. Warm browser: keep one Chrome alive in the MCP server / preview process and reuse it for
     exports (target: one-keyframe re-edit < 1 s end to end; today ~2.7 s, ~2 s is start-up).
  3. Audio: mux the timeline's audio into the MP4 and drive preview playback from it; then
     text layers and `kinetix lint-edit` (ADR-015).

- **Open questions for the user:** proxy quality (`-qp 20`) costs ~29 Mbps on detailed 1080p
  footage (wolf: 5 Mbps); say if disk matters. `export` replaces the planned separate
  `segment_reedit` capability.

- **Read On Demand:** `ARCHITECTURE.md` | `PLAN.md` | `DECISIONS.md` | `SKILL.md`
