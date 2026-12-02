# HANDOFF (Last Updated: 2026-12-02)

- **Phase:** V11-08b merged into local `main` (ff). README hero = LET THE WORLD BURN (docs/media/burn.webp,
  as on the profile page), on local `main`. **V11-14 One writer**: 14a done + most of 14b on branch
  `v1.1/V11-14` (from main), local commits only. NOTHING pushed: `main` is ahead of origin; ask the user.
- **Gate:** green 2026-12-02, 158 s (ruff, format, ty, pytest -n 3); wolf one-change warm 0.81 s.
  test_edit (dom phase 0.0) flaked once under -n 3 load, passes alone (seen before).
- **What landed (ADR-116):** `timeline.append`/`step_back`: inter-process lock (re-entrant), log first
  (fsync) then atomic file, `recover` (torn tail cut, lagging file rolled forward, hand edits logged),
  per-author undo by inverse ops, base_rev rebase or a named conflict. Cut ids (random), Studio edits
  queued in order and resolved by id under the lock. SSE `/__kinetix/studio/events` (gate, 8 max,
  300 s). `cache` capability (prune LRU, current export kept); memo one file per state. Open out.mp4
  named; YuNet per thread; images by bytes; Studio 400s name the field.
- **Numbers:** 4x100 patches 400/400; 200 kill -9: file == log every time (`bench/v11_14_chaos.py`,
  123 s); 10 X presses = 10 cuts; patch -> Studio < 0.3 s.
- **Scratch:** `../kinetix-work/_v11_14/` (gate.log, chaos/).
- **Branches:** leave `v1.1/V11-hear` alone.
- **Gotchas:** shell heredocs feeding Python mangle `\n`; write files with the edit tools. Windows can
  refuse a READ of a file being replaced: use `timeline.read_bytes` (bounded retry).
- **Next:** 1. The user: push `main`? merge `v1.1/V11-14`? 2. V11-14b rest (prompt below). 3. V11-15.
- **Read On Demand:** PLAN.md protocol + V11-14 card | ADR-106, 116

## Exact prompt for V11-14b (rest)
Finish V11-14 in kinetix-html/ on branch `v1.1/V11-14`. Read CLAUDE.md, AGENTS.md, ENGINE.md,
HANDOFF.md, PLAN.md's protocol, the V11-14 card, ledger rows F-16 and F-45, and ADR-116. Red first.
1. F-16: deadlines on ready/plan/snapshots (`export.py` `_READY`, `session.py`); a page that never
   becomes ready is recycled and the MCP server keeps answering (known answer: `k.data` on a hanging
   URL, then an unrelated render completes).
2. F-45's five items, each with a test: truncated downloads cached as good (`fetch.py`), `feed`
   leaking ffmpeg on error (`proc.py`), pins watcher keyed by index (`pins.py`), leading `-` paths
   (`media.py`), pipe + emoji UnicodeEncodeError (`cli.py`).
3. Mutants in bench/mutants.py of the lock, the rebase overlap, the undo cursor and prune's
   protection; all die for the right reason.
Keep the gate green; wolf one-change <= 1.0 s. Scratch ../kinetix-work/_v11_14/. Finish: ADR-116
"Open" line, ledger rows FIXED, HANDOFF, local commit. No push, no merge: ask the user.
