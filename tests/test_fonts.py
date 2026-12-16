"""The pinned type library: any edit can use it by family name, frame-exact from frame 0."""

from pathlib import Path

import numpy as np
import pytest

from kinetix import api, eyes, project, vendor
from kinetix.errors import KinetixError

pytestmark = [
    pytest.mark.slow,
    pytest.mark.skipif(
        len(vendor.present_fonts()) < len(vendor.load_manifest().fonts),
        reason="run: uv run kinetix setup-vendor",
    ),
]

PAGE = """<!doctype html><meta charset="utf-8">
<style>
  #stage {{ width: 640px; height: 360px; background: #000; }}
  #t {{ display: none; padding: 40px; font: {weight} 96px/1 {family}; color: #fff; }}
</style>
<div id="stage"><div id="t">HELLO WORLD</div></div>
<script src="/kinetix.js"></script>
<script>
  const k = Kinetix.edit({{ size: [640, 360], fps: 30, frames: 30 }});
  const stage = k.html('#stage');
  k.scene('a', 0, 30, (s) => {{
    // The text first exists at frame 20: its font must already be loaded then.
    document.querySelector('#t').style.display = s.frame >= 20 ? 'block' : 'none';
    s.draw(stage);
  }});
</script>"""


def ink(tmp_path: Path, name: str, family: str, weight: int = 400) -> float:
    folder = tmp_path / name
    folder.mkdir()
    page = PAGE.format(family=family, weight=weight)
    (folder / "edit.html").write_text(page, encoding="utf-8")
    shot = api.render_frames(str(folder), "25")
    gray = next(iter(eyes.gray_frames(Path(shot.path)))).astype(np.float64)
    return float((gray > 128).mean())


def test_library_face_is_used_for_text_that_appears_late(tmp_path: Path) -> None:
    library = ink(tmp_path, "anton", '"Anton"')
    fallback = ink(tmp_path, "fallback", '"No Such Family", serif')
    assert library > 0 and fallback > 0
    assert abs(library - fallback) / fallback > 0.15, (library, fallback)


def test_variable_weight_axis_is_real_not_synthesised(tmp_path: Path) -> None:
    thin = ink(tmp_path, "thin", '"Archivo"', weight=200)
    black = ink(tmp_path, "black", '"Archivo"', weight=900)
    # Synthetic bold only thickens strokes a little; Archivo's own 200 -> 900 axis
    # more than doubles the ink.
    assert black / thin > 2.0, (thin, black)


def test_new_edit_lists_the_type_menu(tmp_path: Path) -> None:
    created = api.new_edit(str(tmp_path / "fresh"))
    families = " ".join(created.fonts)
    for family in ("Archivo", "Fraunces", "JetBrains Mono", "Anton"):
        assert f'"{family}"' in families
    assert any("width 62% 125%" in line and "italic" in line for line in created.fonts)
    assert not created.notes


@pytest.mark.parametrize(
    ("code", "missing"),
    [
        ('p { font: 400 90px "Abril Fatface" }', "Abril Fatface"),
        ("c.font = '90px Anton';", "Anton"),
        ('c.font = "700 90px \\"Bebas Neue\\"";', "Bebas Neue"),
        ("// Anton chose this colour", ""),
        ('p { font: 90px "My Own Face" }', ""),
    ],
)
def test_a_library_face_this_machine_lacks_is_refused_not_replaced(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, code: str, missing: str
) -> None:
    monkeypatch.setattr(vendor, "present_fonts", list)
    edit = tmp_path / "edit.html"
    edit.write_text(code, encoding="utf-8")
    if not missing:
        project.check_faces(edit)
        return
    with pytest.raises(KinetixError, match=f"not on this machine: {missing}") as refused:
        project.check_faces(edit)
    assert "setup-vendor" in refused.value.fix
