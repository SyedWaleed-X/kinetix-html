# HANDOFF (Last Updated: 2026-11-19 04:30)

- **Phase / Milestone:** PLAN Phase A. Done: A1, A2, A3, A4 (ADR-047/048/049), A6, A7.
  **A5 nearly done**: flow/blur/match cuts in drafts (ADR-050), drop hysteresis (ADR-051),
  voice moments + audio in-points/lengths/gain curves (ADR-052). Left in A5: palette looks.
- **Active Goal:** the speed-of-light loop (PLAN): a 5-min edit in ~3-5 min of agent time.

- **Environment Status:** doctor OK (whisper CUDA). Dogfood folders (gitignored):
  `bench/media/truth50/` (Xiph 50 fps truth), `matchdog/clips`, `match60/clips` (60 s
  music), `voice60/clips` (talk.mp4 + montage + 60 s music). Scratch drafts in `$TEMP/dr`
  (v60 = voice draft; xold / onlydance = the fixed stall's repro).

- **Last Verified Command & Result:**
  - Gate: ruff + format + ty clean; pytest **217 passed, 140 s** wall (budget 150: A8!).
  - voice60 draft: voice "Nobody tells you this. The first edit is never the edit." at
    17.0-21.3 s; export audio (decoded seek-free): music x0.242 in window / 0.996 outside,
    voice at file level (RMS 0.0996 vs 0.0998), lag 0.3 ms; lint 100 (first 40 s).
  - Benchmarks (KinetixHTML side, after A4/A5 runtime): unchanged, frame-exact.
- **Files Changed This Turn (paths + 5-word role):**
  - `src/kinetix/runtime/kinetix.js` — k.audio from/length/gain curves; bounded export waits
  - `src/kinetix/export.py` — `gain_filter`, atrim/adelay mix chain
  - `src/kinetix/director.py` — Voice, voice_run, voice_window, engine voice
  - `src/kinetix/api.py` — `_voice`, words as a layer, captions.json
  - `src/kinetix/ears.py`, `doctor.py` — `whisper_off_gpu` shared check
  - `tests/test_audio_mix.py` (new), `tests/test_director.py` — known answers
  - SKILL, DECISIONS ADR-052, PLAN
- **Locked Invariants / Gotchas Discovered:**
  - `ffmpeg -ss` on AAC/M4A is not sample-accurate (46 ms steps): decode, then slice.
  - A duck starting < 0.7 s after a drop erases the drop in the export: VOICE_CLEAR_S 1 s.
  - A voice moment over 1/3 of an edit turns it into speech: lint skips beat rules.
  - Exports must never wait unbounded: every await in exportSegments has a 60 s stall guard.
  - Transcript = layer over the cached analysis (`analyze(words=True)` no longer redoes eyes).
  - Explicit texture frames past a clip's end hung the decoder (ADR-053): now clamped, and
    decode rejects out-of-range frames. The 60 s voice draft exports (23 s) and lints 100.

- **Exact Next 1–3 Steps:**
  1. A5 last item: more than one look (palette from footage into timeline.json `look`).
  2. A8 suite < 120 s (now 140 s: draft tests pay flow + whisper); then Phase B per PLAN.
- **Open questions for the user:** none.

- **Read On Demand:** `DECISIONS.md` ADR-047..053 | `SKILL.md` draft, k.audio | `PLAN.md`
