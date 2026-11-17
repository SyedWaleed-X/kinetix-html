"""lint v2 in a real browser: type contrast is measured, not guessed; strobes are caught."""

from pathlib import Path

import pytest

from kinetix import api, export, project

pytestmark = pytest.mark.slow

PAGE = """<!doctype html><meta charset="utf-8">
<style>
  #stage {{ width: 640px; height: 360px; position: relative; }}
  #t {{ position: absolute; left: 40px; top: 120px; font: 900 96px/1 "Archivo", sans-serif;
    color: #ffffff; }}
</style>
<div id="stage"><div id="t">TYPE</div></div>
<script src="/kinetix.js"></script>
<script>
  const K = Kinetix;
  const k = K.edit({{ size: [640, 360], fps: 30, frames: 60 }});
  const plate = k.shader(`uniform float v; vec4 pixel(vec2 uv) {{ return vec4(vec3(v), 1.0); }}`);
  const stage = k.html('#stage');
  k.scene('a', 0, 60, (s) => {{
    {plate}
    s.draw(stage);
  }});
</script>"""


def write(folder: Path, plate: str) -> Path:
    folder.mkdir(parents=True)
    (folder / "edit.html").write_text(PAGE.format(plate=plate), encoding="utf-8")
    return folder


def srgb_to_linear(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def test_type_contrast_is_the_wcag_ratio_of_type_and_plate(tmp_path: Path) -> None:
    light = write(tmp_path / "light", "s.fill(plate, { v: 221 / 255 });")  # #dddddd plate
    dark = write(tmp_path / "dark", "s.fill(plate, { v: 0.0 });")
    expected = 1.05 / (srgb_to_linear(221 / 255) + 0.05)  # white on #ddd: 1.36:1
    low = export.measure_type(project.locate(light), 15, 10)
    high = export.measure_type(project.locate(dark), 15, 10)
    assert [s["frame"] for s in low] == [0, 15, 30, 45]
    assert all(abs(s["ratio"] - expected) < 0.05 for s in low), (expected, low)
    assert all(s["ratio"] > 19 for s in high), high  # white on black is 21:1
    assert all(0.01 < s["coverage"] < 0.3 for s in low), "the word, not the frame"


def test_lint_reports_strobing_and_unreadable_type(tmp_path: Path) -> None:
    # Frames 0-29: white type on a #ddd plate. Frames 30-59: the plate strobes black/white
    # every 2 frames (7.5 flashes a second), well past WCAG's 3.
    plate = "s.fill(plate, { v: s.frame < 30 ? 221 / 255 : (Math.floor(s.frame / 2) % 2) });"
    folder = write(tmp_path / "bad", plate)
    judged = api.lint_edit(str(folder))
    assert judged.counts.get("strobe") == 1 and judged.counts.get("low_contrast") == 1, judged
    strobe = next(f for f in judged.findings if f.rule == "strobe")
    assert 0.9 <= (strobe.time_s or 0) <= 1.2, strobe
    assert judged.score <= 100 - 30 - 6, judged
    again = api.lint_edit(str(folder))
    assert again.findings == judged.findings and again.seconds < judged.seconds, "cached"
