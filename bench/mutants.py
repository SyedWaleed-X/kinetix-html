"""Mutation check (F-46): do the tests notice a broken formula, and for the right reason?

Run: `uv run python bench/mutants.py [name ...]` (~4 min for all). Each mutant is one line
changed in a COPY of src/ (the repo is never touched); the copy is first on PYTHONPATH. A mutant
is KILLED only when the named test fails on its own assertion (`why` matches the failure) AND
the control tests still pass: a mutant that breaks everything (a syntax error, a missing file, a
browser that will not start) proves nothing about the formula and is reported WRONG REASON.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS = "kinetix/runtime/kinetix.js"
PIXELS = "tests/test_pixel_truth.py"
BROKEN = "tests/test_artefact.py"
CONTROL = f"{PIXELS}::test_the_export_holds_the_picture_render_frames_shows"


@dataclass(frozen=True, slots=True)
class Mutant:
    name: str
    old: str
    new: str
    test: str
    why: str = r"^E +(AssertionError|assert)"  # regex on the failing test's own error lines
    file: str = JS


MUTANTS = [
    # The six that survived nine render/audio test files on 2026-11-25.
    Mutant("screen is add", "screen: [gl.ONE, gl.ONE_MINUS_SRC_COLOR]", "screen: [gl.ONE, gl.ONE]",
           f"{PIXELS}::test_blend_modes[screen]", r"array\(\["),
    Mutant("multiply ignores alpha", "multiply: [gl.DST_COLOR, gl.ONE_MINUS_SRC_ALPHA]",
           "multiply: [gl.DST_COLOR, gl.ZERO]", f"{PIXELS}::test_blend_modes[multiply]",
           r"array\(\["),
    Mutant("opacity squared", "outColor = pixel(uv) * opacity; }`;",
           "outColor = pixel(uv) * opacity * opacity; }`;", f"{PIXELS}::test_opacity_is_linear"),
    Mutant("rotation sign", "r = (rotationDeg * Math.PI)", "r = -(rotationDeg * Math.PI)",
           f"{PIXELS}::test_rotation_is_clockwise_degrees"),
    Mutant("contain is cover", "fit === 'contain' ? Math.min(sx, sy)",
           "fit === 'contain' ? Math.max(sx, sy)", f"{PIXELS}::test_fit[contain]", r"array\(\["),
    Mutant("outCubic squared", "outCubic: (t) => 1 - (1 - t) ** 3",
           "outCubic: (t) => 1 - (1 - t) ** 2",
           f"{PIXELS}::test_easings_have_their_published_values", r"0\.578125"),
    # The five that died then (the edge fade for a wrong reason).
    Mutant("video frame off by one", "const k = start + Math.floor((localFrame",
           "const k = start + 1 + Math.floor((localFrame",
           "tests/test_edit.py::test_video_layer_is_frame_exact_and_audio_is_muxed"),
    Mutant("texture pool evicts the newest", "(a.used <= b.used ? a : b)",
           "(a.used > b.used ? a : b)",
           f"{PIXELS}::test_an_echo_draws_four_different_frames_of_one_clip"),
    Mutant("DOM layer never re-uploaded", "if (content !== r.uploaded && !stale",
           "if (r.uploaded === null && !stale",
           f"{PIXELS}::test_a_changed_dom_layer_is_uploaded_again", r"array\(\["),
    Mutant("shake jumps", "return (a + (b - a) * s) * amount;", "return a * amount;",
           "tests/test_toolkit.py", "shake must glide"),
    Mutant("no edge fade", 'trim += f",afade=t=in:d={EDGE_FADE_S}"', 'trim += ""',
           "tests/test_audio_mix.py::test_a_cut_into_a_waveform_is_faded_not_clicked",
           file="kinetix/export.py"),
    # V11-11's own formulas.
    Mutant("canvas upload straight",
           "uploading(r.texture, true);\n          gl.texImage2D(gl.TEXTURE_2D",
           "uploading(r.texture, false);\n          gl.texImage2D(gl.TEXTURE_2D",
           f"{PIXELS}::test_a_translucent_layer_draws_at_its_alpha[canvas2d]", r"array\(\["),
    Mutant("DOM upload straight", "uploading(r.texture, true);\n          if (r.naturalSize",
           "uploading(r.texture, false);\n          if (r.naturalSize",
           f"{PIXELS}::test_a_translucent_layer_draws_at_its_alpha[dom]", r"array\(\["),
    Mutant("lost GPU ignored", "      if (!gl.isContextLost()) return;", "      return;",
           f"{BROKEN}::test_a_lost_gpu_never_yields_a_file[warm]", r"DID NOT RAISE|Regex pattern"),
    Mutant("a blocked page is a stall", "if (late > 100) beat += late;", "",
           f"{BROKEN}::test_a_slow_compile_is_progress_not_a_stall", "export stalled"),
    Mutant("draws overlap", "done = lane.then(work)", "done = Promise.resolve().then(work)",
           f"{PIXELS}::test_a_preview_draw_never_overlaps_an_export"),
    Mutant("black is not looked for", "if max(int(drawn[f].max()) for f",
           "if 0 * max(int(drawn[f].max()) for f",
           f"{BROKEN}::test_review_of_black_video_is_zero", file="kinetix/artefact.py"),
    Mutant("the file is never compared", "if _coded_in_mp4(path) == made_of.coded:",
           "if made_of.coded:",
           f"{BROKEN}::test_review_of_black_video_is_zero", file="kinetix/artefact.py"),
    Mutant("asked-for black is a flaw", "dark.all() and not asked.all()", "dark.all()",
           f"{BROKEN}::test_a_wholly_black_declared_edit_passes", file="kinetix/artefact.py"),
]  # fmt: skip


def pytest(src: Path, test: str) -> tuple[bool, str]:
    env = {**os.environ, "PYTHONPATH": str(src)}
    cmd = [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-x", test]
    done = subprocess.run(
        cmd, cwd=ROOT, env=env, capture_output=True, text=True, encoding="utf-8",
        errors="replace", timeout=600, check=False,
    )  # fmt: skip
    return done.returncode == 0, done.stdout + done.stderr


def judge(mutant: Mutant, tmp: Path) -> str:
    src = tmp / re.sub(r"\W+", "-", mutant.name)
    shutil.copytree(ROOT / "src", src, ignore=shutil.ignore_patterns("__pycache__"))
    file = src / mutant.file
    text = file.read_bytes().decode().replace("\r\n", "\n")
    if text.count(mutant.old) != 1:
        return f"STALE        its line occurs {text.count(mutant.old)} times: update the mutant"
    file.write_bytes(text.replace(mutant.old, mutant.new).encode())
    # The copied edit must really be what runs.
    where = subprocess.run(
        [sys.executable, "-c", "import kinetix; print(kinetix.__file__)"],
        cwd=ROOT, env={**os.environ, "PYTHONPATH": str(src)}, capture_output=True, text=True,
        check=True,
    ).stdout  # fmt: skip
    if str(src) not in where:
        return f"NOT RUN      python imports {where.strip()}"
    passed, output = pytest(src, mutant.test)
    if passed:
        return "SURVIVED"
    crash = r"^E +(SyntaxError|ImportError|ModuleNotFound|NameError)|no tests ran|ERROR collecting"
    right = re.search(mutant.why, output, re.MULTILINE)
    if not right or re.search(crash, output, re.MULTILINE):
        errors = [line for line in output.splitlines() if line.startswith("E  ")][:2]
        return f"WRONG REASON {' / '.join(errors)[:160] or output[-160:]}"
    said = next(line[1:].strip() for line in output.splitlines() if line.startswith("E  "))
    control, output = pytest(src, CONTROL)
    if not control:
        return f"WRONG REASON the control test fails too: {output[-160:]}"
    return f"killed       {ascii(said)[1:90]}"


def main() -> None:
    chosen = [m for m in MUTANTS if not sys.argv[1:] or m.name in sys.argv[1:]]
    killed = 0
    for test in sorted({m.test for m in chosen} | {CONTROL}):
        passed, output = pytest(ROOT / "src", test)
        if not passed:
            raise SystemExit(f"baseline is red, nothing to learn: {test}\n{output[-800:]}")
    with tempfile.TemporaryDirectory(prefix="kinetix-mutants-", ignore_cleanup_errors=True) as tmp:
        for mutant in chosen:
            started = time.perf_counter()
            verdict = judge(mutant, Path(tmp))
            killed += verdict.startswith("killed")
            took = time.perf_counter() - started
            print(f"{mutant.name:32} {verdict}  ({took:.0f} s)", flush=True)
    print(f"{killed} of {len(chosen)} killed for the right reason")
    if killed < len(chosen):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
