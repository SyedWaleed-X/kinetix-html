# HANDOFF (Last Updated: 2026-12-14)

- **Phase:** the slop matrix (ADR-126) on branch `v1.2/V12-30-space`, after V12-30 3D (ADR-119..125).
- **What it is:** fresh agents, repo only, one sloppy prompt per genre, media fetched fresh (CC0/PD/CC BY);
  every export watched at 4 fps; each weak second fixed at its root in the editor. Verdicts, speed
  table and per-second scores: `../kinetix-work/matrix/` (VERDICTS.md, SPEED.md).
- **Built:** `voice` (Kokoro-82M, word-timed), `talk` (air/fillers cut into silences), `w.reel`
  (stills/clips in depth in one call), `K.rig` (pose skeleton, rubber limbs, smears), fetch truth
  (sniffed size/type, honest Openverse sizes, 500 px Commons previews, no urllib UA, opt-in CC BY).
- **Rules:** PLAYBOOK Card 11 + EDIT_PLAN `| s |` seconds table; `bench/edit_meter.py --genre
  --intent --watch` (dead/flat/hook/unplanned/repeated seconds, loudness, structural cuts);
  review `tiny_type`, unused CREDITS; mix ceiling -1.5 dBFS (files <= -1 dBTP).
- **Measure a cold run:** `uv run python bench/cold_edit/transcript.py <subagent .jsonl>`.
- **Next:** an expressive voice; review's ~7 s per CLI call; signature judged from frames; bars/sections;
  external references for the provisional ad/talk/story floors.
- **Gate:** GPU idle; timing tests flake at -n 3; never edit the runtime while agents render
  (runtime_hash is in every segment key: they re-render everything).
