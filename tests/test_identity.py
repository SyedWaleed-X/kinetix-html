"""Identity is the whole closure (V11-12; F-04, F-05, F-09, F-43): a byte a frame can see changes
that frame's key, and nothing else's. Every picture is read from the delivered MP4."""

import json
import os
import time
from collections.abc import Callable
from pathlib import Path

import cv2
import numpy as np
import pytest

from conftest import in_page
from kinetix import api, export, project, vendor
from kinetix.proc import require, run, run_bytes

pytestmark = pytest.mark.slow

RED, GREEN = (200, 40, 40), (40, 200, 40)
PAGE = """<!doctype html><meta charset="utf-8">
<style>html, body {{ background: #000; }} .layer {{ width: 160px; height: 90px; }} {css}</style>
{markup}
<script src="/kinetix.js"></script>{head}
<script{module}>
  const k = Kinetix.edit({{ size: [160, 90], fps: 30, frames: {frames} }});
  {body}
</script>"""


def make(
    folder: Path, body: str, *, markup: str = "", css: str = "", head: str = "",
    frames: int = 60, module: bool = False,
) -> Path:  # fmt: skip
    folder.mkdir(parents=True, exist_ok=True)
    kind = ' type="module"' if module else ""
    tag = f"<meta name=test content={folder.parent.name}>"
    markup = markup.replace('class="layer', f'data-test="{folder.parent.name}" class="layer')
    text = PAGE.format(
        body=body, markup=tag + markup, css=css, head=head, frames=frames, module=kind
    )
    (folder / "edit.html").write_bytes(text.encode())
    return folder


def image(path: Path, rgb: tuple[int, int, int]) -> None:
    """A BMP: two colours make files of exactly the same size."""
    data = np.full((90, 160, 3), rgb[::-1], np.uint8)
    path.write_bytes(cv2.imencode(".bmp", data)[1].tobytes())


def keep_times(path: Path, write: Callable[[], object]) -> None:
    """Change the file in place, keeping its size and its mtime."""
    stat = path.stat()
    time.sleep(0.05)  # the file system's clock ticks every few ms
    write()
    assert path.stat().st_size == stat.st_size, "the swap must keep the size"
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns))


def ship(edit: Path) -> tuple[int, list[tuple[int, ...]]]:
    """Export: (segments rendered, each delivered frame's mean RGB)."""
    made = api.export(str(edit), bitrate_mbps=4.0)
    cmd = [require("ffmpeg", fix=""), "-v", "error", "-i", made.path, "-f", "rawvideo"]
    raw = run_bytes([*cmd, "-pix_fmt", "rgb24", "pipe:1"])
    frames = np.frombuffer(raw, np.uint8).reshape(made.frames, -1, 3).mean(axis=1)
    return made.segments_rendered, [tuple(round(float(v)) for v in frame) for frame in frames]


def look(edit: Path, frames: list[int]) -> list[int]:
    """The mean level of some frames, drawn in order in one page: what an export would encode
    (the control below goes through the MP4)."""
    shots = in_page(edit, lambda page: export._snap(page, frames, 160))
    return [round(float(shot.mean())) for shot in shots]


def near(got: tuple[int, ...], want: tuple[int, int, int], tol: int = 8) -> bool:
    return all(abs(a - b) <= tol for a, b in zip(got, want, strict=True))


# Layer A (frames 0-29) sees the file; layer B (30-59) sees nothing that changes.
TWO = """
  const a = k.html('#a'), b = k.html('#b');
  k.scene('a', 0, 30, (s) => s.draw(a));
  k.scene('b', 30, 60, (s) => s.draw(b));"""
A = '<div id="a" class="layer"></div>'
B = '<div id="b" class="layer" style="background: #222288"></div>'
USE = (
    '<div id="a" class="layer"><svg width="160" height="90" viewBox="0 0 160 90">'
    '<use href="s.svg#s"/></svg></div>'
)


def _svg(rgb: tuple[int, int, int]) -> str:
    colour = "#{:02x}{:02x}{:02x}".format(*rgb)
    return (
        '<svg xmlns="http://www.w3.org/2000/svg">'
        f'<rect id="s" width="160" height="90" fill="{colour}"/></svg>'
    )


SEEN: dict[str, tuple[str, str, str]] = {
    "img": ("a.bmp", '<div id="a" class="layer"><img src="a.bmp"></div>', ""),
    "css url": ("a.bmp", A, "#a { background: url(a.bmp); }"),
    "pseudo": ("a.bmp", A, "#a::before { content: url('a.bmp'); display: block; }"),
    "variable": ("a.bmp", A, "#a { --p: url('a.bmp'); background: var(--p); }"),
    "inline style": ("a.bmp", A.replace(">", ' style="background: url(a.bmp)">', 1), ""),
    "svg use": ("s.svg", USE, ""),
}


def test_a_swapped_file_renders_exactly_the_segments_that_see_it(tmp_path: Path) -> None:
    """One edit, a second per way of seeing a file, and one that sees none."""
    kinds = list(SEEN)
    markup, css, body = B, "", "const b = k.html('#b');"
    for i, (kind, (name, layer, rules)) in enumerate(SEEN.items()):
        own = f"{i}{name}"
        markup += layer.replace('id="a"', f'id="a{i}"').replace(name, own)
        css += rules.replace("#a", f"#a{i}").replace(name, own)
        body += f"const a{i} = k.html('#a{i}');"
        body += f"k.scene('{kind}', {i * 30}, {i * 30 + 30}, (s) => s.draw(a{i}));"
    last = len(kinds) * 30
    body += f"k.scene('b', {last}, {last + 30}, (s) => s.draw(b));"
    edit = make(tmp_path / "e", body, markup=markup, css=css, frames=last + 30)

    def write(i: int, rgb: tuple[int, int, int]) -> None:
        name = SEEN[kinds[i]][0]
        if name.endswith(".svg"):
            (edit / f"{i}{name}").write_text(_svg(rgb), "utf-8")
        else:
            image(edit / f"{i}{name}", rgb)

    for i in range(len(kinds)):
        write(i, RED)
    rendered, colours = ship(edit)
    assert rendered == len(kinds) + 1
    # Same size, same mtime: nothing but the bytes says the file changed. One file, then the rest.
    for swapped in ([0], range(1, len(kinds))):
        for i in swapped:
            file = edit / f"{i}{SEEN[kinds[i]][0]}"
            assert near(colours[i * 30 + 10], RED), (kinds[i], colours[i * 30 + 10])
            keep_times(file, lambda i=i: write(i, GREEN))
        rendered, now = ship(edit)
        for i in swapped:
            shown = now[i * 30 + 10]
            assert near(shown, GREEN), f"{kinds[i]}: a stale picture was exported as new: {shown}"
        assert rendered == len(swapped), "only the segments that see the files"


@pytest.mark.parametrize("where", ["own", "inside"])
def test_a_swapped_font_renders_the_segments_that_use_it(tmp_path: Path, where: str) -> None:
    fonts = [vendor.fonts_dir() / f.asset.file for f in vendor.present_fonts()]
    if len(fonts) < 2:
        pytest.skip("needs two library typefaces")
    face = '@font-face { font-family: "Own"; src: url("type/own.ttf"); }'
    use = '.t { font: 60px/1 "Own"; color: #fff; background: #000; }'
    markup = '<div id="a" class="layer t">HXO</div>' + B
    if where == "inside":
        markup = '<div id="a" class="layer"><p class="t">HXO</p></div>' + B
    edit = make(tmp_path / "e", TWO, markup=markup, css=f"{face} {use}")
    (edit / "type").mkdir()
    (edit / "type/own.ttf").write_bytes(fonts[0].read_bytes())
    _, before = ship(edit)
    (edit / "type/own.ttf").write_bytes(fonts[-1].read_bytes())
    rendered, after = ship(edit)
    assert before[10] != after[10], "the old typeface was exported as new"
    assert rendered == 1, "only the segment whose type uses it"


def keyed(edit: Path, colour: str, note: str = "", options: str = ", { key: 0 }") -> None:
    body = """
  const c = document.createElement('canvas'); c.width = 160; c.height = 90;
  const x = c.getContext('2d'), layer = k.canvas(c), other = k.html('#b');
  k.scene('a', 0, 30, (s) => {
    if (!s.planning) { x.fillStyle = 'COLOUR'; x.fillRect(0, 0, 160, 90); } NOTE
    s.draw(layerOPTIONS);
  });
  k.scene('b', 30, 60, (s) => s.draw(other));"""
    body = body.replace("COLOUR", colour).replace("NOTE", note).replace("OPTIONS", options)
    make(edit, body, markup=B)


@pytest.mark.parametrize("options", [", { key: 0 }", ""], ids=["keyed", "opaque"])
def test_a_canvas_is_bound_to_the_code_that_draws_it(tmp_path: Path, options: str) -> None:
    edit = tmp_path / "e"
    keyed(edit, "rgb(200,40,40)", options=options)
    rendered, colours = ship(edit)
    assert rendered == 2 and near(colours[10], RED)
    keyed(edit, "rgb(200,40,40)", note="// the author's note", options=options)
    assert ship(edit)[0] == 0, "a comment draws nothing"
    keyed(edit, "rgb(40,200,40)", note="/* another */", options=options)
    rendered, colours = ship(edit)
    assert near(colours[10], GREEN), f"the old code's picture: {colours[10]}"
    assert rendered == 1, "the other segment holds no canvas"


PAINT = """
  const c = document.createElement('canvas'); c.width = 160; c.height = 90;
  const x = c.getContext('2d'), layer = k.canvas(c);
  k.scene('a', 0, 60, (s) => { HOW; s.draw(layer, { key: 0 }); });"""


def test_a_keyed_canvas_is_bound_to_external_scripts(tmp_path: Path) -> None:
    body = PAINT.replace("HOW", "x.fillStyle = COLOUR; x.fillRect(0, 0, 160, 90)")
    edit = make(tmp_path / "e", body, head='<script src="code.js"></script>')
    (edit / "code.js").write_text("window.COLOUR = 'rgb(200,40,40)';", "utf-8")
    assert near(ship(edit)[1][10], RED)
    (edit / "code.js").write_text("window.COLOUR = 'rgb(40,200,40)';", "utf-8")
    rendered, colours = ship(edit)
    assert rendered == 2 and near(colours[10], GREEN), colours[10]


def test_a_keyed_canvas_is_bound_to_the_textures_its_code_loads(tmp_path: Path) -> None:
    body = """
  const tex = new Image(); tex.src = 'a.bmp'; await tex.decode();""" + PAINT.replace(
        "HOW", "x.drawImage(tex, 0, 0)"
    )
    edit = make(tmp_path / "e", body, module=True)
    text = (edit / "edit.html").read_text("utf-8")
    first = "const tex = new Image(); tex.src = 'a.bmp'; await tex.decode();"
    text = text.replace(first, "").replace("  const k =", f"  {first}\n  const k =")
    (edit / "edit.html").write_text(text, "utf-8")
    image(edit / "a.bmp", RED)
    assert near(ship(edit)[1][10], RED)
    keep_times(edit / "a.bmp", lambda: image(edit / "a.bmp", GREEN))
    assert near(ship(edit)[1][10], GREEN), "the old texture was exported as new"


# F-05: a layer driven from outside its own markup: (css, once, each frame). Levels must rise.
SHADOW = (
    "const root = el.attachShadow({ mode: 'open' });"
    "root.innerHTML = '<div style=\"width:160px;height:90px\"></div>';"
)
DRIVEN: dict[str, tuple[str, str, str]] = {
    "inline style (control)": ("", "", "el.style.background = C(s.frame);"),
    "root variable": (
        "#a { background: var(--c); }", "",
        "document.documentElement.style.setProperty('--c', C(s.frame));"),
    "body class": (
        ".k0 #a { background: #202020 } .k1 #a { background: #808080 }"
        " .k2 #a { background: #e0e0e0 }", "",
        "document.body.className = 'k' + Math.floor(s.frame / 10);"),
    "stage class": (
        ".k0 #a { background: #202020 } .k1 #a { background: #808080 }"
        " .k2 #a { background: #e0e0e0 }", "",
        "el.parentElement.className = 'k' + Math.floor(s.frame / 10);"),
    "style text": (
        "", "const st = document.createElement('style'); document.head.append(st);",
        "st.textContent = '#a { background: ' + C(s.frame) + ' }';"),
    "insertRule": (
        "", "const sh = document.styleSheets[0], n = sh.cssRules.length;",
        "while (sh.cssRules.length > n) sh.deleteRule(n);"
        "sh.insertRule('#a { background: ' + C(s.frame) + ' }', n);"),
    "rule style": (
        "#a { background: #000 }",
        "const rule = [...document.styleSheets].flatMap((x) => [...x.cssRules])"
        ".find((r) => r.selectorText === '#a');",
        "rule.style.background = C(s.frame);"),
    "adopted sheet": (
        "", "const ad = new CSSStyleSheet(); document.adoptedStyleSheets = [ad];",
        "ad.replaceSync('#a { background: ' + C(s.frame) + ' }');"),
    "shadow content": ("", SHADOW, "root.firstChild.style.background = C(s.frame);"),
    "shadow sheet": (
        "", SHADOW + "const ss = new CSSStyleSheet(); root.adoptedStyleSheets = [ss];",
        "ss.replaceSync('div { background: ' + C(s.frame) + ' }');"),
    "scroll": (
        "#a { overflow: hidden }",
        "el.innerHTML = '<div style=\"height:900px;"
        "background:linear-gradient(#000,#fff)\"></div>';",
        "el.scrollTop = s.frame * 25;"),
    "sibling": (
        "#b.k1 + #a { background: #808080 } #b.k2 + #a { background: #e0e0e0 }"
        " #a { background: #202020 }",
        "k.html('#b'); k.html('#a');",
        "document.querySelector('#b').className = 'k' + Math.floor(s.frame / 10);"),
    "has": (
        "body:has(#b.k1) #a { background: #808080 } body:has(#b.k2) #a { background: #e0e0e0 }"
        " #a { background: #202020 }", "",
        "document.querySelector('#b').className = 'k' + Math.floor(s.frame / 10);"),
    "ancestor animation": (
        "@property --g { syntax: '<color>'; inherits: true; initial-value: #000 }"
        " @keyframes g { to { --g: #fff } } html { animation: g 1s linear forwards }"
        " #a { background: var(--g) }", "", ""),
}  # fmt: skip


@pytest.mark.parametrize("kind", DRIVEN)
def test_a_layer_driven_from_outside_its_markup_moves(tmp_path: Path, kind: str) -> None:
    css, setup, each = DRIVEN[kind]
    body = (
        "const el = document.querySelector('#a'), a = k.html('#a');"
        "const C = (f) => `rgb(${f * 8},${f * 8},${f * 8})`;"
        f"{setup} k.scene('a', 0, 30, (s) => {{ {each} s.draw(a); }});"
    )
    edit = make(tmp_path / "e", body, markup=B + A, css=css, frames=30)
    levels = look(edit, [0, 15, 29])
    assert levels[0] + 20 < levels[1] < levels[2] - 20, levels


FADES = {
    "style": "el.style.opacity = s.frame / 30;",
    "will-change": "el.style.willChange = 'opacity'; el.style.opacity = s.frame / 30;",
    "waapi": "w ??= el.animate([{ opacity: 0 }, {}], { duration: 1000, fill: 'both' });",
    "css": "el.className = 'layer fade';",
}


@pytest.mark.parametrize("kind", FADES)
def test_the_opacity_of_a_layers_own_root_is_drawn(tmp_path: Path, kind: str) -> None:
    """F-55, found by the purity probe: it froze at its second frame, or was ignored."""
    body = (
        "let w; const el = document.querySelector('#a'), a = k.html('#a');"
        f"k.scene('a', 0, 30, (s) => {{ {FADES[kind]} s.draw(a); }});"
    )
    css = "#a { background: #fff } .fade { animation: f 1s linear both }"
    css += " @keyframes f { from { opacity: 0 } }"
    edit = make(tmp_path / "e", body, markup=A, css=css, frames=30)
    # Through the MP4 once; the others as the page draws them, every frame of the way.
    levels = [c[0] for c in ship(edit)[1]] if kind == "style" else look(edit, list(range(30)))
    for f in (5, 15, 25):
        assert abs(levels[f] - f * 8.5) <= 12, (f, levels)


@pytest.mark.parametrize("how", ["translate({x}px, 0)", "translate3d({x}px, 0, 0)"])
def test_the_transform_of_a_layers_own_root_is_drawn_every_frame(tmp_path: Path, how: str) -> None:
    move = how.replace("{x}", "${20 + s.frame * 4}")
    body = (
        "const el = document.querySelector('#a'), a = k.html('#a');"
        f"k.scene('a', 0, 30, (s) => {{ el.style.transform = `{move}`; s.draw(a); }});"
    )
    css = "#a { background: #fff }"
    levels = look(make(tmp_path / "e", body, markup=A, css=css, frames=30), list(range(26)))
    for f in (0, 10, 25):  # the part of the 160 px it still covers
        assert abs(levels[f] - 255 * (140 - f * 4) / 160) <= 8, (f, levels[f])


def test_a_typed_value_is_part_of_the_layer(tmp_path: Path) -> None:
    body = (
        "const a = k.html('#a'), box = document.querySelector('#box');"
        "k.scene('a', 0, 30, (s) => { box.checked = s.frame >= 15; s.draw(a); });"
    )
    markup = '<div id="a" class="layer"><input type="checkbox" id="box"></div>'
    css = "#box { appearance: none; margin: 0; width: 160px; height: 90px; background: #282828 }"
    css += " #box:checked { background: #e0e0e0 }"
    before, after = look(make(tmp_path / "e", body, markup=markup, css=css, frames=30), [5, 25])
    assert before < 60 < 200 < after, (before, after)


def test_a_patch_landing_during_the_mux_is_not_filed_as_rendered(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def write(v: float) -> Path:
        return make(tmp_path / "e", f"k.scene('a', 0, 60, (s) => s.clear({v}, {v}, {v}));")

    edit = write(0.2)
    real = export._splice

    def patched_meanwhile(source: Path, plan: dict, out: Path) -> None:
        write(0.8)
        real(source, plan, out)

    monkeypatch.setattr(export, "_splice", patched_meanwhile)
    assert near(ship(edit)[1][10], (51, 51, 51))
    monkeypatch.setattr(export, "_splice", real)
    rendered, colours = ship(edit)
    assert rendered == 2 and near(colours[10], (204, 204, 204)), (rendered, colours[10])


def test_variants_never_return_an_old_sheet(tmp_path: Path) -> None:
    def write(gain: float) -> Path:
        head = '<script src="/__kinetix/json?src=timeline.json&as=T"></script>'
        body = f"k.scene('a', 0, 60, (s) => s.clear(T.v * {gain}, 0, 0));"
        return make(tmp_path / "e", body, head=head)

    edit = write(0.5)
    (edit / "timeline.json").write_text(json.dumps({"v": 0.1}), "utf-8")

    def look() -> bytes:
        return Path(api.variants(str(edit), "/v", "[0.4, 0.8]", "10").sheet).read_bytes()

    before = look()
    write(1.0)
    assert look() != before, "edit.html changed: the sheet must too"


def test_a_render_sheet_follows_media_outside_the_folder(tmp_path: Path, clip: Path) -> None:
    media, other = tmp_path / "clip.mp4", tmp_path / "other.mp4"
    media.write_bytes(clip.read_bytes())
    body = "const v = k.video('../clip.mp4'); k.scene('a', 0, 60, (s) => s.draw(v));"
    edit = make(tmp_path / "e", body)
    before = api.render_frames(str(edit), "0").path
    cmd = [require("ffmpeg", fix=""), "-v", "error", "-y", "-i", str(clip)]
    assert run([*cmd, "-vf", "negate", str(other)], timeout=60.0).ok
    media.write_bytes(other.read_bytes())
    assert api.render_frames(str(edit), "0").path != before


def test_the_edit_folder_print_notices_a_swap_that_keeps_size_and_time(tmp_path: Path) -> None:
    edit = make(tmp_path / "e", "k.scene('a', 0, 60, () => {});")
    (edit / "a.bin").write_bytes(b"one")
    before = project.fingerprint(edit / "edit.html")
    keep_times(edit / "a.bin", lambda: (edit / "a.bin").write_bytes(b"two"))
    assert project.fingerprint(edit / "edit.html") != before
