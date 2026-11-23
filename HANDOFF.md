# HANDOFF (Last Updated: 2026-11-23)

- **Phase / Milestone:** Phases E1, E1.5, E1.6 done on branch `v1.1-phase-e1` (not pushed):
  Studio errors, tempo, pins, pages/panels, Words, LYRICS of loud songs, WORKFLOW.md. Next: E2.
- **Active Goal:** two equal doors over one data file + patch log: agents (MCP/CLI) and people
  (`kinetix studio`); the editor knows the footage, the words, the lyrics and the beats.

- **Environment Status:** nothing of ours running (a `kinetix studio` Home started 7:36 PM is
  the user's: it held kinetix.exe, so `uv sync` failed; the 3 lyrics packages were installed
  with `uv pip install --no-deps` from the lock instead: run `uv sync --extra all` once it is
  closed). Lyrics weights in `models/lyrics/` (hardlinks; the converted Qwen -hf folders and
  the BS-RoFormer checkpoint; spike copies in the session scratchpad are disposable).
- **Last Verified Command & Result:**
  - Gate: ruff + format + ty clean; `pytest -n 3`: 308 passed in 108 s (120 s wall; the lyrics GPU test is 20-45 s of it).
  - Lyrics: burn.mp3 130 words, cold 37.8 s, cached 0.05 s; MCP captions(song=true) 2.5 s,
    3.8K chars; Studio WORDS on ae_showcase: 92 words on the edit's clock in 0.5 s (cached).
  - Tool context: 14.66K chars (19 tools + instructions), budget 15K.
- **Files Changed This Turn (paths + 5-word role):**
  - `src/kinetix/lyrics.py` NEW: separate, segment, transcribe, align
  - `src/kinetix/words.py` lyrics engine, vocals export, sources
  - `src/kinetix/api.py` `captions(song=true)` for agents
  - `src/kinetix/studio.py`, `runtime/studio_panels.js` engine choice, vocals export
  - `src/kinetix/mcp_server.py` instructions point to WORKFLOW
  - `WORKFLOW.md` NEW: the agents' default plan
  - `pyproject.toml`, `uv.lock` (`lyrics` extra), `vendor.toml` (checkpoint pin)
  - `bench/lyrics_spike.py` the measured spike (subagent)
  - `tests/test_lyrics.py` NEW (4, one GPU); test_words real-speech test dropped (covered)
  - `DECISIONS.md` ADR-092, `PLAN.md`, `V1.1.md`, `ARCHITECTURE.md`, `AGENTS.md`
- **Locked Invariants / Gotchas Discovered:**
  - One CUDA model at a time: separation 3.3 GB, Qwen3-ASR 5.2 GB, aligner 2.5 GB: each is
    deleted + `empty_cache` before the next (the user saw 11 GB while tests and the spike ran).
  - bs-roformer must stay 0.3.10 (1.x is another architecture); torch 2.11 removed
    sdp_kernel: `lyrics.separate` patches Attend.flash_attn to plain SDPA. fp16 only (bf16 fails).
  - Qwen3-ASR loads with `.to("cuda")`, not device_map (needs accelerate, not shipped).
  - Cap generate at 8 tokens per second of audio: a repetition loop ran 41 s for 2 words.
  - `captions(song=true)` works on audio-only files (analyze refuses them).
  - Earlier this session: panels act only through `window.studio`; pins track only draft
    edits; `uv run --with` can shadow CUDA torch; librosa tracks on the MEDIAN envelope.
- **Exact Next 1–3 Steps:** (V1.1.md Phase 2 + Phase 4)
  1. E2 footage workflow: anime shot cuts, `<source>/shots/` + shots.json (Qwen3-VL names),
     speaker diarization spike, language per clip.
  2. E4 visual pass: CapCut top-left tabs, DaVinci lane headers, an Export page for everything.
  3. E5: Beat This! downbeats as bars; words through spliced songs (`musicSegs`).
- **Open questions for the user:** BS-RoFormer weights have no stated licence (OK locally);
  which diarization model is acceptable (pyannote's weights are gated behind a HF login).

- **Read On Demand:** `WORKFLOW.md` | `V1.1.md` | `PLAN.md` Phase E | ADR-086..092
