"""The open edit contract: arbitrary HTML/JS/GLSL edits, deterministic, cached by commands."""

import json
import math
import re
import sys
from pathlib import Path

import numpy as np
import pytest

from conftest import CLIP_FRAMES, in_page
from kinetix import api, export, eyes, media, project
from kinetix.errors import KinetixError
from kinetix.proc import run, which
from kinetix.proxy import build_proxy

pytestmark = pytest.mark.slow  # every test here drives a real headless browser

FPS = 30
FRAMES = 150  # 5 s; the late keyframe below (frames 130-149) sits in the last segment
SEGMENTS = math.ceil(FRAMES / round(FPS * export.SEGMENT_SECONDS))
SWITCH = 75  # the HTML layer turns white on this frame

PAGE = """<!doctype html><meta charset="utf-8">
<style>#panel {{ width: 320px; height: 180px; }}</style>
<div id="panel"></div>
<script src="/kinetix.js"></script>
<script>
  const K = Kinetix;
  const k = K.edit({{ size: [320, 180], fps: {fps}, frames: {frames} }});
  {body}
</script>"""

BASIC = """
  const panel = k.html('#panel');
  const dot = k.shader(`
    uniform vec2 at;
    vec4 pixel(vec2 uv) {{
      return vec4(vec3(0.9, 0.3, 0.1) * step(distance(screen, at), 0.08), 1.0);
    }}`);
  k.scene('main', 0, {frames}, (s) => {{
    // The DOM itself changes on one exact frame: this must show up on that frame.
    panel.el.style.background = s.frame >= {switch} ? '#fff' : '#000';
    s.draw(panel);
    const x = K.key(s.frame, [[0, 0.1], [50, 0.8, 'outExpo'], [130, 0.8], [149, {late}]]);
    s.fill(dot, {{ at: [x, 0.5] }}, {{ blend: 'add' }});
  }});
"""


def make_edit(folder: Path, body: str, *, fps: int = FPS, frames: int = FRAMES) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "edit.html").write_text(PAGE.format(fps=fps, frames=frames, body=body), "utf-8")
    return folder


def basic(late: float = 0.8) -> str:
    return BASIC.format(frames=FRAMES, switch=SWITCH, late=late)


def brightness(path: Path) -> list[float]:
    return [float(frame.astype(np.float64).mean()) for frame in eyes.gray_frames(path)]


def _segment_frames(segment: Path) -> int:
    ffprobe = which("ffprobe")
    assert ffprobe
    shown = ["-count_frames", "-show_entries", "stream=nb_read_frames", "-of", "csv=p=0"]
    probe = run([ffprobe, "-v", "error", "-f", "h264", "-i", str(segment), *shown], timeout=60.0)
    return int(probe.stdout.strip().strip(","))


@pytest.mark.usefixtures("cold")  # the one-shot browser a CLI export uses
def test_export_is_frame_exact_and_cached_by_draw_commands(tmp_path: Path) -> None:
    from kinetix import paths

    edit = make_edit(tmp_path / "e", basic())
    folder = paths.cache_dir() / "segments"
    before = set(folder.glob("*.h264"))
    first = api.export(str(edit), bitrate_mbps=2.2)
    assert first.notes == [], "markup-only edit: nothing to advise"
    phases = first.ms_per_frame
    assert phases.dom > 0 and phases.record > 0, "render time is broken down per phase"
    assert (first.frames, first.segments, first.segments_rendered) == (FRAMES, SEGMENTS, SEGMENTS)
    # One encoder renders the whole run; each segment must still be a self-contained stream
    # (own SPS, exactly its frames) so any cached segment can start a file.
    made = sorted(set(folder.glob("*.h264")) - before)
    assert len(made) == SEGMENTS
    for segment in made:
        data = segment.read_bytes()
        types = [data[m.end()] & 0x1F for m in re.finditer(rb"\x00\x00\x01", data[:4096])]
        first_slice = next(i for i, t in enumerate(types) if t in (1, 5))
        assert types[first_slice] == 5, f"{segment.name} must open on an IDR: {types}"
        assert {7, 8} <= set(types[:first_slice]), f"{segment.name} needs its own SPS/PPS"
    assert sum(_segment_frames(p) for p in made) == FRAMES
    assert {_segment_frames(p) for p in made} == {round(FPS * export.SEGMENT_SECONDS)}

    levels = brightness(Path(first.path))
    assert max(levels[:SWITCH]) < 60 and min(levels[SWITCH:]) > 200, "DOM change on its exact frame"

    untouched = api.export(str(edit), bitrate_mbps=2.2)
    assert untouched.browser == "none" and untouched.segments_rendered == 0
    assert untouched.seconds < 1.0, "nothing changed: splice from cache without a browser"

    # A comment changes the file but not one draw command: nothing may re-render.
    page = edit / "edit.html"
    page.write_text(page.read_text("utf-8").replace("<script>", "<script>// a note\n", 1), "utf-8")
    commented = api.export(str(edit), bitrate_mbps=2.2)
    assert commented.browser != "none" and commented.segments_rendered == 0

    # A value that only matters after frame 130 dirties only the last segment.
    page.write_text(PAGE.format(fps=FPS, frames=FRAMES, body=basic(late=0.2)), "utf-8")
    edited = api.export(str(edit), bitrate_mbps=2.2)
    assert edited.segments_rendered == 1 and edited.frames == FRAMES


def test_seeking_is_deterministic(tmp_path: Path) -> None:
    edit = project.locate(make_edit(tmp_path / "e", basic()))
    script = """async () => {
      const hashes = [];
      for (const f of [40, 10, 40, 149, 40]) {
        await window.__kinetix.seekFrame(f); hashes.push(await window.__kinetix.frameHash());
      }
      return hashes;
    }"""
    mode, (first, other, again, last, third) = in_page(
        edit,
        lambda page: (page.evaluate("() => window.__kinetix.info.htmlMode"), page.evaluate(script)),
    )
    assert mode in ("html-in-canvas", "foreignObject")
    assert first == again == third, "same frame must give the same pixels after seeking away"
    assert len({first, other, last}) == 3, "different frames must differ"


def test_video_layer_is_frame_exact_and_audio_is_muxed(clip: Path, tmp_path: Path) -> None:
    frames = CLIP_FRAMES * 2  # the 30 fps clip on a 60 fps edit
    body = f"""
      const clip = k.video({json.dumps(str(clip))});
      k.audio({json.dumps(str(clip))});
      k.scene('main', 0, {frames}, (s) => s.draw(clip, {{ fit: 'stretch' }}));
    """
    edit = make_edit(tmp_path / "v", body, fps=60, frames=frames)
    result = api.export(str(edit), bitrate_mbps=4.0)
    assert result.frames == frames and result.audio_tracks == 1

    truth = brightness(Path(build_proxy(media.probe(clip)).path))
    exported = brightness(Path(result.path))
    # Edit frame f must show source frame f // 2, including across the clip's hard cuts.
    worst = max(abs(exported[f] - truth[f // 2]) for f in range(frames))
    assert worst < 4.0, f"exported frames drift from their source frames (worst {worst:.1f})"

    ffprobe = which("ffprobe")
    assert ffprobe
    shown = ["-show_entries", "stream=codec_type,codec_name", "-of", "csv=p=0"]
    streams = run([ffprobe, "-v", "error", *shown, result.path]).stdout.split()
    assert "h264,video" in streams and "aac,audio" in streams


@pytest.mark.usefixtures("cold")
def test_render_frame_lets_an_agent_look(tmp_path: Path) -> None:
    edit = make_edit(tmp_path / "e", basic())
    shot = api.render_frames(str(edit), str(SWITCH))
    assert (shot.width, shot.height) == (320, 180) and Path(shot.path).stat().st_size > 100
    assert float(next(iter(eyes.gray_frames(Path(shot.path)))).mean()) > 200
    with pytest.raises(KinetixError, match="outside"):
        api.render_frames(str(edit), str(FRAMES))


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        (
            "k.scene('boom', 0, 150, (s) => { if (s.frame === 3) throw new Error('nope'); });",
            'scene "boom" failed at frame 3: nope',
        ),
        (
            "const bad = k.shader('vec4 pixel(vec2 uv) { return oops; }');"
            " k.scene('a', 0, 150, (s) => s.fill(bad));",
            "GLSL error",
        ),
        ("", "declares no scenes"),
        ("k.scene('a', 0, 999, () => {});", "start < end"),
        (
            "const v = k.video('missing.mp4'); k.scene('a', 0, 150, (s) => s.draw(v));",
            "media file not found",
        ),
    ],
)
def test_author_mistakes_are_reported_with_their_cause(
    tmp_path: Path, body: str, expected: str
) -> None:
    edit = make_edit(tmp_path / "bad", body)
    with pytest.raises(KinetixError) as excinfo:
        api.export(str(edit), bitrate_mbps=2.0)
    assert expected in str(excinfo.value) and excinfo.value.fix


def test_new_edit_commands_survive_spaces_in_the_path(tmp_path: Path) -> None:
    import shlex

    folder = str(tmp_path / "my edit")
    created = api.new_edit(folder)
    assert shlex.split(created.export)[-1] == folder
    assert shlex.split(created.preview)[-1] == folder


def test_new_edit_scaffold_exports(tmp_path: Path) -> None:
    created = api.new_edit(str(tmp_path / "fresh"))
    assert Path(created.path).name == "edit.html"
    result = api.export(str(tmp_path / "fresh"), bitrate_mbps=4.0)
    assert result.frames == 300 and (result.width, result.height) == (1920, 1080)
    with pytest.raises(KinetixError, match="already exists"):
        api.new_edit(str(tmp_path / "fresh"))


@pytest.mark.parametrize(
    ("edit_height", "proxy"), [(180, 720), (720, 720), (1080, 1080), (1350, 1440), (4320, 2160)]
)
def test_edits_render_from_frames_at_least_as_tall_as_the_output(
    edit_height: int, proxy: int
) -> None:
    from kinetix import project

    assert project.proxy_height(edit_height) == proxy


def test_asset_proxy_is_never_taller_than_the_source(clip: Path) -> None:
    from kinetix import project

    assert project.asset_manifest(clip, 1080)["height"] == 360, "the test clip is 640x360"


def test_an_odd_size_names_the_even_sizes_to_use(tmp_path: Path) -> None:
    # H.264 4:2:0 cannot encode odd sizes; the error must hand back the exact fix.
    folder = make_edit(tmp_path / "odd", basic())
    page = (folder / "edit.html").read_text(encoding="utf-8")
    (folder / "edit.html").write_text(page.replace("size: [320, 180]", "size: [321, 181]"), "utf-8")
    with pytest.raises(KinetixError, match=r"use size: \[320,180\] or \[322,182\]"):
        api.render_frames(str(folder), "0")


@pytest.mark.skipif(sys.platform != "win32", reason="an open file blocks a replace on Windows")
def test_an_open_out_mp4_is_named_and_the_render_is_kept(tmp_path: Path) -> None:
    """F-19: a player holding out.mp4 ended the export with a raw PermissionError after the
    whole render. Now the error names the file, and once it is closed the next export reuses
    every segment (renders 0)."""
    edit = make_edit(tmp_path / "open", basic())
    first = api.export(str(edit), bitrate_mbps=2.0)
    out = Path(first.path)
    make_edit(tmp_path / "open", basic(late=0.6))  # one late segment changes
    with out.open("rb"), pytest.raises(KinetixError) as held:
        api.export(str(edit), bitrate_mbps=2.0)
    assert "out.mp4" in str(held.value) and "close" in held.value.fix
    again = api.export(str(edit), bitrate_mbps=2.0)
    assert again.segments_rendered == 0, "the render before the lock was kept"


def test_a_page_that_never_gets_ready_is_cut_off_and_the_session_lives_on(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """F-16: `k.data` on a request that never answered held the one browser thread forever;
    an unrelated render behind it never ran (MCP was dead). Known answer: the hung edit
    fails by its deadline, naming the cause, and the next render in the same session works."""
    import time

    from kinetix import serve, session

    real_inside = serve.inside

    def hanging(root: Path, parts: list[str]) -> Path | None:
        if parts[-1] == "hang.json":
            time.sleep(8)  # longer than the deadline below: the request never answers in time
        return real_inside(root, parts)

    monkeypatch.setattr(serve, "inside", hanging)
    monkeypatch.setattr(export, "READY_S", 2.0)
    hung = make_edit(tmp_path / "hung", "const d = k.data('hang.json');\n" + basic())
    (hung / "hang.json").write_text("{}", encoding="utf-8")
    fine = make_edit(tmp_path / "fine", basic())
    with session.activated():
        started = time.perf_counter()
        with pytest.raises(KinetixError, match="not ready after 2 s"):
            api.render_frames(str(hung), "0")
        assert time.perf_counter() - started < 6
        shot = api.render_frames(str(fine), "0,10")
        assert Path(shot.path).is_file() and shot.frames == [0, 10]


def test_a_proxy_being_built_is_waited_for_and_named_if_it_outlasts_the_cap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A 17-minute source's first proxy outran the 180 s ready deadline and was killed (cold
    podcast agent, 2026-12-15). Known answer: while a proxy is building the page is waited
    for past the deadline; past the cap the error names the proxy, not a lost request."""
    import time

    from kinetix import proxy, serve, session

    real_inside = serve.inside

    def slow(root: Path, parts: list[str]) -> Path | None:
        if parts[-1] == "slow.json":
            time.sleep(4)  # past the 1 s deadline: a page waiting on a proxy
        return real_inside(root, parts)

    monkeypatch.setattr(serve, "inside", slow)
    monkeypatch.setattr(export, "READY_S", 1.0)
    monkeypatch.setitem(proxy.BUILDING, "k", "a 1080p proxy of long.mp4 (17.0 min)")
    edit = make_edit(tmp_path / "slow", "const d = k.data('slow.json');\n" + basic())
    (edit / "slow.json").write_text("{}", encoding="utf-8")
    with session.activated():
        assert api.render_frames(str(edit), "0").frames == [0]
        monkeypatch.setattr(export, "PROXY_WAIT_S", 1.0)
        later = make_edit(tmp_path / "later", "const d = k.data('slow.json');\n" + basic())
        (later / "slow.json").write_text("{}", encoding="utf-8")
        with pytest.raises(KinetixError, match=r"still building a 1080p proxy of long\.mp4"):
            api.render_frames(str(later), "0")


def test_a_new_proxy_build_clears_the_temps_of_a_killed_one(tmp_path: Path) -> None:
    from kinetix import cache, media, proxy

    clip = tmp_path / "c.mp4"
    cmd = ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=320x180:rate=30:duration=1",
           "-pix_fmt", "yuv420p", "-y", str(clip)]  # fmt: skip
    import subprocess

    subprocess.run(cmd, check=True)
    info = media.probe(clip)
    key = proxy._key(info, 180, "")
    orphan = cache.folder("proxy") / f".{key}.abcdef012345.tmp.h264"
    orphan.write_bytes(b"half a proxy")
    other = cache.folder("proxy") / ".zzz.abcdef012345.tmp.h264"
    other.write_bytes(b"another key's temp: not ours to delete")
    try:
        proxy.build_proxy(info, height=180)
        assert not orphan.exists() and other.exists()
        assert proxy.BUILDING.get(key) is None  # done: nothing left to wait for
    finally:
        other.unlink(missing_ok=True)
