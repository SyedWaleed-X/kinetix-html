"""Light (ADR-120), against answers known without the code: bloom spreads a white dot into a
round glow, symmetric, and leaves a plate under its threshold untouched; god rays run from a
highlight away from the light; an anamorphic streak is wide, not tall; particles thrown one
way land on that side only, add light without darkening, and the same frame renders the same
pixels whether it is drawn first or after a later one (closed form in time, no state)."""

from pathlib import Path

import cv2
import numpy as np
import numpy.typing as npt
import pytest
from playwright.sync_api import Page

from conftest import in_page
from kinetix import cache

pytestmark = pytest.mark.slow

W, H = 640, 360
DOT = '<div id="dot" style="width:24px;height:24px;background:#fff"></div>'
GREY = '<div id="grey" style="width:200px;height:120px;background:#808080"></div>'
FRAMES = {
    "dot": "s.draw(dot)",
    "bloom": "s.draw(dot); s.bloom({ threshold: 0.8, intensity: 1, radius: 0.8 })",
    "grey": "s.draw(grey)",
    "grey_bloom": "s.draw(grey); s.bloom({ threshold: 0.7, knee: 0.05 })",
    "rays": "s.draw(dot); s.post(rays)",
    "flare": "s.draw(dot); s.post(flare)",
    "throw": "jet.time = 0.25; w.draw(s)",
    "seek": "jet.time = 0.25; w.draw(s)",
    "later": "jet.time = 0.6; w.draw(s)",
    "over": "s.draw(grey); jet.time = 0.25; w.draw(s)",
}
NAMES = list(FRAMES)


@pytest.fixture(scope="module")
def shots(tmp_path_factory: pytest.TempPathFactory) -> dict:
    folder = tmp_path_factory.mktemp("light")
    scenes = "\n".join(
        f"  k.scene('{name}', {i}, {i + 1}, (s) => {{ s.clear(0, 0, 0); {code}; }});"
        for i, (name, code) in enumerate(FRAMES.items())
    )
    (folder / "edit.html").write_text(
        f"""<!doctype html><meta charset="utf-8">{DOT}{GREY}
<script src="/kinetix.js"></script>
<script type="module">
  import * as THREE from 'three';
  const k = Kinetix.edit({{ size: [{W}, {H}], fps: 30, frames: {len(FRAMES)} }});
  const dot = k.html('#dot'), grey = k.html('#grey');
  const rays = k.shader(`vec4 pixel(vec2 uv) {{
    vec3 light = kx_rays(uv, vec2(0.5, -0.3), 0.5, 0.8, 0.98, vec3(1.0));
    return vec4(tex(uv).rgb + light * 4.0, 1.0); }}`);
  const flare = k.shader(`vec4 pixel(vec2 uv) {{
    return vec4(tex(uv).rgb + kx_anamorph(uv, 0.5, 200.0, vec3(1.0)) * 6.0, 1.0); }}`);
  const w = k.world(THREE, {{ light: false, antialias: false }});
  // Thrown right only: no spread, no gravity, no wander.
  const jet = w.particles('sparks', {{ at: [{W // 2}, {H // 2}, 0], dir: [1, 0, 0], spread: 0,
    gravity: 0, drag: 0, speed: [200, 600], count: 300, blur: 0 }});
{scenes}
</script>""",
        encoding="utf-8",
    )
    out = cache.folder("frames")
    order = [n for n in NAMES if n != "seek"] + ["seek"]  # 'seek' is drawn after 'later'

    def render_all(live: Page) -> None:
        for name in order:
            live.evaluate(
                "j => window.__kinetix.savePng(j.frame, j.name)",
                {"frame": NAMES.index(name), "name": f"frames/light-{folder.name}-{name}.png"},
            )

    in_page(folder, render_all)
    return {name: _rgb(out / f"light-{folder.name}-{name}.png") for name in NAMES}


def _rgb(png: Path) -> npt.NDArray[np.float64]:
    image = cv2.imread(str(png), cv2.IMREAD_COLOR)
    if image is None:
        raise FileNotFoundError(png)
    return image[..., ::-1].astype(np.float64)


def test_bloom_spreads_a_dot_into_a_round_glow_and_spares_what_is_under_threshold(
    shots: dict,
) -> None:
    glow = shots["bloom"].mean(axis=2) - shots["dot"].mean(axis=2)
    cy, cx = H // 2, W // 2
    ring = [glow[cy, cx + 30], glow[cy, cx - 30], glow[cy + 30, cx], glow[cy - 30, cx]]
    assert min(ring) > 3, ring  # light reaches 30 px out in every direction
    assert max(ring) - min(ring) <= 3, ring  # and evenly: round, not boxy or shifted
    assert glow[cy, cx + 30] > glow[cy, cx + 90] >= 0  # falling off with distance
    assert np.abs(shots["grey_bloom"] - shots["grey"]).max() <= 1


def test_god_rays_run_from_a_highlight_away_from_the_light(shots: dict) -> None:
    added = shots["rays"].mean(axis=2) - shots["dot"].mean(axis=2)
    cy, cx = H // 2, W // 2
    below = added[cy + 40 : cy + 80, cx - 3 : cx + 4].mean()
    above = added[cy - 80 : cy - 40, cx - 3 : cx + 4].mean()
    assert below > 4 * max(above, 0.25), (below, above)


def test_an_anamorphic_streak_is_wide_not_tall(shots: dict) -> None:
    added = shots["flare"].mean(axis=2) - shots["dot"].mean(axis=2)
    cy, cx = H // 2, W // 2
    side, up = added[cy, cx + 60], added[cy + 30, cx]
    assert side > 2 and up <= 1, (side, up)


def test_particles_go_where_they_are_thrown_and_only_add_light(shots: dict) -> None:
    lit = shots["throw"].max(axis=2) > 40
    right, left = lit[:, W // 2 + 8 :].sum(), lit[:, : W // 2 - 8].sum()
    assert right > 200 and left == 0, (right, left)
    # Over grey, every pixel is at least the grey it was: light, never a dark fringe.
    grey = shots["grey"]
    inside = grey.mean(axis=2) > 100
    assert (shots["over"][inside] >= grey[inside] - 1).all()


def test_a_particle_frame_is_the_same_drawn_first_or_after_a_later_one(shots: dict) -> None:
    assert np.abs(shots["seek"] - shots["throw"]).max() <= 1
    assert np.abs(shots["later"] - shots["throw"]).max() > 50  # and time does move them
