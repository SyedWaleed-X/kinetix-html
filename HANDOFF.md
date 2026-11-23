# HANDOFF (Last Updated: 2026-11-23)

- **Phase / Milestone:** Phase E1 done (V1.1 -> V2.0 grand plan in `V1.1.md`, table in `PLAN.md`):
  Studio errors visible (ADR-087), tempo by grid fit (ADR-086), Pins (ADR-088). Next: E2.
- **Active Goal:** two equal doors over one data file + patch log: agents (MCP/CLI) and people
  (`kinetix studio`); a person points at the picture, an agent knows exactly what and where.

- **Environment Status:** no server or browser left running. `starter-clips-draft/` (gitignored)
  holds two dogfood pins in `directives.json` + `.kinetix/pins/*.jpg`. A hardlinked dogfood copy
  of ae_showcase sits in the session scratchpad (disposable). `../kinetix-work/ae_showcase`
  untouched (no notes written there).
- **Last Verified Command & Result:**
  - Gate: ruff + format + ty clean; `pytest -n 3`: 301 passed in 88.9 s (90 s wall).
  - Browser (built-in pane): `kinetix studio ../kinetix-work/ae_showcase` reaches ready in 5.3 s
    (was: black "loading" forever); pins on the 9:16 starter draft follow a cloud while playing.
  - Tempo: DnB 112.3 -> 168.5 BPM; phonk 92.3, 99 BPM, montage 161.5 and the ae export unchanged.
- **Files Changed This Turn (paths + 5-word role):**
  - `src/kinetix/studio.py` shapes, pins, look upload, tolerant stops
  - `src/kinetix/pins.py` NEW: kinds, clock, bar.beat, LK follow
  - `src/kinetix/runtime/studio.html` fault overlay, pins UI, prompt copy
  - `src/kinetix/runtime/kinetix.js` records edit script errors early
  - `src/kinetix/ears.py` grid_tempo, accent onsets, tight beats
  - `src/kinetix/taste.py` PULSE_MIN 0.9 -> 0.75 (accents)
  - `src/kinetix/api.py`, `review.py`, `exported.py` pin fields; versions bumped
  - `bench/tempo_spike.py`, `bench/tempo_spike2.py` the measured tempo spikes
  - `tests/test_studio.py`, `tests/test_m1.py` 6 new known-answer tests
  - `V1.1.md` (rewritten grand plan), `PLAN.md`, `ARCHITECTURE.md`, `DECISIONS.md`, `AGENTS.md`
- **Locked Invariants / Gotchas Discovered:**
  - A bespoke engine may shape timeline fields its own way (`fx: "flare"`): the Studio edits
    only stacks/stop lists; anything else is `own` (shown, set with A). Never assume shapes in JS.
  - `</script>` inside an inline script string closes the tag: write `<\/script>`.
  - kinetix.js changed (error capture): `runtime_hash` moved, cached exports re-render once.
  - librosa `beat_track(y=)` tracks on a MEDIAN-aggregated onset envelope; onset_detect uses the
    mean. Feeding the mean one to the tracker moved 93 BPM to 96.9.
  - Grid "energy on the grid" picks the slowest tempo; F-measure (grid vs onsets) does not.
  - Pins map edit <-> source only for draft-engine edits (`studio.DRAFT_SIGN` in edit.html);
    bespoke engines get the Studio's look image and `track_note`, no track.
  - Opening the note bar shrinks the picture: take screenshots AFTER opening it when driving clicks.
  - LK follows texture: an animated test pattern (testsrc2) moves inside; freeze it with `loop`.
  - Beat/bar in notes are on the music file's clock (edits with `musicFrom` are offset).
- **Exact Next 1–3 Steps:** (Phase E2, details in `V1.1.md`)
  1. Anime shot cuts: histogram + edge-change detector on the motion thumb; ds120 has ~6 cuts.
  2. Shot manifest via `ingest(split=true)`: one line per shot; spike Qwen3-VL naming first.
  3. AX: ingest reply < 4K for 9 clips; locked-file errors name the file; analyze audio-only.
- **Open questions for the user:** keep fan-footage loops in the README or swap for PD/original;
  OK to add a `vision` AI tier (Qwen3-VL, ~4-8 GB weights) if the E2 spike earns it.

- **Read On Demand:** `V1.1.md` | `PLAN.md` Phase E | ADR-086..088 | `../kinetix-work/ae_showcase/README.md`
