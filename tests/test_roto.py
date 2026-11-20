"""Rotoscoping (real models, when the roto tier is present) and multi-texture draws."""

import importlib.util
import json
from pathlib import Path

import cv2
import numpy as np
import pytest

from kinetix import api, eyes, media, roto
from kinetix.errors import KinetixError
from kinetix.proc import run, which
from kinetix.proxy import build_proxy


@pytest.mark.parametrize(
    ("text", "expected"),
    [("0.5,0.5", [(0.5, 0.5)]), ("0.1,0.2; 0.3,0.4", [(0.1, 0.2), (0.3, 0.4)]), ("", [])],
)
def test_parse_points(text: str, expected: list[tuple[float, float]]) -> None:
    assert roto.parse_points(text) == expected


@pytest.mark.parametrize("text", ["1.2,0.5", "0.5", "a,b"])
def test_parse_points_rejects_with_a_fix(text: str) -> None:
    with pytest.raises(KinetixError) as excinfo:
        roto.parse_points(text)
    assert excinfo.value.fix


def _gpu_roto_ready() -> bool:
    if importlib.util.find_spec("torch") is None:
        return False
    import torch

    return bool(torch.cuda.is_available())


@pytest.mark.slow
@pytest.mark.skipif(not _gpu_roto_ready(), reason="needs the roto tier and a CUDA GPU")
def test_rotoscope_writes_a_cached_frame_exact_matte(clip: Path, tmp_path: Path) -> None:
    try:
        # C1: a click in the Studio shows SAM2's mask from a model that stays loaded, on a
        # frame encoded once; a second click there runs only the prompt decoder.
        clicked, score = roto.click_mask(clip, 5, [(0.5, 0.5)], [])
        again_clicked, _ = roto.click_mask(clip, 5, [(0.5, 0.5)], [])
        matte = api.rotoscope(str(clip), "0.5,0.5", start=5, end=17, out=str(tmp_path / "m.mp4"))
    except KinetixError as exc:
        if "vendor/" in str(exc) or "model" in str(exc):
            pytest.skip(f"roto assets not set up: {exc}")
        raise
    assert not roto._clicker, "the bake freed the click model first (one CUDA model at a time)"
    assert np.array_equal(clicked, again_clicked) and score == pytest.approx(
        matte.sam_score, abs=1e-3
    )
    # The bake seeds from the same mask: its first matte frame is that mask, refined.
    first = next(iter(eyes.gray_frames(Path(matte.path)))) > 127  # thumbnail size
    seed = cv2.resize(clicked, first.shape[::-1], interpolation=cv2.INTER_AREA) > 127
    overlap = (first & seed).sum() / max((first | seed).sum(), 1)
    assert overlap > 0.85, overlap  # measured 0.924 (the matte refines the edges)
    assert (matte.start, matte.end, matte.frames) == (5, 17, 12)
    assert matte.peak_vram_mb > 0 and Path(matte.path) == (tmp_path / "m.mp4").resolve()
    ffprobe = which("ffprobe")
    assert ffprobe
    shown = ["-count_frames", "-show_entries", "stream=nb_read_frames,width,height", "-of", "json"]
    stream = json.loads(run([ffprobe, "-v", "error", *shown, matte.path]).stdout)["streams"][0]
    assert int(stream["nb_read_frames"]) == 12
    again = api.rotoscope(str(clip), "0.5,0.5", start=5, end=17)
    assert again.cache_hit


SAMPLE_OTHER = (
    "uniform sampler2D other; vec4 pixel(vec2 uv) { return vec4(texOf(other, uv).rgb, 1.0); }"
)
TEXTURE_PAGE = """<!doctype html><meta charset="utf-8">
<script src="/kinetix.js"></script>
<script>
  const k = Kinetix.edit({{ size: [320, 180], fps: 30, frames: 60 }});
  const clip = k.video({clip});
  // A procedural layer whose brightness comes ONLY from the extra texture.
  const fx = k.shader(`{shader}`);
  k.scene('a', 0, 60, (s) => s.fill(fx, {{}}, {{ textures: {{ other: [clip, {frame}] }} }}));
</script>"""


@pytest.mark.slow
def page_for(clip: Path, frame: int, shader: str = SAMPLE_OTHER) -> str:
    return TEXTURE_PAGE.format(clip=json.dumps(str(clip)), frame=frame, shader=shader)


@pytest.mark.slow
def test_extra_textures_are_sampled_and_hashed(clip: Path, tmp_path: Path) -> None:
    folder = tmp_path / "t"
    folder.mkdir()
    page = folder / "edit.html"
    page.write_text(page_for(clip, 10), encoding="utf-8")
    first = api.export(str(folder), bitrate_mbps=2.0)
    shown = [float(f.astype(np.float64).mean()) for f in eyes.gray_frames(Path(first.path))]
    proxy = Path(build_proxy(media.probe(clip)).path)
    truth = [float(f.astype(np.float64).mean()) for f in eyes.gray_frames(proxy)]
    assert max(abs(v - truth[10]) for v in shown) < 6, "every frame shows source frame 10"

    # Point the texture at a frame from another shot: every segment's commands change.
    page.write_text(page_for(clip, 100), encoding="utf-8")
    second = api.export(str(folder), bitrate_mbps=2.0)
    assert second.segments_rendered == second.segments


@pytest.mark.slow
def test_undeclared_texture_sampler_is_named_in_the_error(clip: Path, tmp_path: Path) -> None:
    folder = tmp_path / "bad"
    folder.mkdir()
    page = page_for(clip, 0, shader="vec4 pixel(vec2 uv) { return vec4(1.0); }")
    (folder / "edit.html").write_text(page, encoding="utf-8")
    with pytest.raises(KinetixError, match="uniform sampler2D other"):
        api.render_frames(str(folder), "0")
