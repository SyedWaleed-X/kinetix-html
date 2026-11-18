# BENCHMARKS

Measured on one machine (RTX 3060 12 GB, i5-13400F, 32 GB, Windows 11, Chrome 152), on
2026-11-18. Everything here is reproducible from this repo; numbers are wall time of each
tool's own CLI in a fresh process (what a person or an agent runs), Python/Node start-up
included.

## Head to head: KinetixHTML vs HyperFrames vs Remotion

**The composition** (`bench/rivals/make.py` writes it for all three from one spec): a
1920x1080 30 fps clip played frame for frame, graded `saturate(1.25) contrast(1.1)` (CSS
semantics; KinetixHTML runs the same matrix and formula in GLSL), a 120 px Archivo title
that rises in over the first second and fades over the last, and a progress bar whose width
changes on every frame (DOM that must be re-captured each frame). Output: 1920x1080, 30
fps, H.264 at 12 Mbit/s. Same clip, same font file, same local GSAP.

**Versions** (pinned in `bench/rivals/*/package.json` + lockfiles; installed with
`npm install --ignore-scripts`; telemetry off): HyperFrames 0.9.9 (render with `--gpu`,
its NVENC path, workers `auto` = 6), Remotion 4.0.540 (`npx remotion render`, defaults,
bundled chrome-headless-shell), KinetixHTML at this commit (`kinetix export`). The pins are
the newest releases at least two weeks old; HyperFrames ships several releases a day
(0.9.65 on the test day), so rerun `bench/rivals/run.py` with newer pins before quoting.

| 10 s (300 frames) | cold | warm (same render again) | full re-render | one change (fade 30 -> 45 frames) |
|---|---|---|---|---|
| **KinetixHTML** | **9.8 s** | **0.9 s** (cached: nothing changed) | **3.9 s** | **2.9 s** (1 of 10 segments) |
| HyperFrames 0.9.9 | 24.7 s | 22.0 s | 22.0 s | 27.9 s |
| Remotion 4.0.540 | 55.5 s | 44.2 s | 44.2 s | 43.9 s |

| 60 s (1800 frames) | cold | warm | full re-render | one change |
|---|---|---|---|---|
| **KinetixHTML** | **19.2 s** | **1.0 s** (cached) | **13.2-13.6 s** | **3.1 s** (2 of 60 segments) |
| HyperFrames 0.9.9 | 134.2 s | 122.4 s | 122.4 s | 123.3 s |
| Remotion 4.0.540 | 261.7 s | 244.3 s | 244.3 s | 240.6 s |

- **cold**: each tool's caches cleared first (KinetixHTML: a fresh cache folder, so the
  1080p proxy of the clip is built inside the measurement; HyperFrames: its frame-extract
  and temp folders; Remotion: its webpack cache and temp). Browser binaries already installed.
- **full re-render** is the like-for-like rendering speed: KinetixHTML with its segment
  cache cleared (proxy kept); for the rivals it equals "warm" (neither caches rendered
  frames). Like for like, KinetixHTML renders 5.6-9x faster than HyperFrames and 11-18x
  faster than Remotion here (~212 fps at 10 s, ~176 fps at 60 s including the per-frame
  DOM re-capture of the progress bar).
- **one change** is where the architecture shows: KinetixHTML re-renders only the 1 s
  segments whose draw commands changed (ADR-017/021); the others render every frame again.
- **Correctness, all runs, all tools**: every output has exactly the declared frame count,
  and a 12-bit frame counter burned into the clip reads back as the frame index on **every
  frame** (frame-exact video: 100 % for all three, cold, warm and changed). The pictures
  agree: mean absolute difference vs KinetixHTML 0.56-0.57 (HyperFrames) and 0.70-0.74
  (Remotion) levels of 255, every 30th frame. Raw numbers: `bench/rivals/results.json`.

**Rerun after A4/A5** (flow warp in `tex()`, `motionBlur`, 2026-11-18, KinetixHTML only:
the rivals are pinned and unchanged; `BENCH_TOOLS=kinetix uv run python bench/rivals/run.py
10 60` -> `bench/rivals/results.kinetix.json`): 10 s cold 9.7 s, warm 0.8 s, one change
2.8 s; 60 s cold 20.4 s, warm 1.1 s, one change 3.1 s; frame-exact on every frame. Same as
above within run-to-run noise: the new shader branches cost nothing when unused.

Honest caveats: one machine, Windows (HyperFrames reports `screenshot capture` here;
BeginFrame capture on Linux may be faster); Remotion encodes with x264 on the CPU (no
NVENC option on Windows), at its default concurrency; KinetixHTML encodes with Chrome's
hardware WebCodecs encoder. Bitrates land within 11.2-14.2 Mbit/s for all three.

## Stress (`bench/stress_spike.py`)

| Check | Result |
|---|---|
| 9:16 (1080x1920) end to end | OK: 1080x1920, 60/60 frames, 140 fps |
| 640x360 | OK: 60/60 frames, 227 fps |
| odd size (1279x721) | refused (H.264 4:2:0); the error names the fix: `use size: [1278,720] or [1280,722]` |
| offline, `/lib` and fonts missing | `new_edit`: one note, "23 pinned files unavailable (...)" + `uv run kinetix setup-vendor`; an edit using GSAP fails with "/lib/gsap.min.js is not on this machine" and the same fix |
| hard kill mid-render / mid-proxy-build, via `uv run` and via the venv launcher | 0 of 11-14 started processes (Chrome, Node driver, ffmpeg) alive 5 s later, in all four |

## KinetixHTML's own budgets

The regression guards (re-export, review loop, ingest, 20-minute export, proxies, suite)
live in `AGENTS.md` with their current values; the design decisions behind each number
are in `DECISIONS.md` (ADR-042 review loop, ADR-044 proxies, ADR-045 GPU whisper).

## Reproduce

```
uv run python bench/rivals/make.py 10            # writes the three compositions
cd bench/rivals/remotion && npm ci --ignore-scripts && npx remotion browser ensure
cd bench/rivals/hyperframes && npm ci --ignore-scripts
uv run python bench/rivals/run.py 10 60          # ~25 min; writes results.json
uv run python bench/stress_spike.py
```
The test clip is made from the 20-minute bench source with a burned-in frame counter; the
ffmpeg line is in `bench/rivals/README.md`.
