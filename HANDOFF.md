# HANDOFF (Last Updated: 2026-11-18 02:00)

- **Phase / Milestone:** M0-M4, long footage, time ownership, type library, speed-of-light
  profiling, lint v1-v3, recipes part 1, captions, director v2-v3, chaos 1-2, faces,
  preview == export + colour-exact round trip (ADR-041) done. Next: whisper on the GPU
  (product speed + suite time), benchmark vs HyperFrames/Remotion (user OK'd safe
  downloads: pinned npm versions in an isolated bench/rivals/), recipes part 3.
- **Active Goal:** Agent drops clips in a folder -> `ingest`/`draft` -> writes edit.html in
  any web code (nothing built in is a ceiling) -> looks at frames -> `lint_edit` -> exports
  fast. The editor must never be the creativity bottleneck (AGENTS.md rule).

- **Environment Status:** `kinetix doctor` all tiers OK; YuNet pinned; whisper models cached:
  faster-whisper small, medium.en, large-v3-turbo (no tiny); whisper runs on CPU because
  cublas64_12.dll is missing. Cache 21 GB. Media: `../wolf.mp4`, `examples/montage/clips/`,
  `examples/captions/clips/` (gitignored), `bench/media/` (gitignored).

- **Last Verified Command & Result:**
  - Gate: ruff/ty clean, **178 passed in 132 s** (budget now 2.5 min, ADR-041).
  - tests/test_preview.py (5): scrub == export hashes; MP4 frame k == render k (< 3 levels,
    neighbours further); rAF scrub-back replays via reload; backward seekFrame refused;
    colours: untagged SD bars render within 4 levels of ffmpeg's reading, export tagged bt709.
  - Before the colour fix: pure green 254 rendered 216; export decoded as 601 off by 14.
- **Files Changed This Turn (paths + 5-word role):**
  - `src/kinetix/runtime/kinetix.js` — decoder colorSpace, rAF rewind handling
  - `src/kinetix/media.py` — source colour space from probe
  - `src/kinetix/project.py` — colorSpace in asset manifest
  - `src/kinetix/export.py` — BT.709 tags on the MP4
  - `tests/test_preview.py`, `tests/conftest.py` (`in_page`) + 4 tests moved to it
  - docs: ADR-041, AGENTS (invariants, budget), PLAN
- **Locked Invariants / Gotchas Discovered:**
  - Never leave colour to guessing: decode sources with their colour space, tag exports 709.
  - rAF-stateful edits: the player reloads to scrub back; `seekFrame` refuses backwards.
  - Tests: seek + frameHash in ONE evaluate; `wait_for_function(..., polling=ms)` (rAF is
    virtual); open pages through `in_page` (warm session), never `export.opened` directly.
  - Python patch scripts through bash heredocs lose `\n`: write them with the Write tool.
  - Run ruff AFTER the last docs edit.

- **Exact Next 1–3 Steps:**
  1. Whisper on GPU: CUDA 12 cuBLAS for ctranslate2 (pip wheel + DLL directory), measured on
     the 20-min clip and the speech test; fall back to CPU with a note.
  2. Benchmark vs HyperFrames and Remotion: same composition/clip/machine, pinned versions in
     gitignored bench/rivals/, table in ARCHITECTURE (ADR-002 proven or rewritten).
  3. Recipes part 3 (flow interpolation < 0.4x, camera-move motion blur); a human-facing
     timeline/inspector UI over edit.html (biggest UX gap for people, not agents).
- **Open questions for the user:** none blocking.

- **Read On Demand:** `ARCHITECTURE.md` | `PLAN.md` | `DECISIONS.md` | `SKILL.md`
