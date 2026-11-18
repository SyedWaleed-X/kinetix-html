"""A7 stress: odd sizes and 9:16 end to end; offline with /lib missing; zombies after a kill.

Run: `uv run python bench/stress_spike.py [sizes|offline|kill]` (default: all three)

sizes    an edit with video + HTML at 1080x1920, 1279x721 and 640x360 exports; ffprobe
         must report that size (or the even size it was rounded to, said in the notes)
         and the declared frame count.
offline  KINETIX_MODELS_DIR -> an empty folder and every download pointed at a dead proxy:
         new_edit must say what is unavailable with the fix; an edit loading /lib/gsap
         must fail with an error that names the missing library.
kill     `kinetix export` of a 60 s edit is hard-killed (its own processes only, as a crash
         or a closed terminal would) mid-render; every process it started must be gone.
Prints one verdict line per check; scratch folders go under bench/media/stress/.
Subprocesses go through `subprocess`: each run needs its own environment.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORK = ROOT / "bench" / "media" / "stress"
CLIP = ROOT / "bench" / "rivals" / "media" / "clip60.mp4"
UV = shutil.which("uv") or "uv"
NL = "\n"

PAGE = """<!doctype html><meta charset="utf-8">
<style>#t {{ font: 900 {px}px/1 "Archivo"; color: #fff; padding: 20px; }}</style>
<div id="t">STRESS {w}x{h}</div>
<script src="/kinetix.js"></script>
<script>
  const k = Kinetix.edit({{ size: [{w}, {h}], fps: 30, frames: {frames} }});
  const clip = k.video('{clip}');
  const t = k.html('#t');
  k.scene('a', 0, {frames}, (s) => {{ s.draw(clip, {{ start: 0, fit: 'cover' }}); s.draw(t); }});
</script>"""


def edit(name: str, w: int, h: int, frames: int, extra_head: str = "") -> Path:
    folder = WORK / name
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    clip = Path(os.path.relpath(CLIP, folder)).as_posix()
    page = PAGE.format(w=w, h=h, frames=frames, clip=clip, px=max(24, h // 12))
    (folder / "edit.html").write_bytes((extra_head + page).encode())
    return folder


def cli(*args: str, env: dict[str, str] | None = None, timeout: float = 900) -> dict[str, object]:
    done = subprocess.run(
        [UV, "run", "kinetix", *args, "--json"], cwd=ROOT, capture_output=True, text=True,
        encoding="utf-8", errors="replace", env=env, timeout=timeout, check=False,
    )  # fmt: skip
    try:
        return json.loads(done.stdout)
    except json.JSONDecodeError:
        return {"error": (done.stderr or done.stdout).strip()[-500:], "code": done.returncode}


def probe(path: str) -> tuple[int, int, int]:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-count_packets", "-select_streams", "v:0", "-show_entries",
         "stream=width,height,nb_read_packets", "-of", "csv=p=0", path],
        capture_output=True, text=True, check=True,
    ).stdout.strip().split(",")  # fmt: skip
    return int(out[0]), int(out[1]), int(out[2])


def sizes() -> None:
    for w, h in ((1080, 1920), (1279, 721), (640, 360)):
        made = cli("export", str(edit(f"size-{w}x{h}", w, h, 60)))
        if "error" in made:
            print(f"sizes {w}x{h}: FAIL {made['error']}", flush=True)
            continue
        got = probe(str(made["path"]))
        ok = got[2] == 60 and abs(got[0] - w) <= 1 and abs(got[1] - h) <= 1
        print(f"sizes {w}x{h}: {'OK' if ok else 'FAIL'} -> {got[0]}x{got[1]}, {got[2]} frames, "
              f"{made['render_fps']} fps, notes {made['notes']}", flush=True)  # fmt: skip


def offline() -> None:
    empty = WORK / "no-models"
    shutil.rmtree(empty, ignore_errors=True)
    empty.mkdir(parents=True)
    dead = "http://127.0.0.1:9"  # nothing listens on the discard port: every fetch fails fast
    env = dict(os.environ, KINETIX_MODELS_DIR=str(empty), HTTPS_PROXY=dead, HTTP_PROXY=dead)
    shutil.rmtree(WORK / "offline-new", ignore_errors=True)
    made = cli("new-edit", str(WORK / "offline-new"), env=env, timeout=300)
    found = made.get("notes")
    notes = [str(n) for n in found] if isinstance(found, list) else [str(made.get("error"))]
    print(f"offline new_edit: {len(notes)} notes; first: {notes[0][:200]}", flush=True)
    folder = edit("offline-gsap", 640, 360, 30, '<script src="/lib/gsap.min.js"></script>' + NL)
    page = (folder / "edit.html").read_text(encoding="utf-8")
    # Make the edit actually use GSAP, as a real one would.
    page = page.replace(
        "const t = k.html('#t');", "const t = k.html('#t'); gsap.to('#t', { x: 100, duration: 1 });"
    )
    (folder / "edit.html").write_bytes(page.encode())
    failed = cli("export", str(folder), env=env, timeout=300)
    print(
        f"offline export with /lib/gsap missing: {str(failed.get('error', failed))[:400]}",
        flush=True,
    )


def tree(root: int) -> dict[int, str]:
    """Every live descendant of ``root`` -> its image name (Windows: CIM parent links).
    root 0 = every process on the machine."""
    script = (
        "Get-CimInstance Win32_Process | ForEach-Object "
        '{ "$($_.ProcessId) $($_.ParentProcessId) $($_.Name)" }'
    )
    out = subprocess.run(
        ["powershell", "-NoProfile", "-Command", script], capture_output=True, text=True, check=True
    ).stdout  # fmt: skip
    rows = [line.split(maxsplit=2) for line in out.split(NL) if line.strip()]
    parent = {int(r[0]): int(r[1]) for r in rows}
    name = {int(r[0]): r[2].strip().lower() for r in rows}
    if root == 0:
        return name
    found: set[int] = set()
    frontier = {root}
    while frontier:
        frontier = {p for p, q in parent.items() if q in frontier} - found
        found |= frontier
    return {p: name[p] for p in found}


def kill(during: str = "chrome", *, direct: bool = False) -> None:
    """``during``: "chrome" kills mid-render (proxy cached); "ffmpeg" kills mid-proxy-build
    (a fresh cache folder, so the proxy must be built first)."""
    folder = edit(f"kill-{during}", 1920, 1080, 1800)
    env = dict(os.environ)
    if during == "ffmpeg":
        home = WORK / "fresh-home"
        shutil.rmtree(home, ignore_errors=True)
        home.mkdir(parents=True)
        shutil.copyfile(ROOT / "vendor.toml", home / "vendor.toml")
        env |= {
            "KINETIX_HOME": str(home),
            "KINETIX_MODELS_DIR": str(ROOT / "models"),
            "KINETIX_VENDOR_DIR": str(ROOT / "vendor"),
        }
    # `uv run` holds its children in a Windows job object that dies with it; the venv's own
    # launcher (what an IDE or a script may call) has no such safety net: test both.
    launcher = ROOT / ".venv" / "Scripts" / "kinetix.exe"
    cmd = [str(launcher) if direct else UV, *([] if direct else ["run", "kinetix"])]
    cmd += ["export", str(folder)]
    child = subprocess.Popen(
        cmd, cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )
    seen: dict[int, str] = {}
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:  # until the process to interrupt is running
        seen |= tree(child.pid)
        if any(during in n for n in seen.values()):
            break
        time.sleep(0.3)
    time.sleep(2)
    seen |= tree(child.pid)
    # A crash: the kinetix process itself dies (uv, its launcher, python), not its tree.
    ours = [p for p, n in seen.items() if n in ("python.exe", "kinetix.exe", "uv.exe")]
    for pid in [*ours, child.pid]:
        subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True, check=False)
    time.sleep(5)
    live = tree(0)
    left = {p: n for p, n in seen.items() if p not in ours and p in live}
    started = sorted(set(seen.values()))
    print(
        f"kill during {during} ({'venv launcher' if direct else 'uv run'}): "
        f"{len(seen)} processes started ({started}); "
        f"{len(left)} alive 5 s after the kill: {sorted(set(left.values()))}",
        flush=True,
    )
    for pid in left:  # started by this spike's export: ours to clean up
        subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True, check=False)


def main() -> None:
    runs = {
        "sizes": sizes,
        "offline": offline,
        "kill": kill,
        "kill-ffmpeg": lambda: kill("ffmpeg"),
        "kill-direct": lambda: kill("chrome", direct=True),
        "kill-ffmpeg-direct": lambda: kill("ffmpeg", direct=True),
    }
    wanted = sys.argv[1:] or [*runs]
    for name in wanted:
        runs[name]()


if __name__ == "__main__":
    main()
