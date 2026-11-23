# HANDOFF (Last Updated: 2026-11-23)

- **Phase / Milestone:** Phase E1 + E1.5 done on branch `v1.1-phase-e1` (not pushed). Grand plan:
  `V1.1.md`; phase table: `PLAN.md` Phase E. Next: E2 (ready footage) or the E4 visual pass.
- **Active Goal:** two equal doors over one data file + patch log: agents (MCP/CLI) and people
  (`kinetix studio`); a person points at the picture, an agent knows exactly what and where.

- **Environment Status:** no server left running. `starter-clips-draft/` (gitignored) holds 3
  dogfood pins (2 spots, 1 text pin) in `directives.json`. beat_this lives only in the
  scratchpad (`--no-deps` install, see ADR-091); the project does not depend on it.
- **Last Verified Command & Result:**
  - Gate: ruff + format + ty clean; `pytest -n 3`: 305 passed in 90.4 s (92 s wall).
  - Browser (1440x900): pages switch, a text pin made in 3 clicks, WORDS transcribed a 2:47
    instrumental in 3.0 s (0 words, said plainly); ae_showcase opens (ADR-087).
  - Beat This!: DnB 166.7 / phonk 93.7 / 99 BPM 100.0 / speech 0 beats (ours 168.5/92.3/99.4/152).
- **Files Changed This Turn (paths + 5-word role):**
  - `src/kinetix/runtime/studio_panels.js` NEW: pages, panels, guides, prompts
  - `src/kinetix/runtime/studio.html` layout, pin modes, lanes, ruler
  - `src/kinetix/words.py` NEW: transcribe, place, export words
  - `src/kinetix/studio.py` words/unpin/panels routes, text pins
  - `src/kinetix/pins.py` + `watch()`: live pin stream for agents
  - `bench/beat_this_spike.py` Beat This! vs grid fit
  - `tests/test_words.py` NEW, `tests/test_studio.py` +1 browser test
  - `V1.1.md`, `PLAN.md`, `ARCHITECTURE.md`, `DECISIONS.md` (ADR-089..091)
- **Locked Invariants / Gotchas Discovered:**
  - Panels act ONLY through `window.studio` (model, seek, edit, post, say, openNote, openRoto);
    studio.html fires `studio:model` / `studio:frame` events. Keep panel code out of studio.html.
  - Agents work in turns: pins reach them by a pasted prompt or by `python -m kinetix.pins
    <folder>` under a Monitor (one JSON line per new pin). Nothing else wakes an agent.
  - `uv run --with <pkg>` can install a CPU torch from PyPI that shadows CUDA torch: install
    torch-ecosystem extras with `uv pip install --no-deps` (torchaudio from the cu130 index).
  - beat_this hides torch 2.11's weights_only failure behind "Could not load the checkpoint":
    pass the local checkpoint path (torch hub cache) to see/avoid it.
  - Opening the note bar shrinks the picture: take screenshots AFTER opening it when driving clicks.
  - Bash heredocs with backticks/`${}` break: write patch scripts with the file tool.
  - From earlier this session: bespoke engines' fields stay `own`; `<\/script>` in inline JS;
    librosa tracks on a MEDIAN onset envelope; pins track only draft-engine edits.
- **Exact Next 1–3 Steps:**
  1. E2: anime shot cuts on the motion thumb; `ingest(split=true)` shot manifest; Qwen3-VL spike.
  2. E4 visual pass (CapCut top-left tabs with thumbnails, DaVinci track headers, Export page:
     matte alpha/PNG, audio, stills to a chosen folder; drag-drop import into an open edit).
  3. E5: Beat This! downbeats as real bars + speech rejection (ADR-091: deps via --no-deps tier).
- **Open questions for the user:** E2 or the E4 visual pass first; OK to add Beat This!
  (torchaudio + 81 MB) and a Qwen3-VL tier (~4-8 GB) if their spikes earn it.

- **Read On Demand:** `V1.1.md` | `PLAN.md` Phase E | ADR-086..091 | `runtime/studio_panels.js`
