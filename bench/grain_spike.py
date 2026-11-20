"""Spike (ADR-070 Revisit): how much film grain survives the export's H.264, by grain size?

A 2 s 1080p60 edit: mid-grey with four grain variants side by side, each at the same
strength (amount 0.12, pre-encode std 0.12 * 0.289 = 0.035 at mid-grey):
  a 1 px      kx_grain today: one hash per pixel
  b 2 px      one hash per 2x2 block
  c 2 px soft value noise on a 2 px lattice, smoothly interpolated
  d 3 px soft the same on a 3 px lattice
Exported at 12 and 24 Mbps; per quadrant, the temporal noise (std of frame t - t+1, / sqrt 2:
static structure cancels) relative to the pre-encode std = how much survives.

    uv run python bench/grain_spike.py
"""

import subprocess
import tempfile
from pathlib import Path

import numpy as np

from kinetix import api

PAGE = """<!doctype html><meta charset="utf-8"><script src="/kinetix.js"></script><script>
  const k = Kinetix.edit({ size: [1920, 1080], fps: 60, frames: 120 });
  const grain = k.shader(`
    float lattice(vec2 p, float cell, vec2 jump) {
      vec2 q = p / cell, i = floor(q), f = q - i;
      f = f * f * (3.0 - 2.0 * f);
      float a = kx_hash(i + jump), b = kx_hash(i + vec2(1.0, 0.0) + jump);
      float c = kx_hash(i + vec2(0.0, 1.0) + jump), d = kx_hash(i + vec2(1.0, 1.0) + jump);
      return mix(mix(a, b, f.x), mix(c, d, f.x), f.y);
    }
    vec4 pixel(vec2 uv) {
      vec2 jump = vec2(kx_hash(vec2(frame, 7.0)), kx_hash(vec2(3.0, frame))) * 917.0;
      vec2 p = gl_FragCoord.xy;
      float n;
      if (uv.x < 0.25) n = kx_hash(floor(p) + jump) - 0.5;
      else if (uv.x < 0.5) n = kx_hash(floor(p / 2.0) + jump) - 0.5;
      // value noise has a smaller spread than uniform noise: scaled to the same std
      else if (uv.x < 0.75) n = (lattice(p, 2.0, jump) - 0.5) * 1.6;
      else n = (lattice(p, 3.0, jump) - 0.5) * 1.6;
      return vec4(vec3(0.5 + n * 0.12), 1.0);
    }`);
  k.scene('g', 0, 120, (s) => s.fill(grain));
</script>"""

PRE = 0.12 * 0.2887


def temporal_noise(video: Path) -> list[float]:
    cmd = ["ffmpeg", "-v", "error", "-i", str(video), "-vf", "format=gray"]
    raw = subprocess.run([*cmd, "-f", "rawvideo", "-"], capture_output=True, check=True).stdout
    frames = np.frombuffer(raw, np.uint8).reshape(-1, 1080, 1920).astype(np.float32) / 255
    diff = (frames[30:90] - frames[31:91]) / np.sqrt(2)
    quarter = 1920 // 4
    columns = [slice(q * quarter + 40, (q + 1) * quarter - 40) for q in range(4)]
    return [float(diff[:, 200:880, c].std()) for c in columns]


def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        (folder / "edit.html").write_text(PAGE, encoding="utf-8")
        for mbps in (12.0, 24.0):
            out = api.export(str(folder), out=str(folder / f"g{mbps:.0f}.mp4"), bitrate_mbps=mbps)
            kept = [n / PRE for n in temporal_noise(Path(out.path))]
            names = ("1 px", "2 px", "2 px soft", "3 px soft")
            shown = "  ".join(f"{n} {k:5.1%}" for n, k in zip(names, kept, strict=True))
            print(f"{mbps:4.0f} Mbps: {shown}")


if __name__ == "__main__":
    main()
