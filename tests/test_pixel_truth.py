"""Pixel truth (V11-11, F-01, F-46): translucent layers, blends, opacity, rotation and fit land
on colours worked out by hand, on every path pixels take to the GPU.

Expected values are premultiplied "over" in 8-bit sRGB numbers (the engine's compositing space
until V12-10): 25 % of (255, 90, 20) on black is (64, 23, 5).
"""

import base64
from pathlib import Path

import cv2
import numpy as np
import pytest
from playwright.sync_api import Page

from conftest import in_page
from kinetix import api, export, eyes, project, session
from kinetix.proc import run, which
from test_edit import make_edit

pytestmark = pytest.mark.slow

TRUTH = (64, 23, 5)  # rgba(255,90,20,.25) over black
W, H = 320, 180

# One 80x180 quarter per path, each filled with rgba(255,90,20,.25).
SWATCH = "width:80px;height:180px;background:rgba(255,90,20,.25)"
PATHS = {
    "dom": f"""
      const el = document.createElement('div'); el.style.cssText = '{SWATCH}';
      document.body.append(el); return k.html(el);""",
    "canvas2d": """
      const c = document.createElement('canvas'); c.width = 80; c.height = 180;
      const x = c.getContext('2d');
      x.fillStyle = 'rgba(255,90,20,.25)'; x.fillRect(0, 0, 80, 180);
      return k.canvas(c);""",
    # What three.js writes: premultiplied colour into a premultiplied drawing buffer.
    "webgl_premultiplied": """
      const c = document.createElement('canvas'); c.width = 80; c.height = 180;
      const g = c.getContext('webgl2', { preserveDrawingBuffer: true, premultipliedAlpha: true });
      g.clearColor(64 / 255, 23 / 255, 5 / 255, 64 / 255); g.clear(g.COLOR_BUFFER_BIT);
      return k.canvas(c);""",
    "webgl_straight": """
      const c = document.createElement('canvas'); c.width = 80; c.height = 180;
      const g = c.getContext('webgl2', { preserveDrawingBuffer: true, premultipliedAlpha: false });
      g.clearColor(1, 90 / 255, 20 / 255, 64 / 255); g.clear(g.COLOR_BUFFER_BIT);
      return k.canvas(c);""",
}
# Run before the runtime loads: the browser then has no HTML-in-Canvas (the fallback path).
NO_HTML_IN_CANVAS = "<script>delete WebGL2RenderingContext.prototype.texElementSubImage2D;</script>"


def picture(edit: Path, frame: int = 0) -> np.ndarray:
    """One frame of the edit as the runtime drew it, (h, w, 3) RGB."""
    path, _ = export.render_frame(project.locate(edit), frame)
    image = cv2.imread(str(path))
    assert image is not None
    return image[:, :, ::-1]


def close(got: np.ndarray, want: tuple[int, int, int], tol: int = 2) -> bool:
    return bool(np.all(np.abs(got.astype(int) - np.array(want)) <= tol))


def drawn(folder: Path, body: str, *, head: str = "", markup: str = "", frames: int = 1) -> Path:
    edit = make_edit(folder, body, frames=frames)
    page = edit / "edit.html"
    text = page.read_text("utf-8").replace(
        '<div id="panel"></div>', f'<div id="panel"></div>{markup}{head}'
    )
    page.write_text(text, "utf-8")
    return edit


def one(make: str, options: str = "{ x: 160, y: 90 }", clear: str = "0, 0, 0") -> str:
    return (
        f"const layer = (() => {{ {make} }})();"
        f"k.scene('a', 0, 1, (s) => {{ s.clear({clear}); s.draw(layer, {options}); }});"
    )


@pytest.mark.parametrize("path", PATHS)
def test_a_translucent_layer_draws_at_its_alpha(tmp_path: Path, path: str) -> None:
    size = "{ x: 160, y: 90, w: 80, h: 180 }"
    frame = picture(drawn(tmp_path / "e", one(PATHS[path], size)))
    assert close(frame[90, 160], TRUTH), frame[90, 160]
    assert close(frame[90, 20], (0, 0, 0))


def test_a_translucent_layer_draws_at_its_alpha_in_the_fallback(tmp_path: Path) -> None:
    edit = drawn(tmp_path / "e", one(PATHS["dom"]), head=NO_HTML_IN_CANVAS)
    mode = in_page(edit, lambda page: page.evaluate("() => window.__kinetix.info.htmlMode"))
    assert mode == "foreignObject", "the test must really run the fallback"
    frame = picture(edit)
    assert close(frame[90, 160], TRUTH), frame[90, 160]


def test_a_straight_alpha_png_in_an_img_draws_at_its_alpha(tmp_path: Path) -> None:
    pixels = np.zeros((180, 80, 4), np.uint8)
    pixels[:] = (20, 90, 255, 64)  # BGRA, straight: what a PNG stores
    ok, encoded = cv2.imencode(".png", pixels)
    assert ok
    src = "data:image/png;base64," + base64.b64encode(encoded.tobytes()).decode()
    markup = f'<div id="p"><img src="{src}" width="80" height="180" style="display:block"></div>'
    body = one("return k.html('#p');")
    edit = drawn(tmp_path / "e", body, markup=markup)
    assert close(picture(edit)[90, 160], TRUTH), picture(edit)[90, 160]


def test_the_delivered_mp4_holds_the_translucent_colours(tmp_path: Path) -> None:
    """Law 1: the four paths side by side, read back from the exported file."""
    make = "".join(f"const l{i} = (() => {{ {js} }})();" for i, js in enumerate(PATHS.values()))
    draws = "".join(
        f"s.draw(l{i}, {{ x: {40 + 80 * i}, y: 90, w: 80, h: 180 }});" for i in range(4)
    )
    edit = drawn(
        tmp_path / "e",
        f"{make} k.scene('a', 0, 10, (s) => {{ s.clear(0, 0, 0); {draws} }});",
        frames=10,
    )
    made = api.export(str(edit), bitrate_mbps=4.0)
    ffmpeg = which("ffmpeg")
    assert ffmpeg
    raw = tmp_path / "f.png"
    cmd = [ffmpeg, "-v", "error", "-y", "-i", made.path, "-vf", "select=eq(n\\,5)"]
    assert run([*cmd, "-frames:v", "1", str(raw)]).ok
    frame = cv2.imread(str(raw))
    assert frame is not None
    for i, name in enumerate(PATHS):
        got = frame[60:120, 20 + 80 * i : 60 + 80 * i, ::-1].reshape(-1, 3).mean(0)
        assert close(got, TRUTH, 3), (name, got)  # +1: 8-bit 4:2:0 rounding


def test_white_text_edges_match_chromes_own_screenshot(tmp_path: Path) -> None:
    # 300 px: Chrome draws glyphs this big as paths, soft-edged even where the system's font
    # smoothing is off (as on the dev PC: smaller type is then aliased everywhere, here too).
    css = (
        "#t{width:320px;height:180px;margin:0;color:#fff;overflow:hidden;"
        "font:700 300px/180px Archivo;text-align:center}"
    )
    markup = f'<style>{css}</style><div id="t">S</div>'
    body = "const t = k.html('#t'); k.scene('a', 0, 1, (s) => { s.clear(0,0,0); s.draw(t); });"
    edit = drawn(tmp_path / "e", body, markup=markup)
    ours = picture(edit)

    # The same element on a black page, painted by Chrome itself.
    plain = make_edit(tmp_path / "p", "k.scene('a', 0, 1, (s) => s.clear(0,0,0));", frames=1)

    def shot(page: Page) -> bytes:
        page.evaluate(
            """async ([css, text]) => {
              await document.fonts.load('700 300px Archivo');
              document.body.replaceChildren();
              const style = document.createElement('style'); style.textContent = css;
              const el = document.createElement('div'); el.id = 't'; el.textContent = text;
              document.body.append(style, el); document.body.style.background = '#000';
            }""",
            [css, "S"],
        )
        return page.screenshot(clip={"x": 0, "y": 0, "width": W, "height": H})

    theirs = cv2.imdecode(np.frombuffer(in_page(plain, shot), np.uint8), 1)
    assert theirs is not None
    edge = (theirs > 20) & (theirs < 235)
    assert edge.sum() > 500, "the screenshot must hold anti-aliased edges"
    off = np.abs(ours.astype(int) - theirs.astype(int))
    assert off.max() <= 12 and off[edge].mean() <= 3, (off.max(), off[edge].mean())


# --- compositing formulas, each pinned by hand (the F-46 mutants) --------------------------

# A half-transparent (200, 100, 40) at alpha .5 over the backdrop (60, 120, 180):
# premultiplied source S = (100, 50, 20), a = 128/255.
BLENDS = {
    "normal": (130, 110, 110),  # S + D(1 - a)
    "add": (160, 170, 200),  # S + D
    "screen": (136, 146, 186),  # S + D(1 - S)
    "multiply": (53, 83, 104),  # S D + D(1 - a)
}


@pytest.mark.parametrize("blend", BLENDS)
def test_blend_modes(tmp_path: Path, blend: str) -> None:
    make = (
        "const el = document.createElement('div');"
        "el.style.cssText = 'width:80px;height:80px;background:rgba(200,100,40,.5)';"
        "document.body.append(el); return k.html(el);"
    )
    body = one(make, f"{{ x: 160, y: 90, blend: '{blend}' }}", "60/255, 120/255, 180/255")
    frame = picture(drawn(tmp_path / "e", body))
    assert close(frame[90, 160], BLENDS[blend]), frame[90, 160]
    assert close(frame[20, 20], (60, 120, 180)), "outside the layer the backdrop is untouched"


def _solid(colour: str, w: int, h: int) -> str:
    return (
        "const el = document.createElement('div');"
        f"el.style.cssText = 'width:{w}px;height:{h}px;background:{colour}';"
        "document.body.append(el); return k.html(el);"
    )


def test_opacity_is_linear(tmp_path: Path) -> None:
    body = one(_solid("#c86428", 80, 80), "{ x: 160, y: 90, opacity: 0.5 }")
    got = picture(drawn(tmp_path / "e", body))[90, 160]
    assert close(got, (100, 50, 20)), got


def test_rotation_is_clockwise_degrees(tmp_path: Path) -> None:
    """A wide bar turned +45 degrees runs top-left to bottom-right (y is down, as in CSS)."""
    body = one(_solid("#fff", 160, 20), "{ x: 160, y: 90, rotation: 45 }")
    frame = picture(drawn(tmp_path / "e", body))
    assert frame[130, 200].min() > 240 and frame[50, 120].min() > 240
    assert frame[50, 200].max() < 15 and frame[130, 120].max() < 15


def _ramp_canvas() -> str:  # 100x100: left half red, right half blue
    return (
        "const c = document.createElement('canvas'); c.width = 100; c.height = 100;"
        "const x = c.getContext('2d'); x.fillStyle = '#f00'; x.fillRect(0, 0, 50, 100);"
        "x.fillStyle = '#00f'; x.fillRect(50, 0, 50, 100); return k.canvas(c);"
    )


@pytest.mark.parametrize(
    ("fit", "left", "red"),
    [("contain", (0, 0, 0), (255, 0, 0)), ("cover", (255, 0, 0), (255, 0, 0))],
    ids=["contain", "cover"],
)
def test_fit(tmp_path: Path, fit: str, left: tuple, red: tuple) -> None:
    """A square in a 200x100 box: contain leaves 50 px bars, cover fills and crops."""
    options = f"{{ x: 160, y: 90, w: 200, h: 100, fit: '{fit}' }}"
    frame = picture(drawn(tmp_path / "e", one(_ramp_canvas(), options, "0, 0, 0")))
    assert close(frame[90, 80], left), frame[90, 80]
    assert close(frame[90, 140], red)
    assert close(frame[90, 180], (0, 0, 255))


def test_a_changed_dom_layer_is_uploaded_again(tmp_path: Path) -> None:
    body = _solid("#f00", 80, 80).replace("return k.html(el);", "const layer = k.html(el);")
    body += """k.scene('a', 0, 2, (s) => {
      el.style.background = s.frame ? '#00f' : '#f00';
      s.clear(0, 0, 0); s.draw(layer, { x: 160, y: 90 });
    });"""
    edit = drawn(tmp_path / "e", body, frames=2)
    shots = in_page(
        edit, lambda page: page.evaluate("() => window.__kinetix.snapshots([0, 1], 320)")
    )
    for shot, want in zip(shots, [(255, 0, 0), (0, 0, 255)], strict=True):
        image = cv2.imdecode(np.frombuffer(base64.b64decode(shot), np.uint8), 1)
        assert image is not None
        got = image[90, 160, ::-1]
        assert close(got, want, 6), got


def test_an_echo_draws_four_different_frames_of_one_clip(tmp_path: Path) -> None:
    """Frame n of the clip is gray 16 + 6n; each export frame draws four neighbours at once,
    oldest first, from a pool of four textures: recycling one still in use shows twice."""
    folder = tmp_path / "e"
    folder.mkdir()
    ffmpeg = which("ffmpeg")
    assert ffmpeg
    source = "color=c=black:s=320x180:r=30:d=1,geq=lum=16+6*N:cb=128:cr=128"
    encode = ["-c:v", "libx264", "-qp", "4", "-pix_fmt", "yuv420p"]
    assert run([ffmpeg, "-v", "error", "-f", "lavfi", "-i", source, *encode,
                str(folder / "c.mp4")]).ok  # fmt: skip
    body = """const clip = k.video('c.mp4');
      k.scene('a', 0, 12, (s) => { s.clear(0, 0, 0);
        for (let i = 0; i < 4; i++) {
          s.draw(clip, { frame: s.frame + i, x: 40 + 80 * i, y: 90, w: 80, h: 180 });
        } });"""
    edit = drawn(folder, body, frames=12)
    made = api.export(str(edit), bitrate_mbps=4.0)
    for n, frame in enumerate(eyes.gray_frames(Path(made.path))):
        h, w = frame.shape
        levels = [float(frame[h // 2, int(w * (i + 0.5) / 4)]) for i in range(4)]
        steps = np.diff(levels)
        assert steps.min() > 3 and steps.max() < 11, (n, levels)


def test_easings_have_their_published_values(tmp_path: Path) -> None:
    edit = make_edit(tmp_path / "e", "k.scene('a', 0, 1, (s) => s.clear(0,0,0));", frames=1)
    got = in_page(
        edit,
        lambda page: page.evaluate(
            "() => ['linear', 'inCubic', 'outCubic'].map((n) => [0, .25, .5, 1].map("
            "(t) => Kinetix.ease[n](t)))"
        ),
    )
    assert got[0] == pytest.approx([0, 0.25, 0.5, 1])
    assert got[1] == pytest.approx([0, 0.015625, 0.125, 1])
    assert got[2] == pytest.approx([0, 0.578125, 0.875, 1])  # 1 - (1 - t)^3


def test_the_export_holds_the_picture_render_frames_shows(tmp_path: Path) -> None:
    """The delivered frames are bright where the edit is bright (an export is not just green)."""
    assert session.ACTIVE is not None
    body = one(_solid("#fff", 320, 180)).replace("0, 1, (s)", "0, 10, (s)")
    edit = drawn(tmp_path / "e", body, frames=10)
    made = api.export(str(edit), bitrate_mbps=2.0)
    assert min(float(f.mean()) for f in eyes.gray_frames(Path(made.path))) > 240


def test_a_preview_draw_never_overlaps_an_export(clip: Path, tmp_path: Path) -> None:
    """The page's own draw of frame 0 is still decoding when the host asks for frames: the
    frames the host gets must be the ones it would get alone."""
    folder = tmp_path / "e"
    folder.mkdir()
    (folder / "c.mp4").write_bytes(clip.read_bytes())
    body = """const clip = k.video('c.mp4');
      k.scene('a', 0, 30, (s) => { for (let i = 0; i < 4; i++) {
        s.draw(clip, { frame: s.frame * 4 + i * 20, x: 40 + 80 * i, y: 90, w: 80, h: 180 });
      } });"""
    edit = drawn(folder, body, frames=30)
    script = """async (overlap) => {
      const host = window.__kinetix, scrub = document.querySelector('#k-scrub');
      host.plan(30); // cancels the page's own first draw
      const out = [];
      for (const f of [3, 4, 5, 6]) {
        if (overlap) { scrub.value = 20 - f; scrub.dispatchEvent(new Event('input')); }
        const shot = host.snapshots([f], 320);
        if (overlap) { scrub.value = 24 - f; scrub.dispatchEvent(new Event('input')); }
        out.push((await shot)[0]);
      }
      return out;
    }"""
    alone = in_page(edit, lambda page: page.evaluate(script, False))
    assert in_page(edit, lambda page: page.evaluate(script, True)) == alone
