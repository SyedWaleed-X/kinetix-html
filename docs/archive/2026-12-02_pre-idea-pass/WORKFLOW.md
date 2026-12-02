# WORKFLOW: the default plan every agent starts from

Read this before any job, then write YOUR plan for THIS request: 5-15 lines saying which
stages, which tools, and what you will hand back. Run only what the job needs.

A person may ask for a whole edit, or only "split and name these clips", "give me the
lyrics", or "cut him out of this shot". Same toolbox, smallest path. **Quality and speed both,
always**: never trade one away silently; say what you skipped and why.

## Before an EDIT (not for lyrics-only or split-only jobs)
- Read the **Card** at the top of `EDIT_PLAYBOOK.md`, plus the section 12 entry for this edit
  type. When you write edit code, read `SKILL.md` §2 (SDK card) and §3 (bans).
- Everything else is on demand: open a playbook or SKILL §6 section when your plan touches it.
- Where these docs disagree with the user's request, the user wins: say so.

## The rules that make it fast
0. **Inventory, then pick the best.** In your plan, name the best tool for each stage and how
   you will verify its output (AGENTS.md "The bar").
   - **Lyrics:** see "Lyrics you can trust" below.
   - **Beats:** Beat This! (`beat_this`, installed) beats + downbeats are the truth; librosa is a
     second opinion; never a hand-fit grid (PLAYBOOK §18). Drops: downbeats where the sub enters.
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
   - **Cost = context x turns.** Send independent calls in one turn (`batch`; 84 % of turns in
     SHOWCASE45 held a single call). Never read a 100K engine to change a number. At each
     stage's end write the edit's state to its README.md (`review` keeps a state block there
     itself) and continue in a fresh context under ~200K tokens (estimated -63 % input tokens
     on SHOWCASE45).
   - **A picture you looked at is not the export.** `render_frames` seeks directly; an impure
     scene shows something else there. Judge frames pulled from `out.mp4` with `inspect_frames`
     before you say done, and sample frames just after cuts and at the very end (black, frozen).
6. **Long runs in the background**, waited on with a condition. Never `| tail` a long run.
7. **Source folders are read-only** (AGENTS "Source safety"). Split shots go to
   `<edit>/shots/`, never `<source>/shots/`; old `shots/` folders beside sources: leave them.

## Stages (pick, don't march)
| # | Stage | Tools | Output | Typical cost (KX-COLD-20 cold, 2026-11-24) |
|---|---|---|---|---|
| 0 | **Plan** | this file, `HANDOFF.md`, the request | 5-15 line plan | 0 tool calls |
| 1 | **Inventory** | `probe`, `ingest` | per file: kind, length, fps, size, audio (rows; details in a file) | 7 files cold 28 s; warm < 1 s |
| 2 | **Shots** (by hand until PLAN V12-01) | `ingest` shot cuts, `inspect_frames` per shot (anime: also look for hard cuts the detector missed), ffmpeg per shot when files are needed | `<edit>/shots/NN_what-happens_1.6s.mp4` + `shots.json` (file, source + in/out, seconds, motion, faces, who) | ~0.3 s/shot target |
| 3 | **Understand**: only what the job uses | `captions(song=true)` for lyrics, plain `captions` for speech, beats/drops from `ingest`/`draft`, `faces`, `match_cuts`, `rotoscope`/`depth`/`flow` on chosen ranges | timed words, beats, drops, mattes | lyrics 79 s with a cold server (38 s with warm models); roto 32 s / depth 8 s / flow 4.5 s on short ranges |
| 4 | **Plan the edit as data** | the stage-3 files | `<edit>/EDIT_PLAN.md` (below), written before edit.html; grid, sections, type moments, sfx, transitions as data | 0 GPU |
| 5 | **Build** | `draft` (< 1 s warm) or `new_edit` + SKILL.md (bespoke) | edit.html + timeline.json | |
| 6 | **Look and fix** | `review` (pins come first as `directives`), `patch`, `variants`, `render_frames`, `bench/edit_meter.py --sync --cuts` (energy, word coverage, cuts vs Beat This! on the export) | lint + meter floors + frames that pass the taste bar | review 3-13 s, meter ~3 s |
| 7 | **Deliver** | `export`; Words/vocals exports from the Studio | out.mp4 / .srt / vocals.wav at the path asked | heavy 1080p60 edit: 64-85 fps; the first export ever with new shaders adds their compile (20-30 s) |

## EDIT_PLAN.md: every choice has a why (serious edits)
Write `<edit>/EDIT_PLAN.md` (<= 150 lines) before edit.html; `review` notes it missing or stale.
A plan that names shots but no moves, effects or type treatments is a slideshow plan (truth-bench).
1. **Arc:** "the viewer should feel ___", the one-sentence story, and an energy TABLE per section:
   target events/s and motion (PLAYBOOK Card 2 floors), what is withheld, the last drop the max.
2. **Look:** palette (2 opposed families, real blacks), type pairing and size ladder, one light.
3. **Motif:** the signature move, its 2-4 appearances, how it grows each time.
4. **Moments:** `frame | cue | shot | camera move | type | effect/transition | why here | feel`.
   Every row names its camera move (PLAYBOOK §17 family) and type treatment, or says "none: why".
5. **Effects & transitions ledger:** one row per effect or transition: where (frames), why THIS
   one HERE (what in the music, lyric or picture motivates it), what it does to the viewer, what
   simpler choice it beat, and the strength that reads at phone size (checked on a frame).
6. **Words table:** sung lines in the window vs shown (generated count, readable count from the
   meter; a skipped line names its reason).
**The floor is a masterclass, not a lyric video.** Every edit carries at least three "what
sorcery is this" moments BUILT from its own footage and story (roto, depth, flow, particles from
its pixels), placed on the story's turning points. "Whip", "glitch", "shake", "zoom", "flash" are
labels, not ideas: name the construction and why it could exist only in this edit.
**Self-critique before building:** for each moment ask "have I, or every CapCut editor, done
this? would a stranger rewind it?" If it's generic, replace it, then build.
**Deliberate, don't list.** For each moment and each effect, think on the page: 2-3 options
("a whip? a face-locked spin? a dive into the eye?"), what each does to the viewer, then the pick
and why it beats the others. "Feel" is a sentence about the viewer's body and mind ("the cut
lands before they're ready, so the scream feels like theirs"), never one word. Name the trick
and where it comes from (PLAYBOOK §17 trick menu, a known editor move). Dense, not padded:
a 10-row plan with real thought beats 40 rows of one-word cells (user, 2026-12-02).
**Living:** every fix after a frame check updates its row in the same step (new frame, why), and
the energy table gets the meter's measured numbers before you call it done.

## Lyrics you can trust
- Run `captions(src, song=true)`, then READ the result. ASR mishears sung lines: on the
  KX-COLD-20 song it got two words of the hook wrong, and the user caught it.
- Get the published lyrics with ONE web search (title and artist from the file name or tags).
  Where the user has said what is sung, they win.
- CTC-align the corrected lines: it gives real word times; keeping the old times does not.
  Until PLAN V11-02 lands the known-good aligner is `../kinetix-work/showcase45/tools/ctc_align.py`
  (wav2vec2 lv60-self on the vocal stem): reuse it (a fresh agent spent 9 min rebuilding it).
- Generate the on-screen words (`words_on_screen.json`: `[{w, t, out}]`, edit seconds) from
  the aligned file BY CODE; the edit reads it. A hand-typed word list dropped 10 of 62 sung words
  and a group exit at a cut hid 4 more (truth-bench). Check: `bench/edit_meter.py out.mp4 --words
  <aligned> --shown words_on_screen.json --offset <song s at edit 0>`.
- Never put an unconfirmed word on screen. Real quotes on screen are attributed (PLAYBOOK §13).

## Recipes (the plan for common requests)
| Request | Stages | Notes |
|---|---|---|
| "Split / rename the clips in X" | 1, 2 | write into the edit or job folder, never into X; hand back the manifest lines |
| "What are the lyrics / subtitle this" | 1, 3 | `captions(src, song=true)` for music, plain `captions` for speech; SRT from the Studio's WORDS page or the JSON |
| "Just the vocals" | 3 | Studio WORDS -> export vocals (BS-RoFormer stem, cached) |
| "Cut him out of this shot" | 1, 3 (roto) | `rotoscope` on the shot's range; the Studio's ROTO page for clicks |
| "Make an edit of these clips to this song" | 1-7 | lyrics + beats decide type and cuts; the Card + §17 floors decide taste (never our old edits) |
| "Do my pins" | 6 | `review` lists them; do each; patch `/notes/i/done` + `reply` |
| "Live: do my pins as I drop them" | 6 | Monitor on `uv run python -m kinetix.pins "<edit folder>"` |

## Where things live
- **Source folder** (the user's): originals, untouched. Nothing is written there.
- **Edit folder**:
  - `EDIT_PLAN.md` (the living plan), `edit.html`, `timeline.json` (the edit's data),
    `directives.json` (pins)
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

## Known traps until their cards land (PLAN ledger)
- Swapped an image, SVG or font file, or changed the code behind a keyed `k.canvas`? The export
  keeps old pixels: rename the file, or put a version in the key (F-04).
- Drive layers on the element itself, never through `:root`, `body` or a stylesheet (F-05).
- No `setTimeout` / `setInterval` / `new Date()` animation; no own folder called `lib/` or `fonts/`.
- First audio track mono = the whole mix goes mono at its sample rate (F-20): put a stereo 48 kHz
  track first. Keep a gain curve under ~90 stops and under ~150 audio tracks.
- Do not patch one edit from two processes at the same time (F-10).

## Hand back, every time
After the final watch (PLAYBOOK §19: every frame, scored against the floor, weak seconds redone),
say what you built (paths), what you measured (seconds, counts, lint, sync numbers), what you
left (what you skipped and why), and the next best step. If a request is ambiguous in a way
that changes the work, ask ONE question first.
