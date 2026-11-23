# HANDOFF (Last Updated: 2026-11-24)

- **Phase / Milestone:** Phases E1, E1.5, E1.6 done on branch `v1.1-phase-e1` (not pushed).
  This turn: SHOWCASE45 v2 after the user's review of v1 (random shots, gimmick effects, loose
  sync, early lyrics); lessons codified in `EDIT_PLAYBOOK.md` §15. Next: E2 + the gaps below.
- **Active Goal:** two equal doors over one data file + patch log: agents (MCP/CLI) and people
  (`kinetix studio`); the editor knows the footage, the words, the lyrics and the beats.

- **Environment Status:** MCP HTTP server may still be running on :8765 (this project's
  process, safe to stop). `../kinetix-work/showcase45/` holds the edit (v1 kept in `scan/`);
  split shots live beside the D: sources in `<source folder>/shots/` (originals untouched).
- **Latest (v4, 2026-11-24):** user's 2nd review applied. Lyrics fixed (CTC aligner
  `showcase45/tools/ctc_align.py` + whisper large-v3-turbo on the vocal stem); the Colossal burns
  (matte flames); the ring is head-tracked; master `showcase45/out.mp4` (-14.0 LUFS, -1.9 dBTP).
  v5 = out.mp4, lint 88 (strobe in v4 fire fixed; 4 off-beat flags = lint grid vs measured grid,
  1 is a source drawing change). Open files lock exports on Windows (WinError 5): export to a new path.
- **Last Verified Command & Result:**
  - showcase45 v2: `export` 2700 frames 1080p60 in 35.7 s (84.5 fps render); `review` lint 100
    with beat rules self-skipped (0.70 < 0.75 pulse); sync verified by hand: 37 cuts on the
    anchored grid, type first frames on the sung onsets (BURN f350 vs f349, END f767 vs f766).
    Master -14.0 LUFS, -1.9 dBTP, LRA 11.7, -91 dB silence before the final drop.
  - Gate not run (no src/ changes; docs only). Last gate: 308 passed.
- **Files Changed This Turn (paths + 5-word role):**
  - `EDIT_PLAYBOOK.md` §15 NEW: lessons from real reviews
  - `WORKFLOW.md` read §15 before every edit
  - `HANDOFF.md` this file
  - `../kinetix-work/showcase45/` v2 edit, README, tools (grid2, realign, notes)
- **Locked Invariants / Gotchas Discovered:**
  - Beat trackers (music.json here) sat a median 27 ms off the real attacks (93/119 > 30 ms).
    The bar accents of this song are a 0.6451 s grid within 1 ms: anchor on strong attacks,
    interpolate weak beats; snapping weak beats grabs hi-hats (moved cuts up to 118 ms).
  - Qwen3 forced aligner collapses on held sung notes even with correct text on short windows;
    verse lines align fine. pyin note onsets on the vocal stem give the chorus words.
  - Lint beat grid = a tracker on the exported mix (SFX included); it disagreed with measured
    attacks by 3-8 frames and self-skips on audio edits. It should take `timeline.beats`.
  - Shot detection misses 2-frame flash inserts, dissolves, foreground wipes, Twixtor-blended
    cuts (showcase45/tools/shots_detect.py; E2 needs a frame-look pass).
  - Export mix has no true-peak limiter (raw -0.6 dBTP); ffmpeg loudnorm 2-pass goes dynamic and
    crushes LRA: use linear gain + `alimiter` at 192 kHz. Per-channel highlight roll-off turns
    fire lime: roll off on luma. GSAP `fromTo` renders its from-state immediately.
  - Eye positions from thumbnails were off by a whole eye: measure on full-size frames.
  - Bash heredocs with mixed quotes/`$` break in this shell: write scripts with the file tool.
- **Exact Next 1–3 Steps:**
  1. Lint: use the edit's own `timeline.json` beats when present; add a "type visible on its
     word" rule (first visible frame vs `words` onsets).
  2. E2 footage workflow: productise shots_detect (+ dissolve/flash/Twixtor), Qwen3-VL names.
  3. A master true-peak limiter in the export mix; E5 lyric re-alignment (pitch for held notes).
- **Open questions for the user:** BS-RoFormer weights have no stated licence (OK locally);
  which diarization model is acceptable (pyannote's weights are gated behind a HF login).

- **Read On Demand:** `WORKFLOW.md` | `EDIT_PLAYBOOK.md` §15 | `V1.1.md` | `PLAN.md` Phase E |
  `../kinetix-work/showcase45/README.md`
