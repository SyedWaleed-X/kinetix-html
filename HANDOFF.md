# HANDOFF (Last Updated: 2026-11-18 00:50)

- **Phase / Milestone:** M0-M4, long footage, time ownership, type library, speed-of-light
  profiling, lint v1-v3 (ADR-031/037/040), recipes part 1 (ADR-033), captions (ADR-034),
  suite speed (ADR-035), director v2-v3 (ADR-036/040), chaos parts 1-2 (ADR-038/039),
  faces (ADR-040) done. Next: P2 proof: preview == export check; benchmark vs HyperFrames/
  Remotion (user said "if u need to download smth, safely, do it": npm installs allowed,
  into an isolated bench folder, pinned versions).
- **Active Goal:** Agent drops clips in a folder -> `ingest`/`draft` -> writes edit.html in
  any web code (nothing built in is a ceiling) -> looks at frames -> `lint_edit` -> exports
  fast. The editor must never be the creativity bottleneck (AGENTS.md rule).

- **Environment Status:** `kinetix doctor` all tiers OK; YuNet pinned in vendor.toml
  [models.yunet] (sha256-verified via `kinetix models --download`). `KINETIX_BROWSER_ARGS`
  adds Chrome flags. Whisper on CPU. `gh` absent (use curl + api.github.com). Cache 21 GB.
  Media: `../wolf.mp4`, `examples/montage/clips/`, `examples/captions/clips/` (gitignored),
  `bench/media/` (gitignored: pan/, 4k/, montage-draft/, pan-draft/).

- **Last Verified Command & Result:**
  - Gate: ruff/ty clean, **173 passed in 117 s** (budget 2 min: no headroom).
  - Faces: dance 4/4 faces per frame (0.90-0.94), bunny + squirrel, none on the wolf;
    ~30 ms/frame at 720p CPU. `kinetix faces <clip> "10,70"` 0.49 s.
  - lint v3: word over dancers' faces flagged, same word in the lower third not; all
    examples + both drafts still lint 100 via MCP. Draft warm 1.25 s (was 0.67 s).
  - Director v3 upper-third layout rendered and looked at (title + sky falloff).
  - xdist measured: -n 4 95.6 s, -n 8 148.8 s: rejected (ADR-040 note).
- **Files Changed This Turn (paths + 5-word role):**
  - `vendor.toml` — YuNet pinned (MIT, sha256)
  - `src/kinetix/faces.py` — YuNet detector, normalised boxes
  - `src/kinetix/api.py`, `capabilities.py` — `faces` capability; lint face cover
  - `src/kinetix/runtime/kinetix.js` — measureType grid + plate JPEGs
  - `src/kinetix/taste.py` — `type_over_face` rule
  - `src/kinetix/director.py` — title band away from faces
  - `src/kinetix/export.py` — measure_type plates argument
  - `bench/face_spike.py`; tests: test_lint, test_taste, test_director
  - docs: ADR-040, SKILL, AGENTS, ARCHITECTURE, PLAN, MCP instructions
- **Locked Invariants / Gotchas Discovered:**
  - Faces are found on chosen frames only (~30 ms each), never a whole-clip pass.
  - Lint finds faces on the PLATE (picture without type), at 2 Hz; type_over_face needs
    two samples (>= 0.5 s). readPixels rows are bottom-up: flip for grids and images.
  - The sink takes one folder level: `lint-plates/<key>-f<frame>.jpg`.
  - OpenCV 5: log level via `cv2.utils.logging.setLogLevel`; images typed `cv2.typing.MatLike`.
  - Page performance.now is virtual: time page code with an iframe's clock.
  - Run ruff AFTER the last docs edit.

- **Exact Next 1–3 Steps:**
  1. Preview == export: hash frames rendered by the live player path vs the export
     (sampled), as a test; fix any divergence.
  2. Benchmark vs HyperFrames and Remotion: same composition, clip and machine, pinned
     npm versions in an isolated `bench/rivals/` (gitignored), table in ARCHITECTURE.
  3. Recipes part 3 (flow interpolation < 0.4x, camera-move motion blur); director: use
     the title's width when choosing its band.
- **Open questions for the user:** none blocking.

- **Read On Demand:** `ARCHITECTURE.md` | `PLAN.md` | `DECISIONS.md` | `SKILL.md`
