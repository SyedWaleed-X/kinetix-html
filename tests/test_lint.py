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
    every = [(f, False) for f in range(0, 60, 15)]
    low = export.measure_type(project.locate(light), every)
    high = export.measure_type(project.locate(dark), every)
    assert [s["frame"] for s in low] == [0, 15, 30, 45]
    assert all(abs(s["ratio"] - expected) < 0.05 for s in low), (expected, low)
    assert all(s["ratio"] > 19 for s in high), high  # white on black is 21:1
    assert all(0.01 < s["coverage"] < 0.3 for s in low), "the word, not the frame"


def test_lint_reports_strobing_and_unreadable_type(tmp_path: Path) -> None:
    # Frames 0-29: white type on a #ddd plate. Frames 30-59: the plate strobes black/white
    # every 2 frames (7.5 flashes a second), well past WCAG's 3.
    plate = "s.fill(plate, { v: s.frame < 30 ? 221 / 255 : (Math.floor(s.frame / 2) % 2) });"
    folder = write(tmp_path / "bad", plate)
    judged = api.review(str(folder))
    assert judged.counts.get("strobe") == 1 and judged.counts.get("low_contrast") == 1, judged
    strobe = next(f for f in judged.findings if f.rule == "strobe")
    assert 0.9 <= (strobe.time_s or 0) <= 1.2, strobe
    assert judged.score <= 100 - 30 - 6, judged
    again = api.review(str(folder))
    assert again.findings == judged.findings and again.seconds < judged.seconds, "cached"


DANCE = (
    Path(__file__).resolve().parent.parent / "examples" / "montage" / "clips" / "example_dance.mp4"
)


@pytest.mark.skipif(not DANCE.is_file(), reason="needs examples/montage/clips (gitignored)")
def test_type_over_faces_is_caught_and_type_below_them_is_not(tmp_path: Path) -> None:
    # The dancers' faces sit around 25-40 % of the height. A word there for 2 s is over
    # them; the same word in the lower third is not.
    def edit(name: str, top: int) -> Path:
        folder = tmp_path / name
        folder.mkdir()
        (folder / "clip.mp4").write_bytes(DANCE.read_bytes())
        style = (
            "#stage { width: 1280px; height: 720px; position: relative; }"
            f" #t {{ position: absolute; left: 0; top: {top}px; width: 1280px;"
            ' text-align: center; font: 900 150px/1 "Archivo"; color: #fff; }'
        )
        (folder / "edit.html").write_text(
            f'<!doctype html><meta charset="utf-8"><style>{style}</style>'
            '<div id="stage"><div id="t">FACES</div></div>'
            '<script src="/kinetix.js"></script><script>'
            "const k = Kinetix.edit({ size: [1280, 720], fps: 25, frames: 60 });"
            "const clip = k.video('clip.mp4'); const stage = k.html('#stage');"
            "k.scene('a', 0, 60, (s) => { s.draw(clip); s.draw(stage); });</script>",
            encoding="utf-8",
        )
        return folder

    over = api.review(str(edit("over", 170)))
    below = api.review(str(edit("below", 540)))
    assert over.counts.get("type_over_face") == 1, over
    assert "type_over_face" not in below.counts, below


def test_light_the_type_throws_is_not_counted_as_the_type(tmp_path: Path) -> None:
    # White type on black, then a pass that pours dim light down from it (god rays, glow).
    # That light changes with the type but is not type: white on black stays ~21:1. Counting
    # it scored a lit title as unreadable (the oath edit, 2026-12-13).
    folder = write(tmp_path / "rays", "s.fill(plate, { v: 0.0 });")
    page = (folder / "edit.html").read_text(encoding="utf-8")
    page = page.replace(
        "    s.draw(stage);\n",
        "    s.draw(stage);\n    s.post(rays);\n",
    ).replace(
        "  const stage = k.html('#stage');",
        "  const stage = k.html('#stage');\n"
        "  const rays = k.shader(`vec4 pixel(vec2 uv) { vec3 g = vec3(0.0);\n"
        "    for (int i = 1; i <= 24; i++) g += texc(uv - vec2(0.0, float(i) * 0.016)).rgb;\n"
        "    return vec4(tex(uv).rgb + g * 0.012, 1.0); }`);",
    )
    (folder / "edit.html").write_text(page, encoding="utf-8")
    measured = export.measure_type(project.locate(folder), [(f, False) for f in range(0, 60, 15)])
    assert measured and all(s["ratio"] > 15 for s in measured), measured


def test_the_smallest_line_of_type_is_measured_from_its_glyphs(tmp_path: Path) -> None:
    # 640x360: the TYPE caps at 96 px are ~68 px of glyph rows; a 12 px caps label under it is
    # ~9 px. Both as shares of the short side (360). Italic or not, the line is its rows.
    alone = write(tmp_path / "alone", "s.fill(plate, { v: 0.0 });")
    label = write(tmp_path / "label", "s.fill(plate, { v: 0.0 });")
    page = (
        (label / "edit.html")
        .read_text(encoding="utf-8")
        .replace(
            '<div id="t">TYPE</div>',
            '<div id="t">TYPE</div><div style="position:absolute;left:40px;top:260px;'
            "font:500 12px/1 'JetBrains Mono';color:#fff\">SMALL-BATCH ROASTED</div>",
        )
    )
    (label / "edit.html").write_text(page, encoding="utf-8")
    frames = [(f, False) for f in range(0, 60, 15)]
    big = export.measure_type(project.locate(alone), frames)
    small = export.measure_type(project.locate(label), frames)
    assert all(55 / 360 < s["glyph"] < 80 / 360 for s in big), big
    assert all(6 / 360 < s["glyph"] < 12 / 360 for s in small), small
