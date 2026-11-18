"""Spike: synthesising in-between frames for slow motion. Blend vs DIS optical-flow warp.

    uv run python bench/flow_spike.py <clip> [frames] [strides] [sweep]
    uv run python bench/flow_spike.py bench/media/truth50/park_joy.mp4 81 2,4 presets

Known truth: a 50/60 fps clip (Xiph park_joy, ducks_take_off, old_town_cross 720p50; see
HANDOFF for where they came from). Keep every `stride`-th frame (stride 2 = a 25 fps source
played at 0.5x, stride 4 = 0.25x), synthesise each dropped frame from its two kept
neighbours, and score it against the real one:
  - PSNR over the whole frame and over the MOVING pixels only (|a - b| > 12/255 on luma):
    ghosting lives where things move; the static background scores the same for every method.
  - SSIM on luma (Gaussian, 11 px), the structure a viewer sees as double edges.
Sweeps: `presets` (DIS preset x flow resolution), `storage` (8-bit encodings of the flow:
linear +-span or square-root companded), `consistency` (fade to the blend where forward and
backward flow disagree by more than tau + FB_REL * |F| px; FB_REL from the environment).
The warp is Super SloMo's linear approximation (both flows read AT the target pixel; that is
what a fragment shader can do: no forward splatting):
    F_t0 = -(1-t) t F_01 + t^2 F_10,   F_t1 = (1-t)^2 F_01 - t (1-t) F_10
    I_t  = (1-t) a(x + F_t0) + t b(x + F_t1)
Writes a crop strip (truth | blend | medium flow) to KINETIX_SPIKE_OUT if set.
"""

import os
import sys
import time
from pathlib import Path

import cv2
import numpy as np

PRESETS = {
    "ultrafast": cv2.DISOPTICAL_FLOW_PRESET_ULTRAFAST,
    "fast": cv2.DISOPTICAL_FLOW_PRESET_FAST,
    "medium": cv2.DISOPTICAL_FLOW_PRESET_MEDIUM,
}
MOVING = 12 / 255
RELATIVE = float(os.environ.get("FB_REL", "0.5"))
# (preset, flow resolution as a fraction of the frame, storage span or None, consistency tau)
SWEEPS = {
    "presets": [(p, f, None, 0.0) for p in PRESETS for f in (0.25, 0.5)],
    "storage": [("medium", 0.5, s, 0.0) for s in (None, 64.0, 128.0, -128.0, -256.0)],
    "consistency": [("medium", 0.5, None, tau) for tau in (0.0, 1.0, 2.0, 4.0)],
}
Score = tuple[float, float, float]


def frames_of(path: Path, count: int) -> list[np.ndarray]:
    cap = cv2.VideoCapture(str(path))
    out = []
    while len(out) < count:
        ok, bgr = cap.read()
        if not ok:
            break
        out.append(bgr.astype(np.float32) / 255)
    return out


def luma(img: np.ndarray) -> np.ndarray:
    return img @ np.array([0.114, 0.587, 0.299], np.float32)


def psnr(a: np.ndarray, b: np.ndarray, mask: np.ndarray | None = None) -> float:
    d = (a - b) ** 2
    mse = float(d[mask].mean()) if mask is not None else float(d.mean())
    return 10 * np.log10(1 / max(mse, 1e-10))


def _gauss(x: np.ndarray) -> np.ndarray:
    return cv2.GaussianBlur(x, (11, 11), 1.5)


def ssim(a: np.ndarray, b: np.ndarray) -> float:
    c1, c2 = 0.01**2, 0.03**2
    ma, mb = _gauss(a), _gauss(b)
    va, vb, cov = _gauss(a * a) - ma * ma, _gauss(b * b) - mb * mb, _gauss(a * b) - ma * mb
    s = ((2 * ma * mb + c1) * (2 * cov + c2)) / ((ma * ma + mb * mb + c1) * (va + vb + c2))
    return float(s.mean())


def score(out: np.ndarray, truth: np.ndarray, moving: np.ndarray) -> Score:
    return psnr(out, truth), psnr(out, truth, moving), ssim(luma(out), luma(truth))


def flows(
    a: np.ndarray, b: np.ndarray, preset: str, frac: float
) -> tuple[np.ndarray, np.ndarray, float]:
    """(F_ab, F_ba) at flow resolution in flow-resolution pixels, and seconds for both."""
    h, w = a.shape[:2]
    size = (round(w * frac), round(h * frac))
    ga = (cv2.resize(luma(a), size, interpolation=cv2.INTER_AREA) * 255).astype(np.uint8)
    gb = (cv2.resize(luma(b), size, interpolation=cv2.INTER_AREA) * 255).astype(np.uint8)
    dis = cv2.DISOpticalFlow.create(PRESETS[preset])
    t0 = time.perf_counter()
    fab = dis.calc(ga, gb, None)  # ty: ignore[no-matching-overload]
    fba = dis.calc(gb, ga, None)  # ty: ignore[no-matching-overload]
    return fab, fba, time.perf_counter() - t0


def quantised(f: np.ndarray, span: float) -> np.ndarray:
    """What an 8-bit gray channel holding +-|span| px gives back (bilinear decode aside).
    A negative span = square-root companding: fine steps for small motion, coarse for big."""
    if span < 0:
        v = np.sign(f) * np.sqrt(np.minimum(np.abs(f) / -span, 1))
        q = np.round((v * 0.5 + 0.5) * 254) / 254 * 2 - 1
        return np.sign(q) * q * q * -span
    q = np.clip(np.round((f / span * 0.5 + 0.5) * 255), 0, 255)
    return (q / 255 - 0.5) * 2 * span


def _remap(img: np.ndarray, f: np.ndarray) -> np.ndarray:
    h, w = f.shape[:2]
    gx, gy = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
    return cv2.remap(
        img, gx + f[..., 0], gy + f[..., 1], cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE
    )


def consistency(fab: np.ndarray, fba: np.ndarray) -> np.ndarray:
    """|F01(x) + F10(x + F01(x))| / (1 + RELATIVE |F01|): ~0 where both flows agree."""
    back = _remap(fba, fab)
    return np.linalg.norm(fab + back, axis=-1) / (1 + RELATIVE * np.linalg.norm(fab, axis=-1))


def warp(
    a: np.ndarray, b: np.ndarray, fab: np.ndarray, fba: np.ndarray, t: float, tau: float = 0
) -> np.ndarray:
    h, w = a.shape[:2]
    scale = w / fab.shape[1]
    f01 = cv2.resize(fab, (w, h), interpolation=cv2.INTER_LINEAR) * scale
    f10 = cv2.resize(fba, (w, h), interpolation=cv2.INTER_LINEAR) * scale
    ft0 = -(1 - t) * t * f01 + t * t * f10
    ft1 = (1 - t) ** 2 * f01 - t * (1 - t) * f10
    out = (1 - t) * _remap(a, ft0) + t * _remap(b, ft1)
    if tau > 0:
        err = np.maximum(consistency(fab, fba), consistency(fba, fab))
        trust = cv2.resize(np.clip(1 - err / tau, 0, 1), (w, h), interpolation=cv2.INTER_LINEAR)
        out = trust[..., None] * out + (1 - trust[..., None]) * ((1 - t) * a + t * b)
    return out


def _name(preset: str, frac: float, span: float | None, tau: float) -> str:
    stored = "" if span is None else f" {'sqrt' if span < 0 else 'lin'}{abs(span):g}"
    return f"{preset}@{frac}{stored}" + (f" fb{tau:g}" if tau else "")


def _crop(img: np.ndarray) -> np.ndarray:
    h, w = img.shape[:2]
    return img[h // 4 : h // 4 + h // 2, w // 4 : w // 4 + w // 3]


def run_stride(fr: list[np.ndarray], stride: int, sweep: str) -> list[np.ndarray]:
    scores: dict[str, list[Score]] = {}
    cost: dict[str, list[float]] = {}
    peak: list[float] = []
    strip: list[np.ndarray] = []
    for i in range(0, len(fr) - stride, stride):
        a, b = fr[i], fr[i + stride]
        moving = np.abs(luma(a) - luma(b)) > MOVING
        if moving.mean() < 0.002:
            continue
        computed: dict[tuple[str, float], tuple[np.ndarray, np.ndarray, float]] = {}
        for preset, frac, span, tau in SWEEPS[sweep]:
            if (preset, frac) not in computed:
                computed[preset, frac] = flows(a, b, preset, frac)
            fab, fba, sec = computed[preset, frac]
            peak.append(float(np.abs(fab).max()))
            if span is not None:
                fab, fba = quantised(fab, span), quantised(fba, span)
            name = _name(preset, frac, span, tau)
            cost.setdefault(name, []).append(float(sec))
            for j in range(1, stride):
                out = warp(a, b, fab, fba, j / stride, tau)
                scores.setdefault(name, []).append(score(out, fr[i + j], moving))
                if name == "medium@0.5" and not strip and j == 1:
                    blend = (1 - j / stride) * a + j / stride * b
                    strip = [_crop(fr[i + j]), _crop(blend), _crop(out)]
        for j in range(1, stride):
            t = j / stride
            for name, out in (("repeat", a if t < 0.5 else b), ("blend", (1 - t) * a + t * b)):
                scores.setdefault(name, []).append(score(out, fr[i + j], moving))
    n = len(scores["blend"])
    print(f"\nstride {stride} ({n} synthesised; max |flow| at flow res {max(peak):.1f} px)")
    print(f"{'method':22} {'PSNR':>6} {'moving':>7} {'SSIM':>6} {'ms/pair (2 flows)':>18}")
    for name, rows in scores.items():
        m = np.array(rows).mean(0)
        ms = f"{1000 * np.mean(cost[name]):.1f}" if name in cost else "-"
        print(f"{name:22} {m[0]:6.2f} {m[1]:7.2f} {m[2]:6.4f} {ms:>18}")
    return strip


def main() -> None:
    src = Path(sys.argv[1])
    count = int(sys.argv[2]) if len(sys.argv) > 2 else 81
    strides = [int(s) for s in (sys.argv[3] if len(sys.argv) > 3 else "2,4").split(",")]
    sweep = sys.argv[4] if len(sys.argv) > 4 else "presets"
    fr = frames_of(src, count)
    print(f"{src.name}: {len(fr)} frames {fr[0].shape[1]}x{fr[0].shape[0]}, sweep {sweep}")
    strips = [run_stride(fr, stride, sweep) for stride in strides]
    out_dir = os.environ.get("KINETIX_SPIKE_OUT")
    if out_dir and strips[0]:
        img = (np.clip(np.concatenate(strips[0], 1), 0, 1) * 255).astype(np.uint8)
        cv2.imwrite(str(Path(out_dir) / f"flow_{src.stem}.png"), img)


if __name__ == "__main__":
    main()
