# HANDOFF (Last Updated: 2026-11-17 19:10)

- **Phase / Milestone:** M0-M4, long footage, time ownership, type library, speed-of-light
  profiling, director, `lint_edit` (ADR-031), recipes part 1 (ADR-033), captions (ADR-034)
  done. Next: director v2 using the recipes, lint v2, recipes part 3.
- **Active Goal:** Agent drops clips in a folder -> `ingest`/`draft` -> writes edit.html in
  any web code (nothing built in is a ceiling) -> looks at frames -> `lint_edit` -> exports
  fast. The editor must never be the creativity bottleneck (AGENTS.md rule).

- **Environment Status:** `kinetix doctor` all tiers OK; libraries in `models/libs/`.
  Whisper on CPU (cublas64_12.dll missing for CUDA; ~1x real time). Media: `../wolf.mp4`,
  `examples/montage/clips/` (velocity uses `../montage/clips`), `examples/captions/clips/
  talk.mp4` (gitignored; SAPI TTS over the dance clip, command in that edit.html),
  `bench/media/` (gitignored). Dogfood: `uv run kinetix mcp --http --port 8765` as a
  tracked background task + `bench/mcp_call.py <tool> '<json>'`; restart after changes.

- **Last Verified Command & Result:**
  - Gate: ruff/ty clean, **153 passed in 106 s** (was 170 s: one warm browser for the suite,
    recipe cases from one page; session tabs capped at 4, ADR-035).
  - test_captions.py (6): pauses/sentence ends, balanced lines break at punctuation and not
    on weak words, real SAPI speech: words align with the audio energy (+-0.2 s), runtime
    phrase/word states + stable markup + author styles kept, `k.data` load + 404 error.
  - test_taste: pulse tells music (1.0) from scattered onsets (< 0.9).
  - Via MCP: `captions` 0.18 s cached, 1.7K-char response, file written into the edit;
    examples/captions export 135-163 fps, lint 100 (rhythm skipped: no pulse, 0.79);
    all music examples still 100 with 18-22 beats. Frames looked at: words arrive with the
    voice, serif emphasis, "Faster."/"Tighter." hits, no reflow after the metrics fix.
- **Files Changed This Turn (paths + 5-word role):**
  - `src/kinetix/captions.py` — words to readable phrases
  - `src/kinetix/api.py`, `capabilities.py` — `captions` capability, lint pulse gate
  - `src/kinetix/ears.py` — whisper fed 16 kHz (bug)
  - `src/kinetix/taste.py` — `pulse` gate for rhythm rules
  - `src/kinetix/runtime/kinetix.js` — k.data, K.caption, K.captionInto
  - `tests/test_captions.py`, `tests/test_taste.py` — known answers
  - `examples/captions/edit.html` (+ captions.json) — kinetic captions example
  - docs: ADR-034, SKILL (data, captions), PLAN, ARCHITECTURE, README, AGENTS, MCP text
- **Locked Invariants / Gotchas Discovered:**
  - ANALYZER_VERSION 5: word times before it were 1.378x late (22050 Hz fed as 16 kHz).
  - Lint rhythm rules need a pulse: >= 0.9 of onsets on the beat grid (speech ~0.8).
  - Captions: emphasis is the agent's reading decision (data-w), not acoustic; keep weight
    and width equal across word states; drive motion from --p/--in/--out, never CSS
    animations on inserted spans (start time differs between render orders).
  - Transition toolkit declares `from` + `fromFit`; fractional frames blend via `tex()`.
  - Run lint (ruff) AFTER the last docs edit: twice a docs patch broke mcp_server line
    length after the gate had already passed.
  - `eyes.gray_frames` returns the 160x90 thumb. pyproject sets `-q`: never add `-q`.
  - Tests run in one warm session (conftest `warm_browser`); use the `cold` fixture to cover
    the CLI's one-shot browser. Measure known pixel answers from PNGs, never an MP4.

- **Exact Next 1–3 Steps:** (PLAN.md P1)
  1. Director v2 using the recipes: velocity ramps into drops, whips on flow direction,
     captions when a clip has speech; its test asserts `lint_edit` 100 on the render.
  2. lint v2: type contrast vs the plate under it, type over faces, strobe safety.
  3. Recipes part 3: flow interpolation for < 0.4x slow motion, camera-move motion blur.
- **Open questions for the user:** none blocking.

- **Read On Demand:** `ARCHITECTURE.md` | `PLAN.md` | `DECISIONS.md` | `SKILL.md`
