# ARCHITECTURE

> **Read this with the ledger open (PLAN.md "Confirmed flaws").** The 2026-11-25 audit proved that
> some statements below describe the intent, not yet the behaviour. They are marked *(intent)*.

## The whole system on one screen
```
 clips/ ──► INGEST / ANALYZE (once, cached by content)       ┌── doors: CLI (--json) · MCP (stdio, HTTP)
            probe ─► proxy pass (one ffmpeg: NVDEC ─► NVENC)  │   generated from one capability registry
                     ├─ GOP-8 720p .h264 + frame + key index  │
                     ├─ 160x90 lossless motion thumb ─► eyes: cuts, motion, flow, impacts
                     └─ .m4a                          ears: tempo, beats, energy, drops, words
            AI passes on targeted ranges: rotoscope (SAM2.1 -> MatAnyone2) · depth (VDA-Small)
                                     │ cached assets (proxies, mattes, depth, analysis JSON)
                                     ▼
 edit.html (written per video: HTML/CSS/JS/GLSL + GSAP/three/Lottie from /lib)
   └─ kinetix.js runtime: owns time ─► record commands ─► prepare (decode, DOM snapshot)
                                                       ─► execute (one WebGL2 canvas)
                                     │ same frame => same pixels
                                     ▼
 EXPORT: plan (hash every frame's commands, µs/frame) ─► dirty 1 s segments only
         ─► WebGL canvas ─► VideoFrame ─► one HW VideoEncoder per run (IDR per segment)
         ─► PUT segments ─► byte concat ─► ffmpeg -c copy (+ cached audio mix) ─► ffprobe check
```
Left of `edit.html` is slow, cached, and done once per clip. From `edit.html` rightward a
frame is a pure function of (frame index, the edit's code, cached assets) (held by the closure and the
purity probe, ADR-109). Everything is
served by `kinetix.serve` on `http://127.0.0.1`, never `file://`.

## Python package (`src/kinetix/`)
| Module | Role |
|---|---|
| `api` | **the product surface**: every capability's signature and its agent-facing docs, each a one-line call into the module that owns the idea (ADR-056, ADR-128) |
| `analysis`, `inventory` | one media file understood and cached (picture + sound), its bounded summary; `ingest`'s one row per clip |
| `look` | frames of a clip, an export or an unfinished edit as one labelled grid; `faces` |
| `draft` | gathers what `director` needs (analysis, a voice moment, a style, flow, crops), writes the draft's files |
| `judge` | the lint run over a delivered export: feeds `taste` what the MP4 really holds |
| `patching` | `patch`, `undo`, `variants`: an edit's data changed, stepped back, compared |
| `capabilities` | registry: one entry per capability generates its CLI command and MCP tool |
| `cli`, `mcp_server` | the two doors; plus `doctor`, `setup-vendor`, `models`, `preview`, `watch`, `mcp` |
| `session` | warm Chrome for long-running processes (MCP, watch): one thread, a tab per edit; in the MCP server it works ahead (a draft's first render is queued as the draft returns, ADR-060) |
| `project` | hosts an edit folder: `/kinetix.js` (+ GLSL library + font declarations), proxies on request, `/lib`, `/fonts`, media, `/__kinetix/json` (a data file as a script) |
| `export` | plan -> render dirty segments -> splice + audio mux -> verify frame count |
| `proxy` | the proxy pass: GOP-8 Annex B + offsets/keyframes + audio + motion thumb; `decodable`, `rgb_blocks`, `gray_video_command`, `cached_proxy` |
| `eyes`, `ears`, `peaks` | picture analysis (reads the thumb); sound analysis: librosa's tracker, then `grid_tempo` picks tempo x {1, 2, 1/2, 3/2, 2/3, 4/3, 3/4} by grid-vs-onset F-measure (ADR-086), beats held to it, `accent_frames` for the lint's pulse; spaced top-k |
| `lyrics` | word-timed lyrics of loud music (ADR-092, 112): BS-RoFormer vocals (cached stem) -> sung segments <= 12 s -> words heard by Gemini (key set) else batched Qwen3-ASR-1.7B -> batched Qwen3-ForcedAligner -> repairs -> `fuse` with Gemini's own clock; one CUDA model at a time; doors: WORDS engine `lyrics`, export vocals, `captions(song=true)` |
| `gemini` | Gemini Interactions API over stdlib HTTP (ADR-112): request shape, word-time parsing, model fallback on 429/5xx with reasons, answers cached by (audio sha, model, prompt version), live model list for `doctor`; the key lives in the environment and a header only |
| `words` | the Studio's WORDS page (ADR-089): faster-whisper over the music / a clip / the export, placed on the edit's clock, `.kinetix/words.json`, SRT/TXT/JSON export to any folder |
| `pins` | a Studio note made agent-ready (ADR-088): `kinds_of` (sfx/vfx/text/cut/speed/look), m:ss + bar.beat, `follow` (Lucas-Kanade on half-size proxy luma, fwd+back, stops at 2 px FB error), crop-window mapping |
| `sheet` | contact sheets: tiles from proxy bytes or by seeking a CFR file; labelled grid (red frames for flagged tiles) |
| `exported` | an export analysed from its parts: per-segment picture stats + tiles (cached by segment key), ears per audio mix; equals analysing the MP4 (tested) |
| `review` | the whole `review` call, and pure: which moments to look at (findings, drops, cuts, type), changed segment ranges, the edit map image |
| `start`, `brief/*.md` | `start`: one call from a person's words to the whole brief (the idea, dealt cards, the route's card, the SDK by example, the loop); the words are data, the code only deals and joins (ADR-127) |
| `watch` | pure + sheets: every second of the film as a viewer meets it (activity, events, dead / flat / repeated / unplanned seconds against EDIT_PLAN.md), loudness, labelled contact sheets |
| `hear` | the film's sound judged: every `k.audio` call rebuilt by the export's rules, proven against the file, then words buried, hits off their picture, holes, clipping, joins, tone; thresholds set on sounds broken on purpose (`bench/ear_breaks.py`) |
| `timeline` | edit data: RFC 6902 ops over JSON pointers (type-kept replaces), content-addressed history, undo/redo |
| `roto`, `depth` | cached AI passes streamed from the proxy into gray all-intra MP4s |
| `flow` | DIS optical flow per frame pair (fwd + bwd, half size, sqrt-companded 8 bit, four quadrants) into a gray MP4; the runtime's `tex()` warps fractional frames with it |
| `director` | pure planner: music beats/drops + footage motion/impacts/flow -> cut list with speed curves and motivated whips, as timeline.json; the engine page that renders it is `runtime/draft.html` (each cut's `fx` stack = one post pass per effect that is on, from its `FX` table, ADR-060) |
| `runtime/glsl/transition.glsl` | two-shot transitions in one draw: the outgoing clip is the `from` texture, fitted by its own `fromFit` |
| `taste` | pure lint rules: rhythm over the export's cuts/beats/drops/motion (only when the audio has a pulse), code habits over edit.html, WCAG flash counting over per-frame luma, type-contrast stretches, capped score |
| `faces` | YuNet (OpenCV DNN, CPU, ~30 ms at 720p) on chosen frames: normalised boxes; used by `faces`, lint and the director |
| `captions` | pure: frame-timed words -> phrases (pauses, sentence ends, balanced lines by exact DP) in seconds |
| `media`, `cache`, `paths`, `proc`, `errors` | ffprobe model; content-addressed cache (atomic, locked); locations; subprocesses; `KinetixError` + specific fixes |
| `sfx` | sound effects synthesised in numpy by name (`sfx:<kind>?seconds=&seed=`), cached WAVs that the preview's media route and the export's mix both resolve (ADR-064) |
| `score` | `score:tune.json`: a written score read (every mistake named at once) and played by a SoundFont through a numpy sampler; beat i at i * 60 / bpm |
| `voice`, `talk` | offline narration with word times, lines placed at their second, each line cached; a recording's moments cut tight into one clip, every cut in measured quiet (ADR-128) |
| `fetch` | stock media (C3): Pexels/Pixabay (video, photos), Freesound (CC0 sounds), Openverse (CC0/PDM photos and sounds, no key): search (<= 12 licence-checked hits, cached 24 h) -> download by id into `<folder>/assets/<provider>/`, cached by id, a line in CREDITS.txt; keys from env vars only; all network through `request`/`save` (tests replace them with recorded replies; ADR-065) |
| `reframe` | where the subject is across a clip (faces at 4 Hz from one 640x360 decode, ONE subject followed; where no face, the thickest mass on a light plain background, else the motion centroid, both from the motion thumb; cached by content) and each shot's crop: still at the median, or one eased pan (ADR-068) |
| `style` | a reference's look as draft defaults (ADR-070): stats (luma spread, chroma, palette) of small frames; the kx_contrast amount solved against the footage (None where its tones barely respond); saturation and pace as clamped ratios |
| `serve`, `browser` | loopback server (routes, mounts, GET handlers, POST handlers, PUT sink, Range); Chrome launch/probe |
| `studio` | the human door (B1): `runtime/studio.html` (edit in an iframe + Canvas2D timeline) over 15 `/__kinetix/studio/*` routes (the route table at the end of `studio.py`); split/roll/delete/marker become `api.patch` ops computed with the director's speed math (ADR-057); notes go to `directives.json`, which `review` reads (ADR-059); E = the cut inspector: speed stops and cubic-bezier handles dragged on the edit's own K.key, effect stack toggles (`speed` / `fx` edits, ADR-060); the last `review` (`.kinetix/review.json`) as finding markers, R reviews (ADR-062); O = click roto on a shot's first source frame (resident SAM2, `roto.click_mask`), Enter bakes /cuts/i/matte (ADR-063); fields a bespoke engine shapes differently go under `own` and every load/runtime error is drawn on the picture (ADR-087); pins: click = point, drag = box, Shift-click timeline = range, the point tracked through its shot (`pin_track`), the look captured from the player canvas, copy-agent-prompt (ADR-088); pages: a bottom page bar (EDIT/PINS/ROTO/WORDS/BEATS/GUIDES) switches the left panel (`runtime/studio_panels.js`, only through `window.studio`), pin modes, lane names, 0.05 s ruler; `python -m kinetix.pins <folder>` streams new pins to an agent's monitor (ADR-090) |
| `home` | Studio Home (ADR-080): `runtime/home.html` over `/__kinetix/home/{state,browse,poster,compare,open,draft,export,starter}`; lists edits (recent in `.kinetix-cache/home.json`, examples, drafts, code edits), browses folders server-side, calls `api.draft` (takes too) / `export` / `fetch`, and starts one Studio (or player) server per opened edit; every loopback POST refuses a foreign Origin *(intent: bypassed by an unread body on keep-alive, F-13)* |
| `hardware`, `doctor`, `vendor` | encoder probe; machine report; pinned repos, weights and web libraries |
| `runtime/kinetix.js` | SDK + clock + renderer + live player + export hooks (runs in the page) |
| `runtime/glsl/*.glsl` | effect toolkit, 26 `kx_*` functions, auto-included by name with `// needs:` deps |
| `runtime/template.html` | what `new_edit` scaffolds |

## The runtime (`runtime/kinetix.js`)
**Time.** Loaded before any library, it replaces `performance.now`, `Date.now`,
`requestAnimationFrame` and `Math.random` (seeded, reseeded per frame) with a virtual clock.
Before each frame is recorded, `setClock(f)` pauses and seeks every
`document.getAnimations()` entry (CSS animations/transitions, `element.animate()`; one born
later counts from its first frame), renders GSAP's root timeline at the frame's time
(`gsap.updateRoot`, children kept, ticker asleep), and runs rAF ticks in order up to f
(never while planning). Result: ordinary web motion is frame-exact in any render order.

**Frame = record -> prepare -> execute.** Scene callbacks append commands (`draw`, `fill`,
`post`, `clear`); prepare resolves async inputs (video frames, DOM snapshots); execute
draws into ping-pong framebuffers on one WebGL2 canvas (post passes swap, then blit).
- Identity (cache key text) per command: shader source, uniforms, transform, blend, source
  frame + asset key for video, and for HTML layers `layerState`: outerHTML, shadow roots, form
  values, scroll, animation progress, stylesheets, what ancestors (and siblings, when a selector
  asks) hand down. `plan()` also says what each segment can SEE (paths its layers name, `code`
  for a keyed canvas, `all` for a keyless canvas, a canvas/video inside a layer, rAF or timer
  code); `project.closure` binds it to those bytes as served (ADR-109).
- DOM layers: HTML-in-Canvas (`<canvas content="drawable">`, `texElementSubImage2D`,
  re-upload only when the identity changed); SVG `foreignObject` fallback, reported.
- Video layers: per clip, HTTP Range in 32-frame blocks (6 cached) and a `VideoDecoder`
  kept 6 chunks ahead; frames the timeline passed are closed on arrival; backward or far
  jumps reset the decoder; a 25 ms stall triggers a flush. A 4-slot texture pool per clip
  serves repeated source frames. Source frame for edit frame f uses exact rational math.
- Proxy height requested = the edit's height snapped to 720/1080/1440/2160, capped at the
  source: a 1080p edit never upscales 720p frames.

**Type.** `/kinetix.js` ends with `Kinetix.declareFonts([...])`: an `@font-face` rule
per pinned typeface on disk (family, style, real weight/width axis ranges from the file's
`fvar` table, `font-display: block`). `ready` loads every library face before frame 0
(~100 ms for 19 files) so text that first appears late is never captured in a fallback.

`window.__kinetix` (host side): `ready`, `info`, `seekFrame(f)`, `plan(segmentFrames)` ->
`{segments, audio, stateful, scenes}`, `exportSegments(jobs, opts)`, `frameHash()`,
`savePng(f, name)`, `mediaSources()`. `Kinetix.time` exposes the clock.

## Export path
```
project fingerprint + media file states unchanged?  -> reuse the last plan, no browser (~0.5 s)
else: page (warm session tab or one-shot Chrome) -> plan() -> segment keys
      = hash(runtime, size, fps, bitrate, segment command hash, closure.bind(segment))
      missing segments, in order: render frame -> VideoFrame(canvas) -> one VideoEncoder
      (IDR forced at each segment start; output routed by timestamp; a segment uploads as
      soon as the next one's IDR arrives) -> PUT /__sink/segments/<key>.h264
splice: stream segment bytes into ffmpeg -f h264 -framerate n/d -c copy (+ cached AAC mix)
verify: ffprobe packet count == the edit's frame count  (both skipped when out.mp4 is the
        file the last export wrote and nothing re-rendered)
```
`export.render` (segments + mix) and `export.finish` (splice + verify) are separate so
`review` reads the segments while the MP4 is muxed.

## Review path (review = export + lint + sheet + map)
```
render dirty segments --+--> finish: splice + verify the MP4                 (ffmpeg, thread)
                        +--> exported.observe: decode only segments without cached stats,
                        |    assemble eyes over all (boundary pairs from first/last thumbs);
                        |    ears.listen once per audio mix                          (thread)
                        +--> type samples: measureType on changed segments' frames (browser)
taste rules -> score + findings -> review.pick_moments -> tiles from segments (cached)
            -> sheet.png + map.png + changed_s (segment keys vs the previous review)
```
Every export reports `ms_per_frame` per phase (record, video, dom, draw, capture, wait) and
`notes` (measured advice from the runtime, e.g. a canvas inside an HTML layer). Speed of
light here: Chrome's hardware encode path is ~270-310 fps at 1080p (fill-only floor); real
edits run at 145-245 fps, the rest being the edit's own GPU and DOM cost (ADR-029).
Segments open AUD, SPS, PPS, IDR, so any cached segment can start a file (tested).

## Proxies and analysis
- One ffmpeg pass per (source, height): NVDEC -> `split` -> `scale_cuda` -> NVENC, a keyframe
  (IDR + SPS/PPS) every 8 frames, no B-frames, an AUD per frame, CFR-conformed (ADR-044)
  + 160x90 lossless gray thumb + AAC. CPU path does the same with `scale`. Index: frame
  offsets + keyframes; frame k decodes from the keyframe at or before it (`decodable`).
  20-min 1080p30 source: 50 s at 720p (0.69 GB), 75 s at 1080p (1.17 GB).
- `analyze`: eyes on the thumb (8000 fps) while ears run concurrently with the proxy build;
  results windowed and capped in responses, complete in `analysis/<key>.json`.
- `inspect_frames` (one frame = that frame at full size): from a cached proxy when there is one, else by seeking a CFR file a
  quarter frame early (exact), else (VFR) build the proxy.

## Asset cache (`.kinetix-cache/`, gitignored; a present entry is trusted, writes are atomic)
```
index/sha256.json                 (path, size, mtime) -> content hash memo
proxy/<key>.h264 .idx.json .m4a .thumb.mp4 .json    proxy, offsets + keyframes, audio, thumb, meta
analysis/<key>.json               cuts, motion, shots + flow, impacts, beats, energy, drops, words
mattes/<key>.mp4 .json            rotoscope alpha (frame k = clip frame start + k)
depth/<key>.mp4 .json             depth, white = near, per shot
flow/<key>.mp4 .json              flow quadrants F01.x F01.y / F10.x F10.y, frame j = pair (start+j, start+j+1)
sheets/<key>.png                  contact sheets / frame grids / review maps
segment-eyes/<segment>-v2.npz     an export segment's picture stats (motion, flow, luma, edge thumbs)
tiles/<segment>-<offset>-<w>-v2.png   review tiles decoded from a segment
lint/<key>.json  analysis/<key>.ears.json   type samples per segment; ears per audio mix
reviews/<key>.json                the segment keys an edit had at its last review
inspect/<key>.png  frames/<key>.png   source frames; rendered edit frames
segments/<key>.h264               export segments
exports/<key>.json  audio/<key>.m4a   last plan per project; cached audio mix
reframe/<key>.json                a clip's subject x per frame (for one window width)
fetch/<key>.json  fetch/<key>.bin .json   stock searches (24 h) and hits by id; downloaded files + their credit
stems/ captions/                  BS-RoFormer vocal stems; word-timed speech and lyrics
thumbs/ poster/ palette/ sfx/     Studio/Home images; style stats; synthesised sound effects
lint-plates/ type-samples/ variants/ studio-words/   lint inputs; variant sheets; WORDS page
```
`models/` holds weights, `models/libs/` the web libraries, `models/fonts/` the typefaces
and `models/cuda12/` native runtime DLLs (all pinned by sha256 in `vendor.toml`); `vendor/` holds pinned research repos. None of
them is committed.

## Measured numbers (RTX 3060 12 GB, i5-13400F; benches in `bench/`)
| Path | Number | Bench / evidence |
|---|---|---|
| Capture: canvas -> HW WebCodecs vs CDP screenshot | 271 vs 17 (JPEG) fps | `bench_export.py` (ADR-002) |
| Render 1080p, one tab, lookahead + one encoder | 177-181 fps | `bench_parallel.py` (ADR-026) |
| One-change re-export, warm | 0.83 s (11-15); 0.92-1.36 s (11-22, OVER) | `bench_reedit.py` (ADR-023) |
| 20-min 1080p30 export / ingest | 234 s / 68.6 s | via MCP (ADR-026, ADR-044) |
| Proxy per 20 min of 1080p (720p + 1080p) / random seek, 20-min clip | 1.86 GB / 13.9 ms | `bench_proxy_size.py`, `bench_seek.py` (ADR-044) |
| Rotoscope 720p / depth 720p | 10 / 22 fps | `roto_spike.py`, `depth_spike.py` |
| Effects (each `kx_*` pass) at 1080p | ~200 fps | `bench_post.py` |
| Draft (warm, faces checked under the title) | 1.25 s | MCP (ADR-040) |
| review's lint cold / warm (contrast + faces cached by export hash) | 5-8 s / 0.43 s | MCP (ADR-037/040) |
| review, 5-min edit, warm: one change / unchanged; lint unchanged | 2.30 s median / 0.27 s; 0.23 s | `bench_review.py` (ADR-042) |
| Faces (YuNet, CPU) | ~30 ms per 720p frame | `face_spike.py` (ADR-040) |
| 4K60 export (NVENC-bound) / no-GPU 1080p simple edit | 35.5 fps / 17-42 fps | ADR-039 |
| Killed export -> re-run | renders only missing segments, 0 partial files | `chaos_kill_spike.py` |

## Cross-platform fallback matrix
| Capability | Windows/Linux + NVIDIA | macOS (Apple Silicon) | CPU-only |
|---|---|---|---|
| Proxy encode / decode | NVENC / NVDEC (`-threads 1`) | VideoToolbox | libx264 (QSV/AMF if probed) / software |
| Render + export | Chrome/Edge, ANGLE D3D11, HW WebCodecs | Chrome, ANGLE Metal | SwiftShader + SW WebCodecs (slow, warned) |
| DOM layers | HTML-in-Canvas (Chrome 157+) | same | foreignObject fallback |
| Torch (roto, depth) | CUDA cu130 | MPS | CPU (warned) |
| Whisper | CTranslate2 CUDA float16, batched (cuBLAS 12 from `models/cuda12`, ADR-045) | CPU int8 | CPU int8 |

`kinetix doctor` reports which column a machine actually lands in.

## Where the milliseconds really go (2026-11-25, RTX 3060, Chrome 158)
| Measured | Number |
|---|---|
| ae_showcase / showcase45, 2,700 frames, fresh browser | 75.4 s / 82.3 s wall, **38 fps** (the 84.5 fps on record came from a warm browser). Since V11-11: 46.5 s / 33.2 s, first ever 66.5 s / 63.6 s |
| Of that, `draw` (which is where `linkProgram` blocks) | 10.4 / 14.8 ms per frame = 28 / 40 s |
| One ANGLE/D3D link of the 290-line shot shader | **25-30 s**. 14 links together: 30-37 s |
| The same 150 frames: fresh profile -> second run on a persistent profile | **41.2 s -> 3.2 s** (9.8 MB Chrome shader cache on disk) |
| Warm, compiled, ae_showcase 720 frames: 1 / 2 / 3 browsers | **54 / 52 / 49 fps**, 3D engine at 100 %, NVENC <= 18-27 %; `wait` 11.5 ms is the GPU |
| GPU during a fresh export: 3D / NVENC / NVDEC (mean) | 34-56 % / **6-7 %** / 6-10 % |
| CPU during it: GPU process / renderer | 0.7-1.0 / 0.15 cores of 16 |
| `plan()` of 2,700 heavy frames | 0.3-0.95 s (105-350 us/frame; the 3.4 us on record is a simple edit) |
| Studio edit: key -> disk -> timeline -> repainted player | 0.12 -> 0.17 -> **0.50 s** (the whole iframe reloads) |
| Studio playback, 4 s: draft / ae_showcase / showcase45 | 236 / 115 / **17** of 240 frames |
| Delivered quality, 120 heavy frames, Chrome at "12 Mbps" | VMAF 80.4, worst frame 16.4 dB, 9.1 Mbps spent |
| The same frames, `h264_nvenc` p4 / p7 hq / `hevc_nvenc` p7 Main10 | 88.3, 32.9 dB (15.3 Mbps) / 86.7, 24.6 dB (12.6) / **90.5**, 26.6 dB (13.2) |
| Asking Chrome for 40 Mbps | 13.3 Mbps, VMAF 86.5, **worst frame still 16.4 dB** |

Reading. Two different regimes. **Fresh browser: compile-bound**, the silicon idles while one
program links. **Warm: shader-bound**, the 3D engine is full, the encoder and the CPU idle, and more
tabs make it slower. The levers are therefore: never compile twice; fewer, fused, specialised passes;
never re-render what is cached. Not the levers: more browsers, a native host, a faster encoder.
**Quality** is lost at shot changes inside a 1 s segment: the first P frame of a new picture is
starved (impact frames, the signature moments, look worst) and the held frames after it are never
refined, whatever bitrate is asked for.

## Today's edit data path (verified against the code 2026-11-24)
- **Two doors, one data file.** The Studio and an agent edit the same `timeline.json` with the
  same RFC 6902 patch ops.
- **Undo** is `.kinetix/history/log.jsonl` (content-addressed snapshots).
- **Sync between the doors.** The Studio polls every 300 ms (SSE was rejected) and keeps the
  playhead, so an agent's patch shows within 0.3 s.
- **Only `runtime/draft.html` reads `timeline.json`**, through `/__kinetix/json`. A bespoke
  `edit.html` reads its own fields: the Studio keeps those under `own` and the runtime
  interprets none of them. That gap is why showcase edits are ~100K chars of code (PLAN.md).
- **Why timeline.json:** bidirectional GUI <-> agent sync on free-form code is unsolvable in
  general, because parse/print round trips lose intent. Keeping the edit's *data* in one JSON
  file that code reads makes both doors edit the same thing with the same ops.
- **review** never exports just to look: it renders the chosen frames as small PNGs from one
  warm page, the same path the player and the exporter use.

## Target architecture (v1.1 -> v2.0: cards in PLAN.md, decisions ADR-093..097)
```
 footage ─► INGEST (cached) ─► SIGNALS, each with confidence + method          V11-02/03, V12-01/02/06
            proxies, thumbs     words: confirmed text, CTC + onset snap (onset, vowel, conf)
                                beats / bars / drops / sections: attack-anchored grid
                                shots: anime-grade cuts as ranges + embeddings for search
                                tracks: per-frame points/boxes · mattes · depth · flow/RIFE
                                       │  (one GPU worker: resident small nets, pinned swaps)
                                       ▼
 timeline.json ── every time is an ANCHOR {beat|bar|word|drop|section|shot|track} + offset   V11-04
   cuts · transitions · camera · fx stacks · layers (type / 3D / overlays) · sections · sfx
                                       │  anchors.py -> .kinetix/resolved.json (one resolver for
                                       │  draft, patch, review, Studio); a fixed signal re-times
                                       ▼  everything bound to it
 engine.html (data -> draws) using BLOCKS: runtime/blocks/*.js                     V11-05/06/07
   {id, JSON-Schema params, cost_ms, draw}: pure in the frame, fused post passes, seek-safe
   camera · grade · glow (mip chain) · echo · transitions · type (slam/stack/ring3d/fire) · overlays
   edit-local blocks/ = the scoped escape hatch; a block reused twice is promoted
                                       ▼
 kinetix.js runtime: unchanged contract (owns time; record -> prepare -> execute; dirty segments)
                                       ▼
 review: lint + SYNC (type-on-word frames, cut-on-grid ms, tracking drift px) + sheet + map   V11-01
```
- **Doors.**
  - Agents: MCP (native through `.mcp.json`, V11-08) and the CLI.
  - People: the Studio. Its block browser and inspector are generated from block manifests
    and JSON Schemas (V13-04).
  - Out: MP4 / alpha / stems / SRT, plus OTIO so a person can finish in Resolve (V13-05).
- **Passes** (V12-03..05): one GPU-owner process with a queue grouped by model. Small nets
  stay resident, big ones swap from pinned RAM, and NVDEC -> inference -> NVENC/OFA overlap.
  Speculative passes run for planned ranges. Slow motion becomes RIFE synthesis; OFA is used
  only for motion energy.

## Laws (the twelve of ENGINE.md, as architecture)
1. **Artefact truth.** `export` ends by decoding what it wrote: per-frame luma, hash of a 16x9
   thumb, black and frozen runs, audio peak and channel balance. Intended blacks and holds are
   declared by the plan; anything else fails. `review` scores only decoded files.
2. **Identity closure.** key = H(runtime, encoder, every same-origin byte the page fetched, the
   commands). The server already sees every request: it records (path -> content hash) per page
   load, and a segment whose identity has an opaque part is bound to that closure.
3. **Purity probe.** Each export draws 3 random frames of what it rendered a second time, in the
   other order, and compares plain numbers exactly and pixels up to a 2 px edge shift.
   `Kinetix.strict` (the Studio's "check frames") does it for the frame on screen.
4. **Correct or loud.** One schema per SDK call, checked once per distinct shape at record time
   (not per frame): unknown keys, uniform names and types, blends, NaN.
5. **One writer.** `timeline.json` changes only through `log.append(base_rev, ops)` under an
   inter-process lock; the file is a projection of the log; undo is a cursor; every client
   follows one SSE stream of revisions. Audio `currentTime` is the playback clock.
6. **Mechanical sympathy.** Persistent browser profile; programs compiled in parallel
   (`KHR_parallel_shader_compile`) during `plan()`; GPU time from
   `EXT_disjoint_timer_query_webgl2`, per pass; program switches sorted; one upload path.
7. **Deep doors.** Agents: <= 6 verbs over one document (`look`, `change`, `ask`, `make`, `judge`,
   `deliver`); today's 19 tools become their arguments.
8. **Bounds.** Deadlines on ready/plan/snapshots/type as well as on export; LRU cache budget with
   `kinetix cache --prune`; texture and decoder pools capped per page, not per clip.
9. **Trust.** Per-server random token + Host allowlist + declared files only; early replies
   close the connection; UNC, drives, ADS and dotfiles rejected before the filesystem is touched.
10. **Human frame budget.** Patches are applied in the page without a reload; playback reads the
    render cache.
11. **Token budget.** Pictures inline, batched verbs, handles, diffs; the author's context is
    checkpointed per stage.
12. **Escapes become probes.** `bench/mutants.py` breaks one formula at a time; the kill rate is
    reported at each milestone.

## Five architecture upgrades the roadmap builds (decisions: ADR-102..107)
1. **The export is the render cache, and the render cache is the preview.** The 1 s segments are
   already content-addressed H.264. The Studio plays them with a `VideoDecoder`; an idle worker
   renders dirty segments as soon as a patch lands. A heavy edit plays at 60 fps, and export is
   usually a splice (< 1 s) because it already happened. No second renderer, no proxy of the edit.
2. **One light.** Compositing in linear-light RGBA16F, premultiplied everywhere, sRGB in and out
   exactly, one dither at the end, grain last. Layers can be groups (off-screen), with mips. Every
   look built before this has to be re-tuned after it, so it lands BEFORE the blocks (V11-05..07).
3. **Two encoders, two jobs.** Draft: Chrome's WebCodecs encoder, with an IDR at every cut as well
   as every second. Master: a near-lossless mezzanine (WebCodecs `quantizer` QP ~12-16, or FFV1
   over the sink) -> `h264_nvenc`/`hevc_nvenc` p7 + lookahead + AQ, gated by a measured worst-frame
   PSNR and VMAF. The mezzanine segments stay content-addressed, so a re-master is incremental too.
4. **Pixel provenance.** The runtime records every draw, so it can answer `why(frame, x, y)`: the
   commands that touched that pixel, in order, with clip/frame/uniforms and the timeline pointer
   that set them. People click a pixel and get its layer; agents ask instead of reading 100K chars.
5. **The log is the product.** One revisioned patch log with authors. Ghost diffs, branches, A/B,
   per-agent undo, live co-editing and "open the MP4 as a project" are views of it.

- **What does not change:** one render path, the content-addressed cache, pure capability
  functions, the runtime owning time, frame-exact export with the frame count verified.
