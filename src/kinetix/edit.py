"""Build the single self-contained edit.html: TIMELINE + shaders + engine, no external files."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from kinetix import assets
from kinetix.assets import VideoAsset
from kinetix.timeline import SHADER_DIR, Timeline, shader_uniforms

ENGINE_JS = Path(__file__).parent / "engine" / "engine.js"

_PAGE = """<!doctype html>
<html lang="en">
<meta charset="utf-8">
<title>KinetixHTML edit</title>
<style>
  html, body {{ margin: 0; height: 100%; background: #0b0b0c; color: #c9c9c4; overflow: hidden;
    font: 12px/1 ui-monospace, "Cascadia Mono", Menlo, monospace; }}
  body {{ display: grid; grid-template-rows: 1fr auto; }}
  #stage {{ max-width: 100%; max-height: 100%; margin: auto; display: block; min-height: 0; }}
  #bar {{ display: flex; gap: 14px; align-items: center; padding: 10px 14px; }}
  #scrub {{ flex: 1; accent-color: #c9c9c4; }}
  #toggle {{ all: unset; cursor: pointer; width: 5ch; }}
  #readout {{ white-space: pre; font-variant-numeric: tabular-nums; }}
</style>
<canvas id="stage"></canvas>
<div id="bar">
  <button id="toggle">play</button>
  <input id="scrub" type="range" min="0" value="0" step="1">
  <span id="readout"></span>
</div>
<script>
const TIMELINE = {timeline};
const ASSETS = {assets};
const SHADERS = {shaders};
</script>
<script>
{engine}
</script>
</html>
"""


def _embed(data: object) -> str:
    # "</" inside a <script> would end the element early if a string ever contained it.
    return json.dumps(data, separators=(",", ":")).replace("</", "<\\/")


def _shaders() -> dict[str, dict[str, object]]:
    uniforms = shader_uniforms()
    return {
        name: {
            "uniforms": list(uniforms[name]),
            "source": (SHADER_DIR / f"{name}.glsl").read_text(encoding="utf-8"),
        }
        for name in uniforms
    }


def engine_hash() -> str:
    """Hash of everything that turns a timeline into pixels: the engine and every shader.

    It is part of each export segment's cache key, so changing engine code can never be
    answered with segments rendered by the old engine.
    """
    digest = hashlib.sha256(ENGINE_JS.read_bytes())
    for file in sorted(SHADER_DIR.glob("*.glsl")):
        digest.update(file.name.encode("utf-8"))
        digest.update(file.read_bytes())
    return digest.hexdigest()


def build(timeline: Timeline, resolved: dict[str, VideoAsset] | None = None) -> str:
    """Return the complete edit.html document for ``timeline``.

    Code, shaders and the timeline are inlined. Footage cannot be, so video assets are
    referenced as `assets/<proxy>` and must be served by `kinetix.serve` with
    `assets.mounts()` (which `kinetix preview` and the exporter do).
    """
    if resolved is None:
        resolved = assets.resolve(timeline)
    return _PAGE.format(
        timeline=_embed(timeline.raw),
        assets=_embed(assets.manifest(resolved)),
        shaders=_embed(_shaders()),
        engine=ENGINE_JS.read_text(encoding="utf-8"),
    )
