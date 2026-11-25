# HANDOFF (Last Updated: 2026-11-25)

- **Phase / Milestone:** deep audit of `main` @28c8d98 DONE (docs only; src/ and runtime untouched, every
  flaw still reproduces). Roadmap re-cut to v1.1 -> v2.0+. Not pushed.
- **Active Goal:** Chunk 1 = **V11-11 Pixel truth + instant start** (PLAN.md).
- **Branches:** `main` = audit docs. `v1.1-phase-e1`, `v1.1/V11-00` = 28c8d98 (before the docs commit).
  **`v1.1/V11-hear`** (56388d2, worktree `.claude/worktrees/v11-hear`): gate green per its own HANDOFF,
  NOT merged, not audited; it owns ADR-099..101 and parts of V11-01..03. It touches neither the runtime
  nor export, so V11-11 can start before or after it. Expect small doc conflicts (AGENTS budget table,
  PLAN, DECISIONS index, WORKFLOW).
- **Environment:** Chrome 158.0.8127.37, RTX 3060, Opera is the user's default browser. No Kinetix
  server or audit process left running. Suite not re-run (no code changed); last gate: V11-00.
- **What the audit established (numbers: PLAN ledger F-01..F-51, ARCHITECTURE "Where the ms go"):**
  - P0 pixels: translucent layers draw at full colour (F-01); GPU reset -> black export (F-02) and review
    scores it 100 (F-06); stale assets export as new (F-04); ancestor-driven layers freeze (F-05);
    impure scenes: agent's frame != exported frame (F-08); finish() race (F-09).
  - P0 data / security / sound: lost concurrent edits (F-10); cross-origin write + file read while a
    Studio runs (F-13); mono-first mix collapses to mono (F-20).
  - Speed: fresh showcase export 38 fps, compile-bound (41.2 -> 3.2 s with a kept profile); warm is
    shader-bound (54 fps, 3D 100 %, more tabs do not help).
  - Quality: Chrome's encoder starves cuts (worst frame 16.4 dB at any bitrate).
  - Art: no shared light, weakest final drop, one house style (EDIT_PLAYBOOK section 16).
  - Tests: 6 of 11 broken-formula mutants survive 9 render/audio files.
- **Not established:** whether F-01 predates Chrome 158; Opera's real playback speed; encoder result on
  more than one 120-frame window; every estimate marked as one in PLAN.
- **Files Changed This Turn:** AGENTS, CLAUDE (one line), ARCHITECTURE, DECISIONS (ADR-102..107),
  EDIT_PLAYBOOK (contradictions fixed, section 16), PLAN, WORKFLOW, HANDOFF;
  docs/archive/2026-11-25_pre-deep-audit/ (old versions word for word).
- **Before any push:** the repo is public and the ledger describes F-13 (web page -> local files). Land
  V11-13 first, or keep `main` local.
- **Gotchas:** a Chrome profile admits one process; `pytest -q` twice hides the summary (addopts has -q);
  stop Studio/Home servers when done (F-13).
- **Exact Next 1-3 Steps:**
  1. User: merge `v1.1/V11-hear` (or say to start V11-11 first).
  2. V11-11 on branch `v1.1/V11-11`, then V11-12, V11-13.
  3. Cache: ~14 GB of orphaned segments are safe to prune on the user's OK (V11-14 adds the command).
- **Read On Demand:** PLAN.md protocol + V11-11 card + its ledger rows | ADR-102, ADR-103
