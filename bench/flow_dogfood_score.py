"""Score an exported 3-scene slow-motion edit (flow | blend | truth, equal lengths) against
its truth scene, per frame kind (whole source frames vs synthesised in-betweens).

    uv run python bench/flow_dogfood_score.py bench/media/slowmo/out.mp4 160

Writes a crop strip (truth | blend | flow) of one in-between to KINETIX_SPIKE_OUT if set.
"""

import os
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from flow_spike import frames_of, luma, psnr, ssim


def _crop(img: np.ndarray) -> np.ndarray:
    h, w = img.shape[:2]
    return img[h // 4 : 3 * h // 4, w // 6 : w // 2]


def main() -> None:
    src, n = Path(sys.argv[1]), int(sys.argv[2])
    fr = frames_of(src, 3 * n)
    flow, blend, truth = fr[:n], fr[n : 2 * n], fr[2 * n : 3 * n]
    for kind, picks in (("in-between", range(1, n - 2, 2)), ("whole", range(0, n - 2, 2))):
        for name, got in (("flow", flow), ("blend", blend)):
            s = np.array(
                [(psnr(got[i], truth[i]), ssim(luma(got[i]), luma(truth[i]))) for i in picks]
            ).mean(0)
            print(f"{kind:10} {name:5}  PSNR {s[0]:6.2f}  SSIM {s[1]:.4f}  (n={len(picks)})")
    out = os.environ.get("KINETIX_SPIKE_OUT")
    if out:
        strip = np.concatenate([_crop(truth[41]), _crop(blend[41]), _crop(flow[41])], 1)
        cv2.imwrite(
            str(Path(out) / "flow_dogfood.png"), (np.clip(strip, 0, 1) * 255).astype(np.uint8)
        )


if __name__ == "__main__":
    main()
