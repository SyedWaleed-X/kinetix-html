# HANDOFF (Last Updated: 2026-11-19 01:10)

- **Phase / Milestone:** PLAN Phase A. Done: A1, A2, A3, A4 (ADR-047/048/049), A6, A7.
  **A5 in progress**: part 1 landed (ADR-050: drafts use flow, motion blur, match cuts;
  two planner bugs fixed); drop hysteresis (ADR-051). Left in A5: captions over a clip's
  own speech, palette looks.
- **Active Goal:** the speed-of-light loop (PLAN): a 5-min edit in ~3-5 min of agent time.

- **Environment Status:** doctor OK. Truth footage `bench/media/truth50/` (Xiph 720p50,
  first 200 frames). Dogfood folders: `bench/media/matchdog/clips` (7 real clips, 10 s
  music = wolf), `bench/media/match60/clips` (same + 60 s music cut from long20 at 120 s),
  `bench/media/slowmo`, `bench/media/mblur*`. Scratch drafts live in `$TEMP/dr` (r5src =
  review5's out.mp4 as a one-clip folder). No MCP server left running.

- **Last Verified Command & Result:**
  - Gate: ruff + format + ty clean; pytest **211 passed, 123 s** wall (budget 150).
  - `BENCH_TOOLS=kinetix uv run python bench/rivals/run.py 10 60`: 10 s 9.7/0.8/2.8 s,
    60 s 20.4/1.1/3.1 s (cold/warm/one change), frame-exact: no regression (BENCHMARKS).
  - 5-min one-clip draft: 142 s -> **40 s cold flow / 3.2 s warm** (plan was 112 s of it:
    O(n^2) overlap in `_pick`; flow per span -> one per clip, FAST, gray from ffmpeg).
  - Montage draft: 6.7 s cold, 1.3 s warm, lint 100; export 179-186 fps (238-241 without
    flow + blur, cache-busted repeats).
  - match60 draft: one match cut (bunny -> park_joy 0.82x); lint 89 -> **100** after the
    drop hysteresis (same export).
- **Files Changed This Turn (paths + 5-word role):**
  - `src/kinetix/flow.py` — ranges, pieces, threads, FAST option
  - `src/kinetix/proxy.py` — `half_gray`: ffmpeg-side luma + resize
  - `src/kinetix/director.py` — slow_spans, match cuts, grid + overlap fixes
  - `src/kinetix/api.py` — draft writes flows per clip
  - `src/kinetix/runtime/kinetix.js` — `flow: [video, ranges]` lookup
  - `tests/test_director.py` — spans, grid, match known answers
  - `src/kinetix/ears.py`, `taste.py`, `exported.py` — drop hysteresis (firm/soft)
  - `bench/rivals/run.py` — BENCH_TOOLS filter; results.kinetix.json
  - SKILL, DECISIONS ADR-050, PLAN, mcp_server INSTRUCTIONS
- **Locked Invariants / Gotchas Discovered:**
  - Per-call overhead dominates many small passes: batch into one video per clip.
  - OpenCV DIS already uses all cores; Python threads add ~2x at most (MEDIUM 35-46 pairs/s
    on 720p proxies, FAST 114-210). Decode via ffmpeg gray at half size, -threads 1.
  - Match cuts inside one clip are usually the same scene (jump cuts): drafts forbid them.
  - Borderline drops flip between a song and its re-encode (rises differ <= 0.002): lint
    judges firm drops (>= 0.21) and exempts soft ones (>= 0.19) (ADR-051).
  - Float sums of speeds: epsilon before ceil/floor when mapping seconds to frames.
  - `rm -rf "$VAR"` is blocked by a safety check: write `"${VAR:?}"`.

- **Exact Next 1–3 Steps:**
  1. A5 rest: captions when a clip's own speech is the audio (runtime/export audio needs
     source in-points, lengths, gain envelopes for ducking; `captions` + `K.caption`
     exist); more than one look (palette from footage into timeline.json `look`).
  2. A8 suite < 120 s (now 123 s; the draft test pays a flow pass).
  3. Then Phase B (Studio) per PLAN.
- **Open questions for the user:** none.

- **Read On Demand:** `DECISIONS.md` ADR-047..051 | `SKILL.md` draft + Time | `PLAN.md`
