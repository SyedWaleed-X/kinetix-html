# HANDOFF (Last Updated: 2026-11-19 06:40)

- **Phase / Milestone:** PLAN Phase A. Done: A1-A7 incl. **A4** (ADR-047/048/049) and
  **A5** (ADR-050..054: drafts with flow, blur, match cuts, voice moments, palette tint;
  drop hysteresis; whip stall fixed). Left in Phase A: A8 suite health. Then Phase B.
- **Active Goal:** the speed-of-light loop (PLAN): a 5-min edit in ~3-5 min of agent time.

- **Environment Status:** doctor OK (whisper CUDA). Dogfood folders (gitignored):
  `bench/media/truth50/` (Xiph 50 fps truth), `matchdog/clips`, `match60/clips`,
  `voice60/clips` (talk + montage + 60 s music). Scratch drafts in `$TEMP/dr`
  (v60 = 60 s voice draft, pal2 = palette draft). No server or worktree left running.

- **Last Verified Command & Result:**
  - Gate: ruff + format + ty clean; pytest **220 passed, 134 s** wall (budget 150).
  - voice60 60 s draft: export 23 s at 186 fps, lint 100 (was a hang: ADR-053).
  - `api.palette`: montage shadows warm-red, park footage green/sky; 0.6-1.2 s a draft.
  - Benchmarks (KinetixHTML side after A4/A5 runtime): unchanged, frame-exact.
- **Files Changed This Turn (paths + 5-word role):**
  - `src/kinetix/runtime/kinetix.js` — clamp texture frames; decode rejects
  - `src/kinetix/director.py` — palette_look, tint uniforms, padded title
  - `src/kinetix/api.py` — `palette` sampling for drafts
  - `tests/test_recipes.py`, `tests/test_director.py` — past-end frame, palette tests
  - SKILL, DECISIONS ADR-053/054, PLAN
- **Locked Invariants / Gotchas Discovered:**
  - Explicit texture frames are clamped (past the end = last frame); decode rejects
    out-of-range frames instead of waiting (ADR-053). Exports have 60 s stall guards.
  - An HTML layer is captured at its element's box: animated children must stay inside it
    (pad the box symmetrically).
  - `ffmpeg -ss` on AAC/M4A is not sample-accurate: decode then slice when measuring.
  - Voice moments: drops need 1 s clear before; at most 1/3 of the edit (ADR-052).
  - Borderline drops: lint judges firm (>= 0.21), exempts soft (>= 0.19) (ADR-051).

- **Exact Next 1–3 Steps:**
  1. A8 suite < 120 s (now 134 s): `pytest --durations=15`; draft tests pay flow +
     whisper + export; share drafts/exports between tests (module fixtures, `in_page`).
  2. Phase B (Studio) per PLAN: B1 timeline over timeline.json + patch.
  3. Rerun `bench/rivals/run.py` (all tools) with newer rival pins before quoting.
- **Open questions for the user:** none.

- **Read On Demand:** `DECISIONS.md` ADR-047..054 | `SKILL.md` draft, k.audio | `PLAN.md`
