"""Recipes: time remaps, frame blending, beat phase and transitions land on known answers.

Every case is one frame of ONE edit, rendered to lossless PNGs from a single page: a page
per case cost ~1.3 s of browser start each (40 s for this file). Not an MP4 export: limited-
range YUV moves a flat gray by up to ~1.2 levels (138.5 came back 137), more than the
blend differences these tests measure.
"""

from pathlib import Path
from shutil import which

import numpy as np
import numpy.typing as npt
import pytest
from playwright.sync_api import Page

from conftest import in_page
from kinetix import cache, eyes
from kinetix.proc import run

pytestmark = pytest.mark.slow

CLIP_FPS, CLIP_FRAMES = 30, 40
TOL = 0.6  # gray levels; one source frame step is ~5.8


def _encode(out: Path, spec: str) -> Path:
    ffmpeg = which("ffmpeg")
    if ffmpeg is None:
        pytest.skip("needs ffmpeg")
    result = run(
        [
            *(ffmpeg, "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", spec),
            *("-c:v", "libx264", "-qp", "0", "-pix_fmt", "yuv420p", "-y", str(out)),
        ],
        timeout=60.0,
    )
    assert result.ok, result.stderr
    return out


TRANSITIONS = {
    "whipright": "kx_whip(uv, p, 0.0, 0.45)",
    "whip": "kx_whip(uv, p, 0.0, 0.45)",
    "zoom": "kx_zoomthrough(uv, p, vec2(0.5), 2.0)",
    "luma": "kx_lumawipe(uv, p, 0.1, 0.0)",
}


def _cases() -> dict[str, str]:
    """Case name -> the draw for that frame. The ramp clip's brightness IS its frame number."""
    cases = {f"f{n}": f"s.draw(clip, {{ frame: {n} }});" for n in (4, 10, 11, 15, 16, 23, 24, 36)}
    cases |= {
        "half": "s.draw(clip, { frame: 10.5 });",
        "quarter": "s.draw(clip, { frame: 10.25 });",
        # Speed falls linearly 1 -> 0.25 over edit frames 0..60 (60 fps): source seconds at
        # f = (f - 0.75 f^2 / 120) / 60. f = 40 -> 0.5 s = clip frame 15 exactly. Past the
        # last stop the speed holds: f = 100 -> 0.625 + 40/60 * 0.25 s = clip frame 23.75.
        "ramp40": "s.draw(clip, { time: t(40) });",
        "ramp100": "s.draw(clip, { time: t(100) });",
        # Frame 45 is 15 of 30 frames past the beat at 30: phase 0.5 -> clip frame 15.
        "beat45": "s.draw(clip, { frame: Math.round(K.beat(45, [0, 30, 60, 90]).phase * 30) });",
        "square": "s.draw(sq, { frame: 10 });",
        "bar": "s.draw(bar, { frame: 5 });",
        # kx_whip(0 deg): content travels right. At p = 0.25 the outgoing bar is mid-flight.
        "bar_whip": "s.draw(clip, { frame: 4, shader: fx.whipright, uniforms: { p: 0.25 },"
        " textures: { from: [bar, 5] } });",
        "square_leaving": "s.draw(clip, { frame: 30, shader: fx.whip, uniforms: { p: 0 },"
        " textures: { from: [sq, 10] } });",
        # p = 0 shows the outgoing texture alone: frame 45 of a 40-frame clip must hold the
        # last frame (it used to wait forever on a frame the decoder never produces).
        "from_past_end": "s.draw(clip, { frame: 4, shader: fx.whip, uniforms: { p: 0 },"
        " textures: { from: [clip, 45] } });",
        "from_last": "s.draw(clip, { frame: 4, shader: fx.whip, uniforms: { p: 0 },"
        " textures: { from: [clip, 39] } });",
    }
    for name in TRANSITIONS:
        for p in (0, 0.05, 0.4, 0.49, 0.51, 1):
            cases[f"{name}@{p}"] = (
                f"s.draw(clip, {{ frame: 36, shader: fx.{name}, uniforms: {{ p: {p} }},"
                " textures: { from: [clip, 4] } });"
            )
    return cases


@pytest.fixture(scope="module")
def board(tmp_path_factory: pytest.TempPathFactory) -> dict[str, npt.NDArray[np.float64]]:
    folder = tmp_path_factory.mktemp("recipes")
    _encode(
        folder / "ramp.mp4",
        f"nullsrc=s=320x180:r={CLIP_FPS}:d={CLIP_FRAMES / CLIP_FPS},geq=lum='16+5*N':cb=128:cr=128",
    )
    _encode(folder / "square.mp4", "testsrc2=size=480x360:rate=30:duration=1")  # 4:3
    # A white bar at x 140-180 of 320 on black: where content travels is measurable.
    _encode(
        folder / "bar.mp4",
        "color=c=black:s=320x180:r=30:d=1,drawbox=x=140:y=0:w=40:h=180:color=white:t=fill",
    )
    cases = _cases()
    shaders = ",".join(
        f"{name}: k.shader(`uniform float p; vec4 pixel(vec2 uv) {{ return {call}; }}`)"
        for name, call in TRANSITIONS.items()
    )
    branches = "\n".join(f"    case {i}: {draw} break;" for i, draw in enumerate(cases.values()))
    page = f"""<!doctype html><meta charset="utf-8">
<script src="/kinetix.js"></script>
<script>
  const K = Kinetix;
  const k = K.edit({{ size: [320, 180], fps: 60, frames: {max(len(cases), 120)} }});
  const clip = k.video('ramp.mp4'), sq = k.video('square.mp4'), bar = k.video('bar.mp4');
  const t = k.ramp([[0, 1], [60, 0.25]]);
  const fx = {{ {shaders} }};
  k.scene('cases', 0, {len(cases)}, (s) => {{ switch (s.frame) {{
{branches}
  }} }});
</script>"""
    (folder / "edit.html").write_text(page, encoding="utf-8")
    shots = cache.folder("frames")
    found: dict[str, npt.NDArray[np.float64]] = {}

    def render_all(live: Page) -> None:
        for i in range(len(cases)):
            name = f"frames/recipes-{folder.name}-{i}.png"
            live.evaluate(
                "job => window.__kinetix.savePng(job.frame, job.name)", {"frame": i, "name": name}
            )

    in_page(folder, render_all)
    for i, name in enumerate(cases):
        png = shots / f"recipes-{folder.name}-{i}.png"
        found[name] = next(iter(eyes.gray_frames(png))).astype(np.float64)
    return found


def level(board: dict[str, npt.NDArray[np.float64]], name: str) -> float:
    return float(board[name].mean())


def test_a_fractional_source_frame_blends_its_neighbours(board: dict) -> None:
    ten, eleven = level(board, "f10"), level(board, "f11")
    assert eleven - ten > 3, (ten, eleven)  # one frame step is clearly visible
    assert abs(level(board, "half") - (ten + eleven) / 2) < TOL
    assert abs(level(board, "quarter") - (0.75 * ten + 0.25 * eleven)) < TOL


def test_speed_ramp_integrates_the_speed_curve(board: dict) -> None:
    ramped, exact, neighbour = (level(board, n) for n in ("ramp40", "f15", "f16"))
    assert abs(ramped - exact) < TOL < abs(ramped - neighbour), (ramped, exact, neighbour)
    late, f23, f24 = (level(board, n) for n in ("ramp100", "f23", "f24"))
    assert abs(late - (0.25 * f23 + 0.75 * f24)) < TOL, (f23, late, f24)


def test_beat_phase_reads_the_beat_list(board: dict) -> None:
    assert abs(level(board, "beat45") - level(board, "f15")) < TOL


@pytest.mark.parametrize("name", ["whip", "zoom", "luma"])
def test_transitions_start_on_the_outgoing_shot_and_end_on_the_incoming(
    board: dict, name: str
) -> None:
    # Outgoing = clip frame 4 (dark), incoming = clip frame 36 (bright); both flat, so blur
    # and travel do not change a level: only which shot is showing does.
    dark, bright = level(board, "f4"), level(board, "f36")
    at = {p: level(board, f"{name}@{p}") for p in (0, 0.05, 0.4, 0.49, 0.51, 1)}
    assert abs(at[0] - dark) < TOL and abs(at[1] - bright) < TOL, (dark, at, bright)
    if name != "luma":  # a cut at p = 0.5: one side shows A, the other B
        assert abs(at[0.49] - dark) < TOL and abs(at[0.51] - bright) < TOL, at
    else:  # the outgoing shot's luma (~0.09) sets when it gives way
        assert abs(at[0.05] - dark) < TOL and abs(at[0.4] - bright) < TOL, at


def test_the_outgoing_shot_keeps_its_own_aspect(board: dict) -> None:
    # A 4:3 test pattern leaving through a transition into a 16:9 clip must look exactly as
    # it does drawn alone (cover fit), not stretched to the incoming clip's shape.
    diff = np.abs(board["square"] - board["square_leaving"]).mean()
    assert diff < 1.0, diff


def centroid_x(gray: npt.NDArray[np.float64]) -> float:
    columns = np.clip(gray.mean(axis=0) - 40, 0, None)
    return float((columns * np.arange(columns.size)).sum() / columns.sum())


def test_whip_degrees_name_where_the_content_travels(board: dict) -> None:
    # 0 deg = content moves right, so a shot whose flow_dir_deg is 0 whips on in its own
    # direction (the first version moved it the opposite way).
    assert centroid_x(board["bar_whip"]) > centroid_x(board["bar"]) + 3, (
        centroid_x(board["bar"]),
        centroid_x(board["bar_whip"]),
    )


def test_a_texture_frame_past_the_clip_end_holds_the_last_frame(board: dict) -> None:
    assert np.array_equal(board["from_past_end"], board["from_last"])
    assert level(board, "from_last") > level(board, "f36"), "it is the last, brightest frame"
