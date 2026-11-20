"""Reframing (D1): one subject followed, one editor's crop per shot, and the path a known
moving box takes."""

from pathlib import Path
from shutil import which

import pytest

from kinetix import media, reframe
from kinetix.proc import run
from kinetix.proxy import build_proxy

WINDOW = 9 / 16 * 9 / 16  # a 9:16 window in 16:9 footage: 0.316 of its width


def test_one_subject_is_followed_and_only_replaced_after_a_second_lost() -> None:
    a, b = (0.30, 0.04), (0.75, 0.05)  # (centre x, area): b is the larger face
    samples = [[b, a], [a], [b, a], [b], [b], [b], [b], [b], []]
    # The first sample takes the largest; then the nearest one is kept even when a larger
    # face is elsewhere, and b takes over only after REFRAME_HZ (4) samples without a.
    assert reframe.follow([[a, b]], WINDOW) == [0.30]
    assert reframe.follow(samples[1:], WINDOW) == [0.30, 0.30, 0.30, 0.30, 0.30, 0.30, 0.75, None]
    tiny = (0.9, 0.001)  # a face in the crowd far smaller than the subject is never it
    assert reframe.follow([[b, tiny], [tiny], [tiny]], WINDOW) == [0.75, None, None]


def test_each_shot_is_a_still_crop_or_one_eased_pan_inside_the_frame() -> None:
    wobble = [0.50, 0.52, 0.48, 0.51, 0.55, 0.49]  # within 0.3 of the window either side
    assert reframe.shot_crop(wobble, WINDOW, 60) == [[0, 0.505]]
    walk = [0.2] * 10 + [0.35] * 10 + [0.6] * 10 + [0.8] * 10
    assert reframe.shot_crop(walk, WINDOW, 90) == [[0, 0.2], [89, 0.8, "inOutCubic"]]
    edge = [0.02] * 8  # a subject at the very edge: the window stops at the frame's edge
    assert reframe.shot_crop(edge, WINDOW, 30) == [[0, round(WINDOW / 2, 4)]]
    assert reframe.shot_crop(wobble, 1.2, 60) == [[0, 0.5]], "tall footage: nothing to choose"


@pytest.mark.slow
def test_the_path_follows_a_moving_subject_without_faces(tmp_path: Path) -> None:
    ffmpeg = which("ffmpeg")
    if ffmpeg is None:
        pytest.skip("needs ffmpeg")
    # A white square moving right at 150 px/s over black: no face, so motion decides.
    box = "color=black:s=640x360:r=30:d=3[bg];color=white:s=60x60:r=30:d=3[b];"
    box += "[bg][b]overlay=x='40+t*150':y=150"
    out = tmp_path / "box.mp4"
    cmd = [ffmpeg, "-v", "error", "-f", "lavfi", "-i", box, "-c:v", "libx264", "-pix_fmt"]
    assert run([*cmd, "yuv420p", "-y", str(out)], timeout=60.0).ok
    info = media.probe(out)
    path = reframe.subject_path(info, Path(build_proxy(info).thumb), WINDOW)
    assert len(path) == 90
    for frame in (15, 45, 75):
        centre = (40 + frame / 30 * 150 + 30) / 640
        assert path[frame] == pytest.approx(centre, abs=0.03), (frame, path[frame], centre)
    assert reframe.subject_path(info, Path(build_proxy(info).thumb), WINDOW) == path, "cached"
