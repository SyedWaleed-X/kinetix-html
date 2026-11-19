"""GLSL toolkit + motion helpers: every snippet compiles, includes resolve, helpers are pure."""

from pathlib import Path

import pytest

from conftest import in_page
from kinetix import api, project
from kinetix.errors import KinetixError

# Every public toolkit function, called once, in one shader. If any snippet stops compiling,
# or a `// needs:` dependency is missing, this edit fails to render.
ALL_EFFECTS = """
  const fx = k.shader(`
    uniform sampler2D depth;
    vec4 pixel(vec2 uv) {
      vec3 c = kx_dirblur(uv, vec2(0.02, 0.0)).rgb + kx_dirblur_deg(uv, 30.0, 12.0).rgb;
      c += kx_focus(uv, depth, 0.5, 0.05, 8.0).rgb + kx_coc(0.5, 0.5, 0.05, 8.0) * 0.0;
      c = kx_depthfog(c, kx_depth(depth, uv), 0.6, 0.1, vec3(0.9), 0.5);
      c += kx_zoomblur(uv, vec2(0.5), 0.1).rgb + kx_chroma(uv, vec2(0.5), 0.01).rgb;
      c += kx_halation(uv, 0.5, 20.0, vec3(1.0, 0.5, 0.3));
      c = kx_grade(c * 0.25, vec3(0.0), vec3(1.0), vec3(1.0), 0.9);
      c = kx_contrast(c, 0.2);
      c = kx_vignette(c, uv, 0.3, 0.6);
      c = kx_ink(c, 0.5, 0.02, 0.0) + kx_invert(c, 0.0) * 0.0 + kx_halftone(c, 8.0, 0.0) * 0.0;
      c += kx_speedlines(uv, vec2(0.5), 90.0, 0.0) + kx_hash(uv) * 0.0 + kx_ign(uv) * 0.0;
      c += (kx_whip(uv, 0.3, 0.0, 0.4) + kx_zoomthrough(uv, 0.3, vec2(0.5), 1.0)
        + kx_lumawipe(uv, 0.3, 0.1, 0.0) + kx_from(uv)).rgb * 0.0;
      return vec4(kx_grain(c, 0.02) + kx_luma(c) * 0.0, 1.0);
    }`);
  const base = k.shader(`vec4 pixel(vec2 uv) { return vec4(uv, 0.5, 1.0); }`);
  k.scene('a', 0, 30, (s) => { s.fill(base); s.post(fx); });
"""

PAGE = """<!doctype html><meta charset="utf-8">
<script src="/kinetix.js"></script>
<script>
  const K = Kinetix;
  const k = K.edit({{ size: [320, 180], fps: 30, frames: 30 }});
  {body}
</script>"""


def make(folder: Path, body: str) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "edit.html").write_text(PAGE.format(body=body), encoding="utf-8")
    return folder


def test_library_is_consistent() -> None:
    library = project.glsl_library()
    files, functions = library["files"], library["functions"]
    assert {"kx_dirblur", "kx_halation", "kx_grain", "kx_ink", "kx_speedlines"} <= set(functions)
    for name, file in files.items():
        for need in file["needs"]:
            assert need in files, f"{name}.glsl needs unknown file {need!r}"
    for function in functions:
        assert function in ALL_EFFECTS, f"{function} is not exercised by the compile test"


@pytest.mark.slow
def test_every_toolkit_function_compiles_and_renders(tmp_path: Path) -> None:
    shot = api.render_frames(str(make(tmp_path / "all", ALL_EFFECTS)), "10")
    assert Path(shot.path).stat().st_size > 1000


@pytest.mark.slow
def test_unknown_toolkit_function_names_the_alternatives(tmp_path: Path) -> None:
    body = (
        "const fx = k.shader('vec4 pixel(vec2 uv) { return kx_blur(uv); }');"
        " k.scene('a', 0, 30, (s) => s.fill(fx));"
    )
    with pytest.raises(KinetixError, match=r"no function kx_blur; available: .*kx_dirblur"):
        api.render_frames(str(make(tmp_path / "bad", body)), "0")


@pytest.mark.slow
def test_page_without_body_markup_still_mounts(tmp_path: Path) -> None:
    # Regression: a script-only page runs before <body> exists.
    body = (
        "const fx = k.shader('vec4 pixel(vec2 uv) { return vec4(1.0); }');"
        " k.scene('a', 0, 30, (s) => s.fill(fx));"
    )
    shot = api.render_frames(str(make(tmp_path / "bare", body)), "0")
    assert shot.width == 320


@pytest.mark.slow
def test_motion_helpers_are_pure_and_shaped_right(tmp_path: Path) -> None:
    edit = project.locate(make(tmp_path / "h", "k.scene('a', 0, 30, () => {});"))
    script = """() => {
      const K = Kinetix, hits = [10, 40], frames = [...Array(300).keys()];
      const shakeA = K.shake(17, 8, 3), shakeB = K.shake(17, 8, 3);
      return {
        pulse: [9, 10, 16, 22, 45].map((f) => K.pulse(f, hits, 12)),
        same: shakeA[0] === shakeB[0] && shakeA[1] === shakeB[1],
        bounded: frames.every((f) => K.shake(f, 8).every((v) => Math.abs(v) <= 8)),
        smooth: Math.max(...frames.map((f) => Math.abs(K.shake(f + 1, 8)[0] - K.shake(f, 8)[0]))),
        toFrame: K.toFrame(74, 24, 60),
      };
    }"""
    result = in_page(edit, lambda page: page.evaluate(script))
    before, on, mid, gone, second = result["pulse"]
    assert before == 0 and on == 1 and 0 < mid < 1 and gone == 0 and 0 < second < 1
    assert result["same"] and result["bounded"]
    assert result["smooth"] < 8 * 0.6, "shake must glide between frames, not jump"
    assert result["toFrame"] == 185


def test_runtime_is_valid_javascript() -> None:
    # A stray backtick inside one of the runtime's GLSL template strings once broke every
    # edit at load; catch syntax errors here instead of in a browser.
    from kinetix.proc import run, which

    node = which("node")
    if node is None:
        pytest.skip("needs node for a syntax check")
    source = Path(project.__file__).parent / "runtime" / "kinetix.js"
    result = run([node, "--check", str(source)])
    assert result.ok, result.stderr
