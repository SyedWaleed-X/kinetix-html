"""A frame is a function of its number, and a wrong word is an error (V11-12; F-08, F-12, F-37,
F-38, F-39, `Kinetix.strict`)."""

import json
import re
from pathlib import Path

import pytest
from playwright.sync_api import Page

from conftest import in_page
from kinetix import api, cache, export, vendor
from kinetix.errors import KinetixError
from test_identity import look, make, near, ship

pytestmark = pytest.mark.slow

# --- F-08: scenes that are not a function of their frame -----------------------------------

IMPURE = {
    "counter": "let n = 0;k.scene('count', 0, 60, (s) => { n++; s.clear(n / 240, 0, 0); });",
    "saturated counter": "let n = 0;"  # its pixels clip to white long before the end
    "k.scene('count', 0, 60, (s) => { n++; s.clear(n, n, n); });",
    "first call": "let first = true;"  # planning uses the first call up: frame 0 only
    "k.scene('count', 0, 60, (s) => { s.clear(first ? 1 : 0.5, 0.5, 0.5); first = s.frame < 0; });",
    "accumulating canvas": """
      const c = document.createElement('canvas'); c.width = 160; c.height = 90;
      const x = c.getContext('2d'), layer = k.canvas(c); let y = 0;
      k.scene('count', 0, 60, (s) => {
        if (!s.planning) { x.fillStyle = '#fff'; x.fillRect(0, 0, ++y, 90); }
        s.draw(layer, { key: 0 });
      });""",
    "DOM counter": "const el = document.querySelector('#a'), a = k.html('#a'); let n = 0;"
    "k.scene('count', 0, 60, (s) => {"
    " el.style.background = `rgb(${n++ % 250},0,0)`; s.draw(a); });",
}
# A transition counts from the frame its trigger was first DRAWN: a cold look at frame 45 shows
# its end, an export its middle.
IMPURE["css transition"] = (
    "const a = k.html('#a'); a.el.style.cssText = 'transition: background 1s linear';"
    "k.scene('count', 0, 60, (s) => {"
    " a.el.style.background = s.frame < 20 ? '#000' : '#fff'; s.draw(a); });"
)
LAYER = '<div id="a" class="layer"></div>'


@pytest.mark.parametrize("kind", IMPURE)
def test_an_impure_scene_is_an_error_naming_it(
    tmp_path: Path, kind: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    edit = make(tmp_path / "e", IMPURE[kind], markup=LAYER)
    before = set(cache.folder("segments").glob("*.h264"))
    if kind in (
        "first call",
        "css transition",
    ):  # three random frames of 60 may miss the one that differs
        monkeypatch.setattr(export, "PROBE_FRAMES", 60)
    with pytest.raises(KinetixError, match=r'"count".*not a function of its frame'):
        api.export(str(edit))
    left = set(cache.folder("segments").glob("*.h264")) - before
    assert not left, "a wrong segment must not stay in the cache"


def test_a_dirty_segment_shows_what_the_full_export_shows(tmp_path: Path) -> None:
    """F-56: planning runs GSAP to the end; a segment rendered alone after it rewound past a
    second fromTo() and showed that tween's start (found by the probe in ae_showcase)."""
    head = f'<script src="{_lib("gsap.min.js")}"></script>'
    body = (
        "const a = k.html('#a'); gsap.timeline()"
        ".fromTo('#a', { x: 0, '--o': 1 }, { '--o': 0, duration: 0.2 }, 0.1)"
        ".fromTo('#a', { '--o': 1 }, { '--o': 0, duration: 0.2 }, 2.5);"
        "k.scene('a', 0, 90, (s) => { s.clear(0, 0, s.frame < 60 ? 0 : V); s.draw(a); });"
    )
    css = "#a { background: #fff; opacity: var(--o) }"
    edit = make(tmp_path / "e", body.replace("V", "0.2"), markup=LAYER, css=css, head=head,
                frames=90)  # fmt: skip
    _, full = ship(edit)
    make(tmp_path / "e", body.replace("V", "0.21"), markup=LAYER, css=css, head=head, frames=90)
    rendered, again = ship(edit)
    assert rendered == 1 and full[65][0] < 20, full[65]
    assert abs(again[65][0] - full[65][0]) <= 8, (full[65], again[65])


def test_a_second_scene_is_not_blamed(tmp_path: Path) -> None:
    body = (
        "let n = 0; k.scene('pure', 0, 60, (s) => s.clear(0.1, 0.1, 0.1));"
        "const sh = k.shader('uniform float v; vec4 pixel(vec2 u) { return vec4(v); }');"
        "k.scene('guilty', 0, 60, (s) => s.fill(sh, { v: n++ / 999 }, { blend: 'add' }));"
    )
    with pytest.raises(KinetixError) as caught:
        api.export(str(make(tmp_path / "e", body)))
    assert '"guilty"' in str(caught.value) and '"pure"' not in str(caught.value)


def test_the_same_type_a_pixel_over_is_the_same_picture(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """What Chrome did to a pure edit's type after a rewind (an animated font-stretch): the same
    picture a pixel over, one level off. A scene that slides by 3 px is another matter."""
    monkeypatch.setattr(export, "PROBE_FRAMES", 60)
    body = (
        "const el = document.querySelector('#a'), a = k.html('#a'); let n = 0;"
        "k.scene('a', 0, 60, (s) => { if (!s.planning) n++;"
        " el.style.paddingLeft = 20 + (n > 60 ? SLIDE : 0) + 'px'; s.draw(a); });"
    )
    css = "#a { background: #fff; background-clip: content-box; box-sizing: border-box }"
    edit = make(tmp_path / "e", body.replace("SLIDE", "1"), markup=LAYER, css=css)
    api.export(str(edit))
    css = css.replace("#fff", "#eee")  # planned alike: another colour, or it would be cached
    edit = make(tmp_path / "f", body.replace("SLIDE", "6"), markup=LAYER, css=css)
    with pytest.raises(KinetixError, match=export.IMPURE):
        api.export(str(edit))


def _lib(name: str) -> str:
    if not (vendor.libs_dir() / name).is_file():
        pytest.skip(f"needs {name}")
    return f"/lib/{name}"


PURE = {
    "gsap": """
      gsap.ticker.lagSmoothing(500);
      const a = k.html('#a'), o = { v: 0 };
      const tl = gsap.timeline();
      tl.from('#a', { x: 40, opacity: 0, duration: 0.5, ease: 'back.out' })
        .to('#a', { rotation: 30, scale: 0.5, duration: 0.7 }, 0.4)
        .to(o, { v: 1, duration: 1 }, 0.2).set('#a', { background: '#0f0' }, 1.2);
      gsap.to('#a', { '--hue': 120, duration: 2 });
      k.scene('a', 0, 60, (s) => { s.clear(o.v / 2, 0, 0); s.draw(a); });""",
    "gsap made in a scene": """
      const a = k.html('#a'); let tl = null;
      k.scene('a', 0, 60, (s) => {
        tl ??= gsap.timeline().to('#a', { x: 40, rotation: 20, duration: 1.5 });
        s.draw(a);
      });""",
    "css and waapi": """
      const a = k.html('#a'), el = document.querySelector('#a');
      el.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 900, fill: 'both' });
      k.scene('a', 0, 60, (s) => { el.classList.toggle('late', s.frame >= 30); s.draw(a); });""",
    "three": """
      const r = new THREE.WebGLRenderer({ antialias: true, alpha: true });
      r.setSize(160, 90, false);
      const scene = new THREE.Scene(), cam = new THREE.PerspectiveCamera(50, 16 / 9, 0.1, 10);
      const box = new THREE.Mesh(new THREE.BoxGeometry(), new THREE.MeshNormalMaterial());
      scene.add(box); cam.position.z = 3;
      const layer = k.canvas(r.domElement);
      k.scene('a', 0, 60, (s) => {
        if (!s.planning) { box.rotation.set(s.t, s.t * 2, 0); r.render(scene, cam); }
        s.draw(layer, { key: s.frame });
      });""",
    "lottie": """
      const el = document.querySelector('#a'), a = k.html('#a');
      const anim = lottie.loadAnimation({ container: el, renderer: 'svg', loop: false,
        autoplay: false, animationData: { v: '5.7.0', fr: 30, ip: 0, op: 60, w: 160, h: 90,
          layers: [{ ty: 1, sw: 80, sh: 45, sc: '#ff8800', ks: { o: { a: 0, k: 100 },
            r: { a: 1, k: [{ t: 0, s: [0], e: [180], i: { x: [0.5], y: [1] },
              o: { x: [0.5], y: [0] } }, { t: 59, s: [180] }] },
            p: { a: 0, k: [80, 45, 0] }, a: { a: 0, k: [40, 22, 0] },
            s: { a: 0, k: [100, 100, 100] } }, ip: 0, op: 60, st: 0, ind: 1 }] } });
      k.scene('a', 0, 60, (s) => { anim.goToAndStop(s.frame, true); s.draw(a); });""",
    "random and uniforms left out": """
      const sh = k.shader('uniform float v; uniform vec2 w; '
        + 'vec4 pixel(vec2 u) { return vec4(v, w, 1.0); }');
      k.scene('a', 0, 60, (s) => {
        s.fill(sh, s.frame % 2 ? { v: Math.random() } : { w: [Math.random(), 0.5] });
        s.fill(sh, { v: 0.9, w: [0.8, s.frame / 60] }, { opacity: 0.5 });
      });""",
    "lazy set-up, captions, motion blur": """
      const a = k.html('#a'), el = document.querySelector('#a'); let made = null;
      const dot = document.createElement('canvas'); dot.width = dot.height = 20;
      dot.getContext('2d').fillRect(0, 0, 20, 20); const d = k.canvas(dot);
      const lines = [{ text: 'one two', start_s: 0.2, until_s: 1.5, words: [
        { text: 'one', start_s: 0.2, end_s: 0.6 }, { text: 'two', start_s: 0.6, end_s: 1.2 }] }];
      k.scene('a', 0, 60, (s) => {
        made ??= el.appendChild(document.createElement('b'));
        Kinetix.captionInto(made, Kinetix.caption(s.t, lines));
        s.clear(0.5, 0.5, 0.5); s.draw(a); s.draw(d, { x: s.frame * 5, w: 20, h: 20, key: 0,
          motionBlur: true });
      });""",
}


@pytest.mark.parametrize("kind", PURE)
def test_a_pure_edit_is_never_flagged(
    tmp_path: Path, kind: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(export, "PROBE_FRAMES", 60)  # every frame, not three lucky ones
    head = ""
    if kind.startswith("gsap"):
        head = f'<script src="{_lib("gsap.min.js")}"></script>'
    if kind == "lottie":
        head = f'<script src="{_lib("lottie.min.js")}"></script>'
    body = PURE[kind]
    css = "#a { background: #2244aa; } .late { animation: f 0.4s linear both }"
    css += " @keyframes f { to { transform: translateX(50px) } }"
    edit = make(tmp_path / "e", body, markup=LAYER, css=css, head=head, module=kind == "three")
    if kind == "three":
        url = _lib("three.module.min.js")
        page = edit / "edit.html"
        text = page.read_text("utf-8")
        text = text.replace("  const k =", f"  import * as THREE from '{url}';\n  const k =")
        page.write_text(text, "utf-8")
    made = api.export(str(edit))
    assert made.segments_rendered == 2
    assert made.ms_per_frame.probe > 0.1, "taken for rAF-driven code: nothing was probed"


# --- F-12: a wrong word is an error --------------------------------------------------------

SHADER = "const sh = k.shader('uniform float amt; uniform int n; uniform vec2 at;"
SHADER += " vec4 pixel(vec2 u) { return vec4(amt, at, float(n)); }');"
CANVAS = "const c = document.createElement('canvas'); c.width = 8; c.height = 8;"
CANVAS += "const l = k.canvas(c);"
WRONG = {
    "option": ("s.draw(l, { opactiy: 0.5, key: 0 })", r'"opactiy".*opacity'),
    "blend": ("s.draw(l, { blend: 'overlay', key: 0 })", r'blend.*"overlay".*screen'),
    "fit": ("s.draw(l, { fit: 'covr', key: 0 })", r'fit.*"covr"'),
    "NaN": ("s.draw(l, { x: 0 / 0, key: 0 })", r"x.*NaN"),
    "infinite": ("s.draw(l, { opacity: 1 / 0, key: 0 })", r"opacity.*Infinity"),
    "string": ("s.draw(l, { scale: '2', key: 0 })", r'scale.*"2"'),
    "pair": ("s.draw(l, { scale: [1, undefined], key: 0 })", r"scale"),
    "NaN key": ("s.draw(l, { key: 0 / 0 })", r"key.*NaN"),
    "motion blur": ("s.draw(l, { key: 0, motionBlur: 'yes' })", r'motionBlur.*"yes"'),
    "resource": ("s.draw('clip.mp4')", r"draw.*k\.video"),
    "fill option": ("s.fill(sh, { amt: 1 }, { x: 4 })", r'"x"'),
    "fill blend": ("s.fill(sh, { amt: 1 }, { blend: 'burn' })", r'blend.*"burn"'),
    "post option": ("s.post(sh, { amt: 1 }, { opacity: 1 })", r'"opacity"'),
    "not a shader": ("s.fill('vec4 pixel', {})", r"shader"),
    "clear": ("s.clear(0, 'x', 0)", r"clear"),
    "uniform": ("s.fill(sh, { amount: 1 })", r'"amount".*amt'),
    "uniform NaN": ("s.fill(sh, { amt: 0 / 0 })", r"amt.*NaN"),
    "uniform undefined": ("s.fill(sh, { amt: undefined })", r"amt.*undefined"),
    "uniform size": ("s.fill(sh, { at: [1, 2, 3] })", r"at.*vec2"),
    "uniform fraction": ("s.fill(sh, { n: 1.5 })", r"n.*int"),
    "uniform string": ("s.fill(sh, { amt: '1' })", r"amt.*float"),
    "uniforms without a shader": ("s.draw(l, { key: 0, uniforms: { amt: 1 } })", r"shader"),
}


def test_a_wrong_option_raises_and_names_itself(tmp_path: Path) -> None:
    body = SHADER + CANVAS
    for i, (call, _) in enumerate(WRONG.values()):
        body += f"k.scene('typo', {i}, {i + 1}, (s) => {{ {call}; }});"
    edit = make(tmp_path / "e", body, frames=len(WRONG))
    with pytest.raises(KinetixError, match=r'scene "typo".*opactiy'):
        api.export(str(edit))
    script = """async (n) => {
      const said = [];
      for (let f = 0; f < n; f++) {
        try { await window.__kinetix.seekFrame(f); said.push('drew it'); }
        catch (error) { said.push(error.message); }
      }
      return said;
    }"""
    said = in_page(edit, lambda page: page.evaluate(script, len(WRONG)))
    for (kind, (_, why)), message in zip(WRONG.items(), said, strict=True):
        assert re.search(f'scene "typo".*{why}', message), f"{kind}: {message}"


@pytest.mark.parametrize(
    ("call", "why"),
    [
        ("Kinetix.edit({ size: [160, 90], fps: 30, frames: 30, duration: 4 })", "duration"),
        ("Kinetix.edit({ size: [160, 90], fps: '30', frames: 30 })", "fps"),
        ("k.audio('a.wav', { gian: 1 })", "gian"),
        ("k.audio('a.wav', { gain: 0 / 0 })", "gain"),
        ("k.scene('x', 0, 30)", "scene x"),
    ],
)
def test_a_wrong_declaration_raises(tmp_path: Path, call: str, why: str) -> None:
    edit = make(tmp_path / "e", f"{call}; k.scene('a', 0, 30, () => {{}});", frames=30)
    if call.startswith("Kinetix.edit"):
        page = edit / "edit.html"
        text = page.read_text("utf-8")
        text = text.replace("Kinetix.edit({ size: [160, 90], fps: 30, frames: 30 })", call, 1)
        page.write_text(text.replace(f"{call}; k.scene", "k.scene"), "utf-8")
    with pytest.raises(KinetixError, match=why):
        api.export(str(edit))


def test_every_uniform_type_arrives(tmp_path: Path) -> None:
    body = """
      const sh = k.shader(`uniform int i; uniform bool b; uniform float a[2]; uniform vec2 v[2];
        uniform mat2 m; uniform ivec2 p; // uniform float gone;
        vec4 pixel(vec2 u) {
          bool ok = i == 3 && b && a[1] == 0.5 && v[1].y == 4.0 && m[1][0] == 3.0 && p.y == 7;
          return ok ? vec4(0., 1., 0., 1.) : vec4(1., 0., 0., 1.); }`);
      k.scene('a', 0, 30, (s) => s.fill(sh, { i: 3, b: true, a: [0.1, 0.5],
        v: [[1, 2], [3, 4]], m: [1, 2, 3, 4], p: [6, 7] }));"""
    _, colours = ship(make(tmp_path / "e", body, frames=30))
    assert near(colours[10], (0, 255, 0)), colours[10]


def test_a_comment_declares_no_uniform(tmp_path: Path) -> None:
    body = (
        "const sh = k.shader('// uniform float gone;\\nvec4 pixel(vec2 u) { return vec4(1.); }');"
    )
    body += "k.scene('a', 0, 30, (s) => s.fill(sh, { gone: 1 }));"
    with pytest.raises(KinetixError, match='"gone"'):
        api.export(str(make(tmp_path / "e", body, frames=30)))


# --- F-39: timers and dates follow the frame ------------------------------------------------

BOX = "const el = document.querySelector('#a'), a = k.html('#a'); let lit = 0;"
TIMERS = {
    "timeout": "setTimeout(() => { el.style.background = '#fff'; }, 500);",
    "interval": "const id = setInterval(() => { if (++lit === 5) { el.style.background = '#fff';"
    " clearInterval(id); } }, 100);",
    "chain": "const go = (n) => (n ? setTimeout(go, 100, n - 1)"
    " : (el.style.background = '#fff')); go(5);",
}


@pytest.mark.parametrize("kind", TIMERS)
def test_a_timer_fires_on_its_frame(tmp_path: Path, kind: str) -> None:
    body = f"{BOX} {TIMERS[kind]} k.scene('a', 0, 60, (s) => s.draw(a));"
    css = "#a { background: #000 }"
    edit = make(tmp_path / "e", body, markup=LAYER, css=css)
    levels = [c[0] for c in ship(edit)[1]] if kind == "chain" else look(edit, list(range(60)))
    lit = [f for f, level in enumerate(levels) if level > 128]
    assert lit == list(range(15, 60)), "500 ms is frame 15 at 30 fps"


def test_a_cleared_timer_never_fires(tmp_path: Path) -> None:
    body = f"{BOX} const t = setTimeout(() => {{ el.style.background = '#fff'; }}, 500);"
    body += "clearTimeout(t); k.scene('a', 0, 60, (s) => s.draw(a));"
    edit = make(tmp_path / "e", body, markup=LAYER, css="#a { background: #000 }")
    assert max(look(edit, list(range(60)))) < 20


def test_a_module_may_wait_before_it_declares_its_edit(tmp_path: Path) -> None:
    wait = "await new Promise((done) => requestIdleCallback(done));"
    wait += "await fetch('edit.html?again').then((r) => r.text());" * 20
    edit = make(tmp_path / "e", "k.scene('a', 0, 60, (s) => s.clear(1, 0, 0));", module=True)
    page = edit / "edit.html"
    text = page.read_text("utf-8")
    page.write_text(text.replace("  const k =", f"{wait} const k ="), "utf-8")
    assert near(ship(edit)[1][10], (255, 0, 0))


def test_dates_are_the_frame(tmp_path: Path) -> None:
    script = """async () => {
      await window.__kinetix.seekFrame(45);
      const d = new Date();
      return [d.getTime() - Date.UTC(2026, 0, 1), Date.now() - d.getTime(), d instanceof Date,
        new Date(2020, 1, 2).getMonth(), Date.UTC(1970, 0, 1), typeof Date(),
        new Date(Date()).getFullYear(), Object.prototype.toString.call(d)];
    }"""
    edit = make(tmp_path / "e", "k.scene('a', 0, 60, () => {});")
    got = in_page(edit, lambda page: page.evaluate(script))
    assert got == [1500, 0, True, 1, 0, "string", 2026, "[object Date]"]


# --- F-37, F-38: names and folders ----------------------------------------------------------


def test_a_name_is_not_a_url(tmp_path: Path) -> None:
    body = "const d = k.data('a#b %20.json'); k.scene('a', 0, 60, (s) => s.clear(d.value.v, 0, 0));"
    edit = make(tmp_path / "e", body)
    (edit / "a#b %20.json").write_text(json.dumps({"v": 1}), "utf-8")
    (edit / "edit.html").rename(edit / "take #2 50%.html")
    _, colours = ship(edit / "take #2 50%.html")
    assert near(colours[10], (255, 0, 0))


def test_the_edits_own_lib_and_fonts_come_first(tmp_path: Path) -> None:
    head = '<script src="/lib/mine.js"></script>'
    head += f'<script src="{_lib("gsap.min.js")}"></script>'
    body = "k.scene('a', 0, 60, (s) => s.clear(window.gsap === 'mine' ? MINE : 0, 0, 0));"
    edit = make(tmp_path / "e", body, head=head)
    (edit / "lib").mkdir()
    (edit / "lib/gsap.min.js").write_text("window.gsap = 'mine';", "utf-8")
    (edit / "lib/mine.js").write_text("export {}; window.MINE = 1;".removeprefix("export {}; "))
    (edit / "fonts").mkdir()
    (edit / "fonts/readme.txt").write_text("mine")
    _, colours = ship(edit)
    assert near(colours[10], (255, 0, 0)), "own lib/ comes first"


# --- the Studio's overlay -------------------------------------------------------------------


@pytest.mark.parametrize(("kind", "shown"), [("counter", True), ("gsap", False)])
def test_strict_names_an_impure_scene_while_it_is_looked_at(
    tmp_path: Path, kind: str, shown: bool
) -> None:
    impure = kind == "counter"
    head = "" if impure else f'<script src="{_lib("gsap.min.js")}"></script>'
    edit = make(tmp_path / "e", IMPURE[kind] if impure else PURE[kind], markup=LAYER, head=head)

    def look(page: Page) -> tuple[bool, str]:
        page.evaluate("() => { Kinetix.strict = true; }")
        page.evaluate(
            "() => { const s = document.querySelector('#k-scrub'); s.value = 20;"
            " s.dispatchEvent(new Event('input')); }"
        )
        page.wait_for_function(
            "() => document.querySelector('#k-strict').dataset.frame === '20'", polling=50
        )
        box = page.locator("#k-strict")
        return box.is_visible(), box.inner_text()

    visible, text = in_page(edit, look)
    assert visible is shown, text
    if shown:
        assert '"count"' in text and "not a function of its frame" in text
