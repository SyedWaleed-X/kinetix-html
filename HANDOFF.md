# HANDOFF (Last Updated: 2026-11-18 19:10)

- **Phase / Milestone:** PLAN Phase A. Done: A1, A2, A3, A6, A7, **A4** (flow slow motion
  ADR-047, `motionBlur` ADR-048, `match_cuts` ADR-049). Left: A5 director 4, A8 suite.
- **Active Goal:** the speed-of-light loop (PLAN): a 5-min edit in ~3-5 min of agent time.

- **Environment Status:** doctor OK. Real 50 fps truth footage (Xiph derf, first 200
  frames of the 720p50 420 y4m, fetched by byte range and re-encoded crf 8):
  `bench/media/truth50/{park_joy,ducks_take_off,old_town_cross}.mp4` (gitignored).
  `bench/media/slowmo/` (25 fps park_joy + 3-scene flow/blend/truth edit) and
  `bench/media/mblur*/` (blur dogfood + worst-case cost edits), `bench/media/matchdog/`
  (7 real clips + an edit playing the top match cuts). An MCP HTTP server may be
  running on :8765 from this session (restart after code changes).

- **Last Verified Command & Result:**
  - Gate: ruff + format + ty clean; pytest **207 passed, 123 s** wall.
  - `bench/flow_spike.py <clip> 81 2,4 {presets|storage|consistency}`: blend -> flow (0.5x)
    park_joy 19.0 -> 24.6 dB, ducks 30.7 -> 30.4 (consistency fade), old_town 30.9 -> 33.7.
  - `bench/flow_roundtrip.py`: storage chain costs 0.17 dB. MCP `flow` 100 pairs 5.9 s.
  - `bench/flow_dogfood_score.py bench/media/slowmo/out.mp4 160`: in-betweens 25.2 dB /
    SSIM 0.83 (flow) vs 19.5 / 0.57 (blend), through a real export.
  - Blur worst case 1080p60 ~50 taps/pixel: 192 vs 204 fps export.
  - MCP `match_cuts` on `bench/media/matchdog/clips`: 5.6 s, 2 KB; top: ducks -> park_joy
    0.985, wolf -> park_joy 0.90 (looked at: the drift carries through the cut).
- **Files Changed This Turn (paths + 5-word role):**
  - `src/kinetix/flow.py` (new) — DIS flow pass, quadrant encoding
  - `src/kinetix/runtime/kinetix.js` — flow warp in tex(); motionBlur
  - `src/kinetix/api.py`, `capabilities.py`, `mcp_server.py` — `flow`, `match_cuts`
  - `src/kinetix/director.py` — `moments`, `match_cuts` (pure ranking)
  - `tests/test_match.py` (new) — synthetic + rendered-pan known answers
  - `tests/test_flow.py`, `tests/test_motion_blur.py` (new) — known-answer tests
  - `bench/flow_spike.py`, `flow_roundtrip.py`, `flow_dogfood_score.py` (new) — measurements
  - SKILL, ARCHITECTURE, AGENTS (budget row), DECISIONS ADR-047/048/049, PLAN
- **Locked Invariants / Gotchas Discovered:**
  - Every `k.video` (flow, depth) is re-proxied lossy (NVENC GOP 8): measure precision
    through that chain, never assume the stored file is what the shader reads.
  - Flow is NOT always better than blending: small chaotic motion (water) lost 0.4 dB
    until the forward/backward consistency fade. Tolerance must scale with |F|.
  - `eyes.gray_frames` downsamples: use cv2.imread for pixel-distance tests.
  - The page sink only writes into an EXISTING cache sub-folder: `cache.folder()` first.
  - Test PNGs from `savePng` are full range (black 0), not limited range.
  - motionBlur re-records f-1 (planning) then f: scene code must stay a function of frame.
  - Flow samples are frame-widths per FRAME: convert to per second before comparing clips.
  - `bench/media/pan/pan_right.mp4` is a locked-off shot, not a pan (despite the name).

- **Exact Next 1–3 Steps:** (PLAN.md Phase A, in order)
  1. A5 Director 4 (`director.py`, `api.draft`): run `flow` on the draft's slow sections
     (speed < 0.5) and pass it in timeline.json; `motionBlur` on whips/punch-ins; one or
     two `match_cuts` per minute placed on beats; captions when a clip's own speech is the
     audio (ducked music); more than one look (palette from footage). Drafts still lint 100
     (tests/test_director.py); measure draft time (flow adds ~5 s per slow range, cached).
  2. A8 suite health: now 123 s (budget 150 s, target < 120 s).
  3. Then Phase B (Studio) per PLAN.
- **Open questions for the user:** none.

- **Read On Demand:** `DECISIONS.md` ADR-047..049 | `SKILL.md` Time, draw opts, match cuts | `PLAN.md`
