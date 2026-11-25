# HANDOFF (Last Updated: 2026-11-25)

- **Phase / Milestone:** Chunk 1 = **V11-11 Pixel truth + instant start: DONE** on branch `v1.1/V11-11`
  (from `main` @39c050d), committed locally. NOT merged, NOT pushed.
- **Gate:** ruff, ty, 357 tests green in 2.05 min (Chrome 158.0.8127.37, RTX 3060).
- **What landed (ADR-103, ADR-108; ledger F-01, 02, 03, 06, 07, 46 and new F-52 FIXED):**
  - Premultiplied uploads for DOM + canvas, never video: (64,23,5) on every path and the fallback.
  - GPU reset: loud, one retry from the last finished segment in a fresh browser (checked by killing
    Chrome's real GPU process mid-export: complete file, difference at run-to-run noise).
  - Kept Chrome profile per slot (OS lock; pruned to GPU caches), programs started together,
    `compile_ms` in every export reply. A blocked page is not a stall.
  - `artefact.py`: black / frozen / dead audio on the delivered bytes; review scores; `Export.flaws`.
  - Canary has 10 known pixels; `bench/mutants.py` kills 19 of 19.
  - `session.ensured()`: a one-shot CLI export or review now uses one browser for all its steps.
- **Numbers (before -> after, wall):** ae_showcase 79-80 -> 66.5 s first ever, 46.5-47.4 s after;
  showcase45 79 -> 63.6 / 33.2 s; wolf one-change 0.73 -> 0.80 s; artefact check 0.7-1.0 %.
  **Both ae_showcase targets (45 / 35 s) are MISSED**: one author shader (20-28 s link) is needed by
  44 of 45 segments, and the compiled edit is shader-bound at 64 fps (V12-20).
- **Found, open:** F-53 Windows font smoothing is off on this PC, so exported type is aliased;
  F-54 a link that never returns has no deadline.
- **User decision waiting:** showcase45 / ae_showcase streaks, embers and blooms relied on F-01 and are
  fainter now. No compatibility flag was added; the originals and their out.mp4 are untouched.
- **Branches:** `v1.1/V11-hear` (56388d2) still unmerged and untouched; expect small doc conflicts
  (AGENTS budget table, PLAN, DECISIONS index, WORKFLOW).
- **Before any push:** the repo is public and the ledger describes F-13. Land V11-13 first.
- **Gotchas:** never poll `COMPLETION_STATUS_KHR` (ADR-103). Heredocs with long scripts break in this
  shell: write files. `bench_reedit.py` picks its value from the clock, so two runs may render 1 or 2
  segments: compare only runs with equal `segments_rendered`.
- **Exact Next 1-3 Steps:**
  1. User: merge `v1.1/V11-11` (and `v1.1/V11-hear`), or ask for changes.
  2. V11-12 Identity closure, then V11-13 Locked door.
  3. Cache: ~14 GB of orphaned segments are safe to prune on the user's OK (V11-14 adds the command).
- **Read On Demand:** PLAN.md protocol + V11-12 card + its ledger rows | ADR-103, ADR-108
