# HANDOFF (Last Updated: 2026-11-25)

- **Phase / Milestone:** Chunk 1 = **V11-11: DONE and MERGED** into local `main` (fast-forward to 85dcc84
  plus this docs commit). NOT pushed. **Next: Chunk 2 = V11-12 Identity closure and purity** (prompt below).
- **Gate at 85dcc84:** ruff, ty, 357 tests green in 2.05 min; mutants 19 of 19 (Chrome 158, RTX 3060).
- **User verdict on V11-11's look changes:** glows checked, premultiply is right. No compat flag.
- **Missed targets that stand:** ae_showcase 66.5 s first / 46.5-47.4 s after (45 / 35): V12-20.
- **Open:** F-53 (font smoothing off on this PC -> aliased type), F-54 (a link with no deadline).
- **PUSH BAN until V11-13 is merged:** the repo is public and the ledger describes F-13. The push gate
  is in the V11-13 card. After it, with the user's OK: push `main`, then README.md's hero and numbers.
- **Profile repo** (SyedWaleed-X/SyedWaleed-X): its hero is already showcase45 v. V11-11, 26-32 s, kept in
  that repo as `media/burn.webp`. Source: `../kinetix-work/_v11_11_keep/s45_new.mp4`.
- **Branches:** `v1.1/V11-hear` (56388d2, worktree `.claude/worktrees/v11-hear`) unmerged: leave it alone.
  A trial merge conflicts in AGENTS, DECISIONS, HANDOFF only.
- **Gotchas:** never poll `COMPLETION_STATUS_KHR` (ADR-103). Long heredocs break: write script files.
  Compare `bench_reedit.py` runs only with equal `segments_rendered`. Do not touch F-13's routes in V11-12.
- **Exact Next 1-3 Steps:** 1. V11-12. 2. V11-13. 3. The push gate, on the user's OK.
- **Read On Demand:** PLAN.md protocol + V11-12 card + its ledger rows | ADR-021, 027, 102, 108

## Exact prompt for V11-12
You are building Chunk 2 of KinetixHTML: V11-12 "Identity closure and purity" (kinetix-html/).
Read HANDOFF.md, then in PLAN.md only: the chunk protocol, the V11-12 card, and ledger rows F-04, F-05,
F-08, F-09, F-12, F-37, F-38, F-39, F-43; then ADR-021, 027, 102, 108. Leave v1.1/V11-hear alone.
Branch v1.1/V11-12 from local main. Do NOT push (F-13). Red first: write each ledger repro as a failing
known-answer test, watch it fail on today's code for the right reason, then fix.
1. Spike first, report numbers, then build: the server records (path -> sha256) of every same-origin byte
   a page load fetched; price it on wolf, showcase45 and ae_showcase before choosing the binding.
2. F-04, F-05: DOM and canvas layers bind to everything they can see (img, CSS url, SVG use, @font-face,
   adopted sheets, open shadow roots, ancestor class/style/variables, scroll); keyed canvases bind to the
   hash of the edit's scripts. Same-size same-mtime swaps must be caught.
3. F-09: one memo stamp, taken once in `_plan`. F-43: `variants` keys on the whole closure.
4. F-08: purity probe, 3 random frames per export drawn in two orders; a mismatch is an error naming the
   scene. Use V11-11's draw lane (F-52). It must never flag a pure edit, three.js/GSAP/Lottie included.
5. F-12: unknown option, uniform, blend, NaN or wrong type raises and names itself. Run every example and
   COPIES of the showcases through it: report what it catches, do not weaken it to pass.
6. F-39: virtual setTimeout/setInterval/Date. F-37, F-38: quoted URLs; `/lib` and `/fonts` mounts only
   where the edit has no such folder.
7. Feature: `Kinetix.strict` Studio overlay naming a scene that is not a function of its frame.
8. Add mutants for each new formula to bench/mutants.py; all must die for the right reason.
Targets: every ledger repro green; a comment-only change renders 0 segments; a change to one file re-renders
only the segments that see it; wolf one-change < 1 s (now 0.80); second-process ae_showcase export
no slower than 47.4 s by more than 3 %; probe + closure cost reported; full gate < 2.5 min green. Report the truth.
Scratch copies in ../kinetix-work/_v11_12/ with their own KINETIX_HOME; D: read-only; kill only your
own processes; look at frames from the delivered MP4; stop Studio servers; clean up. If the context nears
60 %, split at a clean green commit (12a identity: F-04, 05, 09, 43; 12b the rest) and hand off.
Finish with the ADR, ledger rows FIXED, HANDOFF.md holding the exact V11-13 prompt (built from its card
including the push gate), a local commit. No merge, no push: ask the user.
