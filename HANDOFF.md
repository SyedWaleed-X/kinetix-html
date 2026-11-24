# HANDOFF (Last Updated: 2026-11-24)

- **Phase / Milestone:** the v1.1 -> v2.0 re-plan is done (audit, cold benchmark, roadmap).
  v1.1 starts with PLAN.md **V11-00 Export integrity (P0)**. Branch `v1.1-phase-e1`
  (E1-E1.6 + this plan): not pushed, not merged to main.
- **Active Goal:** v1.1 "Truth, Blocks, Diet": a fresh agent makes KX-COLD-20 with 0 hand-built
  tools, words <= 1 frame median off, and <= 1/3 of today's tokens (the PLAN.md outcome table).
- **Environment Status:**
  - **The gate is RED: 303 pass, 5 export-exactness tests fail.** Chrome auto-updated to
    158.0.8127.37 at 06:46 on 2026-11-24 and its encoder output now mistimes exports. That is
    V11-00, not this session (no src/ or tests/ changes).
  - No Kinetix servers are running (8765 and 8766 free). A stray `node.exe` (PID 13232, the
    benchmark server's Playwright driver) may linger: stopping it was blocked by the auto-mode
    classifier, and it is harmless.
- **Latest (this session):**
  - **Audit vs code:** E1-E1.6 landed; Phases 2-5 are missing or partial. 10 structural risks
    (api.py 1,970 lines, `edit()` 1,272 lines, Python/JS math duplicated, lint truth). The
    PLAN cards cite file:line.
  - **KX-COLD-20 v1** (fresh agent, cold cache): 27.7 min active, 149K output tokens, 91 calls,
    7 hand-built scripts (16.5K chars). Words median 2.3 / p90 9.4 frames off, cuts p90
    158 ms, GPU busy 29 %. The export played as 0.83 s.
  - **Forensics:** showcase edits cost 115-317K output tokens ($28.69 for SHOWCASE45); think
    time is 2-8x tool time. The research findings are folded into the PLAN cards.
- **Last Verified Command & Result:**
  - `ruff check .`, `ruff format --check .`, `ty check`: clean. `pytest -n 3`: 303 passed,
    5 failed (above).
  - `bench/cold_edit/score.py`: the run scores words 2.31 / 9.38 frames and cuts 10 / 158 ms;
    SHOWCASE45 scores 0.12 frames and 4.7 ms.
  - Repro: `ffmpeg -f h264 -framerate 60/1 -i stream.h264 -c copy` gives 0.834 s;
    `-bsf:v setts=ts=N/(60*TB)` gives 21.15 s and 1,270 frames.
- **Files Changed This Turn:**
  - PLAN.md (roadmap + chunk cards; V1.1.md folded in), AGENTS.md (leaner, measured
    invariants), WORKFLOW.md (no writes to source folders, stopgap tools).
  - EDIT_PLAYBOOK.md (a Card), ARCHITECTURE.md (drift + target), DECISIONS.md (index +
    ADR-093..097), BENCHMARKS.md (KX-COLD-20, forensics, the budget table).
  - CLAUDE.md, pyproject.toml (E501 ignore for bench/cold_edit), `bench/cold_edit/` (new).
  - `docs/archive/2026-11-24_pre-roadmap/`: every replaced doc, word for word.
- **Locked Invariants / Gotchas Discovered:**
  - The export check counts packets, not timestamps; `review` scored a broken file 100.
  - Segment keys omit the encoder identity, so old and new Chrome segments can splice
    (V11-00 item 8).
  - `captions(song)` with a cold server takes 79 s (budget 38 s), and its words collapse on
    held notes.
  - Never write into source folders (ADR-094). The 66 old `shots/` files on D: are left alone.
  - `mcp_call.py`: 1.1 s per call, `--list` truncated, replies cut at 4K.
  - A usage limit kills background agents mid-run; `SendMessage` resumes them.
- **Exact Next 1–3 Steps:**
  1. **V11-00 Export integrity:** root cause (Chrome 158 vs pre-update segments), explicit
     timestamps, a duration/pts check, a canary, encoder-keyed segments. The gate goes green.
  2. V11-01 Sync truth in review. V11-08 and V11-09 can run in parallel sessions.
  3. V11-02 lyrics, then V11-03 beats. Pull V12-01 (TransNetV2) forward when a session is free.
- **Open questions for the user:** merge `v1.1-phase-e1` into main? The BS-RoFormer weights
  licence; the diarization model (pyannote's weights are gated).
- **Read On Demand:** PLAN.md (protocol + your card) | WORKFLOW.md | BENCHMARKS.md "KX-COLD-20 v1" |
  `../kinetix-work/kx-cold-20/README.md`
