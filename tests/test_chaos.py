"""Chaos: the footage people actually have. Phones held upright, dropped frames, odd sizes,
10-bit HEVC, WebM, no audio, three frames, and a cache entry a crash left half-written."""

import json
from fractions import Fraction
from pathlib import Path
from shutil import which

import cv2
import numpy as np
import pytest

from kinetix import api, eyes, media
from kinetix import proxy as proxy_pass
from kinetix.proc import run

pytestmark = pytest.mark.slow


def ffmpeg(*args: str) -> None:
    binary = which("ffmpeg")
    if binary is None:
        pytest.skip("needs ffmpeg")
    result = run([binary, "-hide_banner", "-loglevel", "error", *args], timeout=120.0)
    assert result.ok, result.stderr


def gray(path: Path) -> np.ndarray:
    return next(iter(eyes.gray_frames(path))).astype(np.float64)


def test_a_phone_held_upright_is_portrait_everywhere(tmp_path: Path) -> None:
    plain, rotated = tmp_path / "plain.mp4", tmp_path / "rotated.mp4"
    ffmpeg("-f", "lavfi", "-i", "testsrc2=size=640x360:rate=30:duration=1",
           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-y", str(plain))  # fmt: skip
    # Landscape pixels + a display matrix, which is how phones store portrait video.
    ffmpeg("-display_rotation", "90", "-i", str(plain), "-c", "copy", "-y", str(rotated))
    info = api.probe(str(rotated))
    assert info.video is not None
    assert (info.video.width, info.video.height, info.video.rotation) == (360, 640, 90)
    shot = api.inspect_frames(str(rotated), "10")
    assert (shot.width, shot.height) == (360, 640)
    # ffmpeg's own reading of the display matrix is the reference for which way is up.
    reference = tmp_path / "reference.png"
    ffmpeg("-i", str(rotated), "-vf", "select=eq(n\\,10)", "-frames:v", "1", "-y", str(reference))
    ours = gray(Path(shot.path))
    assert np.abs(ours - gray(reference)).mean() < 6, "upright, and the right way up"
    assert np.abs(ours - np.flipud(np.fliplr(gray(reference)))).mean() > 20, "not upside down"


def test_dropped_frames_hold_on_the_capture_rate_grid(tmp_path: Path) -> None:
    # A 30 fps clip whose brightness is its frame number, with every 4th frame dropped and
    # the timestamps kept: variable frame rate, the way phones record under load.
    vfr = tmp_path / "vfr.mp4"
    ffmpeg("-f", "lavfi", "-i", "nullsrc=s=320x180:r=30:d=2,geq=lum='16+5*N':cb=128:cr=128",
           "-vf", "select='not(eq(mod(n\\,4)\\,2))'", "-fps_mode", "vfr",
           "-c:v", "libx264", "-qp", "0", "-pix_fmt", "yuv420p", "-y", str(vfr))  # fmt: skip
    info = api.probe(str(vfr))
    assert info.video is not None and info.video.vfr
    assert info.video.fps == Fraction(30), "the capture rate, not the 22.5 fps average"
    assert abs(info.video.frames - 60) <= 1
    levels = [gray(Path(api.inspect_frames(str(vfr), str(k)).path)).mean() for k in (5, 6, 7)]
    # Frame 6 was dropped: the grid holds frame 5 there, then frame 7 arrives on time.
    assert abs(levels[1] - levels[0]) < 1.0 and levels[2] - levels[1] > 8, levels


def test_a_half_written_proxy_is_rebuilt_not_served(tmp_path: Path) -> None:
    # Its own content: the cache is shared by the whole run, keyed by content.
    source = tmp_path / "own.mp4"
    ffmpeg("-f", "lavfi", "-i", "testsrc2=size=320x180:rate=30:duration=2",
           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-y", str(source))  # fmt: skip
    info = media.probe(source)
    built = proxy_pass.build_proxy(info, height=180)
    stream = Path(built.path)
    whole = stream.read_bytes()
    stream.write_bytes(whole[: len(whole) // 2])  # a crash or a full disk mid-write
    assert proxy_pass.cached_proxy(info, height=180) is None, "damaged: not a cache hit"
    again = proxy_pass.build_proxy(info, height=180)
    assert not again.cache_hit and "damaged" in again.note, again.note
    assert stream.stat().st_size == len(whole)
    offsets = json.loads(Path(again.index).read_text(encoding="utf-8"))["offsets"]
    assert len(offsets) == built.frames
    healthy = proxy_pass.build_proxy(info, height=180)
    assert healthy.cache_hit and "damaged" not in healthy.note, "the warning is said once"


H264 = ["-c:v", "libx264", "-pix_fmt", "yuv420p"]
HOSTILE = {
    "odd.mp4": ("853x479", "1", ["-c:v", "libx264", "-pix_fmt", "yuv444p"]),
    "hevc10.mp4": ("640x360", "1", ["-c:v", "libx265", "-pix_fmt", "yuv420p10le",
                                    "-x265-params", "log-level=error"]),
    "vp9.webm": ("640x360", "1", ["-c:v", "libvpx-vp9", "-b:v", "1M", "-deadline", "realtime"]),
    "three.mp4": ("640x360", "0.1", H264),
}  # fmt: skip


def test_hostile_formats_play_in_one_edit(tmp_path: Path) -> None:
    folder = tmp_path / "edit"
    folder.mkdir()
    for name, (size, seconds, codec) in HOSTILE.items():
        spec = f"testsrc2=size={size}:rate=30:duration={seconds}"
        ffmpeg("-f", "lavfi", "-i", spec, *codec, "-y", str(folder / name))
    clips = " ".join(f"clips.push(k.video('{name}'));" for name in HOSTILE)
    page = (
        '<!doctype html><meta charset="utf-8"><script src="/kinetix.js"></script><script>'
        f"const k = Kinetix.edit({{ size: [640, 360], fps: 30, frames: {6 * len(HOSTILE)} }});"
        f"const clips = []; {clips}"
        "k.scene('all', 0, k.frames, (s) => "
        "s.draw(clips[Math.floor(s.frame / 6)], { fit: 'contain' }));</script>"
    )
    (folder / "edit.html").write_text(page, encoding="utf-8")
    made = api.export(str(folder), bitrate_mbps=2.0)
    assert made.frames == 6 * len(HOSTILE) and made.audio_tracks == 0
    frames = list(eyes.gray_frames(Path(made.path)))
    for i, name in enumerate(HOSTILE):
        assert frames[i * 6 + 3].mean() > 30, f"{name} drew nothing"


def test_declaring_a_clip_inside_a_scene_says_how_to_fix_it(tmp_path: Path) -> None:
    from kinetix.errors import KinetixError

    folder = tmp_path / "late"
    folder.mkdir()
    (folder / "edit.html").write_text(
        '<!doctype html><meta charset="utf-8"><script src="/kinetix.js"></script><script>'
        "const k = Kinetix.edit({ size: [320, 180], fps: 30, frames: 10 });"
        "k.scene('a', 0, 10, (s) => s.draw(k.video('clip.mp4')));</script>",
        encoding="utf-8",
    )
    with pytest.raises(KinetixError, match=r"k\.video\('clip\.mp4'\) was called after the edit"):
        api.render_frames(str(folder), "0")


def test_without_a_gpu_the_edit_is_the_same_and_the_export_says_why_it_is_slow(
    tmp_path: Path, cold: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "cpu"
    folder.mkdir()
    (folder / "edit.html").write_text(
        '<!doctype html><meta charset="utf-8"><script src="/kinetix.js"></script><script>'
        "const k = Kinetix.edit({ size: [320, 180], fps: 30, frames: 30 });"
        # Smooth on purpose: grain is a float hash and differs by a level or two between
        # GPU and SwiftShader rounding (measured 1.85 mean), which nobody could see.
        "const fx = k.shader(`vec4 pixel(vec2 uv) {"
        " return vec4(kx_grade(vec3(uv, 0.4), vec3(0.02), vec3(1.1), vec3(1.0), 0.8), 1.0); }`);"
        "k.scene('a', 0, 30, (s) => s.fill(fx));</script>",
        encoding="utf-8",
    )
    on_gpu = gray(Path(api.render_frames(str(folder), "12").path))
    monkeypatch.setenv("KINETIX_BROWSER_ARGS", "--disable-gpu")
    on_cpu = gray(Path(api.render_frames(str(folder), "12").path))
    assert np.abs(on_gpu - on_cpu).mean() < 1.0, "same picture on SwiftShader"
    made = api.export(str(folder), bitrate_mbps=2.0)
    assert made.frames == 30
    assert any("rendering on the CPU" in note for note in made.notes), made.notes


def test_a_4k60_edit_exports(tmp_path: Path) -> None:
    # The encoder was always asked for H.264 level 4.2 (1080p60's ceiling): every 4K export
    # failed as "no H.264 encoder". The level now follows the edit's size and rate.
    folder = tmp_path / "uhd"
    folder.mkdir()
    (folder / "edit.html").write_text(
        '<!doctype html><meta charset="utf-8"><script src="/kinetix.js"></script><script>'
        "const k = Kinetix.edit({ size: [3840, 2160], fps: 60, frames: 30 });"
        "const fx = k.shader(`vec4 pixel(vec2 uv) { return vec4(uv, 0.5, 1.0); }`);"
        "k.scene('a', 0, 30, (s) => s.fill(fx));</script>",
        encoding="utf-8",
    )
    made = api.export(str(folder), bitrate_mbps=20.0)
    info = media.probe(Path(made.path))
    assert info.video is not None
    assert (info.video.width, info.video.height, info.video.frames) == (3840, 2160, 30)


def test_a_browser_without_html_in_canvas_draws_the_same_dom_layer(
    tmp_path: Path, cold: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The fallback path (foreignObject) used to fail every DOM layer with "zero size": the
    # element sat inside the <canvas>, where a browser without HTML-in-Canvas lays nothing
    # out. Any plain preview (or the Studio) outside the export's Chrome hit it.
    folder = tmp_path / "dom"
    folder.mkdir()
    (folder / "edit.html").write_text(
        '<!doctype html><meta charset="utf-8"><style>#t { width: 200px; padding: 10px;'
        " font: 800 40px/1 sans-serif; color: #fff; background: #c33; }</style>"
        '<div id="t">HI</div><script src="/kinetix.js"></script><script>'
        "const k = Kinetix.edit({ size: [320, 180], fps: 30, frames: 10 });"
        "const t = k.html('#t');"
        "k.scene('a', 0, 10, (s) => s.draw(t, { x: 160, y: 90 }));</script>",
        encoding="utf-8",
    )
    native = cv2.imread(api.render_frames(str(folder), "3").path)
    monkeypatch.setenv("KINETIX_BROWSER_ARGS", "--disable-blink-features=CanvasDrawElement")
    fallback = cv2.imread(api.render_frames(str(folder), "3").path)
    assert native is not None and fallback is not None
    red = (fallback[:, :, 2] > 150) & (fallback[:, :, 1] < 90)
    assert red.sum() > 200 * 40, "the layer is drawn"
    assert np.abs(native.astype(int) - fallback.astype(int)).mean() < 1.0
