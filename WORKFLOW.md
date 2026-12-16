# WORKFLOW: jobs that are not a whole film

A film starts with `kinetix start` (AGENTS.md, Door 1). This page is for the smaller jobs people ask
for, and for what holds in all of them. Run only what the job needs; hand back paths and what you skipped.

## Recipes
| Request | Do |
|---|---|
| "Split / rename the clips in X" | `ingest` X; cut on its shot starts into `<job>/shots/NN_what_1.6s.mp4`, never into X; hand back the list |
| "What are the lyrics / subtitle this" | `captions` (`--song` for music); SRT from the Studio's WORDS page or the JSON |
| "Just the vocals" | Studio WORDS page, export vocals (cached stem) |
| "Cut him out of this shot" | `rotoscope` on the shot's range; the Studio's ROTO page for clicks |
| "Do my pins" | `review` lists them as `directives`; do each; patch `/notes/i/done` and `reply` in directives.json |
| "Live: do my pins as I drop them" | watch `uv run python -m kinetix.pins "<edit folder>"` |

## Where things live
- **Source folder** (the user's): originals, untouched. Nothing is written there.
- **Edit folder:** `EDIT_PLAN.md`, `edit.html`, `timeline.json`, `directives.json` (pins), `clips/`
  (hardlinks or copies), `shots/`, `assets/` (+ CREDITS.txt), `mattes/ depth/ flow/`, `.kinetix/`,
  `out.mp4`. **Project:** `.kinetix-cache/` (passes), `models/`, `bench/`, `../kinetix-work/`.

## What holds in every job
- **Cheapest signal first:** `probe`, then `ingest`, then AI passes only on the ranges you use. Every pass is
  cached by content: asking again is free, redoing it "to be sure" is waste.
- **One GPU model at a time** (12 GB): separation 3.3 GB, Qwen3-ASR 5.2 GB, the aligner 2.5 GB.
- **Independent calls go in one turn** (`batch`, or parallel tool calls): cost is context times turns.
- **Judge the file, not the call:** look at frames of the delivered MP4 (`inspect_frames`).
- Words on screen are confirmed text, never unchecked recognition: EDIT_PLAYBOOK §22.
- Renamed assets that keep old pixels, timers, mono first tracks: SKILL §6.12.
