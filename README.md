# KinetixHTML

**A local-first video editor where an edit is code.** Drop clips in a folder and get a
first cut on the beat in seconds; open it in a keyboard-first Studio, or let an AI agent
(MCP) look at the frames, patch the timeline and export, through the same functions. Every
edit is an `edit.html` (HTML, CSS, JS, GLSL; GSAP, three.js and Lottie included), rendered
frame-exact on your GPU, and only the parts that changed re-render.

No cloud, no account, no API keys.

## Start (2 commands)

Needs [uv](https://docs.astral.sh/uv/getting-started/installation/),
[ffmpeg](https://ffmpeg.org/download.html) on your PATH, and Chrome or Edge.

```bash
git clone https://github.com/SyedWaleed-X/kinetix-html && cd kinetix-html
uv sync --extra audio      # the editor + beat detection (no torch)
uv run kinetix studio      # opens the Studio Home in your browser
```

Or double-click **`KinetixStudio.bat`** (Windows) / **`KinetixStudio.command`** (macOS).

The Home lists your edits and the examples, browses to a clips folder (videos plus one
music track), and makes a draft: 16:9 or 9:16, an optional style clip to copy pacing and
colour from, or **three takes** (tight / on the beat / long takes) on one comparison sheet.
Open any edit in the Studio, export an MP4. No clips? **Download a free starter pack**
(public-domain shots and music from Wikimedia Commons) from the same page.

`uv run kinetix doctor` says what your machine supports, with one-line fixes.

## Fast, measured

One composition (a graded 1080p30 clip, an animated title, a per-frame DOM progress bar)
rendered by three tools' own CLIs on one machine (RTX 3060, Windows 11), frame-exact on
every frame for all three. Full method, versions and caveats: [BENCHMARKS.md](BENCHMARKS.md).

| 60 s edit, 1080p30 | cold | full re-render | change one fade |
|---|---|---|---|
| **KinetixHTML** | **19.2 s** | **13.2-13.6 s** | **3.1 s** (2 of 60 segments) |
| HyperFrames 0.9.9 | 134.2 s | 122.4 s | 123.3 s |
| Remotion 4.0.540 | 261.7 s | 244.3 s | 240.6 s |

Like for like, 5.6-9x faster than HyperFrames and 11-18x faster than Remotion on that
machine; after a change, KinetixHTML re-renders only the 1-second segments whose draw
commands changed. One machine, one composition: rerun `bench/rivals/run.py` before quoting.

## What it does

- **Drafts that sound like an editor cut them**: cuts on beats, every drop a cut that hits,
  speed ramps, whips only where the footage moves, flow-based slow motion, a voice moment
  with the music ducked under the words, procedural sound effects, a title kept off faces.
- **Vertical from horizontal**: 9:16 drafts follow faces (else the subject) per shot;
  drag the crop window by hand in the Studio (C).
- **Steal a look**: `style=<clip>` takes a reference's pacing, palette, contrast and saturation.
- **Type behind the subject, rack focus through fog**: rotoscope (SAM 2.1 + MatAnyone2)
  and depth (Video Depth Anything) as cached passes; click the subject in the Studio (O).
- **Web motion, frame-exact**: the runtime owns time, so GSAP timelines, CSS `@keyframes`,
  `element.animate()`, rAF loops and `Math.random` all follow the frame.
- **A review loop**: `review` exports only what changed, runs a taste linter (rhythm, dead
  drops, flashes, contrast, type over faces) and returns one sheet of the frames that matter.
- **Free stock, zero keys**: `kinetix fetch` searches Wikimedia Commons (video, photos,
  sound), the Internet Archive (public-domain films) and Openverse; CC0 / public domain
  only, every file credited in `CREDITS.txt`. Pexels, Pixabay and Freesound keys are optional
  upgrades (`resources.md`).
- **Fast**: ~180 fps 1080p export, a one-line change re-exported in under a second, a
  20-minute edit in ~4 minutes, a 20-minute clip ingested in ~70 s.

## The Studio (for people)

The edit's own player over a Canvas timeline. Space play, J/K/L shuttle, S split, X delete,
drag a cut edge to roll, E speed curves and effects, A apply to many cuts at once, R review
(findings show as markers, F jumps to them), N leaves a note for the agent, Ctrl+Z undo.
Every change is a logged JSON Patch on `timeline.json`: the same ops an agent sends, so a
person and an agent can edit the same cut at the same time.

## Agents (MCP)

```bash
claude mcp add kinetix -- uv run kinetix mcp       # stdio; or: uv run kinetix mcp --http --port 8765
```

19 tools, each one typed Python function that is also a CLI command (`--json`). The loop an
agent runs: `draft` -> `review` (read the sheet) -> `patch` -> `review` -> `export`.
`SKILL.md` is the editing skill: the SDK and the craft rules.

## CLI

```bash
uv run kinetix draft clips/ --aspect 9:16          # first cut, written to clips-draft/
uv run kinetix draft clips/ --takes 3              # three paces + compare.png to choose from
uv run kinetix review clips-draft                  # export changed segments, lint, one sheet
uv run kinetix studio clips-draft                  # the Studio on one edit
uv run kinetix export clips-draft                  # out.mp4
uv run kinetix fetch clips/ --query "ocean waves"  # free stock (then --id <hit> to download)
uv run kinetix new-edit my-edit                    # an empty edit.html to write by hand
uv run kinetix --help                              # everything else
```

## Examples

`examples/` holds hand-written edits: `manga` (inked screentone panels, impact frames,
speed lines, onomatopoeia behind the subject), `opener` and `wolf` (titles behind a
rotoscoped subject, rack focus), `velocity` (speed ramps and transitions on the beat),
`montage`, `captions` (word-timed kinetic captions). They are written over a clip at
`../wolf.mp4` next to this folder (any clip works; the mattes come from
`kinetix rotoscope`, see each file's header), so they need footage of your own. The Studio
Home's starter pack is the zero-footage way in.

## Optional AI tiers

```bash
uv sync --extra all                     # + torch (CUDA / MPS / CPU): rotoscoping, depth
uv run kinetix models --download        # model weights (sha256-verified)
```

The roto and depth models are research releases under **non-commercial licenses**
(`DECISIONS.md`, ADR-006). Everything else (the editor, the drafts, the libraries in `/lib`,
the 13 type families) is free for commercial use. No usable GPU?
`KINETIX_BROWSER_ARGS=--disable-gpu` renders on the CPU (same picture, slower).

## Develop

```bash
uv run ruff check . && uv run ruff format --check . && uv run ty check && uv run pytest -n 3
```

~300 tests with real browser and GPU checks, ~1.5 minutes. Read `AGENTS.md` (how we work),
`ARCHITECTURE.md`, `DECISIONS.md` (every decision with its measurement) and `PLAN.md`.
