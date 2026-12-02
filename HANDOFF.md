# HANDOFF (Last Updated: 2026-12-02)

- **Phase:** truth-bench self-diagnosis done (ADR-117). Docs upgraded; no engine code changed.
  V11-14 and V11-08b are on `main`. Gate last green 2026-12-02 (505 tests).
- **What we learned:** the truth-bench edit (`../kinetix-work/_truth_bench/edit/out.mp4`) had a
  good story, measured sync and lint 100, and was dead: 1.14 picture events/s (popular AMV
  shorts 1.6-3.0), 14 of 24 shots one slow push, a D3 "peak" calmer than D2, a grey-sepia
  grade (luma span 95), subtitle-style type, and 14 of 62 sung words unreadable (10 never authored, 4 cut by
  a group exit). Hearing was fine; the hand-typed word list and missing checks failed.
- **New:** `bench/edit_meter.py` (energy floors + word coverage on any export), PLAYBOOK Card
  rewritten + §17 (floors, camera family, type, reference numbers), WORKFLOW EDIT_PLAN spec
  (camera/type columns, effects ledger, words table, generated words), PLAN F-59..F-68 and card
  V11-21, ADR-117. Old docs: `docs/archive/2026-12-02_pre-taste-floors/`.
- **Pre-read budget:** 29.0K of 30K: keep this file short; trim before adding to the Card.
- **Branches:** leave `v1.1/V11-hear` alone.
- **Next:** 1. Proof edit (prompt below). 2. V11-21 taste floors in review. 3. V11-20 Run me
  (its full prompt: `docs/archive/2026-12-02_pre-taste-floors/HANDOFF.md`). 4. V11-15.

## Exact prompt for the proof edit
Make a new 25-35 s 1080p60 edit from scratch in `../kinetix-work/proof_edit/` (fresh
KINETIX_HOME, no old caches or old edit files), same sources as the truth-bench run (AoT S1E1,
Demon Slayer S4E8, Mushoku Tensei shots on D:, read-only; the song "Let the world burn" in
`D:\NEW MAIN FOLDER PUT SHIT HERE\Editing Aresenal Fr\Audio\cool audio\insane\`). Read
HANDOFF, WORKFLOW, the PLAYBOOK Card and §17, SKILL §2-3. Open no earlier edit (truth-bench,
monsters, showcase45, examples/): all were rejected; never copy or calibrate against them. Write EDIT_PLAN.md with every part,
including the camera move and effect "why here" for every moment. Generate the on-screen words
from the aligned lyrics by code. Before calling it done, `bench/edit_meter.py out.mp4
--sections ... --words ... --shown ...` must pass every floor and show every sung word
readable, and you look at dense frames of out.mp4. Time each stage. Report the meter table
next to the truth-bench row (§17). No engine changes; no push.
