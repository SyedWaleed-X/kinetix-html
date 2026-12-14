# PLAN: v1.1 -> v2.0+, in one-session chunks

**Vision.** KinetixHTML is one engine with two equal doors: CLI + MCP for agents and the Studio
for people, over one data file and one patch log. Drop clips in a folder and an agent, or you,
makes an After-Effects-grade edit fast. Its sync is right by construction and its quality is
verified, not hoped. The editor is never the bottleneck.

Old plans are kept word for word in `docs/archive/` (2026-11-24_pre-roadmap, 2026-11-25_pre-deep-audit).
Why this plan looks the way it does: ADR-093..097, ADR-102..107, and the 2026-11-25 audit below.

## What the measurements say (2026-11-24, corrected by the audit of 2026-11-25)
- **The render core is fast, but nobody gets that speed.** The 85 fps showcase number came from a
  warm browser. A fresh one renders it at **38 fps**, because 28-40 s of the 71 s is shader
  compilation that Chrome would cache on disk if we kept its profile (41.2 s -> 3.2 s measured).
  Once compiled, ae_showcase is **shader-bound**: 54 fps with the 3D engine at 100 % and NVENC at
  <= 18 %; 2 or 3 browsers give 52 and 49 fps. So: compile once (V11-11), then cheaper and fused
  passes (V12-20). More tabs, a faster encoder or a native host would not help.
- **Green lights were lying.** Black video scores 100. Stale pixels export as new. Translucent
  type draws at full strength. The frame an agent checks is not always the exported one.
- **The bottlenecks around the core are real too:**
  1. **Agent context.** Cost = context x turns: SHOWCASE45 read 155M input tokens over 298 turns,
     84 % of them with a single call, at a median 544K context.
  2. **Signal truth.** Lyrics and beat grids (V11-hear is the first real step).
  3. **Art.** No shared light, flat energy arcs, one house style repeated. EDIT_PLAYBOOK section 16.
  4. **Pass throughput.** Models load per call, flow runs on the CPU.
- **Fixed costs no one measured:**
  - an agent loads ~90-104K chars of docs before its first edit call;
  - `bench/mcp_call.py` costs 1.1 s per call (`import mcp`);
  - DECISIONS.md had grown to 164K chars with no index.
- **KX-COLD-20 v1, a fresh agent on a cold cache (BENCHMARKS.md):**
  - 27.7 active minutes, 75 % of them between tool calls.
  - 149K output tokens and 91 tool calls; 7 hand-built scripts (16.5K chars).
  - Words: median 2.3 / p90 9.4 frames off the user's truth. Cuts: p90 158 ms.
  - GPU busy 29 % of the run.
  - **The export was broken**: 1,270 frames timestamped into 0.83 s. The frame-count check
    passed, and `review` gave it lint 100.

## How we measure (outcome budgets, not proxies)
- **KX-COLD-20** (`bench/cold_edit/`): a frozen ~21 s lyric edit by a fresh agent on cold
  cache. Inputs are pinned by sha256, the song window and brief are fixed, and the scorer
  compares against the user-corrected truth.
- It reports wall time per stage, agent tokens, tool calls, sync error (frames/ms), lint, GPU
  busy %, and the hand-built code the agent needed.
- **Run it at every version milestone only.** Chunks prove themselves with micro-benches and
  known-answer tests.
- **Proxy budgets** (reply < 4K chars, tool list size, and the rest) are guards. A change may
  trade one away when KX-COLD-20 says the trade pays.

| Outcome (KX-COLD-20) | v1 baseline (2026-11-24) | v1.1 exit | v1.2 exit |
|---|---|---|---|
| Export plays at its true length (frames / fps) | **no**: 21.17 s timed as 0.83 s | yes, checked on every export | yes |
| Hand-built tools the agent wrote | 7 scripts, 16.5K chars | 0 | 0 |
| Lyric onset error vs truth, median / p90 / max | 2.3 / 9.4 / 31.6 frames | <= 1 / <= 3 / <= 6 frames | same |
| Cut to measured grid, median / p90 | 10 / 158 ms (1 of 2 drops hit) | <= 8 / <= 17 ms, all drops | same |
| Agent output tokens · tool calls · active wall | 149K · 91 · 27.7 min | <= 50K · <= 45 · <= 14 min | wall <= 9 min |
| Agent input tokens (context x turns) | 16.0M | <= 5M | <= 3M |
| Showcase 2,700 frames, fresh browser | 33-47 s (first ever 64-67 s) since V11-11 | <= 35 s | <= 20 s |
| Mutants killed (`bench/mutants.py`) | 61 of 61 (V11-12) | >= 80 % | >= 90 % |
| Code the agent writes for standard looks | 10K-char edit.html + GLSL by hand | 0 lines of GLSL; plan <= 150 lines of data | same |
| GPU busy during the run | 29 % | - | >= 70 % in pass stages |

## The chunk protocol (every session)
1. **Read only what you need.** Read `HANDOFF.md` and `ENGINE.md`, then your chunk's card below, then the files
   under its **Read** line. Open other docs only when the card or a failing test sends you
   there.
2. **Branch** `v1.1/<chunk-id>` from the version branch. Never commit to `main` directly.
   Never push unless the user asks.
3. **Spike before building** when the card says so (`bench/<id>_spike.py`), on real footage,
   and report the numbers first.
4. **Refactor what you touch.** If the chunk edits a capability inside `api.py` (1,970 lines),
   first move it to its own module with no behaviour change and a green gate, then change it.
5. **Prove it.** Write known-answer tests, run the gate, then measure the card's bench target.
   Write the number where the card says.
6. **Write it down.** Add an ADR (3-6 lines), mark the card done with its numbers, overwrite
   HANDOFF.md, commit (no co-author trailer), and merge into the version branch after a green gate.
7. **Context budget.** Near ~60 % of the context window, stop at a clean commit and hand off.
   Never start an L card: split it first.

Sizes: **S** = under 1 hour, **M** = one focused session, **L** = split before starting.
"Parallel-safe" = touches no file another open card touches.

## Confirmed flaws and tech-debt ledger (audit of main @28c8d98, 2026-11-25)
Every row was reproduced on this machine unless marked R (read only). P0 = wrong output or lost work
with no error; P1 = breaks a normal job or exposes the user; P2 = hurts; P3 = polish. Fix = remove
the row's cause, add the known-answer test, then mark it FIXED with the commit. K = `runtime/kinetix.js`,
other paths are under `src/kinetix/`.

| ID | Sev | Flaw | Where | Minimal repro -> measured | Card |
|---|---|---|---|---|---|
| F-01 | P0 | Translucent pixels of DOM and canvas layers draw at full colour: uploaded un-premultiplied, blended as premultiplied | K:986, K:1007, K:512 (no `pixelStorei` anywhere) | `k.html` div `rgba(255,90,20,.25)` on black -> (255,92,20), truth (64,23,5). Same for `k.canvas` 2D and premultiplied WebGL (three.js), and in the fallback. Visible in shipped showcase45 (slab behind BURN, 8.93-9.2 s). `UNPACK_PREMULTIPLY_ALPHA_WEBGL=true`, tried on the DOM path only, gave exactly (64,23,5) | **FIXED** V11-11 (branch `v1.1/V11-11`): premultiplied uploads for DOM and canvas, never video; `test_pixel_truth.py` pins (64,23,5) on all four paths, the fallback, a PNG in `<img>` and the delivered MP4 |
| F-02 | P0 | GPU context loss mid-export: the rest is black and the export succeeds | K:354 (no `webglcontextlost` handler) | `WEBGL_lose_context` at frame 20 of 60 -> export OK, f30 and f59 = (0,0,0) | **FIXED** V11-11 (branch `v1.1/V11-11`): loss raises naming the frame; one retry in a fresh browser from the last finished segment; checked by really killing the GPU process mid-export; `test_artefact.py` |
| F-03 | P0 speed | Every fresh browser recompiles every shader, synchronously, one by one | `browser.py` launch (throwaway profile), K:477 | ae_showcase 150 frames: 41.2 s fresh -> 3.2 s on a persistent profile's second run; one link 25-30 s; `KHR_parallel_shader_compile` available and unused | **FIXED** V11-11 (branch `v1.1/V11-11`): kept profile per slot, programs started together; compile 20-30 s -> 0.03 s from the second process on. **Polling `COMPLETION_STATUS_KHR` stops Chrome caching the program, so it is not used** |
| F-04 | P0 | Segment identity misses bytes the page used: stale pixels export as new | K:887 htmlState, K:901 stylesKey | Replace `a.png` behind `<img>` / CSS `background` / SVG `<use href>`: 0 segments rendered, old colour. Change code behind a keyed `k.canvas` (`key: ['mid', f]`, as both showcases do): 0 rendered, old colour. Also shadow DOM, `adoptedStyleSheets`, same-size+mtime swap; `@font-face` file (R) | **FIXED** V11-12 (branch `v1.1/V11-12`): segments bound to the bytes they see |
| F-05 | P0 | A layer driven from an ancestor freezes, even cold | K:887, the re-upload test in `prepare` | Per frame `:root` custom property, `body.className`, `<style>` text, shadow DOM content, `scrollTop`: frames 0/15/29 all equal. The inline-style control moves | **FIXED** V11-12: `layerState` |
| F-06 | P0 | `review` scores broken pictures 100: no black, frozen or silent check | `taste.py`, `exported.py` | `review` of F-02's file -> score 100, findings [] | **FIXED** V11-11 (branch `v1.1/V11-11`): `artefact.py` after every mux; `black_frames`, `frozen_frames`, `dead_audio`; F-02's file reviews 0 |
| F-07 | P1 | The 30 s watchdog can kill a healthy export: a synchronous shader link counts as a stall | K:1230 | One link took 29,979 ms on this PC; a slower GPU or CPU passes 30,000 | **FIXED** V11-11 (branch `v1.1/V11-11`): time the page itself was blocked no longer counts as a stall. Correction: a blocking link alone never tripped it; it did when the page blocked WHILE the export was waiting on something (`test_a_slow_compile...` is red on the old code) |
| F-08 | P0 | Impure scenes export something else than `render_frames` shows, undetected | K `plan()` runs every scene first, then render re-runs them | `let n=0; scene: n++; clear(n/240)`: export f30 = 98, `render_frame` f30 = 2, notes []. ae_showcase also plans segments 0-1 differently in a warm page than a cold one | **FIXED** V11-12: purity probe (3 random frames per export: a scene impure in 1 of 45 segments can slip one export) |
| F-09 | P0 | `finish()` files the OLD render under the NEW files' key | `export.py:466` (`_memo` re-fingerprints after the mux) | A patch landing during the mux: next export "rendered 0", old picture; `review` says nothing changed | **FIXED** V11-12: stamped once, before the page loads |
| F-10 | P0 | Two processes patching one edit lose confirmed edits; torn files | `timeline.py:349` (fixed temp name, no inter-process lock) | 2 processes x 50 `api.patch`: 62-70 report ok, **file holds 50 of 100** (4 of 4 trials) plus raw PermissionError; one 4-thread run left timeline.json corrupt | **FIXED** V11-14 (`v1.1/V11-14`): 4 processes x 100 patches 400 of 400; 200 kill -9 always readable |
| F-11 | P1 | Undo loops or bricks | `timeline.py:386`, `:301` | 0->1->2->1 then six undos = 2,1,2,1,2,1, never 0. Torn log line or truncated snapshot: undo impossible or restores `{\n "v` | **FIXED** V11-14 (`v1.1/V11-14`): undo is a per-author cursor; torn log line cut |
| F-12 | P1 | Typos and wrong types pass in silence | K:528 setUniforms, draw options, blend lookup | `opactiy`, `amount` for `amt`, `blend:'overlay'`, NaN, `int` uniform: no error, wrong picture. `bool`, arrays, `undefined`: raw TypeErrors | **FIXED** V11-12 (an unknown EASE name is still linear, by documented design) |
| F-13 | P0 security | A web page can write to a running Studio and read any file on disk | `serve.py:120,130` (early 403/404 leaves the body unread on keep-alive), `project.py:127` `_source` takes absolute and UNC paths, no Host check | Chrome 158: cross-origin no-cors fetch -> marker added. DNS-rebound page reads `C:/Windows/win.ini`, also when treated as a public address. Writes from a public page were blocked by Chrome's Local Network Access; other browsers may not have it | **FIXED in V11-13** (branch `v1.1/V11-13`, ADR-111; safe from the first `main` that holds ADR-111): one gate on every server (Host, 128-bit token, explicit token + Origin on writes, close after every refusal), the edit on its own origin; `tests/test_locked_door.py` replays each attack from raw sockets and from Chrome on `evil.test`/`rebind.test` |
| F-14 | P1 security | UNC path is touched before the root check (SMB connect, credential leak risk) | `serve.py:192` | `GET /%5C%5C192.0.2.1%5Cs%5Cx` -> 404 after 42 s | **FIXED in V11-13**: paths are judged as text first; a spy on stat/realpath proves no UNC path reaches the file system (`test_paths_outside_the_edit_...`) |
| F-15 | P1 security | Sink PUT has no Origin check or size cap; dotfiles, ADS and 8.3 aliases served; slowloris holds threads | `serve.py:145` | foreign-Origin PUT `index/sha256.json` -> 204; `/.kinetix/history/log.jsonl`, `edit.html::$DATA` -> 200; 400 half-open sockets -> 402 threads | **FIXED in V11-13**: sink takes `segments/`, `frames/`, `lint-plates/` names only, Origin checked, 256 MB cap refused before reading; dotfiles/ADS/8.3/trailing-dot refused; 15 s socket timeout, 64 requests at once (150 half-open sockets hold 64 threads) |
| F-16 | P1 | A page that never becomes ready hangs the one browser thread: MCP is dead | `export.py:40` `_READY`, `session.py` | `k.data` on a hanging URL: not done after 45 s, an unrelated render behind it never runs | **FIXED** V11-14: readiness deadline (READY_S), hung tab recycled, the session renders on |
| F-17 | P1 | Cache memo fails across processes and on one torn JSON | `cache.py:54,79` | 5 processes x 40 files: 8 PermissionErrors, 70 of 200 entries kept; `{"a` in sha256.json breaks every probe | **FIXED** V11-14 (`v1.1/V11-14`): one memo file per state |
| F-18 | P1 | No cache GC: 22 GB here, 14.4 GB of it orphaned segments | `cache.py` | 9,509 segment files; no prune code | **FIXED** V11-14 (`v1.1/V11-14`): `kinetix cache --prune`, LRU, current export kept |
| F-19 | P1 | Export dies if `out.mp4` is open; `watch` exits | `cache.py:98`, `cli.py:312` | raw PermissionError after the whole render; fingerprint raced a vanishing file 17 of 300 times | **FIXED** V11-14 (`v1.1/V11-14`): named, render kept (next export renders 0) |
| F-20 | P0 | The mix takes the first track's layout and rate | `export.py:317-379` | mono 22.05 kHz voice first + stereo 48 kHz music -> master is mono 22.05 kHz (L-R rms 0.0). 5.1 and 96 kHz pass through | V11-15 |
| F-21 | P1 | Long ducking curves and many sounds cannot export | `export.py:294` nested `if()`, argv length | gain of 200 stops: expression error (90 works); 2,000 stops or 250 sfx: Windows argv limit, reported as "executable not found: ffmpeg" (`proc.py:76`) | V11-15 |
| F-22 | P2 | Audio edge cases | `export.py:317` | silent video as audio: raw filtergraph error; `from` past the end: a 0.05 s stream, no error | V11-15 |
| F-23 | P1 | The player's sound is not its picture's clock | K tick, K:1498 | picture leads `currentTime` by 33-49 ms (2-3 frames at 60): the user judges sync on this. At 120 ms per frame 8 of 19 sfx never play | V11-15 |
| F-24 | P2 | Preview sound != export sound (gain clamped to 1, no limiter, no edge fades) | K:1498 | R | V11-15 |
| F-25 | P1 | Chrome's encoder starves shot changes; asking for more bits does nothing | K:1273-1296 (IDR only at segment starts) | 120 heavy frames: VMAF 80.4, worst 16.4 dB at 9.1 Mbps; "40 Mbps" -> 13.3 Mbps, worst still 16.4. NVENC p4 32.9 dB worst. Impact frame turns blocky and cream turns pink, and the held frames after it stay that way | V11-16 |
| F-26 | P1 | Common colour tags crash every draw of the clip | `media.py:154` (transfer falls back to the matrix family, e.g. `bt470bg`, not a WebCodecs value) | bt470bg matrix without transfer (ProRes, AV1, odd-size, 240 fps and 8K test files): "Failed to read the 'transfer' property" | V11-17 |
| F-27 | P2 | HDR is not tone-mapped | `media.py`, K tex path | PQ, HLG, linear and BT.709 mid-grey codes all land on 128 | V11-17 |
| F-28 | P1 | Clip alpha is dropped; interlaced footage is not deinterlaced; `-output_ts_offset` files are refused | `proxy.py` | ProRes 4444 / VP9 alpha 50 % red over blue -> (254,0,0); 1080i comb error 121; start offset 100 s: "60 indexable frames, source has 3060" | V11-17 |
| F-29 | P2 | Tiny clips fail on NVENC's minimum size; stills shift colour by 30 | `proxy.py` | 16x16 -> InitializeEncoder; PNG of SMPTE bars via `k.video` | V11-17 |
| F-30 | P1 | Face detector is shared across threads | `faces.py:33` (`@cache` on a stateful net) | 60 parallel `detect` -> 37 cv2.error; a Studio edit returned a dropped socket because of it | **FIXED** V11-14 (`v1.1/V11-14`): one YuNet per thread |
| F-31 | P1 UX | Showcase edits do not play in the Studio | K player renders live at full size, no render cache | distinct frames in 4 s: showcase45 17, ae_showcase 115, draft 236 of 240; UI blocked up to 5.2 s | V11-18 |
| F-32 | P1 | Studio opens the default browser; there preview != export | `cli.py:250,267` `webbrowser.open` | Opera 157 (this user's default): foreignObject fallback (no external resources, different type rendering). Its frame rate was not measured fairly (headless throttling) | V11-18 |
| F-33 | P1 UX | Every edit reloads the whole player iframe | `studio.html:657` | split: disk 0.12 s, timeline 0.17 s, picture back 0.50 s; the first one 4.1 s (face pass inside the patch) | V11-18 |
| F-34 | P1 UX | No Export button, media import, trim handles, copy/paste, track mute/lock, volume, zoom buttons or text tool in the Studio | `studio.html` | read + clicked every page: preview is 1/3 of a 1600x900 window, PINS needs scrolling, drop labels collide (D10D11D12), lane names cover the first clip, no thumbnails at fit zoom | V13-01..04 |
| F-35 | P2 UX | The fault banner never clears after the cause is fixed | `studio.html:182` | break then repair timeline.json: banner stays | V11-18 |
| F-36 | P2 | Non-ASCII folders lose pictures | `cv2.imwrite/imread` (`studio.py:682`, `api.py:1247`, `exported.py:218`) | pin look absent in `Łódź 日本` | **FIXED** V11-14 (`v1.1/V11-14`): images by bytes |
| F-37 | P2 | Unquoted URLs: `take #2.html`, `k.data('a#b.json')` | `project.py:247`, K data() | 404 / "never called Kinetix.edit()" | **FIXED** V11-12 |
| F-38 | P2 | An edit's own `lib/` or `fonts/` folder is shadowed | `project.py:211` mounts | own `lib/mine.js` never served; a module import from `lib/` fails as "edit.html never called Kinetix.edit()" | **FIXED** V11-12: own files win file by file |
| F-39 | P2 | `setTimeout`, `setInterval`, `new Date()` are real time | K:60 clock | timer animation fires in wall time; `new Date()` is today, `Date.now()` is the virtual clock | **FIXED** V11-12 |
| F-40 | P1 look | Compositing is gamma-space, 8-bit, undithered | K:505 | 50 % red over green = (126,128,0), linear light = (188,188,0); a 0-0.12 ramp: 32 levels -> 12 after two inverse posts, flat steps up to 191 px | V12-10 |
| F-41 | P2 look | No mipmaps: scaled-down layers alias and shimmer | K:496 | 3 px checker at 1/5.6 size: std 98 (should be ~0), 146 levels change for a 0.37 px move | V12-11 |
| F-42 | P2 | No CSS `mix-blend-mode` / `backdrop-filter` across layers, no blend modes past 4, no groups, no image resource | K:512 | CSS ones render as if absent | V12-11 |
| F-43 | P2 | `variants` can return a stale sheet | `api.py:1782` | edit.html changed, same values -> the same PNG | **FIXED** V11-12: keyed by the pictures |
| F-44 | P2 | Raw exceptions drop Studio sockets | `studio.py` handlers | `{}`, `[]`, `i="x"`, NUL path: "failed to fetch" | **FIXED** V11-14 (`v1.1/V11-14`): 400 naming the field |
| F-45 | P2 | Truncated downloads cached as good; `feed` leaks ffmpeg on error; pins watcher keys by index; leading `-` paths; pipe + emoji UnicodeEncodeError | `fetch.py:165`, `proc.py:143`, `pins.py`, `media.py:196`, `cli.py` | each reproduced | **FIXED** V11-14: all five, each tested (`tests/test_robustness.py`) |
| F-46 | P1 test | The render tests do not notice broken rendering formulas | `tests/` | 11 mutants of a COPY against 9 render/audio test files (green baseline): **6 survive**: `screen` -> add, `multiply` broken, opacity squared, rotation sign, `contain` = cover, `outCubic` wrong. 4 killed (video frame, LRU, DOM re-upload, shake); the 11th (edge fade) died for a wrong reason. The other 27 test files were not run; `screen`/`multiply` appear in no test at all | **FIXED** V11-11 (branch `v1.1/V11-11`): `bench/mutants.py`: 19 of 19 killed for the right reason, the 6 survivors included (each on its own assertion, control test green) |
| F-47 | P2 AX | Docs contradicted each other (punch on every bar vs 2-4 moments; 5+ transitions vs small vocabulary; show vs hide unresolvable lyrics; boxes) and named one house style | EDIT_PLAYBOOK, SKILL | **FIXED** (docs 2026-11-25; SKILL pairings neutral V11-08b) | V11-08 |
| F-48 | P2 AX | Mandated edit-path docs 42.7K chars (rule: 30K); review sheets up to 1940x2856 px | AGENTS, SKILL, `sheet.py:31` | **FIXED**: docs 2026-11-30 (under 30K, tested); sheets <= 1,000 px V11-08b (`sheet.fit`) | V11-08 |
| F-49 | P2 | The draft uses burned-in credit bars and logos, and stretches four 3-9 s clips to 166 s (47 cuts from one clip) | `director.py` | starter-clips-draft frames 0, 200, 650, 750: white credit strip at the bottom edge, logo at the top | V12-18 |
| F-50 | P3 | Dead code and shape: `captions._s`, `director.WHIP_HALF_FRAMES`; api.py 1,982 lines; `director.plan` CC 45; 42 `dict[str, Any]` | - | - | as touched |
| F-51 | P1 UX | Rapid keys lose edits: each press posts at once with an index from the old model | `studio.html:292`, `:329-339` | 10 X presses on a 162-cut draft -> **1** cut deleted after 20 s, no message; a split mash behaves the same way (R). An index against a stale model can also hit the wrong cut | **FIXED** V11-14 (`v1.1/V11-14`): cut ids + ordered queue: 10 presses 10 cuts |
| F-52 | P1 | The page's own preview draw overlapped the host's: they share the texture pool, so an exported frame could show the wrong clip frames (intermittent) | K `show()` vs `exportSegments` | 4-frame echo test: frame 0 came out (19,13,19,19), truth rising; `test_a_preview_draw_never_overlaps_an_export` is red on the old code | **FIXED** V11-11: draws run one at a time |
| F-53 | P1 | Type has no anti-aliasing at all on a PC whose Windows font smoothing is off, in Chrome and so in exports: an export depends on a desktop setting | system setting `FontSmoothing=0` on this PC | 64 px text: 0 grey edge pixels, in exports and in Chrome's own screenshot; glyphs >= 300 px are fine. No Chrome flag of the 4 tried changes it | open |
| F-54 | P2 | A shader link that never returns has no deadline (the page is blocked inside the driver; polling would break the shader cache, F-03) | K `finishProgram` | A 51.6 s link finished normally; a longer one was still running at 280 s | open |
| F-55 | P0 | The opacity and transform of a layer's OWN root froze at the last paint, or were ignored while animated | K `prepare` (Chrome bakes them when it paints the element, and they alone do not paint) | `el.style.opacity = f/60` on a `k.html` root: 0 25 25 25...; a CSS fade there: 255 always (found by the purity probe) | **FIXED** V11-12: every re-snapshot forces a paint |
| F-56 | P0 | A re-exported segment could differ from the full export: planning rewound GSAP into another state | K `setClock` | ae_showcase 385-397: a hidden ghost word at opacity 1 when rendered alone after a plan; two `fromTo` on one property (found by the purity probe) | **FIXED** V11-12: rewinds go through 0 |
| F-57 | P1 | The artefact check calls a dark saturated ending "black in the file but not in the edit": the file is judged by luma, the redraw by its brightest channel | `artefact.py:36,326` | `examples/velocity` cannot be exported (frames 598-599), on main too; `rgb(0,0,40)` frames | open |
| F-58 | P2 | A keyed canvas is not bound to timeline.json / k.data: a key that omits a value it draws from exports the old picture | `project.closure`, by decision (ADR-109) | ae_showcase keys `['mid', c.i, f]` name no timeline value | open |
| F-59 | P0 art | `review` gives lint 100 to a lifeless edit: nothing measures energy, camera variety, grade range or whether the last drop peaks | `taste.py` | truth-bench 2026-12-02: 1.14 events/s, peak second 4.8, luma span 95, D3 calmer than D2, 14 of 24 shots one slow push -> lint 100 (`bench/edit_meter.py` fails 4 floors) | open -> V11-21 |
| F-60 | P0 | No lyric coverage check anywhere; the cold scorer scores only the words an edit declares (circular) | `review`, `bench/cold_edit/score.py` | truth-bench: 10 sung words never shown, 4 shown < 0.3 s (group exit on a cut), scored "median 0.61 f"; the same failure was codified 2026-11-24 and recurred | open -> V11-21 |
| F-61 | P1 | Type clipped by the frame edge or hidden by its own matte is not flagged | `taste.py` layout | "THEN NO ONE CA" (frames ~950-985), hero "BU RN" behind the hood (1625-1755): lint 100 | open -> V11-21 |
| F-62 | P1 | A `review` reply can exceed the MCP client's 1 MB SSE message limit and is dropped | `review` reply (sheet inline) | truth-bench 1080p60 edit: reply lost, read `.kinetix/review.json` from disk | open -> V11-21 |
| F-63 | P1 | Export bitrate is not the asked 12 Mbit/s and nothing says so | export encoder config | 60 s bench edit 3.8-4.4 Mbit/s; the heavy truth-bench edit 10.5 | open -> V11-16 |
| F-64 | P1 sound | No limiter or true-peak guard; a clipped source passes through | mix | truth-bench source window +4.3 dBTP | open -> V11-15 |
| F-65 | P1 | Shot detection misses anime flash cuts and dissolves | `ingest` shots | 28 of 47 known cuts (recall 0.60), rapid flashes 0 of 7 | open -> V12-01 |
| F-66 | P2 | `inspect_frames` labels cover the bottom-left corner, where type often sits | inspect sheet | "LET" hidden on a truth-bench sheet | open |
| F-67 | P2 | `ingest` size column reports the proxy's size, not the source's | ingest table | 1080p shots listed as 720p | open |
| F-68 | P2 | Stopping the shell that started `kinetix mcp --http` leaves its Python and Chrome children | mcp http server | truth-bench: killed by command line | open |
| F-69 | P1 DX | In an edit page `getBoundingClientRect` returns viewport coordinates, so layout-driven effects (a plate shade under type) land at the wrong height and nothing warns | runtime page / SKILL | proof edit: shade centred at 0.55 instead of 0.86 (a dark band across faces); the truth-bench edit had the same code. Fix: `offsetTop`/`offsetLeft`, or make the rect match the frame | open |
| F-70 | P1 | `faces` finds no faces in anime | `faces` (YuNet, trained on photos) | 0 of 46 frames on 3 anime close-ups; face-locked camera needed points measured by eye | open -> V12 footage intelligence |
| F-71 | P1 | The acoustic lyric judge (CTC likelihood vs silence) prefers "no words" or the shortest candidate on processed vocals | V11-02 design | proof edit: 6 of 10 lines picked "" or a shorter text; only same-length rewordings are decided reliably | open -> V11-02 (normalise per token, compare against free decoding) |
| F-72 | P0 sync | A hand-fit beat grid was half a beat out of phase; lint, meter and plan all judged cuts against the same grid | the edit's own grid (no engine beat truth) | proof edit v2: 310 ms median vs Beat This!; drop 2 0.5 s early; user: "random, off-beat" | FIXED in the proof edit (Beat This!); engine: V11-03 |
| F-73 | P1 | Nothing checks that a rolled or slid plate still covers the frame | review / SDK | proof edit whips showed black corners; fixed with a coverage guard in the edit | open -> V11-21 rule `frame-edge` |
| F-74 | P1 taste | No pixel-particle / disintegration block: effects "from the subject's own pixels" (ash, embers sampled from the matte's colours, moved by flow) have to be faked in a shader, and the fake read as a sticker | SDK blocks | proof edit v4: Roxy's fill "just turns orange" (user); v5 cut it, so a light-only version stands in | open -> V11-06 / v2.0 particles (GPU, matte+flow-driven, deterministic) |
| F-75 | P1 taste | No face-aligned warp or clean-plate inpaint: a memory inside a silhouette (a double exposure) can't be aligned to the head, so it reads as a collage | SDK / AI passes | proof edit v5: the mt_11 profile inside mt_13's hood, at 0.62x and 1.7x, both cut at full size | open -> V12 footage passes (landmarks on anime fail: `faces` returned 0) |
| F-76 | P1 judge | Watching every frame is hand-rolled ffmpeg tiles (look.sh); review has no strip viewer, no luma-per-second or frame-edge scan, so the final watch (§19) costs ~40 image reads | review / MCP | proof edit v5: 31 strips + 15 full frames per pass | open -> V11-21 (strip export + edge scan; the edge scan flagged type over black as an edge: exclude type) |
| F-77 | P2 meter | The luma-span floor (130) fights the "one light" rule when the darkest second is a black breath and the peak plate is already yellow-white: lifting it blew the face out | bench/edit_meter.py floors | proof edit v5: span 93, D3 at 124 mean; one reference only | open -> V11-21 recalibrate on the user's references (measure the brightest 10 % of frames, not the 1 s mean) |
| F-74 | P0 art | Constructions read as overlays: no tools to make an effect come from the subject (particles from its own pixels, clean-plate inpainting so a subject can vanish, light that the effect casts back on the subject), so the agent pasted a clip texture inside a matte | SDK / toolkit gap | proof edit v4: Roxy's face "just turns orange" (user 1.5/10); the matte itself was clean | open -> blocks card (pixel particles, inpaint, emissive light) |

**Held up (do not retest):** path traversal (`../`, `%2f`, `%5c`, drive), plain foreign-Origin POST
(403), MCP HTTP Origin/Host checks, ffmpeg SSRF (HLS, concat, DASH, SDP), 3 processes exporting one
edit, unicode/`#`/`%`/emoji media names in `k.video` and `k.audio`, 296-char paths, killed exports,
3,000-cut timelines (ready 0.5 s, worst long task 215 ms), GIF, VP9, full-range and 8-bit H.264
colour (error <= 8), 48 clips in one page (+1.0 GB VRAM), keyboard focus after clicking the picture.

## Version map
| Version | Theme | Exit gate |
|---|---|---|
| **v1.1 "True"** | Every green light true; instant start; one writer, one clock, a locked door; a Studio that plays; agent diet; anchors | KX-COLD-20 v1.1 targets, mutants >= 80 %, showcase45 plays at 60 fps, all P0 rows FIXED |
| **v1.2 "One Light"** | Linear-light engine, integrated type/3D/fire, blocks, arc/gaze/shot-match tools; footage intelligence + fast passes | v1.2 targets + a blind A/B the user prefers over SHOWCASE45 + KX-LONG <= 50 % |
| **v1.3 "The Room"** | Studio for people: media bin, inspector, ghost diffs, perform mode, lyric editing, delivery suite | a person completes the human-UX script with zero docs |
| **v2.0+ "The Instrument"** | The six-verb agent, relightable footage, generative 2.5D, HDR, an MP4 that is its own project, taste memory | each item its own spike + ADR |

**Every version pairs the four things:**
| | Speed | New power | Studio leap | Art leap |
|---|---|---|---|---|
| v1.1 | 13x less cold-start cost, incremental masters, patches without reload | purity/strict mode, master encodes, buses, declared signals | plays showcases at 60 fps, Export, transport, real sound | correct glows and thin type; impact frames survive the encoder |
| v1.2 | fused passes, GPU profiler lane, GPU worker | `integrate()`, emissive words, `why()`, look match, shot search | scopes, look wipe, arc lane, pixel picker | one light, one film, one peak |
| v1.3 | idle rendering: export is already done | ghost diffs, branches, perform mode, dream-cut, foley | a full editing room, generated from schemas | human gesture recorded as keyframes |
| v2.0 | WebGPU compute where a parity test proves it, whole-edit idle rendering | six verbs, text -> mask -> relight | live multi-author | pictures no AE template can make |

### Chunk order (dependency-ordered; one session each)
**Now (2026-12-02):** a proof edit under the upgraded docs (HANDOFF prompt) -> **V11-21** taste floors
-> V11-20 Run me -> V11-15 Sound truth. Why: ADR-117.
0. **Merge `v1.1/V11-hear`** (user's call; gate-green, touches no runtime file). Finish V11-01..03 after it.
1. **V11-11** Pixel truth + instant start. 2. **V11-12** Identity closure. 3. **V11-13** Locked door.
4. **V11-14** One writer. 5. **V11-15** Sound truth. 6. **V11-16** Two encoders. 7. **V11-17** Footage
truth. 8. **V11-18a/b** Studio that plays. 9. V11-01 -> V11-02 -> V11-03 leftovers, V11-04 anchors.
10. **V11-08** diet. 11. **V11-10** milestone. Parallel-safe pairs: 13 with 11; 15 with 12; 17 with 14.
**V11-05..07 (blocks) move to v1.2, after V12-10**: a look tuned on gamma-space 8-bit, un-premultiplied
pixels has to be tuned twice. V11-09 is absorbed by V11-15.

### V11-11 Pixel truth + instant start (CHUNK 1, P0) · M · DONE 2026-11-25 (merged into local `main`)
- **Result** (RTX 3060, Chrome 158, wall incl. Python; before -> after):
  - ae_showcase 2,700 frames: 79-80 s -> **66.5 s first ever (target 45: MISSED)**, **46.5-47.4 s from
    the second process on (target 35: MISSED)**. showcase45: 79 s -> 63.6 s / 33.2 s.
  - Why missed: 44 of 45 segments need ONE author uber-shader (a `mode` switch) that takes 20-28 s to
    link, so neither parallel compile nor reordering helps; compiled, the edit is shader-bound at 64 fps.
    The card's estimate was wrong. What is left belongs to V12-20.
  - wolf one-change, warm: 0.73 -> **0.80 s** (same work, 15 trials x 6; target < 1 s). Two dirty
    segments: 1.01-1.14 -> 1.08-1.17 s.
  - Artefact check: adds 0.3 s wall = **0.7 %** (ae_showcase), 1.0 % (showcase45); target < 3 %.
  - Gate: 357 green in 2.05 min. Mutants: 19 of 19.
- **Looks that relied on F-01** (no compatibility flag added): showcase45 and ae_showcase lose bright
  light streaks, dense embers and hot type blooms; blobs, slabs and filled entrance blurs are gone.
- **Why.** F-01, F-02, F-03, F-06, F-07, F-46: three of these ship wrong pictures with a score of 100,
  and the fourth makes every fresh export 2x slower than it is.
- **Do.**
  1. *Premultiply.* `UNPACK_PREMULTIPLY_ALPHA_WEBGL` true for DOM and canvas uploads (check
     `texElementSubImage2D`, the fallback image, 2D canvas, WebGL canvas with premultipliedAlpha
     true AND false, straight-alpha PNG in `<img>`). Never for video. Bump what must re-render.
     Look at showcase45's glows before/after on a COPY and report what changes; if a look relied
     on it, say so, do not add a compatibility flag without asking.
  2. *Context loss.* `webglcontextlost` -> `preventDefault`, fail the export naming the frame and
     "the GPU was reset"; retry once from the last finished segment in a fresh page.
  3. *Compile once.* A persistent Chrome profile under `.kinetix-cache/browser/<n>` (one per
     concurrent process: a profile is locked by its first user, so take the first free slot).
     After `plan()`, compile every distinct program with `KHR_parallel_shader_compile`, all
     started before any status is read. Report `compile` ms as its own phase.
  4. *Watchdog.* Compile time is progress: beat around it. Keep 30 s for real stalls.
  5. *Artefact check.* After the mux, decode the MP4 once, small (160x90 gray + audio peaks):
     black runs, frozen runs while commands changed, silent or single-channel audio, first/last
     frame. Declared ones (the plan says so) pass. `review` gains `black_frames`, `frozen_frames`,
     `dead_audio` (score 0 / heavy).
  6. *Canaries and mutants.* Export canary gains a translucent swatch, 4 blend modes, opacity 0.5,
     rotation, contain-fit: known pixels. `bench/mutants.py` with the F-46 list.
- **Read.** K 340-560, 940-1150, 1220-1330; `browser.py`, `session.py`, `export.py` `_plan`/`finish`/
  `canary`, `exported.py`, `taste.py` rule shape, `tests/test_export_timing.py`.
- **Repro snippets.** F-01: `page: <div id=t style="width:320px;height:180px;background:rgba(255,90,20,.25)">`,
  scene `s.clear(0,0,0); s.draw(k.html('#t'))`. F-02: in scene, at `s.frame===20 && !s.planning`, once:
  `document.getElementById('k-stage').getContext('webgl2').getExtension('WEBGL_lose_context').loseContext()`.
- **Known answer.** (64,23,5) +-2 on all four upload paths and in the fallback; white text's AA edge
  matches Chrome's own screenshot; F-02 raises; F-02's file reviewed -> 0; a declared 1 s black passes;
  mutants of blend, opacity, rotation, fit, upload are killed.
- **Bench.** ae_showcase (2,700 frames): 75 s -> **<= 45 s first ever, <= 35 s from the second fresh
  process on** (estimate; report what it is). wolf warm one-change stays < 1 s; artefact check < 3 %
  of export time.

### V11-12 Identity closure and purity (CHUNK 2, P0) · M · DONE 2026-11-26 (branch `v1.1/V11-12`, not merged)
- **Result** (RTX 3060, Chrome 158; main and branch measured back to back, the PC was slower than on 11-25):
  - Spike first: a load fetches 27-133 files; hashing them costs 20-50 ms warm (audio excluded: 1.2 s).
    23 of 45 segments of both showcases draw a keyed canvas, so those bind to code, not to timeline.json.
  - Every ledger repro green. Comment-only change: 0 segments (inside scripts with canvases too). One file
    changed: exactly the segments that see it. Code changed in a showcase: its 23 canvas segments.
  - wolf one-change, warm, one segment: main 0.84-0.87 -> **0.98-1.00 s** over 12
    trials each (target < 1 s: only just; +0.12 s probe, +0.03 s typefaces loaded before the scripts).
  - ae_showcase, second process, wall: main 49.1 / 45.7 -> **47.3 / 46.4 s** (limit 48.8). Plan 1.17 ->
    0.42 s. Probe 0.2-0.5 s = 0.5-1.0 %. Closure: ~35 ms a plan. showcase45 33.2 -> 31.0 s.
  - The probe found F-55 and F-56 (fixed) and uniforms kept between draws (fixed). 40-60 probe frames on
    wolf, captions, manga, montage, opener, monsters, demon-slayer, hype30, ae_showcase, showcase45: no
    flag, no option or uniform error in any of them. `velocity` fails, on main too: F-57.
  - A comment re-rendered 2 ae_showcase segments at first: the first load of a fresh browser let the edit
    measure type before its typeface came. Families an edit names now load first; 18 loads in 6 browsers
    plan alike, and a comment renders 0.
  - Gate: 446 green in **142-160 s**, final run 11-27 **152 s** (limit 150: MISSED by 2 s; main took 120-137 s
    the same hour). Mutants: **61 of 61** killed for the right reason (642 s, 11-27). Showcase look unchanged: 70 + 70
    rendered frames equal to main's.
- F-04, F-05, F-08, F-09, F-12, F-37, F-38, F-39, F-43. The server records (path -> sha256) of every
  same-origin byte a page load fetched; DOM/canvas layers bind to the closure of what they can see
  (img, CSS url, SVG use, @font-face, adopted sheets, open shadow roots, ancestor class+style), keyed
  canvases to the hash of the edit's scripts. Memo stamp computed once in `_plan`. Purity probe: 3
  random frames per export rendered in two orders, mismatch = error naming the scene. SDK schema check.
  Virtual `setTimeout/setInterval/Date`. `/lib`, `/fonts` mounts only where the edit has no such folder.
- **Known answer.** Each ledger repro as a test; a comment-only change still renders 0 segments.
- **Feature:** `Kinetix.strict` overlay in the Studio: "this scene is not a function of its frame".

### V11-13 Locked door · S-M · DONE 2026-11-27 (branch `v1.1/V11-13`, not merged; ADR-111)
- **Result.** 9 attacks red on main 536846e, green now (`tests/test_locked_door.py`, MCP in
  `tests/test_mcp.py`); 17 door mutants, 78 of 78 killed; gate 455 green in 157 s (OVER 150; main
  160 s); wolf one-change 0.84-0.87 s (main 0.87-0.90, same hour). Push-gate evidence: HANDOFF.md.
- F-13, F-14, F-15. Per-server 128-bit token (cookie SameSite=Strict + header on writes), Host
  allowlist, `close_connection` on every early reply, reject UNC/drive/ADS/dotfile/backslash before
  any filesystem call, media limited to files the edit declares or lies beside, sink allowlist + size
  cap, socket timeouts, thread cap. CSP on the Studio page; the edit iframe sandboxed on its own origin
  (second port) so an edit's code cannot call Studio routes.
- **Known answer.** Every attack in the ledger as a test, with a real Chrome page on another host name.
- **Push gate (the user's: `main` and the public README wait for this card).** F-13 is closed only when
  all of these hold; a green unit test alone is not enough:
  1. Every write AND read route refuses without the token, on every server we start (Studio, Home, export,
     MCP HTTP): tests enumerate the real route table, so a new route cannot be forgotten.
  2. Cross-origin no-cors POST (with keep-alive body smuggling), DNS rebinding, a foreign Host, and
     absolute/UNC/ADS/8.3/dotfile/symlink-out paths all fail, driven from real Chrome and from raw
     sockets with no browser protection (Local Network Access must not be what saves us).
  3. Mutants of the token, Host and path checks die. Studio, Home, export and MCP still work end to end.
  4. F-14 and F-15 FIXED too. F-13 rows say fixed-in so a reader of the pushed ledger has a safe version.
  5. Scan every commit in `origin/main..main` for secrets, private paths, copyrighted media and lyrics.
  Then, only on the user's OK: push `main`, update README.md's hero and numbers.

### V11-14 One writer · M · DONE 2026-12-02 (ADR-116)
- F-10, F-11, F-16, F-17, F-18, F-19, F-30, F-36, F-44, F-45, F-51 (cuts get stable ids; keys queue in order). `timeline.append(base_rev, ops, author)`
  under an inter-process file lock; unique temp + replace retry + fsync; log is truth, undo is a cursor,
  per-author undo; stale `base_rev` rebases when pointers do not overlap, else a conflict naming them.
  SSE `/__kinetix/studio/events` replaces the 300 ms poll. `kinetix cache` (`--prune 10GB`, LRU by use).
  Deadlines on ready/plan/snapshots; a hung tab is recycled. One detector per thread.
- **Known answer.** 4 processes x 100 patches: 400 of 400 present; kill -9 mid-write x 200: always
  readable, at most one op lost; prune keeps every segment of the current export.
- **Feature:** authorship on every change ("agent", "you") ready for ghost diffs (V13-09).
- **Landed (ADR-116):** F-10, F-11, F-17, F-18, F-19, F-30, F-36, F-44, F-51 FIXED with red-then-green
  tests; numbers in ADR-116. 14b rest: F-16, F-45 FIXED; mutants of lock / rebase / undo cursor /
  prune: 4 of 4 killed.

### V11-15 Sound truth (absorbs V11-09) · M
- F-20..24 + V11-09's list. Mix bus fixed at 48 kHz stereo float; sources down/up-mixed by rule; gain
  curves and placements rendered in numpy blocks (bounded RAM) and streamed to ffmpeg's stdin: no argv,
  no expression limits. True-peak limiter (-1 dBTP), LUFS in every reply. The player becomes WebAudio
  with the same curves, `AudioContext` as the master clock (minus `outputLatency`), sfx scheduled ahead.
- **Known answer.** Mono+stereo keeps the stereo image; 1,000 sfx and 5,000 stops export; a click+flash
  clip: preview offset <= 8 ms, export <= 1 sample; -1.0 dBTP on 0 dBFS input.
- **Feature:** buses (music / voice / sfx) with ducking as data, and meters in the Studio.

### V11-16 Two encoders · M (spike first)
- F-25. (a) IDR at every cut the plan knows (a >= 35 % command change) as well as each second. (b) Spike
  `bitrateMode:'quantizer'`, `contentHint`, MF vs D3D12 path (log which one Chrome used). (c)
  `export(quality="master")`: near-lossless content-addressed mezzanine -> NVENC p7/x264/VideoToolbox,
  H.264 + HEVC Main10. Report VMAF + worst-frame PSNR against the mezzanine.
- **Known answer.** The impact-frame window: worst frame >= 30 dB draft, >= 35 dB master; masters
  re-encode only dirty segments. **Bench:** master of showcase45 <= +15 s over draft.

### V11-17 Footage truth · S-M
- F-26..29. A total tag table (every ffprobe value maps or is refused with a name); PQ/HLG -> BT.709
  tone map in the proxy pass; alpha as a second proxy (like mattes) drawn automatically; `bwdif` on
  flagged interlace; SAR applied; ts offsets; tiny sizes; `k.image()` (mips, colour managed).
- **Known answer.** A 24-file generated matrix (tags x depths x ranges x alpha x SAR x rates) within 6 levels.

### V11-18 Studio that plays · 18a M, 18b M
- 18a: the Studio opens in Chrome/Edge (`--app`, its own profile), says so if it cannot; patches apply
  in the page (no reload); transport bar, Export button with progress, resizable panes, big viewer,
  fault banner that clears, readable labels (F-31..35).
- 18b: **render-cache playback**: segments play through a `VideoDecoder`; an idle worker renders dirty
  ones nearest the playhead; a green/yellow lane shows what is ready. Live render remains for scrubbing.
- **Known answer.** showcase45 plays >= 58 of 60 fps after caching; input -> new pixels < 100 ms on a
  draft; export right after caching <= 2 s.

### V11-19 Gemini hearing + living plan · S-M · DONE 2026-11-30 (branch `v1.1/gemini-hearing`, not merged; ADR-112, 113)
- **Done.**
  - `kinetix.gemini`: stdlib HTTP, model fallback with reasons, a cache by (sha, model,
    prompt version).
  - `lyrics.transcribe`: the stem goes to Gemini when keyed; `fuse` reconciles two clocks.
  - `doctor`: live model list.
  - `captions` notes name the hearer and what left the machine.
  - SECURITY.md; EDIT_PLAN.md in WORKFLOW, PLAYBOOK Card 0 and SKILL; a `review` note.
  - `bench/gemini_lyrics_bench.py`.
- **Numbers (BENCHMARKS "Gemini hearing"):**
  - Fused p90 22.0 -> 11.4 frames, max 53.6 -> 16.8, median 4.1 -> 3.5.
  - Text tied; +-1 frame not reached (best 25 %).
  - 7 new tests, 2 s.
- **Left:**
  - Rerun the bench when hydrogen/neon answer the key (503 / 0 quota all day).
  - A second answer-key song.
  - Gemini as V11-02's text proposal and slip guard.

---

### V11-21 Taste floors in review: the judge sees what the viewer sees · M · P0 for edits · NEXT after the proof edit
- **Why.** Truth-bench (2026-12-02, EDIT_PLAYBOOK §17): lint 100 on a dead edit, and a lyric
  failure that a prose rule had covered since 2026-11-24 recurred. Rules in docs do not hold;
  checks do (F-59, F-60, F-61, F-62). `bench/edit_meter.py` is the prototype.
- **Do.**
  1. Move the meter's energy profile into `src/kinetix/energy.py`; `review` runs it per section
     (timeline `sections`, else drops). Rules: `energy-floor` (timeline `genre`, default hype:
     >= 2.5 events/s, peak second >= 12, luma span >= 130), `peak-is-last`, `camera-monotony` (one
     move class on > 50 % of shots, classified from per-shot global zoom/pan), `grade-span`.
     Floors come from external references only (never our own past edits: ADR-117).
  2. `lyric-coverage`: confirmed words (`.kinetix/words.json` or timeline `words`) vs the DOM
     text actually visible: at each onset and onset + 18 frames, a word counts when a visible,
     in-frame element shows it. Report sung / readable / missing / short / clipped.
  3. `type-clipped` (a visible text box crosses the frame) and `type-occluded` (a drawn matte
     covers > 20 % of a hero word's box).
  4. The reply gains `energy` and `words: {sung, readable}`, stays < 4K, and never inlines more
     than ~300 KB of images (F-62); everything else on disk.
- **Read.** `taste.py`, `review` in `api.py`/`review.py` (grep), `exported.py`,
  `bench/edit_meter.py`, EDIT_PLAYBOOK §17, `tests/test_lint.py`.
- **Known answer.** The truth-bench export flags exactly: events 1.14, peak 4.8, span 95, D3 <
  D2, coverage 48 of 62 with the same 10 missing and 4 short, the clipped "CA", the occluded
  BURN. The external reference numbers (§17) pass. A synthetic word whose group exits 0.1 s after
  its onset is "short".
- **Bench.** Review of the 30 s truth-bench edit +<= 0.5 s.
- **Done.** Lint 100 is impossible on the truth-bench export; every review states energy and
  word coverage.
- **Related, pull forward if the proof edit still shows a monotone camera:** the transform-only
  camera part of V11-05 (punch, whip, decaying shake, ramp as `K` helpers) does not depend on
  V12-10's colour pipeline.

## v1.1, continued: the earlier cards (V11-00 done; V11-01..03 partly done on `v1.1/V11-hear`)

### V11-00 Export integrity (CHUNK 1, P0) · S-M · DONE 2026-11-24 (ADR-098)
- **Result.**
  - Cause 1 (timing): Chrome 158's SPS lost VUI timing_info; ffmpeg applies `-framerate` only
    to the ~50 probed packets, then 1 tick each (moves with `-probesize`). Fixed by setts
    timestamps + durations: the repro muxes to 21.1667 s, 1,270 frames, one stts run.
  - Cause 2 (colour, found by the failing test_motion): the hardware encoder now writes
    full-range BT.709 (black Y=0, white 255, red 55), no colour VUI; tagged limited, darks
    crushed. Fixed by tagging the range `decoderConfig.colorSpace` reports.
  - `mp4.check_grid` (MP4 index, 11.3 ms for 36,000 frames vs 0.47 s `-count_packets`) on
    every splice and reuse, review `broken_timing` = 0, inspect_frames on recorded exports;
    a forced bad pts is refused naming frame 17. Watchdog 30 s, stage named (tested).
  - Gate: 316 passed in 1.9 min (5 formerly failing + 8 new). Grain bar 0.5 -> 0.45: Chrome
    158 keeps 0.487 (the old 0.569 was the wrong range tag stretching levels by 255/219).
  - wolf / MONSTERS spliced from their cached segments: payloads identical packet for packet,
    only timestamps differ (old: +1 tick jitter on 3,599/3,600 and 2,847/2,848 packets).
  - Bench: mux + check 0.449 -> 0.391 s (wolf, -13 %), 0.431 -> 0.342 s (MONSTERS, -21 %);
    20-min edit is disk-bound (21-41 s spread), fastest runs 21.30 s vs 20.95 s with setts.
    Warm one-change re-export 0.627 s (wolf, budget < 1.4 s). Canary: 60 frames, 2.000 s,
    1.8 s cold.
- **Why.**
  - KX-COLD-20's master was 1,270 frames timestamped into 0.83 s: frames 0-50 at 1/60 s, then
    +1 µs each. Players show ~51 frames.
  - `export` verifies the packet count only (`export.py:376-378`: raw H.264 `-framerate 60/1
    -c copy`), and `review` scored the file 100.
  - **Trigger: Chrome auto-updated to 158.0.8127.37 at 06:46 on 2026-11-24.** BENCHMARKS
    measured Chrome 152. SHOWCASE45's last export (00:45 that day) is fine; every export since
    is mistimed.
  - **The gate is red** since then: 303 passed, 5 failed, all export-exactness tests
    (`test_edit` x2, `test_motion`, `test_preview`, `test_review`, e.g. `assert 52 == 60`
    decoded frames). This session changed no src/ or tests/.
  - Any user whose Chrome auto-updates gets silently broken exports.
- **Repro, offline, no GPU.**
  - `../kinetix-work/kx-cold-20/runs/2026-11-24/mux-bug/out_v2_engine.mp4` (the engine's own
    output).
  - Extract the stream: `ffmpeg -i out_v2_engine.mp4 -map 0:v -c:v copy -bsf:v
    h264_mp4toannexb -f h264 stream.h264`.
  - Mux it with the engine's command: `ffmpeg -f h264 -framerate 60/1 -i stream.h264 -c copy
    x.mp4`. It reproduces 0.834 s.
  - Candidate fix (verified): add `-bsf:v "setts=ts=N/(60*TB)"` (generally
    `N*den/(num*TB)`), which gives 21.15 s and 1,270 frames decoded.
- **Do.**
  1. Root-cause why the parser drops the frame grid after frame 50.
     - Diff the SPS/VUI/SEI (`trace_headers` at `-v info`) of a Chrome 158 segment against a
       pre-update segment still in `.kinetix-cache/segments/` (files dated before
       2026-11-24 06:46).
     - Have `kinetix doctor` report the browser version, and run a 2-second export canary
       (frames + duration) at MCP-server start, so the next browser update is caught there
       instead of by a user.
  2. Make the muxer write explicit timestamps, plus the last frame's duration.
  3. The export check verifies: packet count, duration = frames/fps ± 1 frame, and every pts
     step = one frame. On failure: a `KinetixError` naming the first bad frame.
  4. Never reuse an `out.mp4` without that check.
  5. `review` adds a `broken-timing` finding that scores 0.
  6. Add the same check to `inspect_frames` on exports.
  7. A progress watchdog: an export that renders no new frame for 30 s fails, naming the
     stage it stalled in. An ae_showcase export sat stalled for 200 minutes until the user
     typed "Try again".
  8. Key segments by encoder identity (browser version + encoder config). The 9,314 cached
     segments were all made by Chrome <= 157, and a warm re-export after the update would
     splice old and new encoder output into one stream.
- **Read.** `export.py` (`finish`/splice, ~lines 340-420), `proc.py`, `tests/test_edit.py`
  (export tests).
- **Known answer.**
  - The repro stream muxes to 21.15-21.17 s.
  - A synthetic raw stream with a forced bad pts is refused with the frame named.
  - Every existing export test still passes, and the wolf/MONSTERS outputs are byte-identical
    or differ only in timestamps (say which).
- **Bench.** Mux time stays under +5 %. The warm one-change re-export stays < 1.4 s.

### V11-01 Sync truth in review (chunk 2) · M
- **Why.** The lint re-tracks beats from the exported mix (`api.py:1288`) and self-skips under
  a 0.75 pulse (`taste.py:71`). SHOWCASE45 scored 100 with its rhythm never judged, while the
  user heard type 0.5 s early. Measure what the user measures before fixing anything else.
- **Entry.** Gate green on the version branch.
- **Do.**
  1. Move `review`, `_judge` and their helpers out of `api.py` into `review.py` / `taste.py`,
     with no behaviour change.
  2. `review` uses the edit's own `timeline.json` `beats` / `words` / type moments when present.
     It falls back to the tracker and says so.
  3. New rules:
     - `type-on-word`: the first visible frame of each type moment vs its word's onset,
       within ±1 frame. Use the existing measureType samples.
     - `cut-on-grid`: each cut vs the nearest grid beat, in ms.
  4. The reply gains `sync: {words: {median, p90, worst}, cuts: {...}}` in frames and ms.
  5. Reuse `bench/cold_edit/score.py`'s word alignment (an order-preserving DP over
     normalised words, already self-tested) rather than writing a second matcher.
- **Read.**
  - `src/kinetix/taste.py`, `review.py`, and `api.py` only around `review` / `_judge` /
    `_lint_*` (grep).
  - `tests/test_lint.py`, `tests/test_review.py`.
  - `../kinetix-work/kx-cold-20/README.md`.
- **Touch.** taste.py, review.py, api.py (move-out only), exported.py if type samples need it,
  tests, bench/cold_edit/.
- **Known answer.**
  - A synthetic edit with type at word onset +0/+2/+5 frames: the rule passes, then flags
    exactly.
  - A synthetic grid with cuts at +0/+10/+40 ms: exact ms reported.
  - SHOWCASE45 (local truth, skip if absent): words median <= 1 frame.
- **Bench.** Review of the 60 s edit after one change: <= +10 % (2.30 s today). Reply < 4K.
- **Done.** Every review states sync numbers, and no rhythm rule self-skips on an edit that
  carries beats.

### V11-02 Lyrics you can trust · M (spike first)
- **Why.**
  - `captions(song=true)` gave wrong words and late onsets.
  - SOTA on sung vocals is ~40 ms median (Jamendo), with nothing published at 1 frame.
    Accuracy comes from known text plus a snap layer.
  - Qwen3-ForcedAligner is speech-only (README) and collapses on held notes.
- **Do.**
  1. `captions(src, song=true, text="...")` takes known lyrics, from the user or one web
     search, as plain lines.
  2. Pipeline:
     - stem VAD gives line anchors;
     - CTC forced alignment on the vocal stem (wav2vec2-large-960h-lv60-self, Apache-2.0;
       own the Viterbi, because torchaudio's `forced_align` is deprecated);
     - snap each word to the nearest vocal-stem onset within ±80 ms (spectral flux for
       consonants, pitch change for held vowels).
  3. Per word, write `onset`, `vowel` (the perceived hit: type lands here), `conf`, and a
     `check` list of low-confidence words in the reply.
  4. Words through `musicSegs` (spliced songs). The WORDS page gets "paste lyrics -> align".
  5. Write phrase lines ready for the screen (`words_on_screen`: in = first onset, out >= last
     onset + 0.3 s and never before the next line's in unless stacked) so edits bind type to
     them instead of typing words (truth-bench F-60).
- **Read.** `lyrics.py`, `words.py`, `api.py` `captions`, `tests/test_lyrics.py`, and
  `../kinetix-work/showcase45/tools/ctc_align.py`, the known-good prototype.
- **Touch.** lyrics.py (or a new align.py <= 300 lines), words.py, api.py (captions moves out
  first), studio_panels.js (paste box), tests, ADR for the wav2vec2 weights pin.
- **Known answer.**
  - Speech fixtures with known word times.
  - A synthetic held vowel with a known pitch onset.
  - Local truth (SHOWCASE45 corrected words): median <= 1 frame and p90 <= 3 frames, measured
    at the vowel.
- **Bench.** <= +12 s on the 81 s song cold; cached <= 0.1 s.

### V11-03 Beats you can trust · M (spike first)
- **2026-12-14 core landed (ADR-124):** Beat This! beats/downbeats in `ears.listen` (review,
  analysis, draft), sub-band drops, even-pulse music gate. Left: bars, sections, per-section fits.
- **2026-12-02 update (proof edit, ADR-118): do this BEFORE the next showcase.** A hand-fit
  comb grid was half a beat out (310 ms median vs Beat This!; librosa agrees with Beat This!
  within 35 ms) and every check passed it. Beat This! (installed, final0) becomes the beat and
  downbeat source; drops = downbeat + sub-band entry; `ingest`/`analyze` expose beats, downbeats,
  8ths and a hit map by strength; `review` judges cuts against Beat This! run on the EXPORT
  (prototype: `bench/edit_meter.py --sync --cuts`). BeatScope (MIT, local) evaluated: its
  tracker is librosa-class (beat F 0.70); useful later for bars/sections UI with Beat This! beats.
- **Why.**
  - The tracker sits a median 27 ms off attacks, while the hand fit is within 1 ms.
  - Snapping weak beats grabs hi-hats.
  - There are no bars, sections or reliable drops. Beat This! is measured (ADR-091) but not
    adopted.
- **Do.** Write `beats`, `bars`, `drops` and `sections`, each with its confidence and method,
  into analysis and drafts' `timeline.json`. Pipeline:
  1. Beat This! seed: tempo and downbeats (MIT; no madmom DBN, its model files are NC).
  2. Onset envelope at 1 ms hop, on a drum stem where the spike shows it helps (SCNet /
     BS-RoFormer drums vs HPSS vs low-band flux).
  3. Parabolic peaks.
  4. A Huber fit of tempo + phase per section. Strong attacks anchor; weak beats are
     interpolated.
  5. Drops = a boundary + a low-band energy jump + an onset-density jump. Sections: spike
     SongFormer vs novelty, and check the licence first.
- **Read.** `ears.py`, the analysis part of `api.py`, `bench/tempo_spike2.py`,
  `bench/beat_this_spike.py`, `../kinetix-work/showcase45/tools/grid2.py`.
- **Touch.** ears.py (split out `beats.py`), director.py (consumes it), api.py (analysis moves
  out first), tests; ADRs for the new deps.
- **Known answer.**
  - Synthetic click tracks: tempo drift, swing, and hi-hats between beats.
  - The 168 BPM DnB, 93 phonk and 99 tracks keep the right tempo.
  - Local truth: grid vs SHOWCASE45 attacks, median <= 5 ms.
- **Bench.** <= 3 s per 81 s song with the model warm.

### V11-04 Anchors: musical time is the address space · M
- **Why.** Every bespoke edit copies seconds from lyrics and beats into code (make_plan.py in
  four edits). A corrected word or beat means re-timing by hand. The research agrees: address
  analysis by handle, never by copied timestamp.
- **Do.**
  1. Any time field in `timeline.json` may be an anchor, with an optional `+frames` /
     `+s` offset:
     - `{"beat": 33}`, `{"bar": 9, "beat": 2}`
     - `{"word": "L3.4"}` (line 3, word 4) or `{"word": 17}`
     - `{"drop": 1}`, `{"section": "chorus1"}`, `{"shot": "aot5#3"}`
  2. One pure resolver, `anchors.py`, shared by draft, patch, review and the Studio. It writes
     `.kinetix/resolved.json`, which the engine reads.
  3. A patch to words or beats re-times everything bound to them.
  4. Remove the four hard-coded 60 fps constants (director.py:38, timeline.py:189,
     words.py:93/99, draft.html:51).
- **Read.** `timeline.py`, `director.py` (`timeline_json`), `runtime/draft.html`, and the
  V11-02/03 output formats.
- **Known answer.**
  - Every anchor kind and offset resolves to the exact frame.
  - A missing anchor raises a `KinetixError` with a fix.
  - Patching a word onset moves its type by exactly that much, and nothing else changes
    (segment keys).

### V11-05 Blocks I: camera, light, buffers · L -> split 05a / 05b (spike first) · MOVED to v1.2, after V12-10
- **Why.**
  - MONSTERS → hype30 → ae_showcase each re-typed the same mechanisms (forensics,
    BENCHMARKS): camera drift and punch, grades and looks, finish passes, subject over type,
    ink frames, three whip implementations.
  - SHOWCASE45 copied ae_showcase's 100K-char engine and patched it with ~105K chars of
    string-replace scripts.
  - Speed: the heaviest showcase renders far below MONSTERS' 142 fps. Its costs are a
    290-line per-shot effect shader, a camera pass sampled across a 180° shutter, single-pass
    glow loops (no multi-pass bloom exists anywhere) and three.js layers. Blocks give each
    cost its own number.
  - Glow uses a dual-filter / mip-chain bloom, ~15x cheaper than a full-resolution blur (ARM
    measured 41.9 -> 2.8 ms). Under 1 ms on a 3060 is estimated, so measure it.
- **Do.**
  - `runtime/blocks/*.js` (ES modules, no build). Each block is
    `{id, params: JSON Schema with ranges + defaults, cost_ms_1080p, draw(s, p, ctx)}`, pure in
    the frame, seeded RNG only.
  - `K.block(id, params)` in the SDK. Post passes are fused per layer, as pmndrs EffectPass
    does.
  - A generated `blocks.json` gives one line per block for agents and the Studio.
  - 05a: `camera` (2.5D project, push/punch/shake/spin, Motion Tile mirror edges, auto
    velocity blur) and `grade` (lift/gain/tint/halation/grain).
  - 05b: `glow` (mip-chain, threshold fused into the first downsample, RGBA16F) and `echo`
    (frame-history buffer).
- **Read.**
  - `runtime/kinetix.js`, only `post`/`draw`/fbo code (grep).
  - SKILL.md section 2.
  - The forensics mechanism list (BENCHMARKS KX-COLD-20 section).
  - The camera/glow parts of `../kinetix-work/ae_showcase/edit.html` (grep by name).
- **Known answer.**
  - Frame hashes are equal across render orders.
  - Glow vs a reference Gaussian: PSNR >= 35 dB.
  - `project()` vs analytic positions.
- **Bench.**
  - Glow <= 1.5 ms/frame at 1080p (`bench_post.py`).
  - A draft's export fps does not drop.
  - The warm one-change re-export stays < 1 s.

### V11-06 Blocks II: transitions, type, overlays · L -> split 06a / 06b · MOVED to v1.2
- **Do.**
  - 06a, transitions as blocks: whip, katana slice, shockwave, ink, zoom-through, glitch
    slice, RGB split, flash cut, spin match, stutter. The cut lands at p = 0.5.
  - 06b, type: `slam`, `stack` (fast lyric runs build up), `ring3d` / `slab3d` (three.js),
    `fire` text. Each takes `behind: "matte"` and `anchor: {track}`.
  - 06b, overlays: matte `fire`, `ink`, `impact` frame.
- **Known answer.**
  - The transition at p = 0.5 equals the cut frame.
  - Type's first visible frame equals its anchor, exactly.
  - Hashes are seek-safe.

### V11-07 The showcase engine: an edit is data + blocks · L -> split · MOVED to v1.2
- **Do.**
  - `runtime/draft.html` becomes `engine.html`. It renders the full schema (cuts +
    transitions + camera + fx stacks + layers + sections + sfx) from blocks and anchors.
  - `draft(engine="showcase")` emits that schema from the signals: per cut, the transition is
    chosen by motion and beat strength, and no source second repeats within N s.
  - `new_edit(plan=...)` compiles a compact plan (sections, a shot per lyric line, moments)
    into `timeline.json`.
  - Escape hatch: edit-local `blocks/*.js`, so free-form code stays first class but scoped.
    A block reused by two edits is promoted.
  - Rewrite SKILL.md around blocks: a <= 4K card plus reference sections.
- **Done.**
  - ae_showcase's chorus re-expressed in <= 150 lines of data, frame-compared by eye.
  - KX-COLD-20 by a fresh agent with zero hand-written GLSL.

### V11-08 Agent diet · M · split: 08a DONE 2026-11-30 (ADR-114), 08b DONE 2026-12-01 except item 8 (branch `v1.1/V11-08b`, not merged; ADR-115)
- **08a landed (numbers):** pre-read docs 49,678 -> under 30K chars, tested (`tests/test_doc_budget.py`,
  `bench/preread.py`; ENGINE.md holds the engine rules, SKILL §2 a signature card, §6 the old §2
  verbatim); `.mcp.json` (HTTP + `kinetix.mcp_auth` headersHelper, 0.19 s) and
  `mcp_call.py --batch/--describe/--json`: 10 calls 15.2 s -> 1.27 s, 1.45 s -> ~0.005 s per warm
  call; ingest reply 6,090 -> 1,769 chars on 10 real clips, < 4K for 300 (rows + `details`).
  Items 1, 2, 4, 10, the `--describe` and 4K-cut friction of 9 are done.
- **08b landed (numbers, each with a known-answer test red on the old code):** item 3 errors
  with a fix 1 of 4 kinds -> 4 of 4 (`{message, fix}`, locked file named); 5 audio-only
  analyze (120 BPM click: beats on the 30-frame pulse, = the video's in seconds) and captions
  of a bare voice file; 6 sheets 1940 -> 996 px wide (~3.8K -> ~2.3K tokens for 48 frames);
  7 tools/list pinned byte for byte; 9 depth far/mid/near/center (known plate 0.2/0.5/0.8
  read back within 0.02); 11 four tools' PNGs inline (0 Read turns after a look); 12 review's
  state block in README.md; 13 `batch` (= calls one by one) + review `type` JSON; 14 SKILL
  neutral pairings and a test holding the SDK card to the runtime (mutant killed).
  **Open:** item 8 (`run_script`) needs KX-COLD-20 (ask the user, ~150K tokens); per-word
  type boxes and eye overlap need runtime measurement.
- **Do.**
  1. A project `.mcp.json`, so Claude Code connects natively: no 1.1 s client spawn, and
     schemas in context. Keep the HTTP server for dogfooding.
  2. `bench/mcp_call.py --batch calls.json` and `--json` (full output).
  3. Every MCP error carries `{message, fix}`: a locked file names the file
     (`cache.py:114`), and unguarded `json.loads` in studio.py is fixed.
  4. The ingest reply drops under 4K (rows; details in a file).
  5. `captions` takes audio with `song=false`, and `analyze` takes audio-only files.
  6. Images sized for tokens: sheets <= 1,000 px wide by default, since a 1080p image costs
     ~2.7K tokens and a 448x252 one ~144.
  7. A deterministic tools/list order (cache-friendly).
  8. Spike `run_script`: an agent's Python against `kinetix.api` inside the warm server (the
     code-execution-with-MCP pattern). Adopt it only if KX-COLD-20's plan stage drops >= 2x.
  9. KX-COLD-20 friction, each item one fix:
     - `mcp_call.py --list` shows 100 chars and no arguments, so the agent wrote
       tool_docs.py. Add `--describe <tool>`.
     - Replies are cut at 4K, so the ingest reply lost 2 clips.
     - inspect_frames' 48-frame cap is undocumented: 3 errors.
     - `captions` refuses a vocal stem ("has no video stream").
     - `depth` returns no near/far values, so the agent guessed focus 0.18 -> 0.82.
     - Git Bash `/c/...` paths break Python libraries: normalise every path argument.
  11. Pictures inline: `render_frames`, `inspect_frames`, `review` return MCP image content (29 of
      SHOWCASE45's turns were a call followed by a Read: ~16M input tokens, est. 10 %).
  12. Stage checkpoints: an edit's README.md holds its state; the agent restarts under 200K context.
  13. A `batch` tool (N calls, one turn) and `type_boxes` JSON (every word's box, occlusion, contrast,
      eye overlap per frame) instead of sheet-gazing.
  14. SKILL.md: neutral examples (F-47), 13 one-line SDK signatures generated from the schema.
  10. Split the docs for editing agents. An editing job should need <= 10K chars (WORKFLOW +
      the playbook Card + an SDK card). AGENTS.md's engine-dev rules move behind a link.
- **Known answer.**
  - Error-mapping tests.
  - A 9-clip ingest reply < 4K.
  - Batch results equal sequential results.

### V11-09 Audio master + correctness fixes · ABSORBED by V11-15
- True-peak limiter in the export mix (oversampled; linear gain + `alimiter` at 192 kHz),
  target -1 dBTP.
- `_glitch` np.roll wrap fix with an SFX_VERSION bump.
- `ears._KEPT` keyed by model name, not only device (`ears.py:314`): a second model size
  silently reuses the first.
- Dead code: `captions._s`, `director.WHIP_HALF_FRAMES`, the unrendered `/cuts/i/match`.
- Doc drift found by the audit (ARCHITECTURE "SSE", "patches.jsonl", kx_* counts).
- **Known answer.**
  - A sine at 0 dBFS through the mix lands <= -1.0 dBTP.
  - The glitch has no wrap discontinuity.
  - Loading two whisper sizes gives two models.

### V11-10 Milestone v1.1 · S
- Re-run KX-COLD-20 with a fresh agent, compare, and add the BENCHMARKS.md section.
- Write the ADR, merge into `main` (with the user's OK), and tag `v1.1.0`.

---

## v1.2 "One Light": the look engine (do these first; blocks V11-05..07 follow V12-11)

### V12-30 Space: 3D layers, one camera, three.js in it · M · DONE 2026-12-13 (branch `v1.2/V12-30-space`, ADR-119)
- **Why.** The user moved 3D ahead of everything: AMV 3D (cube turns, card rings, fly-through
  type, footage on meshes) had to be typed by hand, and a hand three.js scene cannot line up
  with footage layers.
- **Landed (numbers).** Draws take `z rx ry cull shade`; `s.camera/view/project`; `camera:
  false`; `k.wait`; `k.canvas(el, {paint})`; `runtime/space.js` (`k.cube/flip/ring/orbit`,
  `k.world(THREE)`: same camera, `w.video/text/model/pose`, key from the scene graph). three
  r170 addons pinned under /lib/three/addons with an import map. World layer within 1 px of the
  native pose; world with footage + PBR type 4.4 ms/frame (2D 4.5); three's video upload 11.8 ->
  1.7 ms/frame (RGBA8 + sRGB pass). `tests/test_space.py` 7 known answers, 3 mutants killed;
  `examples/space` review 100.
- **Light (ADR-120).** `s.bloom`, `w.particles` (sparks/embers/dust/bokeh), `kx_rays`,
  `kx_anamorph`; `tests/test_light.py` 5 known answers, 2 mutants killed; `examples/oath`
  (the user's floor: EDIT_PLAYBOOK §20) review 94 = one lint false positive (HANDOFF).
- **Named vocabulary (ADR-122, 2026-12-14).** `runtime/fx.js`: `k.move` (14), `k.transition`
  (19, incl. the `depth` blade), `k.cuts`; `w.dust`; held world frames decode once (depth shot
  117 -> 224 fps, FORGE 157 -> 177). `tests/test_fx.py` 30 known answers, 8 mutants killed.
  Proof edit `../kinetix-work/ash` (Beat This!: 10/13 cuts within 1 f, median 10 ms).
- **The floor (ADR-123).** Card 10; review `flat_edit` / `no_signature`; draft camera per shot;
  `examples/ash` + its judge log.
- **Next in this line.** Lint grid -> Beat This! (V11-03: it flags half-beat cuts); flow
  datamosh; a roto-held transition (the subject stays, the world swaps); clean plates for
  parallax; three past r170 (ADR); world segments off the code key.

- **V12-10 Linear compositor (M, spike).** RGBA16F targets, sRGB decode on sample, premultiplied linear
  blends, exact encode + TPDF/blue-noise dither at the end, grain after it. Look-versioned: an edit says
  `light: 2`; old edits keep light 1 pixel for pixel. Known answer: (188,188,0); ramp steps <= 2 px;
  parity test with light 1. Bench: <= 1 ms per frame at 1080p (an estimate: the showcases are already shader-bound, so measure first and pair with V12-20).
- **V12-11 Layers that compose (M).** `s.group(opts, fn)` (off-screen, any blend, mask, adjustment),
  12 blend modes, mips + anisotropy for video/DOM/images, `k.image`, 3D LUTs (tetrahedral). CSS
  `mix-blend-mode`/`backdrop-filter` on layers map to groups or are refused by name.
- **V12-12 Motion blur that is real (M).** Hero: N-subframe accumulation (we own time: any GSAP/CSS/three
  motion blurs correctly, for free). Draft: tile-max velocity blur. Budget per shot, not per edit.
- **V12-13 `integrate(layer, plate)` (M, the art card).** Samples the plate's light around a layer
  (irradiance mips), black level, defocus and noise, then light-wraps, spills, shadows and grains the
  layer. Returns a *belonging* report (R/B delta, noise ratio, black delta). Target: type noise ratio
  within 1.5x of the plate (4-7x today).
- **V12-14 Emissive words (M).** Type, fire and 3D are lights: with depth (and normals from it) BURN
  relights the face. A signature look no template has.
- **V12-15 Conform to one film (M).** A per-shot transform to the section's look in OKLab, gamut-safe,
  with crush/clip meters; shot-match across cuts (median Lab jump 41 today -> report and target).
- **V12-16 Arc (S-M).** Draw an energy curve (or take the song's); the engine measures motion, luma,
  saturation and LUFS per section against it; `review` fails an edit whose last drop is not its peak.
- **V12-17 Gaze cut (M, spike).** Saliency + flow at out/in frames rank candidate in-points for a cut;
  one key cycles the best 5; `review` reports eye-trace jumps.
- **V12-18 Plate doctor + originality ledger (S-M).** Bitrate, blockiness, burned-in text/bars/logos,
  real resolution -> caps on zoom/grade, crop of credit strips (F-49), better-source hint, optional
  ArtCNN upscale (MIT, GLSL). Fingerprints of type, composition and shots across past edits warn on
  self-repetition.
- **V12-19 `why(frame, x, y)` (M).** Pixel provenance from recorded commands; click-to-select in the
  Studio; agents ask for a pixel instead of reading the engine.
- **V12-20 GPU frame profiler + pass fusion (M).** Spike first: one Chrome-trace `trace.json` (Python
  passes, ffmpeg, decode, record/prepare/draw/capture per segment) to show stalls the `ms_per_frame`
  averages hide; measure R11F_G11F_B10F and half-resolution intermediates (ADR-113). Timer queries per pass, a cost lane under the timeline
  (ms per segment, worst pass named), automatic fusion of per-pixel posts, per-shot shader variants
  instead of one 290-line branchy shader. Warm ae_showcase: 54 fps, 3D engine at 100 %. Target >= 100 fps.

## v1.2: Footage intelligence + fast passes (compact cards; expand when started)
- **V12-01 Anime-grade shot cuts + virtual shots (S-M; low effort, parallel-safe: pull it
  into v1.1 when a session is free).**
  - TransNetV2 (MIT, `transnetv2-pytorch`) replaces the histogram detector (ClipShots F1 77.9
    vs histogram 19.8).
  - Our rule layer labels instead of dropping:
    - flash = a luma spike back within 3 frames;
    - insert = two cuts under 3 frames apart;
    - Twixtor blend = f(t) ≈ α·f(t−k) + (1−α)·f(t+k) with a low residual.
  - Spike OmniShotCut (MIT, NeurIPS 2026, trained partly on anime, labels dissolve/wipe) as a
    second pass.
  - Shots are ranges in `shots.jsonl`. Files only on request, into the edit folder.
  - Truth: ds120 (~6 cuts) and SHOWCASE45's 66 hand-verified shots.
  - Target: hard-cut recall >= 0.95, precision >= 0.9.
- **V12-02 Shot index and search (M).**
  - A SigLIP 2 index (Apache-2) built at ingest from 1-3 keyframes per shot, plus
    motion/face/palette.
  - Search by text ("titan burning") or lyric line -> top-k shots.
  - Hard queries (metaphor, Japanese): Qwen3-VL-Embedding-2B + its reranker on the top 30.
  - VLM names only for the shots picked. Captioning every shot costs ~100x more.
  - Target: a fitting shot in the top 5 for >= 80 % of lines (judged); < 60 ms per shot to
    index.
- **V12-03 GPU worker, residency, pipeline (M).**
  - One GPU-owner process with a queue grouped by model. Interactive jobs preempt at chunk
    edges.
  - Small nets stay resident: SAM2.1-S, VDA-S, RIFE, TransNetV2 and SigLIP-B are under 2 GB of
    weights together. Activations are the real budget: serialize heavy jobs.
  - Big models (Qwen ~4.5 GB, whisper ~1.6 GB) swap from pinned RAM (~0.3 s vs seconds from
    disk).
  - NVDEC -> GPU tensors (torchcodec CUDA) -> inference -> pinned copy -> CPU post. Overlap
    OFA, NVDEC and NVENC.
  - Target: GPU busy >= 70 % in pass stages; the second roto call pays no load.
- **V12-04 Slow motion by synthesis (M, spike).**
  - RIFE 4.25/4.26 (MIT; 4.25 improved anime) with ONNX -> TensorRT synthesizes the
    in-betweens. It replaces DIS warps for slow motion (est. 120-150 fps at 720p on a 3060).
    Skip held frames (anime on 2s/3s) first.
  - NVIDIA OFA (OpenCV CUDA `NvidiaOpticalFlow_2_0`) for motion energy and cut checks only:
    block matching fails on flat fills.
  - DIS stays as the CPU fallback.
  - Target: anime slow motion with no judder or doubling, judged by eye, at >= 60 fps 720p.
  - Never ship vs-mlrt (GPL-3).
- **V12-05 Roto + depth acceleration (M, spike).**
  - SAM2.1-small or EfficientTAM-S (A/B on our clips) with bf16 + `vos_optimized`, kept
    resident (est. 2-3x).
  - Anime alpha default: a binary mask + 1-2 px feather, or ToonOut (MIT BiRefNet, anime pixel
    accuracy 95.3 -> 99.5 %). MatAnyone2 (non-commercial, human-centric) becomes opt-in.
  - Depth: TensorRT on VDA-S's DINOv2-S encoder (est. 1.5-2x).
  - SAM 3 text prompts on one keyframe only (gated weights, ~3.5 GB, licence restrictions).
  - Target: roto >= 20 fps, depth >= 35 fps at 720p warm.
- **V12-06 Tracking as data (M).** Per-shot point/box tracks, cached (CoTracker-class or LK +
  mask centroid).
  - `anchor: {track}`; review checks drift <= 2 px on every frame.
  - Pins track in edit space for engines with camera moves.
- **V12-07 Who speaks + language (M).** Diarization with licence-clean weights; EN/JA
  automatically; romaji/translated captions.
- **V12-08 Milestone.** KX-COLD-20 plus KX-LONG (20-min footage: ingest, shots, search,
  passes).

## v1.3: Studio for people (compact cards)
Every feature gets a visible button, a GUIDES entry, a plain read-back and a refusal that
names what is missing.
- **V13-01 Studio module split (M).** `studio.html` (1,365 lines) becomes ES modules
  <= 400 lines each. Panels call a real API instead of fake key events. No behaviour change.
- **V13-02 Media bin (M).**
  - Drag-drop import into the edit's `clips/`: hardlink on the same volume, else copy. The
    source is never touched.
  - Thumbnails, durations, shot rows, search (V12-02), "Split & name".
- **V13-03 Lanes 2 (M).**
  - Track headers with lock/mute/eye.
  - Lanes: type/3D, an audio waveform with beats/bars/sections/drops, sfx, pins.
  - Zoom, snap, split and trim as buttons; a colour per clip type.
- **V13-04 Block browser + inspector (M).**
  - Thumbnail grids (from `variants`) for effects, transitions and type, generated from
    `blocks.json`.
  - Drop onto a cut or clip.
  - A selection-driven inspector with forms generated from each block's JSON Schema, plus
    keyframe toggles.
- **V13-05 Export suite (M).** One Export button at top right. Outputs:
  - MP4 (H.264 / HEVC)
  - matte (alpha MOV / PNG sequence)
  - mix and stems (WAV)
  - SRT / ASS
  - stills
  - **OTIO** (Resolve imports it, so a person can finish in Resolve)

  Each goes to a chosen folder.
- **V13-06 Live co-editing (M).**
  - An agent activity feed: each patch as a diff with a badge and one-click undo.
  - An "ask the agent" box that writes a pin; presence.
- **V13-07 Guides 2 (S).** A first-run tour, empty-state help, and a "how do I...?" search
  over GUIDES.
- **V13-09 Ghost diffs and branches (M).** An agent's patch appears as translucent ghost clips over the
  timeline and as a wipe in the viewer: Enter accepts, X rejects, per op. Branch, compare, merge an edit
  like code (the log already holds it).
- **V13-10 Perform mode (M).** Play the song and *perform*: tap keys to drop hits and cuts, push the mouse
  / gamepad / MIDI for camera, shake, grade; it records eased keyframes snapped to the grid. Human feel
  no prompt can type.
- **V13-11 Edit by words (M).** The lyric/transcript is a timeline: drag a line, its shots, type and cuts
  move (anchors); delete a sentence, the edit ripples; type over a word to restyle it.
- **V13-12 Dream-cut (M).** While you sleep: the 3 weakest seconds (arc, gaze, belonging, your past pins)
  get 40 variants at 360p on the idle GPU; the morning shows the best 3 as A/B/C.
- **V13-13 Foley from picture (M, spike).** Motion peaks + shot labels place material-matched recorded
  sound, room reverb and pre-laps on the sfx bus, as editable data.
- **V13-14 Subtract (S).** "Make it quieter": proposes words, hits and effects to remove, as ghost diffs.
- **V13-15 Time-travel critic (S-M).** A fresh low-context agent sees only clips + JSON and returns the
  three weakest seconds with patch ops; the author never carries 500K tokens.
- **V13-08 Milestone.** The human-UX script (import -> split -> draft -> pin -> agent fixes ->
  export matte + SRT + MP4), run by a person with no docs.

## v2.0+ "The Instrument": frontier (each starts with a spike + ADR)
- **Six verbs.** `look`, `change`, `ask`, `make`, `judge`, `deliver` over one document with revisions and
  handles (MCP 2026-07-28: stateless, tasks extension, deterministic lists, images inline). Target: a
  KX-COLD-20 edit in <= 1.5M input tokens.
- **The MP4 is the project.** The master embeds its edit (log, code, hashes; media by reference): open
  an MP4 in the Studio and keep editing; a receipt proves every byte that made it.
- **Relightable footage.** Depth + normals + mattes (Depth Anything 3 Apache sizes, ViPE/DA3 cameras):
  move a light through an anime shot; rain and fire that light it; real parallax with an inpainted plate.
- **Text -> mask -> effect.** SAM 3.1 on a keyframe, propagated: "the sword" is an address.
- **HDR and 10-bit master** from the linear float canvas (HEVC Main10 on this 3060; AV1 on 40-series+).
- **Live room.** Several people and agents in one log, presence, voice notes as pins.
- **WebGPU effects path.**
  - Compute particles, fluids and flow-warps, with `importExternalTexture` zero-copy.
  - Must pass a parity test with WebGL2.
  - Not for bloom: measured per-pass costs show no fixed win.
- **Packs + registry.**
  - Block, look, sfx and type packs (manifest, previews, licence, version) and
    `kinetix add <pack>`.
  - A bridge so HyperFrames registry blocks (Apache-2.0, ~450) run as Kinetix blocks.
- **Co-editing at scale.** A CRDT (Yjs / Automerge) over `timeline.json` with the patch log
  as substrate, for many people + agents.
- **Taste model.** A critic learned from the user's pins and corrections, which pre-flags
  "the user would say this" in review.
- **Director agent.** A story brief becomes a plan with variants in one call, followed by a
  critic/editor loop.
- **Delivery.**
  - 4K60, 10-bit, HEVC, HDR, ProRes.
  - AV1 encode on hardware that has it (Ada+).
  - Long-form: 60-min projects, background renders.
- **Audio 2.** A stems-aware mix and ducking, sound-design blocks paired with visual blocks,
  and mastering presets.

## Not doing (and why)
- **React, Electron or any UI framework:** bloat; the Studio is plain modules.
- **Cloud rendering:** local is faster for this loop.
- **Preset templates:** blocks are parameterised functions, not templates.
- **A second render path for preview:** parity is tested (ADR-041).
- **VLM-naming every shot by default:** embeddings first; names only for picked shots.
- **Copyrighted media or lyrics in the repo:** truth fixtures stay in `../kinetix-work/`.

## Shipped (details: DECISIONS.md, `docs/archive/2026-11-24_pre-roadmap/PLAN.md`)
- **v1.0 (2026-11-22).**
  - Engine, cache, proxies, GPU export (dirty 1 s segments), the three doors, AI passes
    (roto, depth, flow, faces, whisper), the director, the lint, review/patch/undo/variants.
  - Studio B1-B5, click roto, sfx, fetch, reframe, style, takes, Home, the MIT launch.
- **V11-00 (2026-11-24).** Export integrity under Chrome 158: explicit timestamps, an
  index-checked frame grid, encoder-keyed segments, measured colour range, a canary (098).
- **E1-E1.6 (2026-11-23).**
  - Studio errors visible (087), tempo by grid fit (086), pins that follow the object (088).
  - Studio pages, panels, pin modes and the live pin watcher (089/090). Beat This! measured
    (091).
  - Lyrics of loud songs (092). WORKFLOW.md.
