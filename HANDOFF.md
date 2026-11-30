# HANDOFF (Last Updated: 2026-11-30)

- **Phase / Milestone:** **V11-19 Gemini hearing + living plan: DONE and fast-forwarded into local `main` (87c695e).**
  NOT pushed. **Next: V11-14 One writer** (plus V11-08 / V11-18b / V12-20 if run as parallel sessions).
- **Gate:** see the commit message for this branch's run (ruff, format, ty, pytest -n 3). 7 new tests, ~2 s.
- **What landed (ADR-112, 113):**
  - `kinetix.gemini`: stdlib POST to the Interactions API, `store:false`, key in a header only, fallback on
    429/5xx/timeouts with reasons, cache by (sha, model, PROMPT_VERSION).
  - `lyrics.transcribe`: when keyed, the vocal stem (16k mono MP3) goes to Gemini 3.5 Transcribe; its words are
    timed by our aligner, then `fuse` keeps the aligner's time where Gemini agrees within 0.15 s, else Gemini's.
    The memo is keyed by hearer.
  - `doctor`: "gemini hearing" (live model list); `captions` notes name the hearer and that vocals left.
  - SECURITY.md; EDIT_PLAN.md rule in WORKFLOW/PLAYBOOK Card 0/SKILL, plus a `review` note (missing/stale plan).
  - `tools/` gitignored: gemini-api-cli 0.5.0 at `tools/gemini-api-cli/v0.5.0/` (sha256 checked).
- **Numbers (BENCHMARKS "Gemini hearing"):** fused median 3.5 / p90 11.4 / max 16.8 frames vs local 4.1 / 22.0 / 53.6.
  Text tied. +-1 frame NOT reached (best 25 %). Free key: hydrogen + Flash 503 all day; neon/argon/carbon/Pro 0 quota.
- **Needs the user:** (1) push. The tree is clean (library names -> ../kinetix-work/kx-cold-20/inputs.local.json,
  lyrics redacted), but the unpushed commits (35 now) still carry them in history (from 1ef8fff): push a squashed
  commit, or rewrite that range, or accept it. (2) Gate tried with GPU tests on one worker: 166 s, no gain, reverted.
  (3) The key: set it as a user env var (`setx GEMINI_API_KEY ...`). It was pasted in chat: rotate it if that matters.
- **Scratch:** `../kinetix-work/_gemini/` (bench runs, heard words, fuzz spike, consult reply, its own KINETIX_HOME).
- **Open:** F-57, F-58, F-53, F-54. Rerun `bench/gemini_lyrics_bench.py` when hydrogen answers.
- **Branches:** `v1.1/V11-hear` (56388d2, worktree `.claude/worktrees/v11-hear`) unmerged: leave it alone.
- **Gotchas:** Python `write_text` writes CRLF here (normalise to LF). Model ids hold dots: never `partition(".")` them.
- **Exact Next 1-3 Steps:** 1. The user's push decision (history). 2. V11-14 (prompt below), from local main. 3. V11-15.
- **Read On Demand:** PLAN.md protocol + V11-14 card | ADR-106, 111, 112


## Exact prompt for V11-14
You are building Chunk 4 of KinetixHTML: V11-14 "One writer" (kinetix-html/). Read CLAUDE.md, AGENTS.md,
HANDOFF.md, then in PLAN.md only: the chunk protocol, the V11-14 card, and ledger rows F-10, F-11, F-16,
F-17, F-18, F-19, F-30, F-36, F-44, F-45, F-51; then ADR-057, 106, 111. Leave v1.1/V11-hear alone. Branch
v1.1/V11-14 from local main (check V11-13 is merged into it; if not, ask). Do NOT push. The card is M and
may split: 14a = log + undo + SSE + F-51, 14b = robustness (F-16..F-19, F-30, F-36, F-44, F-45); if the
context nears 60 % after 14a, commit and hand off 14b. Red first: each flaw a failing test, red on today's
code for the right reason, then green.
1. `timeline.append(base_rev, ops, author)` under an inter-process file lock; unique temp + replace retry
   + fsync; the log is the truth, undo a cursor, per-author undo; a stale `base_rev` rebases when the
   pointers do not overlap, else a conflict naming them. Known answer: 4 processes x 100 patches = 400 of
   400 present; kill -9 mid-write x 200: always readable, at most one op lost (F-10, F-11).
2. Cuts get stable ids; Studio keys queue in order and name cuts by id (F-51: 10 quick X presses = 10).
3. SSE `/__kinetix/studio/events` replaces the 300 ms poll: it goes through the V11-13 gate (token,
   Host), has a deadline and a connection cap, and a test enumerates it in the route table.
4. `kinetix cache` (`--prune 10GB`, LRU by use); prune keeps every segment of the current export (F-18).
   Cache memo safe across processes and torn JSON (F-17). Export survives an open out.mp4 (F-19).
5. Deadlines on ready/plan/snapshots; a hung tab is recycled, MCP stays alive (F-16). One face detector
   per thread (F-30). Non-ASCII folders keep pictures (F-36). Studio handlers answer bad input with a
   400 naming the field, never a dropped socket (F-44). F-45's five items each with a test.
6. Authorship on every change ("agent", "you"), ready for ghost diffs (V13-09).
7. Mutants of the lock, rebase, undo cursor and prune in bench/mutants.py; all die for the right reason.
Targets: every flaw a red-then-green test; wolf one-change no slower than 1.0 s; gate < 2.5 min green (it
is over: ~160 s on main too; trim as you add, e.g. the slowest tests in `--durations`); look at the Studio.
Scratch in ../kinetix-work/_v11_14/ with its own KINETIX_HOME; kill only your own processes; stop servers.
Finish with the ADR, ledger rows FIXED, HANDOFF.md with the exact next prompt (V11-15, from its card), a
local commit. No merge, no push: ask the user.
