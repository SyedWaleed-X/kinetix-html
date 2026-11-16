"""Shared fixtures: an isolated cache per test session and a synthetic clip with known truth."""

from collections.abc import Iterator
from pathlib import Path

import pytest

from kinetix import paths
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
