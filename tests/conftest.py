"""Shared fixtures: an isolated cache per test session and a synthetic clip with known truth."""

from __future__ import annotations

import importlib.util
import sys
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from playwright.sync_api import Page

from kinetix import export, paths, project, session
from kinetix.proc import run, which

FPS = 30
SHOT_FRAMES = (45, 30, 60)  # three shots => cuts at frames 45 and 75
BPM = 120  # a click every 0.5 s => beats 15 frames apart at 30 fps
CLIP_FRAMES = sum(SHOT_FRAMES)


@pytest.fixture(scope="session", autouse=True)
def isolated_cache(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    """Point KINETIX_HOME at a temp dir so tests never touch the real cache."""
    home = tmp_path_factory.mktemp("kinetix-home")
    patch = pytest.MonkeyPatch()
    real_root = paths.project_root()
    # Isolate the cache, but keep the real (large, slow to fetch) vendor repos and weights.
    patch.setenv(paths.ENV_VENDOR, str(paths.vendor_dir()))
    patch.setenv(paths.ENV_MODELS, str(paths.models_dir()))
    patch.setenv(paths.ENV_HOME, str(home))
    (home / paths.MANIFEST_NAME).write_bytes((real_root / paths.MANIFEST_NAME).read_bytes())
    yield home
    patch.undo()


@pytest.fixture(scope="session", autouse=True)
def warm_browser(isolated_cache: Path) -> Iterator[None]:
    """One warm browser for the whole run, the way the MCP server serves agents: every
    render paid a cold Chrome start (~1.3 s) before, most of the suite's time. Tests that
    must cover the one-shot CLI path use the `cold` fixture."""
    with session.activated():
        yield


@pytest.fixture
def cold() -> Iterator[None]:
    """Run this test with no warm session: the one-shot browser a CLI command uses."""
    outer = session.ACTIVE
    session.ACTIVE = None
    try:
        yield
    finally:
        session.ACTIVE = outer


@pytest.fixture(scope="session")
def clip(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """4.5 s, 640x360@30: three visually distinct shots + a 120 BPM click track."""
    ffmpeg = which("ffmpeg")
    if ffmpeg is None:
        pytest.skip("needs ffmpeg")
    out = tmp_path_factory.mktemp("media") / "clip.mp4"
    sources = ("testsrc2", "smptebars", "rgbtestsrc")
    inputs: list[str] = []
    for source, frames in zip(sources, SHOT_FRAMES, strict=True):
        spec = f"{source}=size=640x360:rate={FPS}:duration={frames / FPS}"
        inputs += ["-f", "lavfi", "-i", spec]
    # A 20 ms 1 kHz burst gated on every half second: an unambiguous 120 BPM pulse.
    click = f"sine=frequency=1000:sample_rate=44100:duration={CLIP_FRAMES / FPS}"
    gate = f"volume='if(lt(mod(t,{60 / BPM}),0.02),1,0)':eval=frame"
    graph = f"[0:v][1:v][2:v]concat=n=3:v=1:a=0[v];[3:a]{gate}[a]"
    result = run(
        [
            *(ffmpeg, "-hide_banner", "-loglevel", "error", *inputs, "-f", "lavfi", "-i", click),
            *("-filter_complex", graph, "-map", "[v]", "-map", "[a]", "-c:v", "libx264"),
            *("-pix_fmt", "yuv420p", "-g", "30", "-c:a", "aac", "-y", str(out)),
        ],
        timeout=120.0,
    )
    assert result.ok, result.stderr
    return out


def in_page[T](edit: Path, fn: Callable[[Page], T]) -> T:
    """Run ``fn(page)`` in the edit's page inside the suite's warm browser. Opening a page
    from the test thread launched a cold Chrome each time (~1.5 s): the suite crept past
    its 2-minute budget on that alone."""

    def opened() -> T:
        with export.opened(project.locate(edit)) as (page, _, _info):
            return fn(page)

    active = session.ACTIVE
    return active.run(opened) if active is not None else opened()


SPOKEN = "Cut it. Then cut it again, faster."


@pytest.fixture(scope="session")
def talk(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A gray 640x360@30 clip saying SPOKEN (Windows SAPI). Made once per session: the
    captions and the voice-moment tests use the same bytes, so the second one finds its
    analysis and transcript in the content cache (TTS + whisper ran twice before)."""
    if sys.platform != "win32" or importlib.util.find_spec("faster_whisper") is None:
        pytest.skip("real speech comes from Windows SAPI; needs the audio tier")
    folder = tmp_path_factory.mktemp("talk")
    wav, out = folder / "voice.wav", folder / "talk.mp4"
    script = (
        "Add-Type -AssemblyName System.Speech;"
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer;"
        f"$s.SetOutputToWaveFile('{wav}'); $s.Speak('{SPOKEN}'); $s.Dispose()"
    )
    made = run(["powershell", "-NoProfile", "-Command", script], timeout=60.0)
    assert made.ok and wav.is_file(), made.stderr
    ffmpeg = which("ffmpeg")
    assert ffmpeg is not None
    gray = "color=c=gray:s=640x360:r=30"
    cmd = [ffmpeg, "-v", "error", "-f", "lavfi", "-i", gray, "-i", str(wav), "-shortest"]
    cmd += ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-y", str(out)]
    assert run(cmd, timeout=60.0).ok
    return out
