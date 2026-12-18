"""A lost GPU, a slow compile, a broken file: never a green light (V11-11: F-02, F-06, F-07)."""

import time
from pathlib import Path

import numpy as np
import pytest

from conftest import in_page
from kinetix import api, artefact, browser, cache, export, paths
from kinetix.errors import KinetixError
from kinetix.proc import run, which
from test_edit import make_edit

pytestmark = pytest.mark.slow

LOSE = (
    "document.getElementById('k-stage').getContext('webgl2')"
    ".getExtension('WEBGL_lose_context').loseContext()"
)
BAR = """
  const bar = k.shader(`uniform float at;
    vec4 pixel(vec2 uv) { return vec4(vec3(0.2 + 0.7 * step(uv.x, at)), 1.0); }`);
"""


def lossy(when: str, frames: int = 60) -> str:
    """A moving white bar whose scene loses the GPU once per page load when ``when`` is true."""
    return f"""{BAR}
      let lost = false, drawn = 0;
      k.scene('main', 0, {frames}, (s) => {{
        if (!s.planning) drawn++;
        if (!s.planning && !lost && ({when})) {{ lost = true; {LOSE}; }}
        s.fill(bar, {{ at: s.frame / {frames} }});
      }});"""


def ffmpeg(*args: str) -> None:
    found = which("ffmpeg")
    assert found
    done = run([found, "-v", "error", "-y", *args], timeout=120.0)
    assert done.ok, done.stderr


@pytest.mark.parametrize("started", ["warm", "cold"])
def test_a_lost_gpu_never_yields_a_file(
    tmp_path: Path, started: str, request: pytest.FixtureRequest
) -> None:
    if started == "cold":
        request.getfixturevalue("cold")
    edit = make_edit(tmp_path / "e", lossy("s.frame === 20"), frames=60)
    with pytest.raises(KinetixError, match=r"GPU was reset.*frame 2\d") as caught:
        api.export(str(edit), bitrate_mbps=2.0)
    assert caught.value.fix == "uv run kinetix doctor"
    assert not (edit / "out.mp4").exists()


def test_one_lost_gpu_resumes_from_the_last_finished_segment(tmp_path: Path) -> None:
    """Lost on the 46th frame a page draws: the first try stops in segment 1 of 2; the retry
    renders segment 1 only (30 frames), so it never reaches its own 46th."""
    edit = make_edit(tmp_path / "e", lossy("drawn > 45"), frames=60)
    made = api.export(str(edit), bitrate_mbps=2.0)
    assert any("GPU was reset" in note for note in made.notes), made.notes
    clean = make_edit(tmp_path / "c", lossy("false"), frames=60)
    truth = api.export(str(clean), bitrate_mbps=2.0)
    ours = artefact.thumbs(Path(made.path))
    theirs = artefact.thumbs(Path(truth.path))
    assert len(ours) == len(theirs) == 60
    off = abs(ours.astype(int) - theirs.astype(int)).max()
    assert off <= 6, off


def test_looking_at_a_frame_on_a_lost_gpu_fails_too(tmp_path: Path) -> None:
    edit = make_edit(tmp_path / "e", lossy("s.frame === 20"), frames=60)
    with pytest.raises(KinetixError, match="GPU was reset"):
        api.render_frames(str(edit), "20,21")


# --- the watchdog (F-07) ---------------------------------------------------------------------


# Its shader is first needed at frame 10: the page's own frame 0 has not linked it already.
LATER = f"""{BAR}
  k.scene('main', 0, 30, (s) => {{
    s.clear(0.2, 0.2, 0.2); if (s.frame >= 10) s.fill(bar, {{ at: s.frame / 30 }});
  }});"""


# A driver whose link takes ``ms`` (busy: reading the status blocks the page, as ANGLE does).
SLOW_LINK = """
  const P = WebGL2RenderingContext.prototype, read = P.getProgramParameter;
  P.getProgramParameter = function (p, what) {
    const now = () => performance.timeOrigin && new Event('x').timeStamp; // the real clock
    for (const until = now() + MS; now() < until;);
    return read.call(this, p, what);
  };"""


def test_a_slow_compile_is_progress_not_a_stall(tmp_path: Path) -> None:
    """A link blocks the page for 1.5 s while the export waits for the encoder: the watchdog's
    timer comes due meanwhile and finds a wait far over its 600 ms limit. Nothing stalled."""
    edit = make_edit(tmp_path / "s", LATER, frames=30)
    cache.folder("segments")  # the page uploads into it
    script = f"""async () => {{
      {SLOW_LINK.replace("MS", "1500")}
      const gl = document.createElement('canvas').getContext('webgl2'), p = gl.createProgram();
      const flush = VideoEncoder.prototype.flush;
      const pause = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
      VideoEncoder.prototype.flush = async function () {{
        await pause(50);
        gl.linkProgram(p); gl.getProgramParameter(p, gl.LINK_STATUS);
        await pause(100);
        return flush.call(this);
      }};
      const job = [{{ start: 0, end: 5, name: 'segments/slow-compile-test.h264' }}];
      try {{
        await window.__kinetix.exportSegments(job, {{ bitrate: 1e6, stallMs: 600 }});
      }} catch (error) {{ return String(error.message); }}
      return 'finished';
    }}"""
    assert in_page(edit, lambda page: page.evaluate(script)) == "finished"


@pytest.mark.usefixtures("cold")
def test_a_program_compiled_once_is_kept_for_the_next_process(tmp_path: Path) -> None:
    """The known answer behind ADR-103: the second fresh browser does not compile again. The
    shader is new every run (seed), slow enough to tell a compile from a cache read."""
    seed = time.time_ns() % 1_000_003 / 1_000_003
    rows = "".join(
        f"for (int i = 0; i < 24; i++) {{ v += texture(src, uv + v.xy * {seed + i / 100:.6f}"
        f" + float(i) * .01) * sin(v.yxwz * {i + 1.1:.2f});"
        f" if (v.x > float(i) * 9.0) v = v.yzwx * .5; }}"
        for i in range(80)
    )
    heavy = f"vec4 pixel(vec2 uv) {{ vec4 v = vec4(.1); {rows} return vec4(abs(v.rgb), 1.0); }}"
    body = f"""const heavy = k.shader(`{heavy}`);
      k.scene('m', 0, 30, (s) => {{ s.clear(.2, .2, .2); if (s.frame >= 10) s.post(heavy); }});"""
    spent = []
    for run_number in range(2):
        edit = make_edit(tmp_path / str(run_number), body, frames=30)
        # A different bitrate: the segment renders again, the shader is the same.
        spent.append(api.export(str(edit), bitrate_mbps=2.0 + run_number).compile_ms)
    assert spent[0] > 300, "the shader must be slow enough to measure"
    assert spent[1] < spent[0] / 5, spent


def test_a_shader_error_still_names_the_shader(tmp_path: Path) -> None:
    body = "const bad = k.shader('vec4 pixel(vec2 uv) { return nonsense; }');"
    body += "k.scene('a', 0, 30, (s) => s.fill(bad));"
    with pytest.raises(KinetixError, match=r"GLSL error.*nonsense"):
        api.export(str(make_edit(tmp_path / "e", body, frames=30)))


# --- the file itself (F-06) ------------------------------------------------------------------

BLACK_FROM_20 = "drawbox=t=fill:c=black:enable='gte(n,20)'"


def _deliver(monkeypatch: pytest.MonkeyPatch, graph: str) -> None:
    """Every export's picture goes through ``graph`` after the mux: what a broken GPU,
    decoder or splice would deliver, on the right frame grid."""
    splice = export._splice

    def broken(edit: Path, plan: dict, out: Path) -> None:
        splice(edit, plan, out)
        bad = out.with_name("bad.mp4")
        encode = ("-c:v", "libx264", "-bf", "0", "-c:a", "copy")
        ffmpeg("-i", str(out), "-vf", graph, *encode, "-video_track_timescale", "15360", str(bad))
        bad.replace(out)

    monkeypatch.setattr(export, "_splice", broken)


def moving(extra: str = "") -> str:
    return f"""{BAR}
      k.scene('main', 0, 90, (s) => {{ s.fill(bar, {{ at: s.frame / 90 }}); }}); {extra}"""


def test_review_of_black_video_is_zero(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """F-02's file: right frames, right timing, black from frame 20 on."""
    _deliver(monkeypatch, BLACK_FROM_20)
    judged = api.review(str(make_edit(tmp_path / "r", moving(), frames=90)))
    assert judged.score == 0 and judged.counts["black_frames"] == 1, judged.counts
    found = next(f for f in judged.findings if f.rule == "black_frames")
    assert found.time_s == pytest.approx(20 / 30, abs=0.04)


def test_exporting_black_video_raises(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _deliver(monkeypatch, BLACK_FROM_20)
    with pytest.raises(artefact.BrokenPicture, match="frames 20-89 are black") as caught:
        api.export(str(make_edit(tmp_path / "r", moving(), frames=90)))
    assert caught.value.fix


def test_a_broken_file_stays_broken_the_second_time(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Nothing changed since: the unchanged-export shortcut must not turn it green."""
    _deliver(monkeypatch, BLACK_FROM_20)
    edit = make_edit(tmp_path / "r", moving(), frames=90)
    for _ in range(2):
        assert api.review(str(edit)).score == 0


def test_a_wholly_black_edit_scores_zero(tmp_path: Path) -> None:
    """Nobody broke the file: the edit draws a layer that comes out black everywhere."""
    body = """const dark = k.shader('vec4 pixel(vec2 uv) { return vec4(0.0, 0.0, 0.0, 1.0); }');
      k.scene('main', 0, 60, (s) => s.fill(dark));"""
    judged = api.review(str(make_edit(tmp_path / "r", body, frames=60)))
    assert judged.score == 0 and judged.counts["black_frames"] == 1, judged.counts


def test_a_frozen_picture_under_moving_commands_is_caught(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _deliver(monkeypatch, "loop=loop=45:size=1:start=20,select='lt(n,90)'")
    judged = api.review(str(make_edit(tmp_path / "r", moving(), frames=90)))
    assert judged.counts.get("frozen_frames") == 1 and judged.score <= 60, judged.counts


def test_a_declared_second_of_black_passes(tmp_path: Path) -> None:
    body = f"""{BAR}
      k.scene('a', 0, 30, (s) => s.fill(bar, {{ at: s.frame / 30 }}));
      k.scene('black', 30, 60, (s) => s.clear(0, 0, 0));
      k.scene('b', 60, 90, (s) => s.fill(bar, {{ at: s.frame / 30 }}));"""
    judged = api.review(str(make_edit(tmp_path / "r", body, frames=90)))
    assert "black_frames" not in judged.counts and "frozen_frames" not in judged.counts


def test_a_wholly_black_declared_edit_passes(tmp_path: Path) -> None:
    """Sound over an empty picture (tests and placeholders do this): nothing was drawn."""
    body = "k.scene('black', 0, 60, (s) => s.clear(0, 0, 0));"
    assert "black_frames" not in api.review(str(make_edit(tmp_path / "r", body, frames=60))).counts


def test_the_last_faint_frames_of_a_fade_are_not_a_lost_picture(tmp_path: Path) -> None:
    """Level 37 of 255 on the page. A full-range encoder's untagged segment decodes as if it
    were limited range, where 37 reads 24: black. Judged on two scales, that was a broken file."""
    body = f"""{BAR}
      k.scene('a', 0, 57, (s) => s.fill(bar, {{ at: s.frame / 57 }}));
      k.scene('b', 57, 60, (s) => s.clear(37 / 255, 37 / 255, 37 / 255));"""
    assert api.export(str(make_edit(tmp_path / "r", body, frames=60))).flaws == []


def test_a_fade_through_black_and_a_hold_pass(tmp_path: Path) -> None:
    """Black and still because the edit draws them so: the page agrees with the file."""
    body = f"""{BAR}
      k.scene('a', 0, 120, (s) => s.fill(bar, {{ at: 0.5 }},
        {{ opacity: s.frame < 30 ? 1 : s.frame < 60 ? 0.0001 * s.frame / 60 : 0.8 }}));
      k.scene('b', 60, 120, (s) => s.fill(bar, {{ at: 0.5 + 0.00001 * s.frame }}));"""
    judged = api.review(str(make_edit(tmp_path / "r", body, frames=120)))
    assert "black_frames" not in judged.counts and "frozen_frames" not in judged.counts


@pytest.mark.parametrize(
    ("graph", "words"),
    [
        ("anullsrc=r=48000:cl=stereo", "silent"),
        ("sine=f=300:r=48000,pan=stereo|c0=c0|c1=0*c0", "left channel only"),
    ],
)
def test_dead_audio(tmp_path: Path, graph: str, words: str) -> None:
    edit = make_edit(tmp_path / "e", moving("k.audio('a.wav');"), frames=90)
    ffmpeg("-f", "lavfi", "-i", graph, "-t", "3", str(edit / "a.wav"))
    made = api.export(str(edit))  # the picture is whole: exported, and it says so
    assert any(words in flaw.message for flaw in made.flaws), made.flaws
    judged = api.review(str(edit))
    assert judged.counts.get("dead_audio") == 1 and judged.score <= 60
    assert words in next(f for f in judged.findings if f.rule == "dead_audio").message


def test_good_audio_passes(tmp_path: Path) -> None:
    edit = make_edit(tmp_path / "e", moving("k.audio('a.wav');"), frames=90)
    graph = "sine=f=300:r=48000,pan=stereo|c0=c0|c1=0.5*c0"
    ffmpeg("-f", "lavfi", "-i", graph, "-t", "3", str(edit / "a.wav"))
    assert "dead_audio" not in api.review(str(edit)).counts


# --- Chrome keeps its shaders (F-03) ---------------------------------------------------------


@pytest.mark.usefixtures("cold")
def test_compile_is_its_own_phase_and_a_slot_is_kept(tmp_path: Path) -> None:
    made = api.export(str(make_edit(tmp_path / "e", LATER, frames=30)), bitrate_mbps=2.0)
    assert made.compile_ms > 0
    kept = list((paths.cache_dir() / "browser").rglob("GPUCache"))
    assert kept, "the GPU program cache is on disk"


def test_two_browsers_never_share_a_profile() -> None:
    with browser.profile_slot() as first, browser.profile_slot() as second:
        assert first != second
        with browser.profile_slot() as third:
            assert third not in (first, second)
    with browser.profile_slot() as again:
        assert again == first, "a freed slot is reused: its shaders are the point"


def test_a_glint_left_in_a_fade_is_not_a_picture_but_a_lit_corner_is() -> None:
    fade = np.zeros((90, 160), np.uint8)
    fade[40, 80] = 90  # one bright pixel of an eye, all that is left at the end of a fade
    assert artefact._brightest(fade) <= artefact.DARK
    lost = np.zeros((90, 160), np.uint8)
    lost[80:88, 4:14] = 90  # a small lit window the file should have held
    assert artefact._brightest(lost) > artefact.DARK + artefact.REDRAWN
