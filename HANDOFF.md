# HANDOFF (Last Updated: 2026-12-16)

- **State:** branch `v1.2/V12-30-space`. ADR-127 says what changed and why, with the blind scores.
- **The product for agents is `src/kinetix/brief/*.md`** (what `kinetix start` returns). Change a line only when a
  cold run shows it earns or loses its place; `tests/test_start.py` runs every command and example in it.
- **How to judge a change:** fresh agents, same words, old editor (a worktree at e211094) against new, at the
  same time; `bench/blind.py pair`, a fresh judge with `bench/judge.md`. Never score your own work.
- **Evidence:** `../kinetix-work/judge/` (packets, keys, answers), films in `../kinetix-work/c3_*`, `u/*_n`, `u/*_o`,
  `last_frame/the_last_frame.mp4`; hearing calibration in `../kinetix-work/ear_lab`, music in `music_lab/listen`.
- **Nobody has listened.** Every sound was judged by measurement. A person's ear outranks all of it.
- **Open:** expressive voice (Qwen3-TTS in `../kinetix-work/tts_lab`, waits for the user's choice); `rotoscope`
  4-9 fps with no progress shown; an all-3D film re-renders whole on a code change (~22 s per 30 s idle).
- **Gate:** GPU idle; never edit the runtime while agents render: use a worktree.
