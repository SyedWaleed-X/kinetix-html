# HANDOFF (Last Updated: 2026-12-15)

- **Phase:** slop matrix (ADR-126), branch `v1.2/V12-30-space`. Verdicts + speed: `../kinetix-work/matrix/`.
- **Built:** `voice`, `talk`, `captions(lyrics=)`, `w.reel`, `K.rig`, fetch truth + CC BY, meter
  every-second (`--intent --watch`), review `tiny_type`, mix <= -1 dBTP.
- **Measure a run:** `bench/cold_edit/transcript.py <agent.jsonl>`.
- **Next:** expressive voice; review ~7 s/CLI call; signature from frames; bars/sections.
- **Gate:** GPU idle; never edit the runtime while agents render (its hash keys every segment).
