# KinetixHTML

**A local-first video editor where an edit is code.** Every edit is an `edit.html`
(HTML, CSS, JS, GLSL; GSAP, three.js and Lottie included) rendered frame-exact on your GPU.
Drop clips in a folder and get a beat-cut draft in seconds; refine it in a keyboard-first
Studio, or let an AI agent drive it over MCP: look at frames, patch the timeline, export.
Both go through the same functions, and only the 1-second segments that changed re-render.

No cloud, no account, no API keys.

<p align="center">
  <img src="docs/media/monsters.webp" width="880" alt="MONSTERS: a zoom-through into an eye, a red-ink manga impact frame, then TITAN slammed letter by letter behind the rotoscoped Colossal Titan">
</p>

<p align="center"><sub><b>MONSTERS</b>, 47 s, made only through the MCP tools: 69 cuts on a 168 BPM
grid, six shader transitions, nine kinetic type styles (TITAN slammed behind the rotoscoped
Colossal Titan), red-ink manga impact frames, depth rack focus, flow slow motion, 60 synthesised
sound effects. The edit is code: <a href="examples/monsters">examples/monsters</a>. Fan edit of
<i>Attack on Titan</i> S1E1 and <i>Demon Slayer</i> S4E08 for demonstration; the anime belongs to
its owners and no footage is in this repository beyond the 5-second loop above.</sub></p>

## Start (2 commands)

Needs [uv](https://docs.astral.sh/uv/getting-started/installation/),
[ffmpeg](https://ffmpeg.org/download.html) on your PATH, and Chrome or Edge.

```bash
git clone https://github.com/SyedWaleed-X/kinetix-html && cd kinetix-html
uv sync --extra audio && uv run kinetix studio
```

Or double-click **`KinetixStudio.bat`** (Windows) / **`KinetixStudio.command`** (macOS).
The Studio Home lists your edits, drafts a clips folder (16:9 or 9:16, an optional style
reference, or three takes on one comparison sheet) and exports MP4. No clips? It downloads a
public-domain starter pack from Wikimedia Commons. `uv run kinetix doctor` reports what your
machine supports, with one-line fixes.

<p align="center">
  <img src="docs/media/studio.webp" width="880" alt="The Studio: playing a draft, O click-to-roto with the SAM2 mask, E speed curve and effect stack, A apply to many cuts">
</p>

## Fast, measured

One composition (a graded 1080p30 clip, an animated title, a per-frame DOM progress bar)
rendered by three tools' own CLIs on one machine (RTX 3060 12 GB, Windows 11), checked
frame-exact on every frame for all three by a frame counter burned into the clip.

| 60 s, 1080p30 | cold | full re-render | change one fade |
|---|---|---|---|
| **KinetixHTML** | **20.1 s** | **12.8-13.6 s** | **3.4 s** (2 of 60 segments) |
| HyperFrames 0.9.9 | 134.2 s | 122.4 s | 123.3 s |
| Remotion 4.0.540 | 261.7 s | 244.3 s | 240.6 s |

Like for like that is 5.6-9x faster than HyperFrames and 11-18x faster than Remotion.
After a change KinetixHTML re-renders only the segments whose draw commands changed; the
others render every frame again. Rival numbers are from 2026-11-18 with the pins above
(HyperFrames ships several releases a day); KinetixHTML's were re-run on this commit.
Method, versions and caveats: [BENCHMARKS.md](BENCHMARKS.md).

**The edit at the top, end to end** (47.5 s, 1080p60, 69 cuts from 15 clips; every step an
MCP tool call against one warm `kinetix mcp --http` server):

| Step | Time |
|---|---|
| ingest 6 new clips (82 s of 1080p: proxies, shots, beats, contact sheets), cold | 13.7 s |
| optical flow, 6 clips (1,977 frames) | 46.9 s |
| rotoscope the Colossal Titan, 118 frames (SAM 2.1 + MatAnyone2, warm) | 19.0 s (8.4 fps) |
| depth for a rack focus, 60 frames | 4.5 s |
| review (export + lint + sheet), full / after a change | 22-39 s / 5.2 s |
| full render, all 2,848 frames | 21.7 s (142 fps) |
| change one word's angle (`patch`), re-export | 0.1 s + 2.3 s (2 of 48 segments) |

The engine is `edit.html` (~330 lines) and the plan is `plan.json`, so an agent changes the
cut, the type or the sound with a `patch` and only the seconds it touched re-render.

## What it does

- **Drafts that cut like an editor**: on beats and drops, speed ramps that hang on the hit,
  whips only where the footage moves (in its own flow direction), flow-warped slow motion,
  a spoken line with the music ducked under it, procedural sound effects, a title off faces.
- **Type behind the subject, rack focus through fog**: rotoscope (SAM 2.1 + MatAnyone2) and
  depth (Video Depth Anything) as cached passes; click the subject in the Studio (O).
- **Any look you can write**: transitions, grades and impact frames are GLSL in the edit
  (the red-ink manga frame above is 12 lines); type is HTML/CSS animated per frame.
- **Sound design without samples**: impacts, sub drops, risers, whooshes, glitches, reversed
  swells, trailer braams and sword shings synthesised offline by name (`sfx:braam?seconds=3`),
  placed by drafts on drops and moves, or by you anywhere.
- **Web motion, frame-exact**: the runtime owns time, so GSAP timelines, CSS `@keyframes`,
  `element.animate()`, rAF loops and `Math.random` all follow the frame being rendered.
- **A review loop**: `review` exports only what changed, lints the MP4 the viewer gets (rhythm,
  dead drops, frozen picture, flashes, type contrast, type over faces) and returns one sheet of
  the frames that matter.
- **Vertical from horizontal**: 9:16 drafts follow faces (else the subject) per shot.
- **Free stock, zero keys**: `kinetix fetch` searches Wikimedia Commons, the Internet Archive
  and Openverse; CC0 / public domain only, every file credited in `CREDITS.txt`.

## How it works

```
clips/ ─► ingest once, cached by content: proxies, shots, motion, beats, drops, words
          AI passes on chosen ranges only: rotoscope · depth · optical flow
                         │
edit.html  (your code: HTML/CSS/JS/GLSL; timeline.json is the data agents patch)
   └─ kinetix.js owns time ─► record draw commands ─► decode + DOM snapshot ─► one WebGL2 canvas
                         │  same frame => same pixels
export: hash each frame's commands ─► re-render dirty 1 s segments only
        ─► in-page hardware H.264 (WebCodecs) ─► byte concat ─► ffmpeg -c copy + audio mix
```

Every capability (`ingest`, `draft`, `rotoscope`, `depth`, `flow`, `render_frames`, `review`,
`patch`, `export`, `fetch` and nine more) is one typed Python function in `kinetix.api`,
registered once; the registry generates the CLI command and the MCP tool. The Studio edits the
same `timeline.json` through the same JSON Patch ops an agent sends, so a person and an agent
can work on one cut at the same time. More: [ARCHITECTURE.md](ARCHITECTURE.md),
[DECISIONS.md](DECISIONS.md) (every decision with the measurement behind it).

## Agents (MCP)

```bash
claude mcp add kinetix -- uv run kinetix mcp      # stdio; or: uv run kinetix mcp --http --port 8765
```

19 tools, ~15K characters of tool definitions. The loop: `draft` -> `review` (read the sheet)
-> `patch` -> `review` -> `export`. [SKILL.md](SKILL.md) is the editing skill: the SDK and the
craft rules the linter enforces.

## CLI

```bash
uv run kinetix draft clips/ --aspect 9:16          # first cut, written to clips-draft/
uv run kinetix draft clips/ --takes 3              # three paces + one comparison sheet
uv run kinetix review clips-draft                  # export what changed, lint, one sheet
uv run kinetix studio clips-draft                  # the Studio on one edit
uv run kinetix export clips-draft                  # out.mp4
uv run kinetix fetch clips/ --query "ocean waves"  # free stock (then --id <hit>)
uv run kinetix --help                              # everything else
```

## Examples

`examples/` holds hand-written edits: `manga` (screentone panels, impact frames, speed lines,
type behind the subject), `opener` and `wolf` (titles behind a rotoscoped subject, rack
focus), `velocity` (speed ramps on the beat), `montage`, `captions` (word-timed kinetic
captions). They are written over a clip at `../wolf.mp4` next to this folder, which is not
included: use any clip of your own, or start from the Studio Home's starter pack.

<p align="center">
  <img src="docs/media/manga.webp" width="436" alt="examples/manga: ink and screentone impact frame">
  <img src="docs/media/wolf.webp" width="436" alt="examples/wolf: title behind the rotoscoped wolf, rack focus">
</p>

## Optional AI tiers

```bash
uv sync --extra all                     # + torch (CUDA / MPS / CPU): rotoscoping, depth
uv run kinetix models --download        # model weights (sha256-verified)
```

KinetixHTML is MIT ([LICENSE](LICENSE)). The roto models it downloads keep their upstream
licences: **MatAnyone2 is non-commercial** (ADR-006), SAM 2.1 and Video Depth Anything Small
are Apache-2.0. No usable GPU? `KINETIX_BROWSER_ARGS=--disable-gpu` renders on the CPU
(same picture, much slower).

## Honest caveats

- Developed and measured on one Windows 11 machine (RTX 3060 12 GB). macOS and Linux paths
  exist (VideoToolbox, VAAPI/QSV probes, MPS/CPU torch) but are not tested here.
- Export needs system Chrome or Edge: bundled Chromium has no H.264 encoder.
- The taste linter skips its beat rules when the mix has no steady pulse (speech, free-time
  music); a 100 then means "no frozen picture, flashes or unreadable type", not "on the beat".
- The examples need footage of your own at `../wolf.mp4`.

## Develop

```bash
uv run ruff check . && uv run ruff format --check . && uv run ty check && uv run pytest -n 3
```

295 tests with real browser and GPU checks, ~1.8 minutes on 3 workers. Start with
[AGENTS.md](AGENTS.md) (how we work); engine work also [ENGINE.md](ENGINE.md).
