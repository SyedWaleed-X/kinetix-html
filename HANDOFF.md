# HANDOFF (Last Updated: 2026-11-24)

- **Phase / Milestone:** v1.1, PLAN.md **V11-00 Export integrity (P0)**, IN PROGRESS (stopped
  at a usage limit). Branch `v1.1/V11-00` (from `v1.1-phase-e1` 17b4b04), one WIP commit.
- **Active Goal:** finish V11-00 so the gate goes green (308 tests), then merge into
  `v1.1-phase-e1`. Do not merge into main until then (the user's answer).
- **Root cause (measured, scratch repro):**
  1. Chrome 158's WebCodecs H.264 SPS has no VUI timing_info (Chrome <=157 wrote 1000/120000),
     no bitstream_restriction, no AUD; max_num_ref_frames 2, level 4.0, POC type 2 (no
     B-frames, so pts = dts = N/fps is exact). No SEI in either.
  2. Raw Annex-B has no timestamps; `-framerate` only seeds the probe-time codec context.
     The ~50 probed packets get 1/60 s, and every later one 1 tick (r_frame_rate falls back
     to 1/time_base = 1.2 MHz). The boundary follows `-probesize`: packet 1 at 32 B, 48 at 1 MB.
  3. The check counted packets only, so the 0.83 s file passed, was memoised, and review gave 100.
- **Done (WIP commit, not gate-tested):**
  - `src/kinetix/mp4.py` (new): `video_timing` reads stts/ctts/elst from the moov (skips
    mdat); `check_grid` raises `BrokenTiming(frame=...)` on count, per-frame pts (±1 tick),
    last-frame duration, total ±1 frame. Cost: ms. ffprobe's packet listing is 1.4 s on 20 min
    vs 0.47 s for `-count_packets`.
  - `export.py`: `_splice` adds `setts=ts=N*den/(num*TB):duration=den/(num*TB)`; `finish`
    runs `check_grid` after every splice AND on every reuse; memo key version 2; removed
    `_count_frames`.
  - Verified: the repro mux gives 21.166667 s, 1,270 frames, one stts entry (1270, 20000),
    mux time 0.138 -> 0.147 s. The old file is refused at frame 4: its pre-fix +1-tick jitter
    already breaks the 1-tick tolerance.
- **Exact Next Steps (card items left):**
  1. Run the gate. Expect the 5 export tests to pass now. Add tests: repro mux 21.15-21.17 s
     (skip if absent); a libx264 stream with setts forcing a bad pts at frame 17 is refused
     naming frame 17.
  2. `review` (`api._judge`): catch `mp4.BrokenTiming` from `finish`, then a `broken_timing`
     finding, with `taste.WEIGHTS["broken_timing"] = (100, 100)` so it scores 0.
  3. `inspect_frames`: `finish` records verified exports by resolved path (frames, fps); re-run
     `check_grid` on recorded exports (no tag in the MP4: keeps bytes = timestamps-only diff).
  4. Watchdog in `runtime/kinetix.js exportSegments`: replace the 60 s `bounded` with one
     30 s progress watchdog (`options.stallMs`) that also covers isConfigSupported and uploads,
     and names the stage. `_page_call`: "export stalled" -> fix `uv run kinetix doctor`.
  5. Segment keys: `browser.launch` returns "chrome <version>"; a new runtime
     `encoderConfig(bitrate)` resolves hw/sw; key = (..., browser label, config, hash); pass the
     config into exportSegments.
  6. `export.canary()` (2 s, 320x180@30, fresh seed, deletes its segments + memo); doctor
     check "export canary"; the MCP server runs it on a thread at start and logs to stderr.
  7. Bench (mux <= +5 %, bench_reedit < 1.4 s), wolf/MONSTERS diff, ADR-098, PLAN card, AGENTS row.
- **Notes for later (not V11-00):** BS-RoFormer ViperX 1296/1297 weights are MIT (confirmed).
  Diarization without an HF login: sherpa-onnx (Apache-2.0) or Silero VAD + WeSpeaker/ECAPA.
- **Gotchas:** all 9,314 cached segments predate Chrome 158 and will be orphaned by encoder
  keys (14.5 GB). The repro and scratch files are in the session scratchpad: regenerate them
  with the PLAN card's ffmpeg commands.
- **Read On Demand:** PLAN.md V11-00 card | `src/kinetix/mp4.py` | `export.py` `_splice`/`finish`
