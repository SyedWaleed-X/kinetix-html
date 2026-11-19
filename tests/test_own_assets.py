"""No ceiling: a font file or JS library dropped in the edit folder works like a built-in."""

import shutil
from pathlib import Path

import numpy as np
import pytest

from kinetix import api, eyes, vendor
from kinetix.errors import KinetixError

pytestmark = pytest.mark.slow

PAGE = """<!doctype html><meta charset="utf-8">
<style>
  {face}
  #stage {{ width: 640px; height: 360px; position: relative; background: #000; overflow: hidden; }}
  #t {{ display: none; padding: 40px; font: 96px/1 {family}; color: #fff; }}
  #box {{ position: absolute; top: 300px; width: 40px; height: 40px; background: #fff; }}
</style>
<div id="stage"><div id="t">HELLO WORLD</div><div id="box"></div></div>
<script src="/kinetix.js"></script>
{head}
<script>
  const k = Kinetix.edit({{ size: [640, 360], fps: 30, frames: 30 }});
  const stage = k.html('#stage');
  k.scene('a', 0, 30, (s) => {{
    // The text first exists at frame 20: its font must already be loaded then.
    document.querySelector('#t').style.display = s.frame >= 20 ? 'block' : 'none';
    s.draw(stage);
  }});
</script>"""

FACE = '@font-face { font-family: "Brand"; src: url("type/brand.ttf"); }'

# A self-written "library" in the edit folder: it animates on its own clock (rAF +
# performance.now), the way third-party motion code does. The runtime must own that clock.
SLIDER = """
(function () {
  const box = document.getElementById('box');
  const start = performance.now();
  function tick(now) {
    box.style.left = ((now - start) / 1000 * 300).toFixed(2) + 'px';  // 300 px per second
    requestAnimationFrame(tick);
  }
  requestAnimationFrame(tick);
})();
"""


def write(folder: Path, *, family: str, face: str = "", head: str = "") -> Path:
    folder.mkdir(parents=True)
    page = PAGE.format(face=face, family=family, head=head)
    (folder / "edit.html").write_text(page, encoding="utf-8")
    return folder


def text_ink(folder: Path) -> float:
    shot = api.render_frames(str(folder), "25")
    gray = next(iter(eyes.gray_frames(Path(shot.path)))).astype(np.float64)
    rows = gray.shape[0] * 250 // 360  # the text block; the box lives below row 300 of 360
    return float((gray[:rows] > 128).mean())


@pytest.mark.skipif(
    not (vendor.fonts_dir() / "Anton-Regular.ttf").is_file(),
    reason="run: uv run kinetix setup-vendor",
)
def test_a_font_file_in_the_edit_folder_is_loaded_before_text_appears(tmp_path: Path) -> None:
    own = write(tmp_path / "own", family='"Brand", serif', face=FACE)
    (own / "type").mkdir()
    shutil.copyfile(vendor.fonts_dir() / "Anton-Regular.ttf", own / "type" / "brand.ttf")
    library = write(tmp_path / "library", family='"Anton", serif')
    fallback = write(tmp_path / "fallback", family='"No Such Family", serif')
    own_ink, library_ink, fallback_ink = map(text_ink, (own, library, fallback))
    # The same file under a new name must render exactly like the built-in face.
    assert abs(own_ink - library_ink) / library_ink < 0.02, (own_ink, library_ink)
    assert abs(own_ink - fallback_ink) / fallback_ink > 0.15, (own_ink, fallback_ink)


def test_a_missing_font_file_names_the_family_and_the_fix(tmp_path: Path) -> None:
    folder = write(tmp_path / "missing", family='"Brand", serif', face=FACE)
    with pytest.raises(KinetixError, match=r'"Brand".*type/brand\.ttf'):
        api.render_frames(str(folder), "0")


def test_a_js_library_in_the_edit_folder_runs_on_the_frame_clock(tmp_path: Path) -> None:
    folder = write(tmp_path / "lib", family="serif", head='<script src="js/slider.js"></script>')
    (folder / "js").mkdir()
    (folder / "js" / "slider.js").write_text(SLIDER, encoding="utf-8")
    shot = api.render_frames(str(folder), "15")  # 0.5 s in -> left = 150 px
    gray = next(iter(eyes.gray_frames(Path(shot.path)))).astype(np.float64)
    scale = 640 / gray.shape[1]  # eyes reads the small gray thumb, not the full frame
    columns = gray[int(300 / scale) :].mean(axis=0)
    weights = np.clip(columns - 40, 0, None)
    centre = float((weights * np.arange(columns.size)).sum() / weights.sum()) * scale
    assert abs(centre - (150 + 20)) < scale, centre
