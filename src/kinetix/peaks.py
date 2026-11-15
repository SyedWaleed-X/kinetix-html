"""Pick the strongest events on a timeline while keeping them apart."""

from __future__ import annotations

import bisect
import heapq
from collections.abc import Callable, Iterable


def spaced_top(
    candidates: Iterable[int], score: Callable[[int], float], *, spacing: int, limit: int
) -> list[int]:
    """The ``limit`` highest-scoring frames with no two closer than ``spacing``. Sorted.

    Greedy by descending score (non-maximum suppression): a strong event claims its
    neighbourhood, so one visual hit or one drop is reported once, not as a cluster.
    The accepted list stays sorted, making each proximity test a bisect instead of a scan.
    """
    ranked = heapq.nlargest(limit * 8, candidates, key=score)  # 8x: headroom for rejections
    chosen: list[int] = []
    for frame in ranked:
        at = bisect.bisect_left(chosen, frame)
        near_left = at > 0 and frame - chosen[at - 1] < spacing
        near_right = at < len(chosen) and chosen[at] - frame < spacing
        if near_left or near_right:
            continue
        chosen.insert(at, frame)
        if len(chosen) == limit:
            break
    return chosen
