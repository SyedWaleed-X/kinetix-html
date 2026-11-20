"""Style (D1, "steal this look"): what a reference clip's look measures as, and the draft
defaults that reproduce it on other footage.

Four things survive a reference's compression and can be measured from small frames:
pacing (its median shot length), palette (the hue of its shadows and highlights),
contrast (the spread of its luma, p90 - p10) and saturation (mean |rgb - luma|). Grain does
not: a draft exported with grain 0.12 (~0.035 of noise added before encoding) read 0.0013
-> 0.0023 at full resolution after Chrome's H.264 at 12 Mbps (bench/style_spike.py), so a
reference's grain is unknowable and is left at the draft's default.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

Rgb = tuple[float, float, float]

LUMA = np.array([0.2126, 0.7152, 0.0722])  # BT.709, RGB order
CONTRAST_RANGE = (-0.5, 0.8)  # kx_contrast mixes an S-curve in; negative flattens
SATURATION_RANGE = (0.0, 1.6)
PACE_RANGE = (0.5, 4.0)
MIN_REFERENCE_SHOTS = 3  # fewer cuts than this say nothing about pacing
# How much the footage's luma spread must move across CONTRAST_RANGE for a spread to name an
# amount. Tones bunched at mid-grey or at the extremes barely respond (a mandelbrot clip
# moved +0.002 for amount 0.4, test bars not at all): there a spread's encode noise would
# read as a wild amount (-0.5, 0.07 for a true 0.4), so the default contrast is kept.
MIN_RESPONSE = 0.06


@dataclass(frozen=True, slots=True)
class Stats:
    spread: float  # luma p90 - p10, 0..1
    chroma: float  # mean |rgb - luma|, 0..1
    shadow: Rgb  # palette: chroma of the darkest quarter (rgb / luma - 1)
    highlight: Rgb  # and of the brightest quarter


def palette_of(rgb: np.ndarray) -> tuple[Rgb, Rgb]:
    """Chroma (rgb / luma - 1) of the darkest and brightest quarter of ``rgb`` (N x 3,
    0..1). Near-black and clipped pixels carry no hue and are left out."""
    luma = rgb @ LUMA
    usable = (luma > 0.03) & (luma < 0.97)
    rgb, luma = rgb[usable], luma[usable]
    if luma.size == 0:
        return (0.0, 0.0, 0.0), (0.0, 0.0, 0.0)
    low, high = np.quantile(luma, [0.25, 0.75])

    def chroma(mask: np.ndarray) -> Rgb:
        r, g, b = (float(v) for v in rgb[mask].mean(0) / luma[mask].mean() - 1)
        return r, g, b

    return chroma(luma <= low), chroma(luma >= high)


def _spread(rgb: np.ndarray) -> float:
    luma = rgb @ LUMA
    return float(np.percentile(luma, 90) - np.percentile(luma, 10))


def stats(rgb: np.ndarray) -> Stats:
    """The look of pixels ``rgb`` (N x 3, 0..1, RGB)."""
    shadow, highlight = palette_of(rgb)
    chroma = float(np.abs(rgb - (rgb @ LUMA)[:, None]).mean())
    return Stats(round(_spread(rgb), 4), round(chroma, 4), shadow, highlight)


def _contrast(rgb: np.ndarray, amount: float) -> np.ndarray:
    """kx_contrast exactly: mix(c, smoothstep-shaped s, amount), per channel."""
    s = rgb * rgb * (3 - 2 * rgb)
    return np.clip(rgb + (s - rgb) * amount, 0, 1)


def contrast_for(rgb: np.ndarray, spread: float) -> float | None:
    """The kx_contrast amount that gives footage ``rgb`` the luma spread ``spread``
    (bisection: the spread grows with the amount), clamped to CONTRAST_RANGE; None when the
    footage's spread barely responds to contrast at all (MIN_RESPONSE)."""
    low, high = CONTRAST_RANGE
    if _spread(_contrast(rgb, high)) - _spread(_contrast(rgb, low)) < MIN_RESPONSE:
        return None
    if _spread(_contrast(rgb, low)) >= spread:
        return low
    if _spread(_contrast(rgb, high)) <= spread:
        return high
    for _ in range(24):
        middle = (low + high) / 2
        low, high = (middle, high) if _spread(_contrast(rgb, middle)) < spread else (low, middle)
    return round((low + high) / 2, 3)


def saturation_for(footage_chroma: float, reference_chroma: float) -> float:
    """The saturation that brings the footage's chroma to the reference's."""
    if footage_chroma <= 1e-4:
        return 1.0  # gray footage: no saturation reaches the reference
    low, high = SATURATION_RANGE
    return round(min(max(reference_chroma / footage_chroma, low), high), 2)


def pace_for(reference_shot_s: float, draft_shot_s: float) -> float:
    """How much longer (> 1) or shorter the draft's shots should be, in quarter steps."""
    ratio = reference_shot_s / max(draft_shot_s, 1e-6)
    low, high = PACE_RANGE
    return round(min(max(ratio, low), high) * 4) / 4
