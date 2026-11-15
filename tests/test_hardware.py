"""Encoder fallback order + a real encode verified with ffprobe."""

import json
from pathlib import Path

import pytest

from kinetix import hardware
from kinetix.hardware import CANDIDATES, EncoderProbe
from kinetix.proc import run, which


def _probes(working: set[str]) -> list[EncoderProbe]:
    return [
        EncoderProbe(s, True, s.name in working, "" if s.name in working else "x")
        for s in CANDIDATES
    ]


def test_priority_is_nvenc_then_videotoolbox_then_cpu() -> None:
    kinds = [spec.kind for spec in CANDIDATES]
    assert kinds.index("nvenc") < kinds.index("videotoolbox") < kinds.index("cpu")
    assert kinds[-1] == "cpu"


@pytest.mark.parametrize(
    ("working", "expected"),
    [
        ({"h264_nvenc", "libx264"}, "h264_nvenc"),
        ({"h264_videotoolbox", "libx264"}, "h264_videotoolbox"),
        ({"libx264"}, "libx264"),
    ],
)
def test_pick_encoder_falls_back(working: set[str], expected: str) -> None:
    chosen = hardware.pick_encoder(_probes(working))
    assert chosen is not None and chosen.name == expected


def test_pick_encoder_none_when_nothing_works() -> None:
    assert hardware.pick_encoder(_probes(set())) is None


def test_missing_binary_is_reported_not_raised() -> None:
    result = run(["kinetix-definitely-not-a-real-binary"])
    assert not result.ok and "not found" in result.stderr


@pytest.mark.skipif(which("ffmpeg") is None or which("ffprobe") is None, reason="needs ffmpeg")
def test_detected_encoder_writes_valid_h264(tmp_path: Path) -> None:
    ffmpeg, ffprobe = which("ffmpeg"), which("ffprobe")
    assert ffmpeg and ffprobe
    spec = hardware.detect_encoder(ffmpeg)
    assert spec is not None, "no working H.264 encoder at all"
    out = tmp_path / "smoke.mp4"
    source = "testsrc2=size=640x360:rate=30:duration=1"
    encode = run(
        [
            ffmpeg,
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            source,
            *spec.ffmpeg_args(),
            "-y",
            str(out),
        ]
    )
    assert encode.ok, encode.stderr
    probe = run(
        [
            ffprobe,
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-count_frames",
            "-show_entries",
            "stream=codec_name,pix_fmt,nb_read_frames",
            "-of",
            "json",
            str(out),
        ]
    )
    stream = json.loads(probe.stdout)["streams"][0]
    assert stream["codec_name"] == "h264"
    assert stream["pix_fmt"] == "yuv420p"
    assert int(stream["nb_read_frames"]) == 30
