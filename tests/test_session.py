"""Warm session, upload sink rules, cached audio mix, streamed splice."""

import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from conftest import CLIP_FRAMES
from kinetix import api, cache, paths, session
from kinetix.export import Export
from kinetix.look import FrameSheet
from kinetix.proc import feed, which
from kinetix.serve import serve

PAGE = """<!doctype html><meta charset="utf-8">
<script src="/kinetix.js"></script>
<script>
  const k = Kinetix.edit({{ size: [320, 180], fps: 30, frames: 90 }});
  const fx = k.shader('uniform float v; vec4 pixel(vec2 uv) {{ return vec4(vec3(v), 1.0); }}');
  k.scene('a', 0, 90, (s) => s.fill(fx, {{ v: s.frame < 60 ? 0.2 : {late} }}));
</script>"""


def write(folder: Path, late: float) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "edit.html").write_text(PAGE.format(late=late), encoding="utf-8")
    return folder


def put(url: str, body: bytes) -> int:
    request = urllib.request.Request(url, data=body, method="PUT")
    try:
        with urllib.request.urlopen(request) as response:
            return response.status
    except urllib.error.HTTPError as exc:
        return exc.code


def test_sink_accepts_only_the_names_a_page_uploads(tmp_path: Path) -> None:
    """Segments, frames and lint plates, in their existing folders; nothing else (F-15)."""
    for sub in ("segments", "frames", "index"):
        (tmp_path / sub).mkdir()
    segment = f"segments/{'0' * 16}.h264"
    with serve(sink=tmp_path) as server:
        assert put(server.url(f"__sink/{segment}"), b"x") == 204
        assert (tmp_path / segment).read_bytes() == b"x"
        assert put(server.url(f"__sink/frames/{'a' * 16}.png"), b"x") == 204
        assert put(server.url(f"__sink/lint-plates/{'b' * 16}-f12.jpg"), b"x") == 404  # no folder
        for refused in ("top.bin", "segments/a.mp4", "index/sha256.json",
                        f"segments/deep/{'0' * 16}.h264", "%2e%2e/escape.bin"):  # fmt: skip
            assert put(server.url(f"__sink/{refused}"), b"x") == 404, refused
    assert not (tmp_path.parent / "escape.bin").exists()
    assert not (tmp_path / "index" / "sha256.json").exists()


def test_feed_streams_bytes_into_a_child() -> None:
    ffmpeg = which("ffmpeg")
    assert ffmpeg
    chunks = (bytes([n]) * 1000 for n in range(50))
    result = feed(
        [ffmpeg, "-hide_banner", "-f", "u8", "-ar", "8000", "-i", "pipe:0", "-f", "null", "-"],
        chunks,
    )
    assert result.ok, result.stderr


@pytest.mark.slow
def test_warm_session_serves_calls_from_any_thread(tmp_path: Path) -> None:
    edit = write(tmp_path / "e", late=0.8)
    exports: list[Export] = []
    frames: list[FrameSheet] = []
    outer = session.ACTIVE
    with session.activated() as active:
        first = api.export(str(edit), bitrate_mbps=1.0)
        assert first.segments_rendered == 3 and first.browser == active.browser_name

        # MCP runs tools on worker threads; the session must marshal them onto its own.
        def from_worker() -> None:
            write(tmp_path / "e", late=0.4)
            exports.append(api.export(str(edit), bitrate_mbps=1.0))
            frames.append(api.render_frames(str(edit), "70"))

        worker = threading.Thread(target=from_worker)
        worker.start()
        worker.join(timeout=120)
    again = exports[0]
    assert again.segments_rendered == 1, "only the last 1 s segment changed"
    assert again.seconds < first.seconds
    assert Path(frames[0].path).stat().st_size > 100
    assert session.ACTIVE is outer, "the outer session is restored"


@pytest.mark.slow
def test_audio_mix_is_cached_across_picture_only_edits(clip: Path, tmp_path: Path) -> None:
    folder = tmp_path / "a"
    folder.mkdir()
    page = f"""<!doctype html><meta charset="utf-8"><script src="/kinetix.js"></script><script>
      const k = Kinetix.edit({{ size: [320, 180], fps: 30, frames: {CLIP_FRAMES} }});
      k.audio({str(clip)!r}, {{ at: 15, gain: 0.8 }});
      const fx = k.shader('uniform float v; vec4 pixel(vec2 uv) {{ return vec4(vec3(v), 1.0); }}');
      k.scene('a', 0, {CLIP_FRAMES}, (s) => s.fill(fx, {{ v: VALUE }}));
    </script>"""
    (folder / "edit.html").write_text(page.replace("VALUE", "0.3"), encoding="utf-8")
    api.export(str(folder), bitrate_mbps=1.0)
    mixes = sorted(cache.folder("audio").glob("*.m4a"), key=lambda p: p.stat().st_mtime_ns)
    newest = mixes[-1].stat().st_mtime_ns
    (folder / "edit.html").write_text(page.replace("VALUE", "0.6"), encoding="utf-8")
    result = api.export(str(folder), bitrate_mbps=1.0)
    assert result.audio_tracks == 1 and result.segments_rendered > 0
    assert max(p.stat().st_mtime_ns for p in cache.folder("audio").glob("*.m4a")) == newest
    assert paths.cache_dir() in mixes[-1].parents
