"""Planning benchmark: how long to compute every segment's cache key for a long edit?

Run: `uv run python bench/bench_plan.py <clip> [minutes]`. Prints one JSON object.

Planning runs each frame's scene callbacks and hashes the recorded draw commands, without
rendering. It runs on every export that follows a file change, so it bounds how fast a
re-edit of a long video can be. The edit here has what a real one has per frame: a video
layer through a shader, a DOM layer whose text changes each second, and a post pass.
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

from kinetix import export, project

PAGE = """<!doctype html><meta charset="utf-8">
<style>#label {{ width: 600px; font: 700 80px/1 sans-serif; color: #fff; }}</style>
<div id="label">0</div>
<script src="/kinetix.js"></script>
<script>
  const K = Kinetix;
  const k = K.edit({{ size: [1920, 1080], fps: 60, frames: {frames} }});
  const clip = k.video({clip});
  const label = k.html('#label');
  const look = k.shader('uniform float gain; vec4 pixel(vec2 uv) {{ return tex(uv) * gain; }}');
  const post = k.shader(`uniform float v;
    vec4 pixel(vec2 uv) {{ return tex(uv) * (1.0 - v * distance(uv, vec2(0.5))); }}`);
  for (let i = 0; i < {frames} / 600; i++) {{
    k.scene('shot' + i, i * 600, (i + 1) * 600, (s) => {{
      label.el.textContent = String(Math.floor(s.globalFrame / 60));
      s.draw(clip, {{ scale: K.key(s.frame, [[0, 1], [599, 1.1, 'inOutCubic']]), shader: look,
                     uniforms: {{ gain: 0.9 + 0.1 * K.random(i) }} }});
      s.draw(label, {{ x: K.key(s.frame, [[0, -300], [20, 500, 'outExpo']]), y: 900 }});
      s.post(post, {{ v: 0.4 }});
    }});
  }}
</script>"""


def main() -> None:
    clip = Path(sys.argv[1]).resolve()
    minutes = float(sys.argv[2]) if len(sys.argv) > 2 else 20.0
    frames = int(minutes * 60 * 60)
    with tempfile.TemporaryDirectory() as tmp:
        (Path(tmp) / "edit.html").write_text(
            PAGE.format(frames=frames, clip=json.dumps(str(clip))), encoding="utf-8"
        )
        edit = project.locate(Path(tmp))
        script = """() => {
          const started = performance.now();
          const plan = window.__kinetix.plan(120);
          return { ms: performance.now() - started, segments: plan.segments.length };
        }"""
        with export.opened(edit) as (page, browser, info):
            first = page.evaluate(script)
            second = page.evaluate(script)
    report = {
        "frames": info["frames"],
        "minutes": minutes,
        "segments": first["segments"],
        "plan_ms": round(first["ms"]),
        "plan_ms_warm": round(second["ms"]),
        "microseconds_per_frame": round(second["ms"] * 1000 / frames, 1),
        "browser": browser,
    }
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
