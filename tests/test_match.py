"""Match cuts: an outgoing move pairs with an incoming move in the same direction at a
similar speed; opposite, perpendicular and same-shot pairs are never offered."""

from fractions import Fraction
from pathlib import Path
from shutil import which

import numpy as np
import pytest

from kinetix import api, director
from kinetix.proc import feed

Move = tuple[int, int, float, float]  # clip frames [a, b), dx, dy in frame-widths per frame


def footage(
    name: str, shots: tuple[tuple[int, int], ...], moves: list[Move], fps: int = 30
) -> director.Footage:
    frames = shots[-1][1]
    every = round(fps / 8)
    flow = tuple(
        (f, *next(((dx, dy) for a, b, dx, dy in moves if a <= f < b), (0.0, 0.0)))
        for f in range(0, frames, every)
    )
    return director.Footage(name, Fraction(fps), frames, shots, (), (0.0,) * frames, flow)


def test_the_best_match_carries_the_same_move_across_the_cut() -> None:
    a = footage("a.mp4", ((0, 300), (300, 600)), [(30, 120, 0.004, 0.0), (330, 420, 0.0, 0.004)])
    # b at 24 fps: 0.005 fw/frame x 24 = 0.12 fw/s, the same speed as a's 0.004 x 30.
    b = footage("b.mp4", ((0, 480),), [(48, 150, 0.005, 0.0), (240, 330, -0.005, 0.0)], fps=24)
    found = director.match_cuts([a, b])
    best = found[0]
    assert {best.out_clip, best.in_clip} == {"a.mp4", "b.mp4"}
    assert best.out_deg == best.in_deg == 0.0 and best.score > 0.99, best
    for m in found:  # a's downward move and b's leftward move have no partner in this set
        assert abs((m.out_deg - m.in_deg + 180) % 360 - 180) < 46, m
        assert m.score >= director.MATCH_MIN


def test_a_shot_never_matches_itself_and_still_footage_offers_nothing() -> None:
    one = footage("one.mp4", ((0, 600),), [(0, 600, 0.004, 0.0)])
    assert director.match_cuts([one]) == []
    still = footage("still.mp4", ((0, 300),), [])
    assert director.moments(still) == []


def _write(out: Path, frames: list[np.ndarray]) -> None:
    ffmpeg = which("ffmpeg")
    if ffmpeg is None:
        pytest.skip("needs ffmpeg")
    h, w = frames[0].shape
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-f", "rawvideo"]
    cmd += ["-pix_fmt", "gray", "-s", f"{w}x{h}", "-r", "30", "-i", "pipe:0"]
    cmd += ["-c:v", "libx264", "-crf", "12", "-pix_fmt", "yuv420p", str(out)]
    assert feed(cmd, (f.tobytes() for f in frames)).ok


def _texture(seed: int, size: int) -> np.ndarray:
    import cv2

    noise = np.random.default_rng(seed).uniform(0, 255, (size, size)).astype(np.float32)
    return np.clip(cv2.GaussianBlur(noise, (0, 0), 6) * 6 - 640, 0, 255).astype(np.uint8)


@pytest.mark.slow
def test_match_cuts_finds_the_shared_move_in_real_footage(tmp_path: Path) -> None:
    w, h, step, n = 320, 180, 6, 60
    big = _texture(1, 900)
    # Content moving RIGHT: the crop window slides left over the texture.
    right = [big[100 : 100 + h, 500 - step * k : 500 - step * k + w] for k in range(n)]
    other = _texture(2, 900)
    down = [other[400 - step * k : 400 - step * k + h, 100 : 100 + w] for k in range(n)]
    _write(tmp_path / "pan_then_fall.mp4", right + down)  # a hard cut at frame 60
    third = _texture(3, 900)
    _write(
        tmp_path / "pan.mp4",
        [third[300 : 300 + h, 500 - 5 * k : 500 - 5 * k + w] for k in range(n)],
    )
    result = api.match_cuts(str(tmp_path))
    assert result.clips == 2 and result.matches, result
    best = result.matches[0]
    assert {best.out_clip, best.in_clip} == {"pan_then_fall.mp4", "pan.mp4"}, best
    assert best.out_deg < 15 or best.out_deg > 345, best  # rightward
    assert (
        abs(best.out_speed / best.in_speed - 6 / 5) < 0.15
        or abs(best.in_speed / best.out_speed - 6 / 5) < 0.15
    )
    # The fall (shot 2, from 2.0 s) moves down: it must not be paired with a rightward pan.
    for m in result.matches:
        side = m.out_s if m.out_clip == "pan_then_fall.mp4" else m.in_s
        involved = "pan_then_fall.mp4" in (m.out_clip, m.in_clip)
        assert not (involved and side > 2.0 and abs(m.out_deg - m.in_deg) > 46), m
