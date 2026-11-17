"""Chaos: kill an export mid-render, export again, and check what the resume produced.

The risk is a segment half-uploaded when the process died being served from cache as if
complete. Run: uv run python bench/chaos_kill_spike.py [seconds-before-kill]
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CLIP = ROOT / "examples" / "montage" / "clips" / "example_dance.mp4"
EDIT = """<!doctype html><meta charset="utf-8"><script src="/kinetix.js"></script><script>
  const k = Kinetix.edit({ size: [1920, 1080], fps: 60, frames: 1800 });
  const clip = k.video('clip.mp4');
  const fx = k.shader(`uniform float t; vec4 pixel(vec2 uv) {
    vec3 c = kx_grade(tex(uv).rgb, vec3(0.0), vec3(1.0), vec3(1.0), 0.5 + 0.5 * sin(t));
    return vec4(kx_grain(c, SEED), 1.0); }`);
  k.scene('a', 0, 1800, (s) =>
    s.draw(clip, { frame: s.frame % 130, shader: fx, uniforms: { t: s.t } }));
</script>"""


def export(edit: Path) -> subprocess.Popen[str]:
    return subprocess.Popen(  # our own CLI, fixed arguments
        ["uv", "run", "kinetix", "export", str(edit), "--json"],
        cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )  # fmt: skip


def kill_tree(process: subprocess.Popen[str]) -> None:
    # The export's own process tree only (uv -> python -> chrome): never other processes.
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)],
                       capture_output=True, check=False)  # fmt: skip
    else:
        process.kill()
    process.wait()


def frames_in(path: Path) -> int:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-count_frames", "-select_streams", "v:0",
         "-show_entries", "stream=nb_read_frames", "-of", "csv=p=0", str(path)],
        capture_output=True, text=True, check=True,
    )  # fmt: skip
    return int(out.stdout.strip() or 0)


def main(wait_s: float) -> None:
    edit = Path(tempfile.mkdtemp(prefix="kinetix-kill-")) / "edit"
    edit.mkdir()
    shutil.copyfile(CLIP, edit / "clip.mp4")
    # A fresh grain amount per run: identical content would come straight from the cache
    # and the "killed" export would already be finished (the first version measured that).
    seed = f"{0.04 + (time.time_ns() % 10_000) * 1e-6:.6f}"
    (edit / "edit.html").write_text(EDIT.replace("SEED", seed), encoding="utf-8")
    first = export(edit)
    time.sleep(wait_s)
    kill_tree(first)
    print(f"killed after {wait_s}s (exit {first.returncode})")
    started = time.perf_counter()
    second = export(edit)
    out, err = second.communicate(timeout=600)
    if second.returncode != 0:
        print("resume FAILED:", err.strip()[-600:])
        return
    made = json.loads(out)
    print(f"resume: {made['segments_rendered']}/{made['segments']} segments rendered, "
          f"{made['frames']} frames, {time.perf_counter() - started:.1f}s")  # fmt: skip
    decoded = frames_in(Path(made["path"]))
    print(f"decoded frames: {decoded} (expected 1800)")


if __name__ == "__main__":
    main(float(sys.argv[1]) if len(sys.argv) > 1 else 6.0)
