# HANDOFF (Last Updated: 2026-11-23)

- **Phase / Milestone:** Phases E1, E1.5, E1.6 done on branch `v1.1-phase-e1` (not pushed).
  This turn: the SHOWCASE45 edit (dogfood of the whole WORKFLOW, no src/kinetix changes).
  Next: E2 (the footage workflow this edit did by hand).
- **Active Goal:** two equal doors over one data file + patch log: agents (MCP/CLI) and people
  (`kinetix studio`); the editor knows the footage, the words, the lyrics and the beats.

- **Environment Status:** MCP HTTP server may still be running on :8765 (started this turn with
  `uv run kinetix mcp --http --port 8765`; this project's process, safe to stop).
  `../kinetix-work/showcase45/` holds the edit; split shots were written beside the D: sources
  in `<source folder>/shots/` (63 shots + shots.json each, originals untouched).
- **Last Verified Command & Result:**
  - showcase45: `export` 2700 frames 1080p60 in 48.8 s (57.8 fps render, GPU-bound: wait
    12.7 ms/frame); `review` lint 100 (82 -> 94 -> 100, real contrast fixes); master
    -14.0 LUFS, -1.9 dBTP, LRA 11.2 LU (ffmpeg gain + oversampled alimiter, video copied).
  - Passes: depth mt 1280-1451 at 17.8 fps (13.5 s); rotoscope mt 2236-2331 at 7.1 fps, SAM 0.875.
  - Gate not run (no repo code changed this turn); last gate: 308 passed.
- **Files Changed This Turn (paths + 5-word role):**
  - `HANDOFF.md` this file (only repo change)
  - `../kinetix-work/showcase45/` NEW edit: README, make_plan.py, edit.html, tools/, out.mp4
- **Locked Invariants / Gotchas Discovered:**
  - Shot detection (pixel diff + colour histogram vs neighbours, `showcase45/tools/shots_detect.py`)
    matched every hand-checked AoT/DS cut, but MISSES: 2-frame flat-colour flash inserts
    (min-gap 0.25 s swallowed them), slow dissolves (aot5 f114-124), foreground wipes, and
    Twixtor-blended cuts (mt f1975, f2849). E2 needs a frame-look pass or a dissolve detector.
  - Song lyrics: Qwen3-ASR + aligner smear held chorus words (e.g. "let the world burn" all
    at 27.04 s); vocal-stem onsets + a spectrogram fixed them. E5 re-alignment is real work.
  - Export mix has no true-peak limiter: the raw mix of 112 SFX hit -0.5 dBTP. ffmpeg
    two-pass loudnorm falls back to DYNAMIC mode and crushes LRA 10.9 -> 3.3: use linear gain
    + `alimiter` at 192 kHz instead. A master limiter in `k.audio` mixing is a real gap.
  - Lint skips beat/drop rules on audio edits with drifting tempo ("no steady pulse", 0.64
    on grid < 0.75) even though music.json has a tracked beat list: the lint should accept
    the edit's own beats.
  - Per-channel highlight roll-off (`col / (1 + max(col - 0.82, 0) * 1.6)`) in the AE engines
    turns fire yellow-green; roll off on luma. GSAP `fromTo` in a timeline renders its from
    state immediately: ghost outlines need `immediateRender: false`.
  - uv on Windows prints CRLF: strip `\r` before feeding a script's output into JSON args.
  - Earlier: one CUDA model at a time; bs-roformer 0.3.10 pinned; Qwen3-ASR `.to("cuda")`.
- **Exact Next 1–3 Steps:** (V1.1.md Phase 2 + Phase 4)
  1. E2 footage workflow: productise `shots_detect.py` (+ dissolve / flash-insert / Twixtor
     detection, Qwen3-VL names) behind `ingest`; `<source>/shots/` + shots.json.
  2. A master true-peak limiter in the export mix; lint reads `timeline.json` beats.
  3. E5: re-align corrected lyrics; Beat This! downbeats; words through spliced songs.
- **Open questions for the user:** BS-RoFormer weights have no stated licence (OK locally);
  which diarization model is acceptable (pyannote's weights are gated behind a HF login).

- **Read On Demand:** `WORKFLOW.md` | `V1.1.md` | `PLAN.md` Phase E | ADR-086..092 |
  `../kinetix-work/showcase45/README.md`
