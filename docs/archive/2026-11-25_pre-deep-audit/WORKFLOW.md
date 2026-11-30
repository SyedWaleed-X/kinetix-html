# WORKFLOW: the default plan every agent starts from

Read this before any job, then write YOUR plan for THIS request: 5-15 lines saying which
stages, which tools, and what you will hand back. Run only what the job needs.

A person may ask for a whole edit, or only "split and name these clips", "give me the
lyrics", or "cut him out of this shot". Same toolbox, smallest path. **Quality and speed both,
always**: never trade one away silently; say what you skipped and why.

## Before an EDIT (not for lyrics-only or split-only jobs)
- Read the **Card** at the top of `EDIT_PLAYBOOK.md`, plus the section 12 entry for this edit
  type.
- When you write edit code, read `SKILL.md` sections 2 (SDK) and 3 (bans).
- Everything else is on demand: open a playbook section when your plan touches it.
- Where these docs disagree with the user's request, the user wins: say so.

## The rules that make it fast
0. **Inventory, then pick the best.** In your plan, name the best tool for each stage and how
   you will verify its output (AGENTS.md "The bar").
   - **Lyrics:** `captions(song=true)`, then confirm the words, then CTC-align the corrected
     lines. Until PLAN V11-02 lands, the known-good aligner is
     `../kinetix-work/showcase45/tools/ctc_align.py` (wav2vec2 lv60-self on the vocal stem).
     Reuse it; don't rewrite it. A fresh agent spent 9 minutes rebuilding it (KX-COLD-20).
   - **Beats:** the anchored grid from strong attacks. Until V11-03 lands,
     `../kinetix-work/showcase45/tools/grid2.py` does this.
   - **Tracked overlays:** per-frame tracks, checked on every frame.
1. **Cheapest signal first.** Probe before ingest, ingest before AI passes, and AI passes only
   on the shots you will use. Read one-line manifests and JSON; look at pictures only to judge
   taste.
2. **Everything is cached by content** (`.kinetix-cache/`): a second run of any pass is free.
   Never redo a pass to "be sure"; read its cached result.
3. **One GPU model at a time** (12 GB budget). Separation takes 3.3 GB, Qwen3-ASR 5.2 GB, the
   aligner 2.5 GB, plus SAM2/MatAnyone2 and depth. Each stage frees before the next loads.
   Batch inside a stage.
4. **Edit data, not files.** A `patch` (~100 chars) beats rewriting edit.html (40-100K chars).
   Bind type and cuts to words and beats in data so a correction re-times them (anchors land
   in V11-04).
5. **Bounded replies** (< 4K chars); full results live in files you name.
6. **Long runs in the background**, waited on with a condition. Never `| tail` a long run.
7. **Never write into the user's source folders** (ADR-094). Originals are never moved,
   renamed, re-encoded or deleted. Everything derived goes into the edit folder or the cache.
   This includes split shots: `<edit>/shots/`, never `<source>/shots/`. Old `shots/` folders
   that earlier sessions left beside sources are read-only: leave them.

## Stages (pick, don't march)
| # | Stage | Tools | Output | Typical cost (KX-COLD-20 cold, 2026-11-24) |
|---|---|---|---|---|
| 0 | **Plan** | this file, `HANDOFF.md`, the request | 5-15 line plan | 0 tool calls |
| 1 | **Inventory** | `probe`, `ingest` | per file: kind, length, fps, size, audio | 7 files cold 28 s (reply 4.7K, OVER); warm < 1 s |
| 2 | **Shots** (by hand until PLAN V12-01) | `ingest` shot cuts, `inspect_frames` per shot (anime: also look for hard cuts the detector missed), ffmpeg per shot when files are needed | `<edit>/shots/NN_what-happens_1.6s.mp4` + `shots.json` (file, source + in/out, seconds, motion, faces, who) | ~0.3 s/shot target |
| 3 | **Understand**: only what the job uses | `captions(song=true)` for lyrics, plain `captions` for speech, beats/drops from `ingest`/`draft`, `faces`, `match_cuts`, `rotoscope`/`depth`/`flow` on chosen ranges | timed words, beats, drops, mattes | lyrics 79 s with a cold server (38 s with warm models); roto 32 s / depth 8 s / flow 4.5 s on short ranges |
| 4 | **Plan the edit as data** | the stage-3 files | story sentence, lyric-to-shot table, grid, sections, type moments, sfx, transitions, written down before building | 0 GPU |
| 5 | **Build** | `draft` (< 1 s warm) or `new_edit` + SKILL.md (bespoke) | edit.html + timeline.json | |
| 6 | **Look and fix** | `review` (pins come first as `directives`), `patch`, `variants`, `render_frames` | lint + frames that pass the taste bar | review 3-13 s |
| 7 | **Deliver** | `export`; Words/vocals exports from the Studio | out.mp4 / .srt / vocals.wav at the path asked | heavy 1080p60 edit ~85 fps |

## Lyrics you can trust
- Run `captions(src, song=true)`, then READ the result. ASR mishears sung lines: [lyric redacted 2026-11-30: lyrics stay in ../kinetix-work]
- Get the published lyrics with ONE web search (title and artist from the file name or tags).
  Where the user has said what is sung, they win.
- Align the corrected lines with the CTC aligner above: it gives real word times; keeping the
  old times does not.
- Never put an unconfirmed word on screen. Real quotes on screen are attributed
  (EDIT_PLAYBOOK section 13).

## Recipes (the plan for common requests)
| Request | Stages | Notes |
|---|---|---|
| "Split / rename the clips in X" | 1, 2 | write into the edit or job folder, never into X; hand back the manifest lines |
| "What are the lyrics / subtitle this" | 1, 3 | `captions(src, song=true)` for music, plain `captions` for speech; SRT from the Studio's WORDS page or the JSON |
| "Just the vocals" | 3 | Studio WORDS -> export vocals (BS-RoFormer stem, cached) |
| "Cut him out of this shot" | 1, 3 (roto) | `rotoscope` on the shot's range; the Studio's ROTO page for clicks |
| "Make an edit of these clips to this song" | 1-7 | lyrics + beats decide type and cuts; the Card + the showcase bar decide taste |
| "Do my pins" | 6 | `review` lists them; do each; patch `/notes/i/done` + `reply` |
| "Live: do my pins as I drop them" | 6 | Monitor on `uv run python -m kinetix.pins "<edit folder>"` |

## Where things live
- **Source folder** (the user's): originals, untouched. Nothing is written there.
- **Edit folder**:
  - `edit.html`, `timeline.json` (the edit's data), `directives.json` (pins)
  - `clips/` (hardlinks when on the same drive, else copies), `shots/`, `assets/` (fetched,
    credited in CREDITS.txt)
  - `mattes/`, `depth/`, `flow/`
  - `.kinetix/` (words.json, pins/*.jpg, review.json, patch log)
  - `out.mp4`
- **Project**:
  - `.kinetix-cache/`: content-addressed passes, stems, analyses
  - `models/`: weights (`kinetix models`)
  - `bench/`: spikes and the KX-COLD-20 benchmark
  - `../kinetix-work/`: big media, renders, local truth fixtures

## Hand back, every time
Say what you built (paths), what you measured (seconds, counts, lint, sync numbers), what you
left (what you skipped and why), and the next best step. If a request is ambiguous in a way
that changes the work, ask ONE question first.
