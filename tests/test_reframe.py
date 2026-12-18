"""Reframing (D1): one subject followed, one editor's crop per shot, and the path a known
moving box takes."""

import json
from pathlib import Path
from shutil import which

import numpy as np
import pytest

from kinetix import api, media, reframe, timeline
from kinetix.patching import Patched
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
    # The subject wanders mid-shot and comes back: a pan from 0.3 to 0.3 is a still crop.
    assert reframe.shot_crop([0.3] * 4 + [0.7] * 2 + [0.3] * 4, WINDOW, 30) == [[0, 0.3]]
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


@pytest.mark.slow
def test_a_patched_shot_is_reframed_on_its_new_subject(tmp_path: Path) -> None:
    ffmpeg = which("ffmpeg")
    if ffmpeg is None:
        pytest.skip("needs ffmpeg")
    # Two still clips, a dark square on a light plain ground at x 0.2 and at x 0.8 (the
    # mass rule finds it). A vertical draft's cut moved to the other clip, or to another
    # in-point, gets the crop of what it now plays; a crop set in the same patch is kept;
    # one undo takes back both; a landscape draft has no crops to keep.
    for name, x in (("left.mp4", 0.2), ("right.mp4", 0.8)):
        scene = "color=0xd8d8d8:s=640x360:r=30:d=3[bg];color=0x202020:s=80x120:r=30:d=3[b];"
        scene += f"[bg][b]overlay=x={round(x * 640) - 40}:y=120"
        cmd = [ffmpeg, "-v", "error", "-f", "lavfi", "-i", scene, "-c:v", "libx264"]
        assert run([*cmd, "-pix_fmt", "yuv420p", "-y", str(tmp_path / name)], timeout=60.0).ok
    edit = tmp_path / "edit"
    edit.mkdir()
    (edit / "edit.html").write_text("<!doctype html>", encoding="utf-8")
    still = [[0, 1.0, "linear"]]
    doc = {
        "frames": 120, "size": [1080, 1920],
        "clips": {n: [f"../{n}", 30, 1] for n in ("left.mp4", "right.mp4")},
        "cuts": [{"at": 0.0, "clip": "left.mp4", "src": 0.5, "speed": still, "crop": [[0, 0.2]]},
                 {"at": 1.0, "clip": "left.mp4", "src": 1.0, "speed": still, "crop": [[0, 0.2]]}],
    }  # fmt: skip
    (edit / "timeline.json").write_bytes(json.dumps(doc).encode())

    def crops() -> list[timeline.Json]:
        return [c.get("crop") for c in timeline.read(edit / "timeline.json")[0]["cuts"]]

    def patch(*ops: dict[str, object]) -> Patched:
        return api.patch(str(edit), json.dumps(list(ops)))

    moved = patch({"op": "replace", "path": "/cuts/1/clip", "value": "right.mp4"})
    assert "/cuts/1/crop" in moved.paths
    (first,), ((_, x),) = crops()[0], crops()[1]
    assert first == [0, 0.2], "an untouched cut keeps its crop"
    assert x == pytest.approx(0.8, abs=0.03)
    patch({"op": "replace", "path": "/cuts/1/clip", "value": "left.mp4"},
          {"op": "replace", "path": "/cuts/1/crop", "value": [[0, 0.5]]})  # fmt: skip
    assert crops()[1] == [[0, 0.5]], "a crop the same patch sets wins"
    api.undo(str(edit))
    assert crops()[1][0][1] == pytest.approx(0.8, abs=0.03), "one undo, both ops"
    doc["size"] = [1920, 1080]
    (edit / "timeline.json").write_bytes(json.dumps(doc).encode())
    flat = patch({"op": "replace", "path": "/cuts/1/clip", "value": "right.mp4"})
    assert flat.paths == ["/cuts/1/clip"] and crops()[1] == [[0, 0.2]]


def _snow() -> np.ndarray:
    return np.full((90, 160), 230.0, dtype=np.float32)  # a motion-thumb-sized light frame


def test_mass_finds_the_thickest_dark_subject_on_a_light_plain_background() -> None:
    one = _snow()
    one[20:80, 100:130] = 20  # a dark subject centred at x = 115 / 160
    assert reframe.mass_centre(one) == pytest.approx(115 / 160, abs=0.02)
    # A body joined by a long thin arm to a hand: one region, but the body is thickest
    # (its joint centroid would sit between them).
    joined = _snow()
    joined[10:85, 20:70] = 15  # body, centre x = 45
    joined[44:48, 70:140] = 15  # arm
    joined[35:60, 140:152] = 15  # hand
    assert reframe.mass_centre(joined) == pytest.approx(45 / 160, abs=0.03)
    # A sleeve filling a corner is not thick just because it runs off the frame.
    corner = _snow()
    corner[15:75, 30:75] = 15  # body, centre x = 52
    corner[0:30, 120:160] = 15  # a wedge in the top-right corner
    assert reframe.mass_centre(corner) == pytest.approx(52 / 160, abs=0.03)
    # Pillarbox bars are not a subject, and x stays in the full frame's coordinates.
    barred = _snow()
    barred[:, :12] = 0
    barred[:, -12:] = 0
    barred[20:80, 100:130] = 20
    assert reframe.mass_centre(barred) == pytest.approx(115 / 160, abs=0.02)


def test_mass_abstains_where_it_cannot_tell_subject_from_background() -> None:
    busy = np.random.default_rng(0).uniform(0, 255, (90, 160)).astype(np.float32)
    assert reframe.mass_centre(busy) is None, "no plain background"
    night = np.full((90, 160), 20.0, dtype=np.float32)
    night[20:80, 100:130] = 220
    assert reframe.mass_centre(night) is None, "a dark border may be a subject filling it"
    tiny = _snow()
    tiny[40:44, 80:84] = 20  # 0.1 % of the frame
    assert reframe.mass_centre(tiny) is None


def test_sixty_parallel_face_detections_never_share_a_net() -> None:
    """F-30: one cached YuNet shared by threads: 60 parallel detects -> 37 cv2.errors (a
    Studio edit dropped its socket on one). Known answer: every call answers, the same as
    one at a time."""
    from concurrent.futures import ThreadPoolExecutor

    import numpy as np

    from kinetix import faces, vendor

    spec = next((m for m in vendor.load_manifest().models if m.name == faces.MODEL), None)
    if spec is None or not vendor.present(spec, vendor.model_path(spec).parent):
        pytest.skip("the face model is not downloaded")
    rng = np.random.default_rng(3)
    images = [rng.integers(0, 255, (360, 640, 3), dtype=np.uint8) for _ in range(6)]
    alone = [faces.detect(img) for img in images]
    with ThreadPoolExecutor(max_workers=12) as pool:
        together = list(pool.map(faces.detect, [images[k % 6] for k in range(60)]))
    assert together == [alone[k % 6] for k in range(60)]
