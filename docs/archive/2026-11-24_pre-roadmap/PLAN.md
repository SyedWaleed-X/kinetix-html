# PLAN

**Vision.** KinetixHTML is one engine with two equal front doors: a keyboard-first Studio
for people and CLI + MCP for agents, over the same pure capability functions. CapCut's
speed, After Effects' creative ceiling (none: an edit is web code), and full agent autonomy.
Drop clips in a folder; an agent (or you) sees everything (shots, beats, drops, motion,
faces, speech, depth), makes a bespoke edit, looks at it, fixes it, and exports, at any
length. Zero bloat: vanilla HTML/CSS/JS in the browser, small pure Python functions behind
it, no React, no Electron, no cloud. The editor is never the bottleneck.

**Rules for every item.** One pure typed function in `kinetix.api`, registered once (CLI
`--json` + MCP generated); tests with known answers; real evidence (ffprobe, frame hashes,
frames looked at); a measured number against the budgets in `AGENTS.md`; docs + ADR;
`HANDOFF.md`. Spike and measure before building anything performance-critical.

## Where we are (2026-11-23: v1.0 shipped, Phase E1 done; Phase E below)
| Area | State |
|---|---|
| Install, doctor, vendor pins, three doors (CLI / MCP stdio + HTTP / SKILL) | done |
| Analysis: cuts, motion, flow samples, impacts, beats, drops, words, faces; bounded replies | done |
| Open HTML/CSS/JS/GLSL contract; runtime owns time (GSAP/CSS/WAAPI/rAF/Lottie) | done |
| GPU export: dirty 1 s segments, warm < 1 s re-edits, 20-min in 259 s, 4K60 | done |
| AI passes: roto (SAM2.1 + MatAnyone2), depth (VDA-Small), faces (YuNet) | done |
| Type library (13 OFL families), GLSL toolkit (~24 `kx_*`), recipes 1 (ramps, blends, beat, transitions) | done |
| Captions from speech (`captions`, `K.caption`) | done |
| Director v3: beat cuts, velocity ramps, motivated whips, titles off faces; drafts lint 100 | done |
| Lint v3: rhythm, dead drops, code habits, contrast (measured), WCAG flashes, type over faces | done |
| Chaos 1-2: rotation, VFR, odd/10-bit/WebM, corrupt cache, killed export, no GPU, 4K | done |
| Preview == export, colour-exact round trip | done |
| A1 review loop: review + render_frames, piecewise export analysis | done |
| A2 edit data: timeline.json, patch, undo, variants | done |
| A3 proxies: short GOPs, 6x smaller | done |
| A6 whisper on the GPU (batched), pinned cuBLAS 12 runtime | done |
| A7 proof: BENCHMARKS.md vs HyperFrames/Remotion, stress suite | done |
| A4 recipes 3: flow slow motion, motionBlur, match_cuts | done |
| A5 director 4: flow/blur/match/voice/palette in drafts | done |
| A9 lean audit: real agent session timed, surface 22 -> 18 tools | done |
| **Phase A** — finish the engine, make the look-and-fix loop near-instant, prove it | done (A8 rest on demand) |
| **Phase B** — Kinetix Studio (human GUI over the same data) | done (B1-B5) |
| **Phase C** — interactive roto, procedural SFX, stock fetch | done (C1-C3) |
| Phase D — power features + flagship showcase | after C |

## The speed-of-light loop (why Phase A starts where it does)
Machine time for a 5-minute edit is already ~3-5 min (analysis ~25 s, draft ~2 s, final
1080p60 export ~1.5-2 min, any one-change re-export < 1 s). What costs 15-40 min is the
LOOP: an agent writes code, calls tools one at a time, looks at frames one at a time, and
rewrites whole files. Each round trip costs model latency, not GPU time. So the levers are
fewer round trips, smaller edits and better pictures per look:
1. **One call to look**: `review(edit)` = dirty-segment render + lint + ONE annotated sheet
   of exactly the moments that matter (cuts, drops, transitions, title in/out, every
   finding) + a one-image map of the whole edit (beats, cuts, drops, speed curves, motion,
   type spans) + what changed since the last review. 10-20 calls become 1.
2. **Look without exporting**: review frames render straight from the page as small PNGs
   (only the chosen frames, at review resolution): ~0.2 s, not an encode of the edit.
3. **Edit data, not files**: cuts, effects, speeds, titles live in `timeline.json`; `patch`
   applies small ops (`{"op":"set","path":"cuts/7/speed","value":...}`). Tiny tokens,
   instant re-render of only what changed, and the Studio edits the very same data.
4. **Decide once**: `variants` renders 2-4 alternatives of a moment side by side in one
   sheet: pick, do not iterate serially.
5. **Let machines judge the measurable** (lint), so looking is only for taste.
Target: a 5-minute edit, agent wall time **~3-5 min** (draft 30 s, 3-5 review/patch passes
of ~20-40 s each, final export running while the agent writes its summary).

## Phase A — engine polish, the fast loop, proof (EXECUTE NEXT)
- [x] **A1 Review loop** (ADR-042). `review(edit, start, end)` -> score, findings, sheet
      (findings framed red, drops, cuts, type in/out), map (whole edit on one axis),
      `changed_s`; `render_frames(edit, spec)` from one page, no export. The export is
      analysed piecewise (per-segment stats, tiles, type samples; ears per mix). Measured,
      5-min edit warm: one-change review median 2.30 s, unchanged 0.27 s, lint 0.23 s;
      replies 1.6-3.3K chars; sheet 1612 px wide. `variants` moved to A2 (needs paths).
- [x] **A2 Timeline data + patch** (ADR-043): drafts write `timeline.json` (cuts, speed
      stops, whips, drops, title, look) loaded via `/__kinetix/json`; `patch` (RFC 6902
      add/remove/replace/test, type-kept replaces, all or none, ~10 ms), `undo`/redo
      (content-addressed history in `.kinetix/`), `variants` (2-4 values of one path, one
      sheet, nothing written). Free-form code stays first class. Captions/markers/effect
      stacks join the file when the Studio (B) edits them.
- [x] **A3 Smaller scrub proxies** (ADR-044): GOP-8 proxies with a keyframe index instead
      of all-intra. 20-min clip: 11.2 -> 1.86 GB (720p + 1080p), >= 46.9 dB PSNR; random
      seeks 24 -> 14 ms, ingest 68.6 s, 20-min export 234 s; scrub == export still exact.
- [x] **A4 Recipes 3**: flow slow motion (ADR-047: `flow` pass, DIS medium half-size,
      sqrt-companded quadrants; `tex()` warps with a consistency fade; +2.8 to +5.7 dB over
      blending on real 50 fps footage), `motionBlur` (ADR-048: the layer's own move, any
      shader, 0.8 levels from the exact answer, ~6 % worst case), `match_cuts` (ADR-049:
      flow-sample moves ranked by direction x speed, one per clip pair, 0.46 s for 20 clips).
- [x] **A5 Director 4**: flow/blur/match cuts in drafts (ADR-050), drop hysteresis
      (ADR-051), voice moments + audio in-points/lengths/gain curves (ADR-052), the whip
      stall fixed (ADR-053), palette split-tone with `look.tint` (ADR-054); drafts lint 100.
- [x] **A6 Whisper on GPU** (ADR-045): pinned CUDA 12 cuBLAS runtime (2 DLLs from the
      NVIDIA wheel, sha256), preloaded; batched on CUDA. 10 min of speech: CPU 857 s ->
      CUDA 6.7 s; the speech test 22 -> 8.7 s; CPU fallback with the fix in its note.
- [x] **A7 Proof** (ADR-046): `BENCHMARKS.md`. One composition, three CLIs, frame-exact
      on every frame for all: one change 2.9-3.1 s vs 28-123 s (HyperFrames) and 44-241 s
      (Remotion); like-for-like full re-render 5.6-9x / 11-18x faster. Stress: 9:16 OK, odd
      sizes and offline now give exact fixes, 0 orphan processes after hard kills.
- [~] **A8 Suite health** (ADR-055, ADR-061): 125-132 s (258 tests, budget 150) after a closed
      tab stopped waiting out a 0.5 s server poll. Before: 128 s (220 tests). Whisper kept loaded
      across a draft (2 clips 3.46 -> 1.79 s), one spoken clip per session. Under 120 s
      needs a shared export across the 1-3 s tests or xdist with a pinned GPU group.
- [x] **A9 Lean audit** (ADR-056): a real MCP session on cold clips (draft -> review ->
      3 patches -> export) timed call by call: tool time 114 -> 64.9 s for a 60 s edit.
      Fixed: review numbered cuts unlike timeline.json (now #i = /cuts/i everywhere), a
      look value dirtying every segment, ~40 ffprobe spawns and per-frame face calls per
      draft (warm draft 2.7 -> 0.15 s), Git Bash paths over MCP. 22 -> 18 tools (single-
      frame tools and lint_edit folded in, preview_proxy dropped), 6-line docstrings,
      12.7K chars of tool context (was 16.4K). Draft engine -> runtime/draft.html.

## Phase B — Kinetix Studio (human GUI, same data as the agent)
Served by the same 127.0.0.1 server; vanilla HTML/CSS/JS + Canvas2D timeline; zero
dependencies. **Architecture decision: the GUI never edits code. It edits `timeline.json`
through the same `patch` ops an agent uses**, and edit.html renders from it. Bidirectional
sync is then trivial: both sides change one file, the server pushes a reload (SSE) and the
player keeps the playhead. Undo/redo = the patch log (Ctrl+Z / Ctrl+Y).
- [x] **B1 Timeline** (ADR-057): `kinetix studio <edit>`: the edit's own player in an
      iframe over a Canvas2D timeline: cuts #i (= /cuts/i) with proxy thumbnails, drops
      D1.., beat grid, music energy, markers, playhead; wheel zoom. Keys: Space, arrows,
      up/down cut to cut, J/K/L, S split, X delete (the shot before plays on: no ripple, the
      music is the clock), M marker, B snap, Ctrl+Z/Y; drag a cut edge to roll. Every edit is
      a logged patch; an agent's patch shows within 0.3 s, playhead kept. Edit round trip
      36 ms, model 30 ms (67 cuts). Found on the way: DOM layers failed in every browser
      without HTML-in-Canvas (fixed in the runtime), the stage sat off-centre in windows
      under 1920 px. Title/voice/caption spans as tracks: with B4.
- [x] **B2 Multi-apply grammar** (ADR-058): a [selector] token in any patch path
      (`/cuts/[drops]/whip`, `[2-5,9]`, `[all]`, `[every:4]`, `[section:run]`,
      `[clip:x.mp4]`, `[beats:4]`) expands to one op per item: agents and the Studio share
      it. Studio: Ctrl/Shift-click multi-select, X deletes them in one patch, A opens an
      apply bar ("drops whip=0", or "whip=90" for the selection) that lights up what the
      selector names as you type (the server's own code). SFX join when C2 makes them.
- [x] **B3 Directives** (ADR-059): in the Studio, N writes a note at the playhead and a
      drag on the picture boxes what it means; `directives.json` keeps the words, box, cut,
      clip + source second and nearest beat. No new tools: `review` shows pending notes
      first (their tile labelled, boxes outlined in amber, `directives` in the reply); the
      agent resolves them with `patch` (file="directives.json", done + reply), which shows
      in the Studio's footer. The Studio reloads on timeline, notes or edit.html changes.
- [x] **B4 Effect stack + curve editor** (ADR-060): `/cuts/i/fx` is an ordered stack
      ({"fx": "kx_chroma", "on": true, params}; 12 effects in the engine's `FX` table, each
      one post pass over the one before; off = no command, so switching off re-renders
      nothing; three on every cut cost ~2 %, encode-bound). Eases may be CSS
      `cubic-bezier(...)` in K.key / k.ramp / director (one solver, same doubles). Studio E:
      drag speed stops and bezier handles on the runtime's own curve, one guarded patch per
      drag, refused past the clip's end; tick/1-9/menu for effects. MCP drafts render ahead:
      first review 8.9 s after a 10 s read (a full render alone is 20.5 s).
- [x] **B5 Review in the Studio** (ADR-062): `review` keeps its result in
      `.kinetix/review.json` (findings on frames with message + fix, moments, sheet/map,
      the files' state); the Studio draws findings as red markers (grey when stale), F /
      Shift+F and clicks go to them with the fix in the footer, the header shows lint +
      sheet/map links, R runs the same review (3.9 s on the 60 s draft). An agent's review
      shows in an open Studio within 0.3 s; no new tool.

## Phase C — interactive roto, procedural SFX, stock fetch
- [x] **C1 Click roto** (ADR-063): Studio O shows a shot's first source frame; clicks ->
      SAM2 mask in 30-82 ms (model resident, 8 embeddings cached, decoder only per click);
      Enter bakes MatAnyone2 over exactly what the shot plays (7.2 s for 17 frames warm) and
      sets /cuts/i/matte; drafts draw the subject over the title and captions (type behind
      the subject), re-rendering only the title's segments. SAM 3 text prompts: no weights
      on disk yet.
- [x] **C2 `sfx`** (ADR-064): five kinds synthesised in numpy (1.4-33 ms each), named
      like files (`sfx:riser?seconds=2&seed=0`) and resolved by the preview and the mix,
      cached; drafts place a one-bar riser + sub + impact on the big drop, lighter impacts
      on drops, whooshes on whips, none into the voice. Found and fixed on the way: drop
      detection normalised by the loudest frame (an effect hid 9 of 11 drops; now the 99th
      percentile) and a mix that clipped (a limiter, latency-compensated). No new tool.
- [x] **C3 `fetch`** (ADR-065): one new tool (no existing one touches the network): query
      -> <= 12 licence-checked hits (Pexels/Pixabay licences, CC0, PDM), cached 24 h; id ->
      the file in `<folder>/assets/<provider>/`, cached by id, credited in CREDITS.txt. Keys
      from env vars; without any, audio and photos come from Openverse (its Freesound
      mirror gives CC0 effects). Tests replay recorded replies (Openverse's live). Live
      through MCP: search 7.5 s cold (Openverse itself 0.5-9 s) / 0.49 s cached, download
      1.0 s; a fetched whoosh patched into /sfx sounds exactly at its 3.09 s peak, lint 100.
      A fetched sound can no longer become a draft's music (the longest audio file wins).
- [x] **Taste: drop hits** (ADR-066): each drop cut carries `hit` (0.3..1: the music's rise,
      x0.55 for a drop within 3 s of the previous, 1 on the big drop); punch, shake, scale-in
      and impact gain follow it, the negative frame only at >= 0.75. A9 draft: 7 full + 9
      light hits instead of 16 identical; impacts heard at -20..-23 vs -25..-29 dBFS.
- [x] **Studio sfx row** (ADR-066): /sfx as blocks in up to 3 lanes, labelled by kind,
      brighter = louder; click selects + seeks + names /sfx/i, X removes it (guarded patch).

## Phase D — power features + flagship
- [~] **D1** [x] 16:9 -> 9:16 auto-reframe (`draft(aspect="9:16")`, ADR-068: faces
      followed, else the thickest mass on a light plain background, else motion; one
      still crop or eased pan per shot in /cuts/i/crop; ADR-069; patches re-crop, ADR-074;
      the Studio's C drags the window, ADR-076);
      [x] speech ducking (word timestamps -> the music's gain curve, `voice.gain`) and
      [x] 10 ms fades wherever the mix cuts into a waveform (ADR-067); [x] "steal this look":
      `draft(style=<clip>)` takes a reference's pacing, palette, contrast and saturation
      (ADR-070; grain does not survive an export, type not measured); [x] vertical footage in a
      wide edit: whole over a blurred fill, cut not whipped (ADR-077); [x] A/B/C takes:
      `draft(takes=3)`, three paces + one compare sheet (ADR-081; real actor retakes still
      need footage).
- [x] **D2 Flagship** (ADR-073): an agent drove a 60 s 9:16 styled edit through MCP only:
      roto behind type, depth rack focus through fog (new /cuts/i/depth), sfx, ramps,
      captions; lint 100; 14 calls, 110.5 s tool time (BENCHMARKS.md). Faceless close-ups
      measured and left as they are (ADR-072).

## v1.0 — anyone can click and use it (2026-11-22)
- [x] Studio Home (ADR-080): `kinetix studio` with no edit / `KinetixStudio.bat|.command`:
      edits + examples, folder picker, draft (16:9/9:16, style, length, takes), open, export,
      a free starter pack; loopback POSTs refuse foreign origins.
- [x] Zero-key stock (ADR-082): Wikimedia Commons (video/images/audio), Internet Archive.
- [x] Manga example (ADR-083): ink + screentone panels, impact frames, speed lines, type
      behind the subject.
- [x] README for GitHub: two-command start, measured benchmarks.

## Phase E — V1.1 -> V2.0 (why, order and done-criteria in V1.1.md)
Order is by dependency: trusted signals -> ready footage -> building blocks -> Studio 2 ->
sound/taste. Each phase is one session ending in HANDOFF.md + the next session's prompt.
| Phase | What | Needs | State |
|---|---|---|---|
| E1 | Studio errors visible (ADR-087) · tempo by grid fit (ADR-086) · Pins (ADR-088) | — | done 2026-11-23 |
| E1.5 | Usable now: pages + side panels, pin modes + readback + refusals, live pin watcher, WORDS (transcribe, lane, export anywhere), guides, 0.05 s ruler (ADR-089/090); Beat This! measured (ADR-091) | E1 | done 2026-11-23 |
| E1.6 | Lyrics of loud songs (BS-RoFormer + Qwen3-ASR + aligner, ADR-092) in WORDS, vocals export, `captions(song=true)`; WORKFLOW.md default plan | E1.5 | done 2026-11-23 |
| E2 | The footage workflow: anime shot cuts · `<source>/shots/` named single-shot clips + shots.json (Qwen3-VL names, originals untouched) · speaker diarization (who says what) · language per clip (EN/JA) · ingest < 4K · AX errors | E1 | next |
| E3 | `runtime/blocks/` from ae_showcase (camera, glow/echo buffers, 9 transitions, type3d) · draft vocabulary as data | E1, E2 | |
| E4 | Studio 2: ES-module split of studio.html, media bin + drag-drop import, matte export (alpha / PNG), FX + transition browser, inspector drawer, edit-space tracking for bespoke engines | E1-E3 | |
| E5 | Beat This! downbeats = real bars + speech rejection (ADR-091) · layered SFX + ducking · energy metrics · sections | E1 | |

## Done (details in DECISIONS.md)
M0 doctor, tiers, pins (ADR-001/009/010/013) · M1 analysis + all-intra proxy (016/019) ·
M2 open contract, HTML-in-Canvas, toolkit, ingest (020/021/022) · M3 exporter, dirty
segments, warm session (008/017/023) · M4 roto + depth (024/025) · long footage (026) ·
runtime owns time (027) · type library (028) · speed of light (029) · director (030/036/040)
· lint (031/037/040) · recipes (033) · captions (034) · suite (035/041) · chaos (038/039)
· faces (040) · preview == export + colour (041).

## Creative backlog (pull in when it is the best next visual win)
Manga pack: done as examples/manga (ADR-083) · kinetic type occluded by
the roto matte · audio-reactive visuals from energy/onsets · light leaks, film burn, gate
weave, anamorphic streaks · three.js 3D type in the footage via depth · Lottie example.

## Not doing (and why)
React/Electron/any UI framework (bloat; the Studio is one page) · cloud rendering (local
is faster for this loop) · preset templates (an edit is code; recipes are functions) ·
a second render path for preview (parity is tested, ADR-041).
