"""One composition, three renderers: writes the same edit for KinetixHTML, HyperFrames and
Remotion (BENCHMARKS.md, PLAN A7).

Run: `uv run python bench/rivals/make.py <seconds> [fade frames] [title]`

The edit: bench/rivals/media/clip60.mp4 (1920x1080, 30 fps) played frame for frame from its
start, graded `saturate(1.25) contrast(1.1)` (CSS semantics; KinetixHTML implements the
same matrix and formula in GLSL), a 120 px Archivo title that rises in over frames 0-30
(cubic out) and fades over the last `fade` frames (30; the one-change benchmark edits
it), and a progress bar whose width changes on every
frame (DOM that must be re-captured each frame). Output 1920x1080, 30 fps, H.264 12 Mbit/s.
Media and the font are hard-linked into each project; GSAP is the pinned local copy.
"""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
CLIP = HERE / "media" / "clip60.mp4"
FONT = ROOT / "models" / "fonts" / "Archivo_wdth-wght.ttf"
GSAP = ROOT / "models" / "libs" / "gsap.min.js"
FPS, WIDTH, HEIGHT = 30, 1920, 1080


def link(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        return
    try:
        os.link(source, target)
    except OSError:
        shutil.copy2(source, target)


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))  # LF on every platform


STYLE = """
  @font-face { font-family: "BenchFont"; src: url("FONT_URL"); font-weight: 100 900; font-stretch: 62% 125%; }
  #title { position: absolute; left: 120px; top: 760px; font: 900 120px/1 "BenchFont";
    color: #fff; letter-spacing: -0.02em; white-space: nowrap; }
  #bar { position: absolute; left: 0; bottom: 0; height: 12px; background: #ffcc00; }
"""


def kinetix(frames: int, fade: int, title: str) -> None:
    folder = HERE / "kinetix"
    style = STYLE.replace(
        '"BenchFont"; src: url("FONT_URL")', '"BenchFont"; src: url("Archivo.ttf")'
    )
    link(FONT, folder / "Archivo.ttf")
    write(
        folder / "edit.html",
        f"""<!doctype html>
<meta charset="utf-8">
<style>{style}
  #stage {{ width: {WIDTH}px; height: {HEIGHT}px; position: relative; }}
</style>
<div id="stage"><div id="title">{title}</div><div id="bar"></div></div>
<script src="/kinetix.js"></script>
<script>
  const K = Kinetix;
  const FRAMES = {frames};
  const k = K.edit({{ size: [{WIDTH}, {HEIGHT}], fps: {FPS}, frames: FRAMES }});
  const clip = k.video('../media/clip60.mp4');
  const stage = k.html('#stage');
  const title = document.querySelector('#title'), bar = document.querySelector('#bar');
  // CSS saturate(1.25) then contrast(1.1), exactly as the filter spec defines them (sRGB).
  const grade = k.shader(`
    vec4 pixel(vec2 uv) {{
      vec3 c = tex(uv).rgb;
      float s = 1.25;
      mat3 sat = mat3(0.213 + 0.787 * s, 0.213 - 0.213 * s, 0.213 - 0.213 * s,
                      0.715 - 0.715 * s, 0.715 + 0.285 * s, 0.715 - 0.715 * s,
                      0.072 - 0.072 * s, 0.072 - 0.072 * s, 0.072 + 0.928 * s);
      c = clamp(sat * c, 0.0, 1.0);
      c = clamp((c - 0.5) * 1.1 + 0.5, 0.0, 1.0);
      return vec4(c, 1.0);
    }}`);
  k.scene('all', 0, FRAMES, (s) => {{
    const f = s.frame;
    s.draw(clip, {{ start: 0, shader: grade }});
    const enter = K.key(f, [[0, 0], [30, 1, 'outCubic']]);
    const leave = K.key(f, [[FRAMES - {fade}, 1], [FRAMES - 1, 0]]);
    title.style.opacity = String(Math.min(enter, leave));
    title.style.transform = `translateY(${{80 * (1 - enter)}}px)`;
    bar.style.width = `${{(f / (FRAMES - 1)) * 100}}%`;
    s.draw(stage);
  }});
</script>
""",
    )


def hyperframes(frames: int, fade: int, title: str) -> None:
    folder = HERE / "hyperframes" / "proj"
    seconds = frames / FPS
    link(CLIP, folder / "assets" / "clip60.mp4")
    link(FONT, folder / "assets" / "Archivo.ttf")
    link(GSAP, folder / "assets" / "gsap.min.js")
    style = STYLE.replace("FONT_URL", "assets/Archivo.ttf")
    write(
        folder / "index.html",
        f"""<!doctype html>
<html lang="en">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width={WIDTH}, height={HEIGHT}" />
    <script src="assets/gsap.min.js"></script>
    <style>
      * {{ margin: 0; padding: 0; box-sizing: border-box; }}
      html, body {{ width: {WIDTH}px; height: {HEIGHT}px; overflow: hidden; background: #000; }}
      #root {{ position: relative; width: 100%; height: 100%; }}
      #v {{ position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover;
        filter: saturate(1.25) contrast(1.1); }}
      {style}
    </style>
  </head>
  <body>
    <div id="root" data-composition-id="main" data-start="0" data-duration="{seconds}"
      data-width="{WIDTH}" data-height="{HEIGHT}">
      <video id="v" class="clip" src="assets/clip60.mp4" data-start="0" data-duration="{seconds}"
        data-media-start="0" data-track-index="0" playsinline muted></video>
      <div id="title" class="clip" data-start="0" data-duration="{seconds}" data-track-index="1">{title}</div>
      <div id="bar" class="clip" data-start="0" data-duration="{seconds}" data-track-index="2"></div>
    </div>
    <script>
      const tl = gsap.timeline({{ paused: true }});
      tl.fromTo("#title", {{ opacity: 0, y: 80 }}, {{ opacity: 1, y: 0, duration: 1, ease: "power3.out" }}, 0);
      tl.to("#title", {{ opacity: 0, duration: {fade / FPS}, ease: "none" }}, {seconds - fade / FPS});
      tl.fromTo("#bar", {{ width: "0%" }}, {{ width: "100%", duration: {seconds}, ease: "none" }}, 0);
      window.__timelines["main"] = tl;
      tl.seek(0);
    </script>
  </body>
</html>
""",
    )


def remotion(frames: int, fade: int, title: str) -> None:
    folder = HERE / "remotion"
    link(CLIP, folder / "public" / "clip60.mp4")
    link(FONT, folder / "public" / "Archivo.ttf")
    write(
        folder / "src" / "index.ts",
        """import { registerRoot } from "remotion";
import { Root } from "./Root";
registerRoot(Root);
""",
    )
    write(
        folder / "src" / "Root.tsx",
        f"""import React from "react";
import {{ Composition }} from "remotion";
import {{ Bench }} from "./Bench";
export const Root: React.FC = () => (
  <Composition id="Bench" component={{Bench}} durationInFrames={{{frames}}} fps={{{FPS}}}
    width={{{WIDTH}}} height={{{HEIGHT}}} />
);
""",
    )
    write(
        folder / "src" / "Bench.tsx",
        f"""import React from "react";
import {{ AbsoluteFill, OffthreadVideo, Easing, interpolate, staticFile, useCurrentFrame,
  useVideoConfig, delayRender, continueRender }} from "remotion";

const font = new FontFace("BenchFont", `url(${{staticFile("Archivo.ttf")}})`, {{ weight: "100 900", stretch: "62% 125%" }});
const waiting = delayRender("font");
font.load().then((f) => {{ document.fonts.add(f); continueRender(waiting); }});

export const Bench: React.FC = () => {{
  const f = useCurrentFrame();
  const {{ durationInFrames: n }} = useVideoConfig();
  const enter = interpolate(f, [0, 30], [0, 1], {{ easing: Easing.out(Easing.cubic), extrapolateRight: "clamp" }});
  const leave = interpolate(f, [n - {fade}, n - 1], [1, 0], {{ extrapolateLeft: "clamp", extrapolateRight: "clamp" }});
  return (
    <AbsoluteFill style={{{{ background: "#000" }}}}>
      <OffthreadVideo src={{staticFile("clip60.mp4")}} muted
        style={{{{ width: "100%", height: "100%", filter: "saturate(1.25) contrast(1.1)" }}}} />
      <div style={{{{ position: "absolute", left: 120, top: 760, font: '900 120px/1 "BenchFont"', color: "#fff",
        letterSpacing: "-0.02em", whiteSpace: "nowrap", opacity: Math.min(enter, leave),
        transform: `translateY(${{80 * (1 - enter)}}px)` }}}}>{title}</div>
      <div style={{{{ position: "absolute", left: 0, bottom: 0, height: 12, background: "#ffcc00",
        width: `${{(f / (n - 1)) * 100}}%` }}}} />
    </AbsoluteFill>
  );
}};
""",
    )


def main() -> None:
    seconds = float(sys.argv[1]) if len(sys.argv) > 1 else 10.0
    fade = int(sys.argv[2]) if len(sys.argv) > 2 else 30
    title = sys.argv[3] if len(sys.argv) > 3 else "KINETIX BENCH"
    frames = round(seconds * FPS)
    kinetix(frames, fade, title)
    hyperframes(frames, fade, title)
    remotion(frames, fade, title)
    print(f"wrote {frames} frames, fade {fade}, title {title!r}")


if __name__ == "__main__":
    main()
