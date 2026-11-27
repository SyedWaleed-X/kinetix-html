# HANDOFF (Last Updated: 2026-11-27)

- **Phase / Milestone:** Chunk 3 = **V11-13 Locked door: DONE** on branch `v1.1/V11-13` (from local `main`
  536846e, V11-12 merged). NOT merged, NOT pushed: ask the user. **Next: Chunk 4 = V11-14 One writer.**
- **Gate:** ruff, ruff format, ty clean; pytest -n 3 green, 455 tests in 157 s (limit 150: OVER by 7 s; main 160 s the same day, earlier runs 160-167 s).
  Mutants 78 of 78 killed for the right reason, 802 s (17 new door mutants).
- **What landed (ADR-111):** one gate in `serve.py` for every server (Host allowlist, 128-bit token by
  `?kx=`/`X-Kinetix-Token` -> `kx<port>` SameSite=Strict HttpOnly cookie, writes need the token said +
  no foreign Origin, another port's sub-requests need it said, every refusal closes, a refused body
  <= 1 MB is drained never parsed); paths judged as text first; media outside an edit only if the edit
  names it; sink allowlist + 256 MB cap; 15 s socket timeout; 64 requests at once, backlog 128. Studio:
  the edit plays on a second server, sandboxed, hash CSP; Studio <-> player by postMessage (runtime
  bridge in `kinetix.js`), keyframe math shared as `runtime/ease.js`. MCP HTTP: token + Host in front of
  the SDK app (`.kinetix-cache/mcp-http.token`, `bench/mcp_call.py` sends it), 32 connections, 15 s idle.
- **Push gate evidence (a-e):** `../kinetix-work/_v11_13/PUSH_GATE.md` (also in the session notes folder).
  e found no secrets and no media; it flags for the user: `bench/cold_edit/inputs.json` (their library's
  folder names and song/anime file names) and two short lyric fragments in EDIT_PLAYBOOK/WORKFLOW.
- **Numbers:** wolf one-change warm, 1 segment: main 0.87-0.90 s, this branch 0.84-0.87 s (same hour).
- **Needs the user's eye:** the Studio looks and plays as before (checked: wolf-demo, keys inside the
  player move the playhead, frame 252 of the MCP export correct). Edits that name media by an absolute
  path still play (the edit declares it); a page asking for any other path outside the edit is refused.
- **Open:** F-57, F-58, F-53, F-54. Known flake seen again once: `artefact._watch` PermissionError on a fresh
  segment (Windows sharing, old code). `test_the_home_lists_recent...` was order-dependent (shared recents):
  fixed in the test.
- **Branches:** `v1.1/V11-hear` (56388d2, worktree `.claude/worktrees/v11-hear`) unmerged: leave it alone.
- **Gotchas:** long shell heredocs eat backslashes and quotes: write patch scripts with the file tool.
  Chrome refuses a cross-port iframe under COEP unless the framed document says CORP cross-origin.
  `http.server` closes by itself when a reply sends `Connection: close`. No symlinks without admin
  here: tests use a directory junction.
- **Exact Next 1-3 Steps:** 1. The user's OK to merge V11-13 into local `main`, then push `main` and update
  README.md's hero and numbers (only on that OK). 2. V11-14 (prompt below). 3. V11-15.
- **Read On Demand:** PLAN.md protocol + V11-14 card + its ledger rows | ADR-106, 111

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
