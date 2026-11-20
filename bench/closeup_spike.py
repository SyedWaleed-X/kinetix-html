"""Spike (D1 reframe, ADR-069 "not solved"): can a faceless close-up centre on the face?

In wolf.mp4's close-ups the shipped mass rule (the thickest point of what stands apart from
the snow) frames a black wolf with its nose at the window's edge. Candidates, each a subject
x per sample at REFRAME_HZ from a 640x360 decode, drawn as full-height 9:16 windows:
  mass   (green)    shipped: distance-transform peak on the 160x90 motion thumb
  detail (red)      the window holding the most interior detail (|Laplacian| in the eroded
                    apart-mask): measured, it chased the knit glove and the sword guard
  core   (magenta)  the same, only inside the THICK core and on gamma-lifted shadows
  dino   (blue)     Grounding DINO tiny, prompt "animal face." (downloads ~660 MB into
                    models/hf; cyan = its boxes with scores)
Result (ADR-072): none centres the face; core and dino land within ~0.03 of mass.
Sheet: bench/media/reframe/<clip>-closeup.png

    uv run python bench/closeup_spike.py bench/media/a9/clips2/wolf.mp4 4 10 ["animal face."]
"""

import sys
import time
from pathlib import Path

import cv2
import numpy as np

from kinetix import media, reframe
from kinetix.proxy import build_proxy

W, H = reframe.DECODE
WINDOW = 9 / 16 * 9 / 16
COLOURS = {"mass": (0, 200, 0), "detail": (0, 0, 255), "dino": (255, 120, 0), "core": (255, 0, 200)}


def apart_mask(gray: np.ndarray) -> np.ndarray | None:
    """The shipped mass rule's 'stands apart' mask at this resolution (None: abstains)."""
    picture, left = reframe._picture(gray)
    border = np.concatenate([picture[0], picture[-1], picture[:, 0], picture[:, -1]])
    bands = np.bincount((border // reframe.PLAIN_BIN).astype(np.int64), minlength=16)
    band = int(bands.argmax())
    if bands[band] < reframe.PLAIN * border.size:
        return None
    background = float(np.median(border[(border // reframe.PLAIN_BIN) == band]))
    if background < reframe.LIGHT:
        return None
    apart = np.zeros(gray.shape, np.uint8)
    top = (gray.shape[0] - picture.shape[0]) // 2
    apart[top : top + picture.shape[0], left : left + picture.shape[1]] = (
        np.abs(picture - background) > reframe.APART
    )
    return apart if apart.mean() >= reframe.MIN_MASS else None


def detail_x(gray: np.ndarray, erode: int = 9) -> float | None:
    apart = apart_mask(gray)
    if apart is None:
        return None
    inner = cv2.erode(apart, np.ones((erode, erode), np.uint8))
    lap = np.abs(cv2.Laplacian(cv2.GaussianBlur(gray, (0, 0), 1.2), cv2.CV_32F, ksize=3))
    column = (lap * inner).sum(axis=0)
    if column.sum() <= 0:
        return None
    width = int(WINDOW * gray.shape[1])
    held = np.convolve(column, np.ones(width), mode="same")
    return float((int(held.argmax()) + 0.5) / gray.shape[1])


def core_detail_x(gray: np.ndarray, core: float = 0.35, gamma: float = 0.35) -> float | None:
    """Detail inside the subject's THICK core (distance transform >= core x its peak: arms,
    blades and gloves are thinner than a head), on gamma-lifted shadows (a black animal's
    eyes and nose are a few levels above its fur)."""
    apart = apart_mask(gray)
    if apart is None:
        return None
    padded = cv2.copyMakeBorder(apart, 1, 1, 1, 1, cv2.BORDER_CONSTANT, value=0)
    depth = cv2.distanceTransform(padded, cv2.DIST_L2, 3)[1:-1, 1:-1]
    inner = depth >= core * depth.max()
    lifted = np.power(np.clip(gray, 0, 255) / 255.0, gamma) * 255.0
    lap = np.abs(cv2.Laplacian(cv2.GaussianBlur(lifted, (0, 0), 1.5), cv2.CV_32F, ksize=3))
    column = (lap * inner).sum(axis=0)
    if column.sum() <= 0:
        return None
    width = int(WINDOW * gray.shape[1])
    held = np.convolve(column, np.ones(width), mode="same")
    return float((int(held.argmax()) + 0.5) / gray.shape[1])


def dino_paths(images: list[np.ndarray], prompt: str) -> tuple[list[float | None], list[list]]:
    """Grounding DINO tiny (Apache-2.0, open vocabulary): the best box for ``prompt`` per
    sample, its centre x; also every box kept (for the sheet)."""
    import os

    import torch
    from transformers import AutoModelForZeroShotObjectDetection, AutoProcessor

    from kinetix import paths as kpaths

    os.environ.setdefault("HF_HOME", str(kpaths.models_dir() / "hf"))
    name = "IDEA-Research/grounding-dino-tiny"
    started = time.perf_counter()
    processor = AutoProcessor.from_pretrained(name, cache_dir=kpaths.models_dir() / "hf")
    model = (
        AutoModelForZeroShotObjectDetection.from_pretrained(
            name, cache_dir=kpaths.models_dir() / "hf"
        )
        .to("cuda")
        .eval()
    )
    print(f"dino load {time.perf_counter() - started:.1f} s")
    xs: list[float | None] = []
    boxes: list[list] = []
    started = time.perf_counter()
    for image in images:
        rgb = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
        inputs = processor(images=rgb, text=prompt, return_tensors="pt").to("cuda")
        with torch.inference_mode():
            out = model(**inputs)
        result = processor.post_process_grounded_object_detection(
            out, inputs.input_ids, threshold=0.3, text_threshold=0.25, target_sizes=[(H, W)]
        )[0]
        pairs = zip(result["scores"], result["boxes"], strict=True)
        kept = [(float(sc), [float(v) for v in b]) for sc, b in pairs]
        kept.sort(reverse=True)
        boxes.append(kept)
        xs.append((kept[0][1][0] + kept[0][1][2]) / 2 / W if kept else None)
    torch.cuda.synchronize()
    print(
        f"dino {1000 * (time.perf_counter() - started) / len(images):.1f} ms/sample, "
        f"peak {torch.cuda.max_memory_allocated() / 2**20:.0f} MB"
    )
    return xs, boxes


def samples(video: Path, step: int) -> list[np.ndarray]:
    capture = cv2.VideoCapture(str(video))
    out, n = [], 0
    while True:
        ok, image = capture.read()
        if not ok:
            break
        if n % step == 0:
            out.append(cv2.resize(image, (W, H), interpolation=cv2.INTER_AREA))
        n += 1
    return out


def main() -> None:
    video = Path(sys.argv[1])
    t0, t1 = float(sys.argv[2]), float(sys.argv[3])
    info = media.probe(video)
    if info.video is None:
        raise SystemExit(f"{video} has no video")
    fps = float(info.video.fps)
    step = max(1, round(fps / reframe.REFRAME_HZ))
    thumb = Path(build_proxy(info).thumb)
    mass, _ = reframe.thumb_centres(thumb)
    images = samples(video, step)
    paths: dict[str, list[float | None]] = {"mass": [mass[i * step] for i in range(len(images))]}
    paths["detail"] = [
        detail_x(cv2.cvtColor(im, cv2.COLOR_BGR2GRAY).astype(np.float32)) for im in images
    ]
    paths["core"] = [
        core_detail_x(cv2.cvtColor(im, cv2.COLOR_BGR2GRAY).astype(np.float32)) for im in images
    ]
    prompt = sys.argv[4] if len(sys.argv) > 4 else "animal face."
    paths["dino"], dino_boxes = dino_paths(images, prompt)
    print(f"dino speaks on {sum(x is not None for x in paths['dino'])}/{len(images)}")
    tiles = []
    for i in range(int(t0 * fps / step), min(len(images), int(t1 * fps / step) + 1), 2):
        image = images[i].copy()
        for name, path in paths.items():
            x = path[i]
            if x is None:
                continue
            centre = min(max(x, WINDOW / 2), 1 - WINDOW / 2)
            left = int((centre - WINDOW / 2) * W)
            cv2.rectangle(image, (left, 2), (left + int(WINDOW * W), H - 3), COLOURS[name], 3)
        for score, b in dino_boxes[i][:3]:
            cv2.rectangle(image, (int(b[0]), int(b[1])), (int(b[2]), int(b[3])), (255, 255, 0), 1)
            at = (int(b[0]), int(b[1]) + 14)
            font = cv2.FONT_HERSHEY_SIMPLEX
            cv2.putText(image, f"{score:.2f}", at, font, 0.5, (255, 255, 0), 1)
        label = f"{i * step / fps:.1f}s"
        cv2.putText(image, label, (8, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (255, 0, 255), 2)
        tiles.append(cv2.resize(image, (480, 270)))
    while len(tiles) % 3:
        tiles.append(np.zeros_like(tiles[0]))
    out = Path(__file__).parent / "media" / "reframe" / f"{video.stem}-closeup.png"
    cv2.imwrite(str(out), np.vstack([np.hstack(tiles[i : i + 3]) for i in range(0, len(tiles), 3)]))
    print(out)


if __name__ == "__main__":
    main()
