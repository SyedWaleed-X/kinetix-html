# HANDOFF (Last Updated: 2026-11-24)

- **Phase / Milestone:** v1.1, PLAN.md **V11-00 Export integrity (P0): DONE and merged**:
  `main`, `v1.1-phase-e1` and `v1.1/V11-00` all at the gate-green V11-00 commit
  (fast-forwards, refs moved in place). Nothing pushed: origin/main is behind.
- **Active Goal:** start V11-01 (Sync truth in review) on `v1.1/V11-01` from `v1.1-phase-e1`.
- **Environment Status:**
  - Gate GREEN: ruff, format, ty (1 pre-existing bench/ warning), `pytest -n 3`: 316 passed
    in 1.9 min (308 + 8 new in `tests/test_export_timing.py`). One Studio drag test
    (`test_the_crop_view_drags_a_vertical_shots_window`) flaked once under -n 3, passes alone.
  - Chrome 158.0.8127.37. No Kinetix servers running.
  - Another session committed two EDIT_PLAYBOOK-only commits on this branch (9d427e4, a741338).
- **Root cause (two Chrome 158 breaks, both measured):**
  1. Timing: the SPS lost VUI timing_info; ffmpeg's raw h264 demuxer applies `-framerate`
     only to the ~50 probed packets, then 1 tick each (r_frame_rate = 1/time_base). Export
     checked packet counts only. Fix: setts timestamps + durations; `mp4.check_grid`.
  2. Colour: the hardware encoder now writes full-range BT.709 (black Y=0, white 255, red 55)
     with no colour VUI; the mux tagged limited, crushing darks (the test_motion failure).
     Fix: tag the range `decoderConfig.colorSpace` reports (software encoder: limited).
- **Latest (this session):** `mp4.py` (index reader + grid check), export: setts, check on
  every splice and reuse, segments keyed by "chrome <version>" + resolved encoder config,
  colour report per encoder (`.kinetix-cache/encoders`), records for inspect_frames,
  `canary()`; runtime: `encoderConfig`, one 30 s stage-naming watchdog; review
  `broken_timing` (scores 0); doctor `export canary`; MCP start canary (stderr).
- **Last Verified Command & Result:** see PLAN.md V11-00 "Result" for every number.
- **Files Changed This Turn:** src/kinetix/{mp4 (new), export, exported, api, browser,
  doctor, mcp_server, taste}.py, runtime/kinetix.js, tests/test_export_timing.py (new),
  tests/test_preview.py (range by truth), tests/test_toolkit.py (grain bar 0.5 -> 0.45,
  measured), bench/v11_00_mux.py + v11_00_setts.py (new), AGENTS.md, DECISIONS.md
  (ADR-098), PLAN.md, HANDOFF.md.
- **Locked Invariants / Gotchas Discovered:**
  - Segment colour is per encoder: never decode a segment without `_tags(plan.full_range)`.
  - The 9,314 cached segments (14.5 GB) predate encoder keys: orphaned, safe to prune.
  - Grain through Chrome 158's encoder keeps 0.487 of its strength (was > 0.5 measured with
    the wrong range tag stretching levels by 255/219).
  - A synchronous infinite loop in edit code still freezes an export: the watchdog lives in
    the page and needs its event loop (Playwright's sync evaluate cannot be interrupted).
- **Exact Next 1–3 Steps:**
  1. V11-01 Sync truth in review. V11-08 and V11-09 can run in parallel sessions.
  2. V11-02 lyrics, then V11-03 beats.
  3. Push `main` only when the user asks; optionally prune the orphaned segments.
- **Notes for later:** BS-RoFormer ViperX 1296/1297 weights are MIT (user confirmed).
  Diarization without an HF login: sherpa-onnx offline diarization (Apache-2.0, 3dspeaker +
  segmentation) or Silero VAD + WeSpeaker/ECAPA clustering.
- **Read On Demand:** PLAN.md (protocol + your card) | DECISIONS.md ADR-098 | WORKFLOW.md
