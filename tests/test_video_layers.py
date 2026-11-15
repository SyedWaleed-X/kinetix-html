"""Video layers: self-contained proxy frames, frame-exact rate conversion, asset-aware cache."""

import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from conftest import CLIP_FRAMES
from kinetix import api, eyes, hardware, media, proxy, timeline
from kinetix.errors import KinetixError
from kinetix.export import plan_segments

OUT_FRAMES = CLIP_FRAMES * 2  # the 30 fps clip on a 60 fps timeline


def video_timeline(clip: Path) -> dict[str, Any]:
    return {
        "version": 1,
        "fps": [60, 1],
        "size": [640, 360],
        "durationFrames": OUT_FRAMES,
        "assets": {"clip": {"kind": "video", "src": str(clip)}},
        "layers": [
            {
                "id": "v",
                "type": "video",
                "asset": "clip",
                "in": 0,
                "out": OUT_FRAMES,
                "fit": "stretch",
            }
        ],
    }


def test_every_proxy_frame_is_self_contained(clip: Path) -> None:
    built = api.preview_proxy(str(clip), height=180)
    offsets = json.loads(Path(built.index).read_text(encoding="utf-8"))
    assert len(offsets) == built.frames == CLIP_FRAMES and offsets[0] == 0
    assert built.codec.startswith("avc1.") and len(built.codec) == 11
    data = Path(built.path).read_bytes()
    for offset in offsets:  # each frame starts with its own SPS: decodable with nothing else
        assert data[offset : offset + 4] == b"\x00\x00\x00\x01" and data[offset + 4] & 0x1F == 7
    assert proxy.frame_bytes(built, 5) == data[offsets[5] : offsets[6]]


def test_cpu_encoder_produces_the_same_indexable_format(clip: Path) -> None:
    libx264 = next(spec for spec in hardware.CANDIDATES if spec.kind == "cpu")
    built = proxy.build_proxy(media.probe(clip), height=180, encoder=libx264)
    assert built.encoder == "libx264" and built.frames == CLIP_FRAMES
    assert len(json.loads(Path(built.index).read_text(encoding="utf-8"))) == CLIP_FRAMES


@pytest.mark.parametrize(
    ("mutate", "expected"),
    [
        (lambda t: t["layers"][0].update(asset="missing"), "unknown asset"),
        (lambda t: t["layers"][0].update(fit="zoom"), "unknown fit"),
        (lambda t: t["layers"][0].update(srcIn=-1), "srcIn"),
        (lambda t: t["assets"].update(bad={"kind": "audio", "src": "x"}), "must be"),
    ],
)
def test_video_layer_validation(clip: Path, mutate: Any, expected: str) -> None:
    data = video_timeline(clip)
    mutate(data)
    with pytest.raises(KinetixError, match=expected):
        timeline.parse(data)


def test_replacing_footage_dirties_the_segments_that_show_it(clip: Path) -> None:
    model = timeline.parse(video_timeline(clip))
    before = plan_segments(model, 1_000_000, {"clip": "aaa"})
    after = plan_segments(model, 1_000_000, {"clip": "bbb"})
    assert all(a[2] != b[2] for a, b in zip(before, after, strict=True))


@pytest.mark.slow
def test_export_shows_the_exact_source_frame_at_double_rate(clip: Path, tmp_path: Path) -> None:
    source = tmp_path / "t.json"
    source.write_text(json.dumps(video_timeline(clip)), encoding="utf-8")
    result = api.export(str(source), str(tmp_path / "out.mp4"), bitrate_mbps=4.0)
    assert result.frames == OUT_FRAMES

    def means(path: Path) -> list[float]:
        return [float(frame.astype(np.float64).mean()) for frame in eyes.gray_frames(path)]

    truth = means(Path(api.preview_proxy(str(clip)).path))
    exported = means(Path(result.path))
    # Timeline frame f must show source frame f // 2: both halves of every pair, including
    # the pairs that straddle the clip's two hard cuts (a one-frame slip would show there).
    worst = max(abs(exported[f] - truth[f // 2]) for f in range(OUT_FRAMES))
    assert worst < 4.0, f"exported frames drift from their source frames (worst diff {worst:.1f})"
