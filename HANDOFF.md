# HANDOFF (Last Updated: 2026-11-19 13:40)

- **Phase / Milestone:** Phase A done (A8 rest on demand). **A9 lean audit done** (ADR-056).
  Phase B started: **B1 Studio timeline** next (design below).
- **Active Goal:** the speed-of-light loop: a 5-min edit in ~3-5 min of agent time; now a
  human door (Studio) over the same timeline.json + patch.

- **Environment Status:** doctor OK (whisper CUDA). Dogfood folders (gitignored):
  `bench/media/a9/` (clips, clips2 = cold copies of voice60 + pan_left; session1/2.jsonl =
  timed MCP call logs; clips-draft, clips2-draft). No server or worktree left running.

- **Last Verified Command & Result:**
  - Gate: ruff + format + ty clean; pytest **222 passed, 127 s** gate wall (budget 150).
  - A9 session through MCP, same 10 calls on cold clips: tool time **114 -> 64.9 s**
    (draft 38.6 -> 18.5, first review 36.3 -> 29.2, look/punch review 25.9 -> 5.6).
  - `bench/bench_draft.py examples/montage/clips <scratch>`: passes cold 9.1 -> 4.2 s,
    all warm 2.72 -> 0.15 s; 60 s six clips 7.7 / 0.33 s.
  - Tool list + instructions 16.4K -> 12.7K chars; 22 -> 18 tools.
- **Files Changed This Turn (paths + 5-word role):**
  - `src/kinetix/api.py` — merged tools, draft overlap, docstrings
  - `src/kinetix/review.py` — cuts named by timeline index
  - `src/kinetix/capabilities.py` — 18 tools; Git Bash paths
  - `src/kinetix/media.py` — in-process probe memo
  - `src/kinetix/runtime/draft.html` — draft engine (was director string)
  - `src/kinetix/mcp_server.py` — instructions describe the loop
  - `bench/mcp_call.py` (KINETIX_MCP_LOG), `bench/bench_draft.py` — session + pass timing
  - tests (call sites, cut naming, MSYS path, punch dirty segments), SKILL/README/AGENTS/
    ARCHITECTURE/PLAN, DECISIONS ADR-056
- **Locked Invariants / Gotchas Discovered:**
  - A value that changes no pixels on a frame must not reach that frame's draw commands
    (they are the segment cache key): the engine passes `reach` only where punch > 0.01.
  - Review "cut #i" / moment `cut` / draft `cut_list` "#i" = `/cuts/i` (array index, not
    time order). Without a timeline.json cuts are numbered #1.. as seen.
  - `inspect_frames` / `render_frames` with ONE frame return it alone at full size.
  - `media.probe` is memoized in process on (path, size, mtime_ns).
  - Heredocs with nested quotes break in this shell: write patch scripts with the Write tool.

- **Exact Next 1–3 Steps:**
  1. B1 Studio: `kinetix studio <edit>` hosts `/__kinetix/studio` (one vanilla page: the
     edit in an iframe driven through its own player controls + Canvas2D timeline: cuts
     #i with proxy thumbs, drops D1.., beat grid, energy, markers, playhead). Edits are
     POSTs that become `api.patch` ops (split/roll/delete computed in `studio.py` with the
     director's speed math: shifted stops keep the curve exact), undo/redo via `api.undo`;
     the page polls a stat key (~4 Hz) and reloads keeping the playhead. Keys: Space,
     arrows, J/K/L, S split, X delete (previous cut covers it: keeps the beat grid), M
     marker, B snap, Ctrl+Z/Y. Tests: split/roll ops exact vs consumed_s; pixels equal
     across a split; page loads, S/X land as patches.
  2. ADR-056 Revisit: start the first export in the background when `draft` returns.
  3. Director taste: scale each drop's hit with its strength (16 equal hits read monotone).
- **Open questions for the user:** none.

- **Read On Demand:** `DECISIONS.md` ADR-043 (timeline/patch), ADR-056 | `PLAN.md` Phase B
