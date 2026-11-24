# WORKFLOW — the default plan every agent starts from

Read this before any job, then write YOUR plan for THIS request (5-15 lines: which stages,
which tools, what you will hand back) and run only what it needs. A person may ask for the
whole edit, or only "split and name these clips", "give me the lyrics", "cut him out of this
shot". Same toolbox, smallest path. **Quality and speed both, always**: never trade one away
silently; say what you skipped and why.

## Before an EDIT (not for lyrics-only or split-only jobs)
Read `EDIT_PLAYBOOK.md` (the craft: what separates great from slop), sections 1, 2, 4, 9, 15 (lessons from real reviews) and
14 always, plus the section 12 entry for this edit type; then `SKILL.md` (the SDK and the rules
the lint measures). Where they disagree with the user's request, the user wins: say so.

## The rules that make it fast
0. **Inventory, then pick the best.** In the plan, name the best tool for each stage you will
   run, and how you will verify its output (AGENTS.md "The bar"). For lyrics that means
   `captions(song=true)`, then whisper large-v3-turbo on the vocal stem, then CTC alignment of
   the corrected lines. For beats it means attacks measured from the audio. For tracked
   overlays it means per-frame tracks, checked every frame.
1. **Cheapest signal first.** Probe before ingest, ingest before AI passes, AI passes only on
   the shots you will use. Read one-line manifests and JSON; look at pictures only to judge taste.
2. **Everything is cached by content** (`.kinetix-cache/`): a second run of any pass is free.
   Never redo a pass to "be sure"; read its cached result.
3. **One GPU model at a time** (12 GB budget): separation 3.3 GB, Qwen3-ASR 5.2 GB, aligner
   2.5 GB, SAM2/MatAnyone2, depth. Each stage frees before the next loads. Batch inside a stage.
4. **Edit data, not files**: `patch` (~100 chars) beats rewriting edit.html (40-90K chars).
5. **Bounded replies** (< 4K chars); full results live in files you name.
6. **Long runs in the background**, waited on with a condition; never `| tail` a long run.
7. **Never destroy the user's footage.** Originals are never moved, renamed, re-encoded or
   deleted unless the user names that action. Everything derived goes next to them in a
   folder you create, or into the edit folder.

## Stages (pick, don't march)
| # | Stage | Tools | Output | Typical cost |
|---|---|---|---|---|
| 0 | **Plan** | this file, `HANDOFF.md`, the request | 5-15 line plan | 0 tool calls |
| 1 | **Inventory** | `probe`, `ingest` | per file: kind (footage / song / voice / still), length, fps, size, audio | ingest 9 clips cold ~10-70 s, warm < 1 s |
| 2 | **Shots** (by hand until PLAN E2 lands) | `ingest` shot cuts, then `inspect_frames` on each shot (anime: also look for hard cuts the detector missed), ffmpeg re-encode per shot | `<source>/shots/NN_what-happens_1.6s.mp4` (frame-exact, named by what is on screen) + `shots.json` (one line per shot: file, source + in/out, seconds, motion, faces, who) | ~0.3 s/shot target |
| 3 | **Understand**, only what the job uses | `captions(song=true)` lyrics; `captions` speech (any language whisper knows; Japanese works); beats/drops from `ingest`/`draft`; `faces`; `match_cuts`; `rotoscope`/`depth`/`flow` on chosen ranges | timed words, beats, drops, mattes | lyrics 81 s song: 38 s cold, 0.05 s cached; roto 8 fps; depth 17-22 fps |
| 4 | **Plan the edit as data** | the stage-3 files | beat grid, sections, shot picks by manifest line, type moments from lyrics, sfx, transitions: written down before building | 0 GPU |
| 5 | **Build** | `draft` (< 1 s warm) or `new_edit` + SKILL.md (bespoke) | edit.html + timeline.json | |
| 6 | **Look and fix** | `review` (pins come first as `directives`), `patch`, `variants`, `render_frames` | lint 100 + frames that pass the taste bar | review 3-9 s |
| 7 | **Deliver** | `export`; Words/vocals exports from the Studio | out.mp4 / .srt / vocals.wav at the path asked | 1080p60 heavy edit ~60 fps |

## Lyrics you can trust
`captions(src, song=true)` gives word-timed lyrics. Read them before using them: if lines are
nonsense, a chorus is missing or names are mangled, do ONE quick web search for the song's real
lyrics (title/artist from the file name or tags), and replace only the wrong words, keeping the
aligned times where the word counts match (re-aligning corrected text is PLAN E5). Never invent
lyrics or quotes; real quotes on screen are attributed (EDIT_PLAYBOOK section 13).

## Recipes (the plan for common requests)
| Request | Stages | Notes |
|---|---|---|
| "Split / rename the clips in X" | 1, 2 | write into `X/shots/`; originals untouched; hand back the manifest lines |
| "What are the lyrics / subtitle this" | 1, 3 | `captions(src, song=true)` for music, plain `captions` for speech; SRT from the Studio's WORDS page or the JSON |
| "Just the vocals" | 3 | Studio WORDS → export vocals (BS-RoFormer stem, cached) |
| "Cut him out of this shot" | 1, 3 (roto) | `rotoscope` on the shot's range; the Studio's ROTO page for clicks |
| "Make an edit of these clips to this song" | 1-7 | lyrics + beats decide type and cuts; SKILL.md + the showcase bar decide taste |
| "Do my pins" | 6 | `review` lists them; do each; patch `/notes/i/done` + `reply` |
| "Live: do my pins as I drop them" | 6 | Monitor on `uv run python -m kinetix.pins "<edit folder>"` |

## Where things live
- **Source folder** (the user's): originals, untouched. Derived beside them: `shots/` +
  `shots.json` (safe to delete; rebuilt from cache in seconds).
- **Edit folder**: `edit.html`, `timeline.json` (the edit's data), `directives.json` (pins),
  `clips/` (hardlinks, no copies), `assets/` (fetched, credited in CREDITS.txt), `mattes/`,
  `depth/`, `flow/`, `.kinetix/` (words.json, pins/*.jpg, review.json, patch log), `out.mp4`.
- **Project**: `.kinetix-cache/` (content-addressed passes, stems, analyses), `models/`
  (weights, `kinetix models`), `bench/` (spikes), `../kinetix-work/` (big media, renders).

## Hand back, every time
Built (paths), measured (seconds, counts, lint), left (what you skipped and why), and the next
best step. If a request is ambiguous in a way that changes the work, ask ONE question first.
