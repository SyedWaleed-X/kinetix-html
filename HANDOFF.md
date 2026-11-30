# HANDOFF (Last Updated: 2026-12-01)

- **Phase:** V11-19 (Gemini hearing, living EDIT_PLAN.md) and **V11-08a Agent diet** are on `main`
  and **pushed** (2026-12-01). History was rewritten once: no co-author trailers, no lyrics or library
  names in any commit (tree unchanged; old local main kept as `backup/pre-rewrite-main`).
  Commits carry NO co-author trailer from now on (ENGINE.md step 8).
- **Gate:** 466 passed, 161 s (2026-12-01). Seen flaky under load once each: test_edit (dom phase 0),
  test_preview (scrub-back null textContent); both pass alone.
- **What landed (ADR-114):**
  - Pre-read docs 49,678 -> under 30K chars, held by `tests/test_doc_budget.py` (HANDOFF <= 4K too).
    Engine rules moved verbatim to `ENGINE.md`; SKILL §2 is a signature card, §6 the old §2.
    Old docs: `docs/archive/2026-11-30_pre-diet/`.
  - `.mcp.json`: Claude Code -> HTTP server :8765, header from `python -m kinetix.mcp_auth`.
    Approve the project server once; untested from a live Claude Code restart (do it).
  - `bench/mcp_call.py --batch/--describe/--json`; a cut over 4K is now named, never silent.
  - `ingest` replies rows + `details` file (`kinetix.inventory`); `api.ingest` stays the full
    summary for draft/Studio.
- **Numbers:** 10 calls 15.2 s -> 1.27 s (batch); warm per-call client cost 1.45 s -> ~0.005 s;
  ingest 10 real clips 6,090 -> 1,769 chars.
- **Scratch:** `../kinetix-work/_v11_08/` (env.sh = its KINETIX_HOME, ingest before/after).
- **Branches:** leave `v1.1/V11-hear` (worktree `.claude/worktrees/v11-hear`) alone.
- **Gotchas:** ruff format keeps a file's first line ending: a CRLF file stays CRLF. Normalise.
- **Next:** 1. V11-08b (prompt below). 2. V11-14 One writer (prompt: `git show fa3fe87:HANDOFF.md`),
  parallel-safe with 08b except `api.py`. 3. V11-15.
- **Read On Demand:** PLAN.md protocol + V11-08 card | ADR-114

## Exact prompt for V11-08b
Build V11-08b "Agent diet, part 2" in kinetix-html/. Read CLAUDE.md, AGENTS.md, ENGINE.md,
HANDOFF.md, then PLAN.md's protocol and the V11-08 card. Branch v1.1/V11-08b from main.
Do NOT push. In card order, each with a before/after number and a known-answer test:
item 3 (every MCP error `{message, fix}`; a locked file names the file; studio.py json.loads),
5 (captions on audio/`song=false`, analyze on audio-only), 6 (sheets <= 1,000 px wide),
7 (a test pinning tools/list order), 9 (`depth` returns near/far), 11 (images inline),
12-14; spike 8 (`run_script`) only with the KX-COLD-20 gate. Keep the gate no slower;
wolf one-change <= 1.0 s. Scratch in ../kinetix-work/_v11_08b/ with its own KINETIX_HOME.
Finish: ADR, card numbers, HANDOFF.md (<= 4K chars), local commit.
