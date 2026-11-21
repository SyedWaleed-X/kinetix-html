# KinetixHTML

A local-first video editor where **an edit is code**. Drop clips in a folder; an AI agent
(or you) sees the footage — shots, beats, drops, depth, subjects — writes an `edit.html` in
HTML, CSS, JS and GLSL (GSAP, CSS animations, three.js and Lottie included), looks at its own
frames, and exports a GPU-rendered MP4. Only the parts that changed re-render.

What it does today (RTX 3060 numbers, see `ARCHITECTURE.md`):
- Ingest a 20-minute clip in ~76 s: cuts, motion, optical flow, impacts, tempo, beats,
  drops, optional word timestamps, and a contact sheet to look at.
- Render ordinary web motion frame-exact: the runtime owns time, so GSAP timelines, CSS
  `@keyframes`, `element.animate()`, rAF loops and `Math.random` all follow the frame.
- A built-in type library: 13 open-license families (Archivo, Mona Sans, Fraunces,
  Instrument Serif, Big Shoulders, JetBrains Mono, ...) usable by name, variable axes included.
- Cinematic tools as shader functions: motion blur, zoom punch, halation, grain, grading,
  manga ink, rack focus and depth fog from a depth pass, type behind a rotoscoped subject.
- Export at ~180 fps (1080p), re-export a one-line change in under a second, export a full
  20-minute edit in ~4.5 minutes.

## Quick start (any machine, no GPU required)

Needs [uv](https://docs.astral.sh/uv/), git, ffmpeg, and Chrome or Edge.

```bash
uv sync                      # core tier: seconds, no torch
uv run kinetix doctor        # what your machine supports, with 1-line fixes
uv run kinetix setup-vendor  # pinned web libraries (GSAP, three.js, Lottie, anime.js) + fonts
```

## Use it (humans: CLI · agents: MCP — same functions, same JSON)

```bash
uv run kinetix ingest clips/                       # every clip analysed + contact sheets
uv run kinetix draft clips/                        # first-draft edit cut to the music (< 1 s)
uv run kinetix analyze clip.mp4 --start 0 --end 900 --json   # exact beats/shots for a section
uv run kinetix inspect-frames clip.mp4 "40-60:4,90"          # look at frames as one grid
uv run kinetix new-edit my-edit                    # scaffold edit.html
uv run kinetix preview my-edit                     # live player with audio
uv run kinetix studio my-draft                     # player + timeline: S split, X delete, drag to roll
uv run kinetix render-frames my-edit 120           # one frame as PNG (a list: one grid)
uv run kinetix export my-edit                      # GPU render to MP4; re-run after edits
uv run kinetix review my-edit                      # score 0-100 + timed fixes + sheet + map
uv run kinetix captions talk.mp4 --out my-edit/captions.json  # what is said, as caption phrases
uv run kinetix watch my-edit                       # re-export on every save (warm browser)
uv run kinetix rotoscope clip.mp4 "0.5,0.4" --start 0 --end 200   # alpha matte (roto tier)
uv run kinetix depth clip.mp4                      # steady depth video (roto tier)
uv run kinetix mcp                                 # MCP over stdio (or --http --port 8765)
```

Agents: read `SKILL.md` first. Claude Code: `claude mcp add kinetix -- uv run kinetix mcp`.
Examples: `examples/opener` (GSAP/CSS titles behind a rotoscoped subject), `examples/wolf`,
`examples/montage` (three clips cut to music), `examples/velocity` (speed ramps on the beat,
whip / zoom-through / luma-wipe transitions), `examples/captions` (word-timed kinetic
captions; the picture reacts to the words).

No usable GPU, or a driver that crashes Chrome? `KINETIX_BROWSER_ARGS=--disable-gpu` renders
on the CPU (same picture; exports say how slow and what to cut).

## Optional AI tiers

```bash
uv sync --extra roto    # torch (CUDA/MPS/CPU): rotoscoping, depth
uv sync --extra audio   # librosa beats + faster-whisper transcription
uv sync --extra all
uv run kinetix models --from <folder>   # reuse weights you already have (sha256-verified)
uv run kinetix models --download        # or download them
```

The `roto` tier uses research models under **non-commercial licenses** (`DECISIONS.md` ADR-006).

## Develop

```bash
uv run ruff check . && uv run ruff format --check . && uv run ty check && uv run pytest -n 3
```

Docs: `AGENTS.md` (rules + how we work) · `ARCHITECTURE.md` · `DECISIONS.md` · `PLAN.md` ·
`SKILL.md` (the editing skill) · `HANDOFF.md` (current state)
