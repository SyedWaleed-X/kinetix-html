"""Post-effect cost: render+encode fps of a 1080p60 video edit with each toolkit effect.

Run: `uv run python bench/bench_post.py <clip>`. Prints one JSON object.

Every variant is the same edit (a clip drawn full-frame) with one post pass added, rendered
and hardware-encoded in headless Chrome. The baseline has a pass-through post so the only
difference between rows is the shader's own cost. Also saves one frame per variant to the
cache so the looks can be checked by eye.
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

from kinetix import api

FRAMES = 240
VARIANTS = {
    "baseline": "return tex(uv);",
    "dirblur_40px": "return kx_dirblur_deg(uv, 20.0, 40.0);",
    "zoomblur": "return kx_zoomblur(uv, vec2(0.5), 0.12);",
    "chroma": "return kx_chroma(uv, vec2(0.5), 0.012);",
    "halation": (
        "vec4 c = tex(uv);"
        " return vec4(c.rgb + kx_halation(uv, 0.6, 28.0, vec3(1.0, 0.45, 0.25)), 1.0);"
    ),
    "grade_vignette_grain": (
        "vec3 c = kx_grade(tex(uv).rgb, vec3(0.02, 0.0, -0.02), vec3(1.0),"
        " vec3(1.05, 1.0, 0.95), 0.8);"
        " c = kx_vignette(c, uv, 0.45, 0.6); return vec4(kx_grain(c, 0.05), 1.0);"
    ),
    "ink_halftone": (
        "vec3 c = kx_ink(tex(uv).rgb, 0.45, 0.03, 1.0);"
        " return vec4(kx_halftone(c, 9.0, 0.35), 1.0);"
    ),
    "speedlines": (
        "vec4 c = tex(uv);"
        " return vec4(mix(c.rgb, vec3(1.0), kx_speedlines(uv, vec2(0.5), 90.0, 1.0)), 1.0);"
    ),
    "full_chain": (
        "vec4 b = kx_dirblur_deg(uv, 20.0, 30.0);"
        " vec3 c = b.rgb + kx_halation(uv, 0.6, 28.0, vec3(1.0, 0.45, 0.25));"
        " c = kx_grade(c, vec3(0.02, 0.0, -0.02), vec3(1.0), vec3(1.05, 1.0, 0.95), 0.85);"
        " c = kx_vignette(c, uv, 0.4, 0.6); return vec4(kx_grain(c, 0.045), 1.0);"
    ),
}
PAGE = """<!doctype html><meta charset="utf-8">
<script src="/kinetix.js"></script>
<script>
  const k = Kinetix.edit({{ size: [1920, 1080], fps: 60, frames: {frames} }});
  const clip = k.video({clip});
  const fx = k.shader(`vec4 pixel(vec2 uv) {{ {body} }}`);
  k.scene('a', 0, {frames}, (s) => {{ s.draw(clip); s.post(fx); }});
</script>"""


def main() -> None:
    clip = Path(sys.argv[1]).resolve()
    report: dict[str, object] = {"size": "1920x1080", "frames": FRAMES}
    with tempfile.TemporaryDirectory() as tmp:
        for name, body in VARIANTS.items():
            folder = Path(tmp) / name
            folder.mkdir()
            page = PAGE.format(frames=FRAMES, clip=json.dumps(str(clip)), body=body)
            (folder / "edit.html").write_text(page, encoding="utf-8")
            result = api.export(str(folder), bitrate_mbps=12.0)
            shot = api.render_frames(str(folder), "100")
            report[name] = {"render_fps": result.render_fps, "frame": shot.path}
            print(name, result.render_fps, file=sys.stderr, flush=True)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
