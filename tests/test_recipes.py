"""Recipes: time remaps, frame blending, beat phase and transitions land on known answers."""

from pathlib import Path
from shutil import which

import numpy as np
import pytest

from kinetix import api, eyes
from kinetix.proc import run

pytestmark = pytest.mark.slow

CLIP_FPS, CLIP_FRAMES = 30, 40


@pytest.fixture(scope="module")
def ramp_clip(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A flat gray clip whose brightness IS the frame number: luma = 16 + 5 * n."""
    ffmpeg = which("ffmpeg")
    if ffmpeg is None:
        pytest.skip("needs ffmpeg")
    out = tmp_path_factory.mktemp("ramp") / "ramp.mp4"
    spec = (
        f"nullsrc=s=320x180:r={CLIP_FPS}:d={CLIP_FRAMES / CLIP_FPS},geq=lum='16+5*N':cb=128:cr=128"
    )
    result = run(
        [
            *(ffmpeg, "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", spec),
            *("-c:v", "libx264", "-qp", "0", "-pix_fmt", "yuv420p", "-y", str(out)),
        ],
        timeout=60.0,
    )
    assert result.ok, result.stderr
    return out


PAGE = """<!doctype html><meta charset="utf-8">
<script src="/kinetix.js"></script>
<script>
  const K = Kinetix;
  const k = K.edit({{ size: [320, 180], fps: 60, frames: 120 }});
  const clip = k.video('{src}');
  {setup}
  k.scene('a', 0, 120, (s) => {{ {draw} }});
</script>"""


def level(tmp_path: Path, clip: Path, name: str, draw: str, frame: int, setup: str = "") -> float:
    folder = tmp_path / name
    folder.mkdir()
    (folder / "ramp.mp4").write_bytes(clip.read_bytes())
    page = PAGE.format(src="ramp.mp4", setup=setup, draw=draw)
    (folder / "edit.html").write_text(page, encoding="utf-8")
    shot = api.render_frame(str(folder), frame)
    return float(next(iter(eyes.gray_frames(Path(shot.path)))).astype(np.float64).mean())


def test_a_fractional_source_frame_blends_its_neighbours(ramp_clip: Path, tmp_path: Path) -> None:
    ten = level(tmp_path, ramp_clip, "ten", "s.draw(clip, { frame: 10 });", 0)
    eleven = level(tmp_path, ramp_clip, "eleven", "s.draw(clip, { frame: 11 });", 0)
    half = level(tmp_path, ramp_clip, "half", "s.draw(clip, { frame: 10.5 });", 0)
    quarter = level(tmp_path, ramp_clip, "quarter", "s.draw(clip, { frame: 10.25 });", 0)
    assert eleven - ten > 3, (ten, eleven)  # one frame step is clearly visible
    assert abs(half - (ten + eleven) / 2) < 0.6, (ten, half, eleven)
    assert abs(quarter - (0.75 * ten + 0.25 * eleven)) < 0.6, (ten, quarter, eleven)


def test_speed_ramp_integrates_the_speed_curve(ramp_clip: Path, tmp_path: Path) -> None:
    # Speed falls linearly 1 -> 0.25 over edit frames 0..60 (60 fps). Source seconds at f:
    # (f - 0.75 f^2 / 120) / 60. At f = 40 that is 0.5 s = clip frame 15 exactly.
    setup = "const t = k.ramp([[0, 1], [60, 0.25]]);"
    ramped = level(tmp_path, ramp_clip, "ramped", "s.draw(clip, { time: t(s.frame) });", 40, setup)
    exact = level(tmp_path, ramp_clip, "exact", "s.draw(clip, { frame: 15 });", 0)
    neighbour = level(tmp_path, ramp_clip, "neighbour", "s.draw(clip, { frame: 16 });", 0)
    assert abs(ramped - exact) < 0.6 < abs(ramped - neighbour), (ramped, exact, neighbour)
    # Past the last stop the speed holds: 2 s at f = 60 + ... -> f = 100 is 0.625 s + 40/60
    # * 0.25 = 0.7917 s = clip frame 23.75 -> a blend of 23 and 24.
    late = level(tmp_path, ramp_clip, "late", "s.draw(clip, { time: t(s.frame) });", 100, setup)
    f23 = level(tmp_path, ramp_clip, "f23", "s.draw(clip, { frame: 23 });", 0)
    f24 = level(tmp_path, ramp_clip, "f24", "s.draw(clip, { frame: 24 });", 0)
    assert abs(late - (0.25 * f23 + 0.75 * f24)) < 0.6, (f23, late, f24)


def test_beat_phase_reads_the_beat_list(ramp_clip: Path, tmp_path: Path) -> None:
    # Brightness = phase through the beat: frame 45 is 15 of 30 frames past the beat at 30.
    draw = (
        "const b = K.beat(s.frame, [0, 30, 60, 90]);"
        "s.draw(clip, { frame: Math.round(b.phase * 30) });"
    )
    mid = level(tmp_path, ramp_clip, "mid", draw, 45)
    f15 = level(tmp_path, ramp_clip, "f15", "s.draw(clip, { frame: 15 });", 0)
    assert abs(mid - f15) < 0.6, (mid, f15)


TRANSITION = """
  const fx = k.shader(`uniform float p;
    vec4 pixel(vec2 uv) {{ return {call}; }}`);
"""


@pytest.mark.parametrize(
    "call",
    [
        "kx_whip(uv, p, 0.0, 0.45)",
        "kx_zoomthrough(uv, p, vec2(0.5), 2.0)",
        "kx_lumawipe(uv, p, 0.1, 0.0)",
    ],
)
def test_transitions_start_on_the_outgoing_shot_and_end_on_the_incoming(
    ramp_clip: Path, tmp_path: Path, call: str
) -> None:
    # Outgoing = clip frame 4 (dark), incoming = clip frame 36 (bright); both flat, so blur
    # and travel do not change a level: only which shot is showing does.
    setup = TRANSITION.format(call=call)
    draw = (
        "s.draw(clip, { frame: 36, shader: fx, uniforms: { p: s.frame / 100 },"
        " textures: { from: [clip, 4] } });"
    )
    name = call.split("(")[0]
    dark = level(tmp_path, ramp_clip, f"{name}-a", "s.draw(clip, { frame: 4 });", 0)
    bright = level(tmp_path, ramp_clip, f"{name}-b", "s.draw(clip, { frame: 36 });", 0)
    start = level(tmp_path, ramp_clip, f"{name}-0", draw, 0, setup)
    end = level(tmp_path, ramp_clip, f"{name}-1", draw, 100, setup)
    assert abs(start - dark) < 0.6 and abs(end - bright) < 0.6, (dark, start, end, bright)
    if name != "kx_lumawipe":  # a cut at p = 0.5: one side shows A, the other B
        before = level(tmp_path, ramp_clip, f"{name}-49", draw, 49, setup)
        after = level(tmp_path, ramp_clip, f"{name}-51", draw, 51, setup)
        assert abs(before - dark) < 0.6 and abs(after - bright) < 0.6, (before, after)
    else:  # the outgoing shot's luma (~0.09) sets when it gives way: p 0.1 -> mostly A
        early = level(tmp_path, ramp_clip, f"{name}-5", draw, 5, setup)
        late = level(tmp_path, ramp_clip, f"{name}-40", draw, 40, setup)
        assert abs(early - dark) < 0.6 and abs(late - bright) < 0.6, (early, late)


def test_the_outgoing_shot_keeps_its_own_aspect(ramp_clip: Path, tmp_path: Path) -> None:
    # A 4:3 test pattern leaving through a transition into a 16:9 clip must look exactly as
    # it does drawn alone (cover fit), not stretched to the incoming clip's shape.
    ffmpeg = which("ffmpeg")
    assert ffmpeg is not None
    square = tmp_path / "square.mp4"
    spec = "testsrc2=size=480x360:rate=30:duration=1"
    made = run(
        [ffmpeg, "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", spec,
         "-c:v", "libx264", "-qp", "0", "-pix_fmt", "yuv420p", "-y", str(square)],
        timeout=60.0,
    )  # fmt: skip
    assert made.ok, made.stderr

    def frame(name: str, draw: str, setup: str = "") -> np.ndarray:
        folder = tmp_path / name
        folder.mkdir()
        (folder / "ramp.mp4").write_bytes(ramp_clip.read_bytes())
        (folder / "square.mp4").write_bytes(square.read_bytes())
        page = PAGE.format(
            src="ramp.mp4", setup="const sq = k.video('square.mp4');" + setup, draw=draw
        )
        (folder / "edit.html").write_text(page, encoding="utf-8")
        shot = api.render_frame(str(folder), 0)
        return next(iter(eyes.gray_frames(Path(shot.path)))).astype(np.float64)

    alone = frame("alone", "s.draw(sq, { frame: 10 });")
    setup = TRANSITION.format(call="kx_whip(uv, p, 0.0, 0.45)")
    leaving = frame(
        "leaving",
        "s.draw(clip, { frame: 30, shader: fx, uniforms: { p: 0 },"
        " textures: { from: [sq, 10] } });",
        setup,
    )
    assert np.abs(alone - leaving).mean() < 1.0, np.abs(alone - leaving).mean()
