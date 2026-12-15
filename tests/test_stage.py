"""Light in the world (ADR-126): a light set from the edit's data is part of the picture (it was
missing from the segment key: patch a lamp brighter and the export kept the old, dim segments),
and w.stage() sculpts 3D type instead of blowing it out flat white the way the even studio room
does under a front-on face."""

import subprocess
from pathlib import Path

import numpy as np
import numpy.typing as npt
import pytest

from kinetix import api

pytestmark = pytest.mark.slow

LAMP = """<!doctype html><meta charset="utf-8">
<script src="/kinetix.js"></script>
<script type="module">
  import * as THREE from 'three';
  const k = Kinetix.edit({ size: [640, 360], fps: 30, frames: 30 });
  const data = k.data('timeline.json');
  const w = k.world(THREE, { light: false });
  const ball = new THREE.Mesh(new THREE.SphereGeometry(120, 32, 16),
    new THREE.MeshStandardMaterial({ color: 0xffffff, roughness: 1 }));
  const lamp = new THREE.PointLight(0xffffff, 0, 0, 0);
  lamp.position.set(0, 0, 800);
  w.scene.add(ball, lamp);
  k.scene('lamp', 0, 30, (s) => {
    lamp.intensity = data.value.power; s.clear(0, 0, 0); w.draw(s);
  });
</script>"""
STAGE = """<!doctype html><meta charset="utf-8">
<script src="/kinetix.js"></script>
<script type="module">
  import * as THREE from 'three';
  const k = Kinetix.edit({ size: [960, 540], fps: 30, frames: 30 });
  const w = k.world(THREE);
  w.letters('MIGHTY', { font: 'Anton', size: 220, depth: 50 });
  w.stage();
  k.scene('stage', 0, 30, (s) => { s.clear(0, 0, 0); w.draw(s); });
</script>"""


def _first(path: str, width: int, height: int) -> npt.NDArray[np.float64]:
    """The delivered file's first frame, RGB."""
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", path, "-frames:v", "1", "-f", "rawvideo", "-pix_fmt",
         "rgb24", "-"],
        capture_output=True, check=True,
    ).stdout  # fmt: skip
    return np.frombuffer(raw, np.uint8).reshape(height, width, 3).astype(np.float64)


def test_a_lamp_patched_brighter_re_renders(tmp_path: Path) -> None:
    (tmp_path / "edit.html").write_text(LAMP, encoding="utf-8")
    seen = []
    for power in (0.5, 2.0):  # both lit: no black frame for the artefact check to catch
        (tmp_path / "timeline.json").write_text(f'{{"power": {power}}}', encoding="utf-8")
        seen.append(_first(api.export(str(tmp_path)).path, 640, 360)[180, 320].mean())
    assert seen[1] > seen[0] + 50, seen


def test_the_stage_sculpts_type_instead_of_blowing_it_out(tmp_path: Path) -> None:
    (tmp_path / "edit.html").write_text(STAGE, encoding="utf-8")
    picture = _first(api.export(str(tmp_path)).path, 960, 540)
    luma = picture.mean(axis=2)
    word = luma[luma > 12]
    assert word.size > 20_000, "the word is there"
    assert (word > 250).mean() < 0.1  # not flat white
    assert word.std() > 25  # light falls off across it
    cool = picture[..., 2] - picture[..., 0]
    assert cool.max() > 40 and cool.min() < -40  # a cool rim, a warm glow
