"""Chaos spike: hostile-but-real inputs through probe -> analyze -> inspect -> edit export.

Each input is made with ffmpeg; every stage reports ok / the error it raised and the
numbers that show whether it was right (frames, size, orientation). Run:
    uv run python bench/chaos_spike.py [names...]
"""

from __future__ import annotations

import shutil
import sys
import tempfile
import time
import traceback
from pathlib import Path

from kinetix import api
from kinetix.proc import run, which

BASE = "testsrc2=size={w}x{h}:rate={r}:duration={d}"
TONE = "sine=frequency=440:sample_rate=48000:duration={d}"

CASES: dict[str, list[str]] = {
    # Random frames dropped and timestamps kept: true variable frame rate, like phones.
    "vfr": ["-f", "lavfi", "-i", BASE.format(w=640, h=360, r=30, d=3),
            "-f", "lavfi", "-i", TONE.format(d=3),
            "-vf", "select='not(eq(mod(n\\,7)\\,3))*not(eq(mod(n\\,11)\\,5))'", "-fps_mode", "vfr",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest"],
    "odd_size": ["-f", "lavfi", "-i", BASE.format(w=853, h=479, r=30, d=2),
                 "-c:v", "libx264", "-pix_fmt", "yuv444p"],
    "hevc_10bit": ["-f", "lavfi", "-i", BASE.format(w=640, h=360, r=30, d=2),
                   "-c:v", "libx265", "-pix_fmt", "yuv420p10le", "-x265-params", "log-level=error"],
    # A phone held upright: landscape pixels + a 90 degree display matrix.
    "rotated": ["-f", "lavfi", "-i", BASE.format(w=640, h=360, r=30, d=2),
                "-c:v", "libx264", "-pix_fmt", "yuv420p", "-display_rotation", "90"],
    "no_audio": ["-f", "lavfi", "-i", BASE.format(w=640, h=360, r=24, d=2),
                 "-c:v", "libx264", "-pix_fmt", "yuv420p"],
    "three_frames": ["-f", "lavfi", "-i", BASE.format(w=640, h=360, r=30, d=0.1),
                     "-c:v", "libx264", "-pix_fmt", "yuv420p"],
    "vp9_webm": ["-f", "lavfi", "-i", BASE.format(w=640, h=360, r=30, d=2),
                 "-c:v", "libvpx-vp9", "-b:v", "1M", "-deadline", "realtime"],
}  # fmt: skip
SUFFIX = {"vp9_webm": ".webm"}

EDIT = """<!doctype html><meta charset="utf-8"><script src="/kinetix.js"></script><script>
  const k = Kinetix.edit({ size: [640, 360], fps: 30, frames: 30 });
  const clip = k.video('clip{suffix}');
  k.scene('a', 0, 30, (s) => s.draw(clip, { fit: 'contain' }));
</script>"""


def make(name: str, folder: Path) -> Path:
    ffmpeg = which("ffmpeg")
    if ffmpeg is None:
        raise SystemExit("needs ffmpeg")
    out = folder / f"{name}{SUFFIX.get(name, '.mp4')}"
    if name == "rotated":  # -display_rotation is an INPUT option: tag a remux of the clip
        plain = folder / "rotated_plain.mp4"
        args = CASES[name]
        result = run([ffmpeg, "-hide_banner", "-loglevel", "error", *args[:4], *args[4:8],
                      "-y", str(plain)], timeout=120)  # fmt: skip
        if not result.ok:
            raise SystemExit(result.stderr)
        result = run([ffmpeg, "-hide_banner", "-loglevel", "error", "-display_rotation", "90",
                      "-i", str(plain), "-c", "copy", "-y", str(out)], timeout=60)  # fmt: skip
    else:
        result = run([ffmpeg, "-hide_banner", "-loglevel", "error", *CASES[name], "-y", str(out)],
                     timeout=120)  # fmt: skip
    if not result.ok:
        raise SystemExit(result.stderr)
    return out


def stage(label: str, fn):  # noqa: ANN001, ANN201
    started = time.perf_counter()
    try:
        value = fn()
    except Exception as exc:  # noqa: BLE001 -- a spike reports every failure, typed or not
        kind = type(exc).__name__
        print(f"  {label:9s} FAIL {kind}: {str(exc).splitlines()[0][:150]}")
        if kind not in ("KinetixError",):
            traceback.print_exc(limit=2)
        return None
    print(f"  {label:9s} ok   {time.perf_counter() - started:5.2f}s")
    return value


def main(names: list[str]) -> None:
    folder = Path(tempfile.mkdtemp(prefix="kinetix-chaos-"))
    for name in names or list(CASES):
        print(f"== {name}")
        src = make(name, folder)
        info = stage("probe", lambda src=src: api.probe(str(src)))
        if info is not None and info.video is not None:
            v = info.video
            print(f"     {v.width}x{v.height} fps {v.fps} frames {v.frames} vfr {v.vfr} "
                  f"codec {v.codec} audio {info.audio is not None}")  # fmt: skip
        seen = stage("analyze", lambda src=src: api.analyze(str(src)))
        if seen is not None:
            print(f"     analysed frames {seen.frames} shots {seen.shot_count} notes {seen.notes}")
        shot = stage("inspect", lambda src=src: api.inspect_frames(str(src), "1"))
        if shot is not None:
            print(f"     frame {shot.width}x{shot.height}")
        edit = folder / f"edit-{name}"
        edit.mkdir()
        shutil.copyfile(src, edit / f"clip{src.suffix}")
        (edit / "edit.html").write_text(EDIT.replace("{suffix}", src.suffix), encoding="utf-8")
        made = stage("export", lambda edit=edit: api.export(str(edit), bitrate_mbps=2.0))
        if made is not None:
            print(f"     exported {made.frames} frames {made.width}x{made.height} {made.encoder}")


if __name__ == "__main__":
    main(sys.argv[1:])
