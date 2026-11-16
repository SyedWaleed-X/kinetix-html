# ARCHITECTURE

## System diagram
```
 clips ──► ANALYZE (once, cached)          edit.html (written per video)        EXPORT
           probe, all-intra proxy (NVENC)  HTML/CSS + JS scenes + GLSL           plan: hash each frame's
           eyes: cuts/motion/flow/impacts  ──► Kinetix runtime (kinetix.js)  ──►  draw commands (no pixels)
           ears: tempo/beats/drops/words       record -> prepare -> execute       dirty segments only:
           [M4] roto mattes, depth              on one WebGL2 canvas              WebGL2 -> WebCodecs H.264
                                                                                  byte-concat + ffmpeg mux
                         kinetix.serve on http://127.0.0.1 (Range, COOP/COEP, never file://)
```
Everything left of `edit.html` is slow and cached. From `edit.html` rightward a frame is a
pure function of (frame index, the edit's code, cached assets).

## Python package (`src/kinetix/`)
| Module | Role |
|---|---|
| `api` | **the capability functions**: probe, preview_proxy, analyze, ingest, inspect_frame(s), rotoscope, depth, new_edit, render_frame, export |
| `capabilities` | registry; generates every CLI command and MCP tool from `api` |
| `cli`, `mcp_server` | the two doors (CLI `--json`; MCP stdio / Streamable HTTP) |
| `project` | hosts an edit folder: injects `/kinetix.js`, serves media, builds proxies on request |
| `export` | plan -> render dirty segments in headless Chrome -> splice + audio mux -> verify |
| `runtime/kinetix.js` | the SDK + renderer + player + export hooks (runs in the page) |
| `runtime/template.html` | what `new-edit` scaffolds |
| `runtime/glsl/*.glsl` | effect toolkit; served with the runtime, auto-included by `kx_*` name |
| `proxy` | all-intra Annex B proxy + frame offset index + audio + 160x90 motion thumb, one NVDEC -> NVENC pass |
| `sheet` | contact sheets: chosen proxy frames decoded in one ffmpeg call, labelled grid |
| `roto` | SAM2.1 clicks -> MatAnyone2 alpha, streamed from proxy to a cached gray MP4 |
| `depth` | Video-Depth-Anything-Small, 32-frame windows streamed per shot -> steady gray MP4 |
| `session` | warm browser for long-running processes (MCP, watch): one thread, tab per edit |
| `media`, `eyes`, `ears`, `peaks` | ffprobe model; picture analysis; sound analysis; top-k |
| `serve`, `browser` | loopback server (routes, mounts, handlers, PUT sink); Chrome launch/probe |
| `cache`, `paths`, `proc`, `errors` | content-addressed cache; locations; subprocess; `KinetixError` |
| `hardware`, `doctor`, `vendor` | encoder probe; machine report; pinned repos + weights |

## The edit contract (runtime/kinetix.js)
Per frame: **record** (run every active scene callback; each `s.draw/fill/post` appends a
command) -> **prepare** (async: decode needed video frames, snapshot changed DOM elements)
-> **execute** (sync WebGL2: draw into ping-pong framebuffers, post passes swap, blit).
Recording first is what buys the three properties:
- Determinism: pixels depend only on the command list; callbacks stay synchronous.
- Speed: async work is batched per frame; a DOM element re-uploads only if its
  `outerHTML` changed; a video frame decodes only if not already in the 4-slot texture pool.
- Exact caching for arbitrary code: `plan()` runs only record + hash (3 µs/frame measured,
  20-minute edit planned in 0.22 s). A segment's key = hash of its frames' command strings
  (shader text, uniform values, source frame + asset key, DOM content + stylesheet hash).
  Opaque canvases (three.js) are keyed by the author's `key` or by the project fingerprint.
- Time (ADR-027): `setClock(f)` runs before each frame is recorded. `performance.now`,
  `Date.now`, `requestAnimationFrame`, `Math.random` are virtual (installed when kinetix.js
  loads, before any library); every `document.getAnimations()` entry is paused and seeked;
  GSAP's root is driven via `gsap.updateRoot(t)` (children kept, ticker asleep). rAF ticks
  never run while planning and run in order up to f when rendering. HTML layer identity =
  markup + animation progress (+ frame if it holds a canvas/video); edits with a live rAF
  loop add the project fingerprint to every frame's identity.
- `/lib/<file>`: pinned web libraries (vendor.toml `[libs]`: GSAP, three, Lottie, anime.js)
  served from `models/libs/`, fetched by `setup-vendor` and `new_edit`.

`window.__kinetix` (host side): `ready`, `info {width,height,fps,frames,htmlMode}`,
`seekFrame(f)`, `plan(segmentFrames)`, `exportSegments(jobs, opts)`, `frameHash()`,
`savePng(f, name)`, `mediaSources()`, `setFingerprint(s)`.

## DOM layers: HTML-in-Canvas (measured: `bench/bench_html.py`, ADR-020)
The stage is `<canvas content="drawable">`; `k.html()` moves the element into it with the
`drawable` attribute. Upload: one rendering update (`requestPaint` -> `paint` event) then
`gl.texElementSubImage2D`. Chrome 157 has this on by default. Without the API (other
browsers, older Chrome) the runtime rasterises via SVG `<foreignObject>` and reports
`htmlMode: "foreignObject"`. Export Chrome runs with `--disable-frame-rate-limit
--disable-gpu-vsync`, otherwise every DOM re-snapshot waits for a 60 Hz vsync.

## Export path (measured: `bench/bench_export.py`, `bench/bench_video.py`)
```
project fingerprint + media file states unchanged since last export?  -> reuse plan, no browser
else: open edit headless -> plan() -> segment keys (runtime hash + size + fps + bitrate + command hash)
      missing segments: prepare/execute per frame -> VideoFrame(canvas) -> VideoEncoder (fresh per segment)
                        -> PUT /__sink/<key>.h264
concat segment bytes -> ffmpeg -f h264 -framerate n/d -c copy  (+ adelay/amix audio, -t to picture length)
-> ffprobe packet count must equal the edit's frame count
```
Video sources: `k.video(src)` -> `GET /__kinetix/asset?src=&height=<edit height>` builds or
fetches a proxy at least as tall as the edit (720/1080/1440/2160, never above the source;
analysis and AI passes use the 720p one) and
returns `{key, url, codec, width, height, fps, size, offsets}`; frames are fetched by HTTP
Range in 32-frame blocks and decoded one at a time (4.5 ms per random frame). Source frame
for edit frame f uses integer arithmetic on both rational frame rates.

## Asset cache layout (`.kinetix-cache/`, gitignored)
```
index/sha256.json        (path,size,mtime) -> content hash memo
proxy/<key>.h264|.idx.json|.m4a|.thumb.mp4|.json   proxy, offsets, audio, motion thumb, meta
analysis/<key>.json      cuts, motion, shots+flow, impacts, beats, energy, drops, words
inspect/<key>.png        source frames for agents to look at
frames/<key>.png         rendered edit frames (render-frame)
segments/<key>.h264      independent Annex B export segments
exports/<key>.json       last plan per (project fingerprint, runtime, bitrate)
```
A present entry is trusted, so every write is atomic (temp file + rename).

## Cross-platform fallback matrix
| Capability | Windows/Linux + NVIDIA | macOS (Apple Silicon) | Any CPU-only box |
|---|---|---|---|
| Encode (proxies) | `h264_nvenc` | `h264_videotoolbox` | `libx264` (also QSV/AMF if probed OK) |
| Decode (proxies) | NVDEC (`-threads 1`) | `-hwaccel videotoolbox` | software |
| Render + export | Chrome/Edge, ANGLE D3D11, HW WebCodecs | Chrome, ANGLE Metal | Chrome + SwiftShader, SW WebCodecs (slow, warned) |
| DOM layers | HTML-in-Canvas (Chrome 157+) | same | foreignObject fallback |
| Torch (`roto`) | CUDA cu130 | MPS | CPU (warned) |
| Whisper (`audio`) | CTranslate2 CUDA (needs CUDA 12 cuBLAS) | CPU int8 | CPU int8 |

`kinetix doctor` reports which column a machine actually lands in.
