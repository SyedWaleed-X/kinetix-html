"""Faces: where people (and cartoon characters) look out of a frame. YuNet via OpenCV.

Measured on our footage at 720p, CPU: ~30 ms a frame; all four dancers found at 0.90-0.94,
the cartoon bunny and squirrel too, nothing on the wolf. So faces are found on the frames
that matter (under a title, under type), never as a pass over a whole clip.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass

import cv2

from kinetix import vendor
from kinetix.errors import KinetixError

MODEL = "yunet"
SCORE = 0.6  # YuNet's own default; real faces scored 0.83-0.94 on our clips
FACES_FIX = "uv run kinetix models --download"


@dataclass(frozen=True, slots=True)
class Face:
    x: float  # left edge, 0..1 of the frame width
    y: float  # top edge, 0..1 of the frame height
    w: float
    h: float
    score: float


_mine = threading.local()  # one net per thread: a DNN net holds state while it runs (F-30)


def _detector(width: int, height: int) -> cv2.FaceDetectorYN:
    """This thread's detector for this size. Shared by threads, the one cached net failed
    37 of 60 parallel calls (`buf.shape() == m.shape()`), and a Studio edit lost its socket."""
    nets: dict[tuple[int, int], cv2.FaceDetectorYN] = _mine.__dict__.setdefault("nets", {})
    if (width, height) not in nets:
        nets[(width, height)] = _built(width, height)
    return nets[(width, height)]


def _built(width: int, height: int) -> cv2.FaceDetectorYN:
    spec = next((m for m in vendor.load_manifest().models if m.name == MODEL), None)
    if spec is None:
        raise KinetixError("vendor.toml has no [models.yunet] entry", fix="restore vendor.toml")
    # OpenCV's DNN warns on stderr ("Targets are not supported by the new graph engine")
    # on every first use: noise in an agent's tool output, not a problem.
    cv2.utils.logging.setLogLevel(cv2.utils.logging.LOG_LEVEL_ERROR)
    path = vendor.model_path(spec)
    if not vendor.present(spec, path.parent):
        raise KinetixError("the face model is not downloaded", fix=FACES_FIX)
    return cv2.FaceDetectorYN.create(str(path), "", (width, height), SCORE, 0.3, 5000)


def detect(image: cv2.typing.MatLike) -> list[Face]:
    """Faces in a BGR image, largest first, in 0..1 frame coordinates."""
    height, width = image.shape[:2]
    _, found = _detector(width, height).detect(image)
    if found is None:
        return []
    faces = [
        Face(
            round(float(row[0]) / width, 4),
            round(float(row[1]) / height, 4),
            round(float(row[2]) / width, 4),
            round(float(row[3]) / height, 4),
            round(float(row[14]), 3),
        )
        for row in found
    ]
    return sorted(faces, key=lambda f: -f.w * f.h)


def overlap(face: Face, top: float, bottom: float) -> float:
    """Share of a face's area inside the horizontal band [top, bottom) (0..1 heights)."""
    inside = max(0.0, min(face.y + face.h, bottom) - max(face.y, top))
    return inside / face.h if face.h > 0 else 0.0
