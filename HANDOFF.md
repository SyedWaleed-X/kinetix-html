# HANDOFF (Last Updated: 2026-11-18 23:40)

- **Phase / Milestone:** PLAN Phase A. Done: A1, A2, A3, A4 (ADR-047/048/049), A6, A7.
  **A5 in progress**: part 1 landed (ADR-050: drafts use flow, motion blur, match cuts;
  two planner bugs fixed). Left in A5: captions over a clip's own speech, palette looks.
- **Active Goal:** the speed-of-light loop (PLAN): a 5-min edit in ~3-5 min of agent time.

- **Environment Status:** doctor OK. Truth footage `bench/media/truth50/` (Xiph 720p50,
  first 200 frames). Dogfood folders: `bench/media/matchdog/clips` (7 real clips, 10 s
  music = wolf), `bench/media/match60/clips` (same + 60 s music cut from long20 at 120 s),
  `bench/media/slowmo`, `bench/media/mblur*`. Scratch drafts live in `$TEMP/dr` (r5src =
  review5's out.mp4 as a one-clip folder). No MCP server left running.

- **Last Verified Command & Result:**
  - Gate: ruff + format + ty clean; pytest **210 passed, 128 s** wall (budget 150).
  - 5-min one-clip draft: 142 s -> **40 s cold flow / 3.2 s warm** (plan was 112 s of it:
    O(n^2) overlap in `_pick`; flow per span -> one per clip, FAST, gray from ffmpeg).
  - Montage draft: 6.7 s cold, 1.3 s warm, lint 100; export 179-186 fps (238-241 without
    flow + blur, cache-busted repeats).
  - match60 draft: one match cut (bunny -> park_joy 0.82x), lint 89 from a PRE-EXISTING
    drop-detector instability (below).
- **Files Changed This Turn (paths + 5-word role):**
  - `src/kinetix/flow.py` — ranges, pieces, threads, FAST option
  - `src/kinetix/proxy.py` — `half_gray`: ffmpeg-side luma + resize
  - `src/kinetix/director.py` — slow_spans, match cuts, grid + overlap fixes
  - `src/kinetix/api.py` — draft writes flows per clip
  - `src/kinetix/runtime/kinetix.js` — `flow: [video, ranges]` lookup
  - `tests/test_director.py` — spans, grid, match known answers
  - SKILL, DECISIONS ADR-050, PLAN, mcp_server INSTRUCTIONS
- **Locked Invariants / Gotchas Discovered:**
  - Per-call overhead dominates many small passes: batch into one video per clip.
  - OpenCV DIS already uses all cores; Python threads add ~2x at most (MEDIUM 35-46 pairs/s
    on 720p proxies, FAST 114-210). Decode via ffmpeg gray at half size, -threads 1.
  - Match cuts inside one clip are usually the same scene (jump cuts): drafts forbid them.
  - Drop detection at the MAX_DROPS = 16 cap is unstable between source music and the
    export's audio: lint then flags a "dead drop" + an off-grid drop cut. Pre-existing.
  - Float sums of speeds: epsilon before ceil/floor when mapping seconds to frames.
  - `rm -rf "$VAR"` is blocked by a safety check: write `"${VAR:?}"`.

- **Exact Next 1–3 Steps:**
  1. Drop detector stability (ears.find_drops at the 16 cap; relative threshold or a
     margin), ANALYZER_VERSION bump, then `bench/media/match60` draft must lint 100.
  2. A5 rest: captions when a clip's own speech is the audio (runtime/export audio needs
     source in-points, lengths, gain envelopes for ducking; `captions` + `K.caption`
     exist); more than one look (palette from footage into timeline.json `look`).
  3. A8 suite < 120 s (now 128 s; the draft test pays a flow pass).
- **Open questions for the user:** none.

- **Read On Demand:** `DECISIONS.md` ADR-047..050 | `SKILL.md` draft + Time | `PLAN.md`
