# HANDOFF (Last Updated: 2026-11-17 22:50)

- **Phase / Milestone:** M0-M4, long footage, time ownership, type library, speed-of-light
  profiling, lint v1/v2 (ADR-031/037), recipes part 1 (ADR-033), captions (ADR-034), suite
  speed (ADR-035), director v2 (ADR-036), chaos part 1 (ADR-038) done.
  Next: face pass (BLOCKED on the user's OK to download YuNet) -> lint v3 + director v3;
  chaos part 2; benchmark vs HyperFrames/Remotion.
- **Active Goal:** Agent drops clips in a folder -> `ingest`/`draft` -> writes edit.html in
  any web code (nothing built in is a ceiling) -> looks at frames -> `lint_edit` -> exports
  fast. The editor must never be the creativity bottleneck (AGENTS.md rule).

- **Environment Status:** `kinetix doctor` all tiers OK; libraries in `models/libs/`.
  opencv-python-headless has NO Haar cascades; `cv2.FaceDetectorYN` (YuNet) exists but needs
  `face_detection_yunet_2023mar.onnx` (~230 KB, github.com/opencv/opencv_zoo, MIT): not
  downloaded, awaiting the user's OK; pin it in vendor.toml [models] with sha256 if yes.
  `gh` CLI not installed. Whisper on CPU. Media: `../wolf.mp4`, `examples/montage/clips/`,
  `examples/captions/clips/talk.mp4` (gitignored), `bench/media/` (gitignored: pan/, drafts).
  Dogfood: `uv run kinetix mcp --http --port 8765` (tracked background task) + mcp_call.py.

- **Last Verified Command & Result:**
  - Gate: ruff/ty clean, **166 passed in 107 s**.
  - `uv run python bench/chaos_spike.py`: vfr, odd_size, hevc_10bit, rotated, no_audio,
    three_frames, vp9_webm all pass probe/analyze/inspect/export.
  - tests/test_chaos.py (5): rotated clip portrait and equal to ffmpeg's own decode (not
    upside down); VFR holds dropped frames on the 30 fps grid (brightness-coded); truncated
    proxy rebuilt with a one-time note; hostile formats in one edit; late k.video fix line.
- **Files Changed This Turn (paths + 5-word role):**
  - `src/kinetix/media.py` — rotation, display size, VFR grid
  - `src/kinetix/proxy.py` — rotated software decode, damage check (v5)
  - `src/kinetix/api.py` — analysis key includes probed stream
  - `src/kinetix/runtime/kinetix.js` — late k.video/audio/data error
  - `bench/chaos_spike.py`, `tests/test_chaos.py` — hostile inputs, known answers
  - docs: ADR-038, PLAN, SKILL (declare resources first, portrait clips)
- **Locked Invariants / Gotchas Discovered:**
  - VideoStream width/height are DISPLAY size; `rotation` is 0/90/180/270. Rotated sources
    never use CUDA decode (autorotate cannot run on CUDA frames).
  - VFR grid = base rate if average <= base <= 240, else the average; frames = duration x rate.
  - Proxy cache hits are checked (stream reaches past its last frame start) or rebuilt.
  - The test cache is shared by the run and keyed by content: a test that damages cache
    entries must use its own content (the corrupt test broke test_m1 via the shared clip).
  - Python patch scripts fed through bash heredocs lose `\n` escapes: write them to a file.
  - Run ruff AFTER the last docs edit.

- **Exact Next 1–3 Steps:**
  1. If the user OKs YuNet: pin it, spike detection on examples (dance faces, bunny, wolf),
     cache a per-shot face pass, then lint v3 `type_over_face` (measureType mask vs boxes)
     and director v3 (titles placed away from faces).
  2. Otherwise / meanwhile: chaos part 2 (killed export resume, offline /lib, forced
     libx264, 4K60) and the HyperFrames/Remotion benchmark (needs their installs: ask).
  3. Recipes part 3: flow interpolation below 0.4x, camera-move motion blur.
- **Open questions for the user:** OK to download YuNet face model (~230 KB, MIT)?

- **Read On Demand:** `ARCHITECTURE.md` | `PLAN.md` | `DECISIONS.md` | `SKILL.md`
