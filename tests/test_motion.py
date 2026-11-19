"""The runtime owns time: ordinary web animation code (CSS, WAAPI, GSAP, rAF) is frame-exact."""

from pathlib import Path

import numpy as np
import pytest

from kinetix import api, eyes, vendor

pytestmark = pytest.mark.slow  # every test here drives a real headless browser

FPS, FRAMES = 30, 60

PAGE = """<!doctype html><meta charset="utf-8">
<style>
  #stage {{ width: 320px; height: 180px; position: relative; background: #000; overflow: hidden; }}
  {css}
</style>
<div id="stage">{markup}</div>
<script src="/kinetix.js"></script>
{head}
<script>
  {script}
  const k = Kinetix.edit({{ size: [320, 180], fps: {fps}, frames: {frames} }});
  const stage = k.html('#stage');
  k.scene('all', 0, {frames}, (s) => s.draw(stage));
</script>"""

SLIDE = (
    "#box {{ position: absolute; left: 0; top: 70px; width: 40px; height: 40px; background: #fff;"
    " animation: slide 1s linear both; }}"
    " @keyframes slide {{ from {{ left: 0px; }} to {{ left: {to}px; }} }}"
)


def edit(
    folder: Path, *, css: str = "", markup: str = "", script: str = "", head: str = ""
) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    page = PAGE.format(css=css, markup=markup, script=script, head=head, fps=FPS, frames=FRAMES)
    (folder / "edit.html").write_text(page, encoding="utf-8")
    return folder


def frames_of(path: str) -> list[np.ndarray]:
    return [f.astype(np.float64) for f in eyes.gray_frames(Path(path))]


def box_centre_x(gray: np.ndarray) -> float:
    columns = gray.mean(axis=0)  # the white box is the only bright thing in the frame
    weights = np.clip(columns - 40, 0, None)
    return float((weights * np.arange(columns.size)).sum() / weights.sum())


def test_css_keyframes_are_seeked_frame_by_frame_and_cached(tmp_path: Path) -> None:
    folder = edit(tmp_path / "css", css=SLIDE.format(to=240), markup='<div id="box"></div>')
    first = api.export(str(folder), bitrate_mbps=4.0)
    # gray_frames scales to 160x90: half the edit's size.
    for f, gray in enumerate(frames_of(first.path)):
        expected = (20 + 240 * min(f / FPS, 1.0)) / 2
        assert abs(box_centre_x(gray) - expected) < 2.0, f"frame {f}"

    page = folder / "edit.html"
    page.write_text(page.read_text("utf-8").replace("<style>", "<!-- note --><style>"), "utf-8")
    assert api.export(str(folder), bitrate_mbps=4.0).segments_rendered == 0, "identity is stable"

    page.write_text(page.read_text("utf-8").replace("left: 240px", "left: 200px"), "utf-8")
    changed = api.export(str(folder), bitrate_mbps=4.0)
    assert changed.segments_rendered == changed.segments, "a keyframe edit re-renders"


def test_web_animations_api_follows_its_curve(tmp_path: Path) -> None:
    script = (
        "document.querySelector('#veil').animate([{opacity: 0}, {opacity: 1}],"
        " {duration: 1000, fill: 'both'});"
    )
    css = "#veil { position: absolute; inset: 0; background: #fff; }"
    folder = edit(tmp_path / "waapi", css=css, markup='<div id="veil"></div>', script=script)
    levels = [g.mean() for g in frames_of(api.export(str(folder), bitrate_mbps=4.0).path)]
    for f in (0, 15, 30, 45):
        assert abs(levels[f] - 255 * min(f / FPS, 1.0)) < 12, f"frame {f}: {levels[f]:.0f}"


RAF_COUNTER = """
  const ctx = document.querySelector('#c').getContext('2d');
  let ticks = 0;
  const noise = Math.random(); // seeded: identical on every load
  function tick() {
    ticks += 1;
    const v = (ticks * 4 + Math.round(noise * 3)) % 256;
    ctx.fillStyle = `rgb(${v},${v},${v})`; ctx.fillRect(0, 0, 320, 180);
    requestAnimationFrame(tick);
  }
  requestAnimationFrame(tick);
"""


def test_raf_code_is_exact_in_any_render_order(tmp_path: Path) -> None:
    folder = edit(
        tmp_path / "raf",
        markup='<canvas id="c" width="320" height="180"></canvas>',
        script=RAF_COUNTER,
    )
    result = api.export(str(folder), bitrate_mbps=4.0)
    # A canvas inside an HTML layer forces a full snapshot every frame: the export says so.
    assert any("k.canvas" in note for note in result.notes), result.notes
    exported = [g.mean() for g in frames_of(result.path)]
    steps = np.diff(exported[:20])
    assert np.all(np.abs(steps - 4) < 2), f"one rAF tick per frame: {steps}"
    # A single frame rendered on a fresh page replays the ticks before it.
    alone = api.render_frames(str(folder), "40")
    shown = next(iter(eyes.gray_frames(Path(alone.path)))).astype(np.float64).mean()
    assert abs(shown - exported[40]) < 3


@pytest.mark.skipif(
    not (vendor.libs_dir() / "gsap.min.js").is_file(), reason="run: uv run kinetix setup-vendor"
)
def test_gsap_timeline_is_driven_and_rewinds_after_planning(tmp_path: Path) -> None:
    head = '<script src="/lib/gsap.min.js"></script>'  # pinned, served offline
    css = "#veil { position: absolute; inset: 0; background: #fff; opacity: 0; }"
    script = "gsap.to('#veil', { opacity: 1, duration: 1, delay: 0.5, ease: 'none' });"
    folder = edit(
        tmp_path / "gsap", css=css, markup='<div id="veil"></div>', script=script, head=head
    )
    levels = [g.mean() for g in frames_of(api.export(str(folder), bitrate_mbps=4.0).path)]
    # The export plans every frame first (GSAP at 2 s), then renders from frame 0.
    for f in (0, 10, 30, 45, 59):
        expected = 255 * float(np.clip((f / FPS - 0.5) / 1.0, 0, 1))
        assert abs(levels[f] - expected) < 12, f"frame {f}: {levels[f]:.0f} vs {expected:.0f}"
