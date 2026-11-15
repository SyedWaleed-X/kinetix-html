# KinetixHTML

Local-first, single-HTML, After-Effects-grade video editor + AI roto/VFX studio + zero-PNG
GPU exporter. Status: analyzer, engine with video layers, live player and GPU export work
end to end; effects, text and roto are next. See `PLAN.md`.

## Quick start (any machine, no GPU required)

Needs [uv](https://docs.astral.sh/uv/), git, ffmpeg, and Chrome or Edge.

```bash
uv sync                 # core tier: seconds, no torch
uv run kinetix doctor   # shows what your machine supports + 1-line fixes
```

## Use it (humans: CLI · agents: MCP — same functions, same JSON)

```bash
uv run kinetix analyze clip.mp4 --json     # shots, impacts, beats, drops (cached)
uv run kinetix inspect-frame clip.mp4 120  # exact frame as PNG
uv run kinetix preview examples/wolf.json  # live player (put a clip at ../wolf.mp4)
uv run kinetix export examples/hello.json  # GPU render to MP4; re-run after edits
uv run kinetix mcp                         # MCP over stdio
uv run kinetix mcp --http --port 8765      # MCP over Streamable HTTP
```

Agents: read `SKILL.md` first. Claude Code: `claude mcp add kinetix -- uv run kinetix mcp`.

## Optional AI tiers

```bash
uv sync --extra roto    # torch (CUDA/MPS/CPU), matting, tracking, depth
uv sync --extra audio   # librosa beats + faster-whisper transcription
uv sync --extra all
uv run kinetix setup-vendor                 # clone pinned research repos into vendor/
uv run kinetix models --from <folder>       # reuse weights you already have (sha256-verified)
uv run kinetix models --download            # or download them
```

The `roto` tier uses research models under **non-commercial licenses** (`DECISIONS.md` ADR-006).

## Develop

```bash
uv run ruff check . && uv run ruff format --check . && uv run ty check && uv run pytest
```

Docs: `AGENTS.md` (rules) · `ARCHITECTURE.md` · `DECISIONS.md` · `PLAN.md` · `HANDOFF.md`
