# HANDOFF (Last Updated: 2026-11-18 17:30)

- **Phase / Milestone:** PLAN Phase A. Done: A1, A2, A3, A6, A7. **A4 in progress**: flow
  slow motion (ADR-047) and `motionBlur` (ADR-048) landed; match cuts next. Then A5, A8.
- **Active Goal:** the speed-of-light loop (PLAN): a 5-min edit in ~3-5 min of agent time.

- **Environment Status:** doctor OK. Real 50 fps truth footage (Xiph derf, first 200
  frames of the 720p50 420 y4m, fetched by byte range and re-encoded crf 8):
  `bench/media/truth50/{park_joy,ducks_take_off,old_town_cross}.mp4` (gitignored).
  `bench/media/slowmo/` (25 fps park_joy + 3-scene flow/blend/truth edit) and
  `bench/media/mblur*/` (blur dogfood + worst-case cost edits). An MCP HTTP server may be
  running on :8765 from this session (restart after code changes).

- **Last Verified Command & Result:**
  - Gate: ruff + format + ty clean; pytest **204 passed, 120 s** wall.
  - `bench/flow_spike.py <clip> 81 2,4 {presets|storage|consistency}`: blend -> flow (0.5x)
    park_joy 19.0 -> 24.6 dB, ducks 30.7 -> 30.4 (consistency fade), old_town 30.9 -> 33.7.
  - `bench/flow_roundtrip.py`: storage chain costs 0.17 dB. MCP `flow` 100 pairs 5.9 s.
  - `bench/flow_dogfood_score.py bench/media/slowmo/out.mp4 160`: in-betweens 25.2 dB /
    SSIM 0.83 (flow) vs 19.5 / 0.57 (blend), through a real export.
  - Blur worst case 1080p60 ~50 taps/pixel: 192 vs 204 fps export.
- **Files Changed This Turn (paths + 5-word role):**
  - `src/kinetix/flow.py` (new) — DIS flow pass, quadrant encoding
  - `src/kinetix/runtime/kinetix.js` — flow warp in tex(); motionBlur
  - `src/kinetix/api.py`, `capabilities.py`, `mcp_server.py` — `flow` capability
  - `tests/test_flow.py`, `tests/test_motion_blur.py` (new) — known-answer tests
  - `bench/flow_spike.py`, `flow_roundtrip.py`, `flow_dogfood_score.py` (new) — measurements
  - SKILL, ARCHITECTURE, AGENTS (budget row), DECISIONS ADR-047/048, PLAN
- **Locked Invariants / Gotchas Discovered:**
  - Every `k.video` (flow, depth) is re-proxied lossy (NVENC GOP 8): measure precision
    through that chain, never assume the stored file is what the shader reads.
  - Flow is NOT always better than blending: small chaotic motion (water) lost 0.4 dB
    until the forward/backward consistency fade. Tolerance must scale with |F|.
  - `eyes.gray_frames` downsamples: use cv2.imread for pixel-distance tests.
  - The page sink only writes into an EXISTING cache sub-folder: `cache.folder()` first.
  - Test PNGs from `savePng` are full range (black 0), not limited range.
  - motionBlur re-records f-1 (planning) then f: scene code must stay a function of frame.

- **Exact Next 1–3 Steps:** (PLAN.md Phase A, in order)
  1. A4 match cuts on flow direction: reuse analysis flow samples (8 Hz, frame-widths per
     frame); a pure ranking function + one capability; known-answer test with synthetic
     pans; dogfood on montage clips.
  2. A5 Director 4: run `flow` on its own slow sections, `motionBlur` on whips/punches,
     match cuts, captions over own speech, palette looks; drafts still lint 100.
  3. A8 suite health (now 120 s, budget 150 s).
- **Open questions for the user:** none.

- **Read On Demand:** `DECISIONS.md` ADR-047/048 | `SKILL.md` Time + draw opts | `PLAN.md`
