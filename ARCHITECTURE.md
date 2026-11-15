# ARCHITECTURE

## System diagram

```
 source clips                       (run once, cached)                      (pure, per frame)
 ───────────►  ANALYZER / ASSET PASSES  ──►  .kinetix-cache/  ──►  edit.html  ──►  EXPORTER
               ffprobe, proxy (NVENC)        content-addressed     TIMELINE +      headless Chrome
               eyes: cuts/flow (OpenCV)      proxies, mattes,      WebGL2 engine   seekFrame(f) loop
               ears: beats/words [audio]     depth, analysis.json  + live player   WebCodecs -> MP4
               roto: SAM -> MatAnyone2 [roto]                           ▲          segments -> concat
               depth: DA-V2-Small [roto]                                │
                                                 kinetix.serve  http://127.0.0.1:<port>
                                                 (Range + COOP/COEP, never file://)
```

Rule of the diagram: everything left of `edit.html` is slow and cached; everything from
`edit.html` rightward is a pure function of `(frame, TIMELINE, cached assets)`.

## Python package (`src/kinetix/`)
| Module | Role |
|---|---|
| `paths` | project root + vendor/models/cache dirs; env overrides; no literals elsewhere |
| `proc` | the only subprocess wrapper; returns `Result`, never hides failure |
| `hardware` | encoder probe + fallback chain; NVIDIA GPU info |
| `serve` | loopback HTTP server: in-memory routes + static root, Range, COOP/COEP |
| `browser` | Chrome/Edge/Chromium discovery + live WebGL2/WebCodecs probe |
| `vendor` | `vendor.toml` manifest: pinned repo sync, sha256 model fetch/link |
| `doctor` | tiered real-probe health checks + fixes |
| `errors` | `KinetixError(message, fix=)`: the only error capabilities raise |
| `cache` | content-addressed entries, memoised file sha256, atomic writes |
| `media` | ffprobe -> `MediaInfo` (rational fps, VFR, bit depth) |
| `proxy` | all-intra CFR scrub proxy: NVDEC -> scale_cuda -> NVENC, software fallback |
| `eyes` | one streaming pass: motion curve, cuts, per-shot DIS flow, impacts |
| `ears` | tempo, beats, onsets, per-frame energy, drops, whisper words |
| `peaks` | `spaced_top`: top-k with non-maximum suppression (heapq + bisect) |
| `api` | **the capability functions** (probe, preview_proxy, analyze, inspect_frame) |
| `capabilities` | the registry; generates CLI commands and MCP tools from `api` |
| `mcp_server` | MCP over stdio / Streamable HTTP, tools built from the registry |
| `cli` | `kinetix <capability> [--json]`, `doctor`, `setup-vendor`, `models`, `mcp` |

Planned: `timeline` (schema + lint, M2),
`export` (M3), `roto` + `depth` (M4). Engine source lives in `engine/` (JS/GLSL) and is
inlined into `edit.html` by a Python builder.

## Data contract: TIMELINE (v1 draft — frozen in M2)
```jsonc
{
  "version": 1,
  "fps": [60, 1],                 // rational; time = frame * den / num, never floats
  "size": [1920, 1080],
  "durationFrames": 3600,
  "assets": {                     // id -> cached, content-addressed file
    "clipA":  { "kind": "video", "src": "cache/proxy/<hash>.mp4", "fps": [24000, 1001] },
    "clipA.matte": { "kind": "matte", "src": "cache/roto/<hash>.mp4" },
    "clipA.depth": { "kind": "depth", "src": "cache/depth/<hash>.mp4" },
    "beats":  { "kind": "curve", "src": "cache/analysis/<hash>.json#beats" }
  },
  "layers": [                     // bottom -> top
    { "id": "bg", "type": "video", "asset": "clipA", "in": 0, "out": 600, "srcIn": 120,
      "transform": { "scale": [{ "f": 0, "v": 1.0 }, { "f": 30, "v": 1.15, "ease": "outExpo" }] },
      "effects": [{ "shader": "directionalBlur", "params": { "amount": { "bind": "beats" } } }] },
    { "id": "title", "type": "text", "text": "KINETIX", "in": 60, "out": 300,
      "matte": { "asset": "clipA.matte", "mode": "behindSubject" } }
  ]
}
```
Contract rules: frame integers only (`in`/`out`/`f`); every animatable value is a constant
or a keyframe list; `bind` wires a parameter to a cached curve; unknown keys are an error.

## Data contract: `window.__kinetix` (every edit.html)
```ts
ready: Promise<void>                 // assets decoded, shaders compiled
timeline: TIMELINE                   // the manifest, read-only
seekFrame(f: number): Promise<void>  // resolves when frame f is fully drawn on the canvas
renderAtTime(t: number): Promise<void> // = seekFrame(round(t * fps))
frameHash(): Promise<string>         // readPixels digest, for determinism tests
```
Live preview = `requestAnimationFrame` choosing `f` from the audio clock, then `seekFrame(f)`.
Export = a plain loop over `f`. Same function, so they cannot diverge.

## Asset cache layout (`.kinetix-cache/`, gitignored)
```
proxy/<hash>.mp4        all-intra H.264 scrub proxy (-g 1, CFR)      key = src bytes + proxy params
analysis/<hash>.json    cuts, motion, beats, onsets, words          key = src + analyzer version
inspect/<hash>.png      single frames for agents to look at         key = proxy + frame
index/sha256.json       (path,size,mtime) -> content hash memo
roto/<hash>.mp4         alpha matte video (per clip interval)       key = src + range + prompt + model sha
depth/<hash>.mp4        packed depth video                          key = src + range + model sha
segments/<hash>.mp4     exported closed-GOP segment                 key = TIMELINE slice + asset hashes + engine version
```
A hash hit means skip the work. Nothing in the cache is ever edited in place.

## Export paths
| Path | Flow | Status |
|---|---|---|
| A (primary) | WebGL2 canvas -> `VideoFrame` -> WebCodecs H.264 -> Mediabunny MP4 segment -> ffmpeg `-c copy` concat + audio | M3, ADR-008 |
| B (fallback) | WebGL2 `readPixels` -> raw RGBA over loopback -> ffmpeg stdin -> probed encoder | M3 benchmark |
| Concat | all segments share codec params, fixed GOP = segment length, closed GOP => stream-copy join | M3 |

Dirty-segment re-edit: diff TIMELINE slices -> re-render changed segment hashes -> concat.
Neither path writes PNGs.

## Cross-platform fallback matrix
| Capability | Windows/Linux + NVIDIA | macOS (Apple Silicon) | Any CPU-only box |
|---|---|---|---|
| Encode | `h264_nvenc` | `h264_videotoolbox` | `libx264` (also QSV/AMF if probed OK) |
| Decode for proxies | `h264_cuvid` / `-hwaccel cuda` | `-hwaccel videotoolbox` | software |
| GPU compositing in ffmpeg | `overlay_cuda`, `scale_cuda` | — | — |
| Browser render | Chrome/Edge, ANGLE D3D11/Vulkan | Chrome, ANGLE Metal | Chrome + SwiftShader (slow, warned) |
| Torch (`roto`) | CUDA cu130 | MPS | CPU (warned) |
| Whisper (`audio`) | CTranslate2 CUDA | CPU int8 | CPU int8 |

`kinetix doctor` reports which column a machine actually lands in.
