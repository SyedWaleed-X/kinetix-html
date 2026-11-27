# HANDOFF (Last Updated: 2026-11-27)

- **Phase / Milestone:** Chunk 2 = **V11-12: DONE** on branch `v1.1/V11-12` (from local `main` 13eeb76).
  NOT merged, NOT pushed: ask the user. **Next: Chunk 3 = V11-13 Locked door** (prompt below).
- **Gate:** ruff, ty, 446 tests green; final run 11-27 **152 s** (limit 150: MISSED by 2 s; earlier 142-160 s;
  main 120-137 s). Mutants **61 of 61** killed for the right reason, 642 s (Chrome 158, RTX 3060).
  `.venv` holds a hand-installed `beat_this` (not in uv.lock): the spike's ignore now covers both states.
- **Numbers:** PLAN.md V11-12 card. wolf one-change 0.98-1.00 s (limit 1.0: only just; main 0.85).
- **Needs the user's eye:** F-55 changes looks: the opacity and transform a layer's OWN root carries are
  now drawn every frame (they froze or were ignored). Both showcases render as before (140 frames equal).
- **Open:** F-57 (a dark saturated ending is called "black in the file": examples/velocity cannot be
  exported, on main too), F-58 (a keyed canvas is not bound to timeline.json: its key must name the
  values), F-53, F-54. An unknown ease name is still linear (documented, tested). One seen flake:
  `artefact._watch` PermissionError on a fresh segment (Windows sharing), 2 in ~25 gate runs, old code.
- **PUSH BAN until V11-13 is merged:** the repo is public and the ledger describes F-13.
- **Branches:** `v1.1/V11-hear` (56388d2, worktree `.claude/worktrees/v11-hear`) unmerged: leave it alone.
- **Gotchas:** long shell heredocs break and eat backslashes: write script files. Never poll
  `COMPLETION_STATUS_KHR`. A 0 ms setTimeout after load is virtual too. `/lib`, `/fonts`: the edit's file
  wins file by file. `python` is LibreOffice's and hangs: `uv run python`.
- **Exact Next 1-3 Steps:** 1. The user's OK to merge V11-12 into local `main`. 2. V11-13. 3. The push gate.
- **Read On Demand:** PLAN.md protocol + V11-13 card + its ledger rows | ADR-102, 106, 109, 110

## Exact prompt for V11-13
You are building Chunk 3 of KinetixHTML: V11-13 "Locked door" (kinetix-html/). Read CLAUDE.md, AGENTS.md,
HANDOFF.md, then in PLAN.md only: the chunk protocol, the V11-13 card, and ledger rows F-13, F-14, F-15;
then ADR-102, 106, 109. Leave v1.1/V11-hear alone. Branch v1.1/V11-13 from local main (check V11-12 is
merged into it; if not, ask). Do NOT push. Red first: write each attack as a failing test that runs against
OUR loopback servers only, watch it succeed on today's code for the right reason, then close it.
1. Every server (Studio, Home, export, MCP HTTP): a per-server 128-bit token (cookie SameSite=Strict, plus
   a header on writes), on every read AND write route. A test enumerates the real route table (routes,
   handlers, posts, mounts, sink), so a new route cannot be forgotten.
2. Host allowlist; Origin checked on every write, the sink PUT too; `close_connection` on every early reply
   (an unread body must never become the next request).
3. Reject UNC, drive, ADS, 8.3, dotfile, backslash and symlink-out paths BEFORE any filesystem call (F-14:
   no SMB connect); media limited to files the edit declares or that lie beside it (`project._source`,
   `LocalServer.find`, `/__kinetix/json`; keep the closure's `find` working, ADR-109).
4. Sink allowlist + size cap, socket timeouts, a thread cap (F-15).
5. CSP on the Studio page; the edit iframe sandboxed on its own origin (second port), so an edit's code
   cannot call Studio routes. The Studio drives the player through `contentWindow` and `contentDocument`
   today (seek, `Kinetix.strict`, `#k-scrub`, key capture, pins, RESUME): move that to postMessage.
6. Mutants of the token, Host, Origin and path checks in bench/mutants.py; all must die for the right reason.
PUSH GATE (the user's: `main` and the public README wait for this card). F-13 is closed only when ALL hold;
a green unit test alone is not enough:
 a. Every write AND read route refuses without the token, on every server we start.
 b. Cross-origin no-cors POST (with keep-alive body smuggling), DNS rebinding, a foreign Host, and
    absolute/UNC/ADS/8.3/dotfile/symlink-out paths all fail, driven from real Chrome AND from raw sockets
    with no browser protection (Local Network Access must not be what saves us).
 c. Mutants of the token, Host and path checks die. Studio, Home, export and MCP still work end to end.
 d. F-14 and F-15 FIXED too. F-13's row says fixed-in, so a reader of the pushed ledger has a safe version.
 e. Scan every commit in origin/main..main for secrets, private paths, copyrighted media and lyrics.
Then, only on the user's OK: push `main`, update README.md's hero and numbers. The profile repo is done.
Targets: every attack a red-then-green test; wolf one-change no slower than 1.0 s; gate < 2.5 min green (it
is at the limit: trim as you add); look at the Studio and delivered frames. Report the truth, misses included.
Scratch in ../kinetix-work/_v11_13/ with its own KINETIX_HOME; D: read-only; kill only your own processes;
stop servers; clean up by literal absolute path. Finish with the ADR, ledger rows FIXED, HANDOFF.md holding
the exact next prompt (V11-14, built from its card), a local commit. No merge, no push: ask the user.
