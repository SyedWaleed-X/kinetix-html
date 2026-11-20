"""Near repeats in a draft (taste, C3 dogfood): shots of the same clip whose source ranges
lie within NEAR_S of each other, cut within WITHIN_S of edit time. A viewer reads those as
the same image twice. Counts them in a timeline.json.

    uv run python bench/repeat_count.py bench/media/a9/c3-hits/timeline.json
"""

import json
import sys
from pathlib import Path

NEAR_S = 1.0
WITHIN_S = 8.0


def main() -> None:
    doc = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    cuts = sorted(doc["cuts"], key=lambda c: c["at"])
    ends = [c["at"] for c in cuts[1:]] + [doc["frames"] / 60]
    shots = []
    for cut, end in zip(cuts, ends, strict=True):
        # Source seconds shown ~ edit length x mean speed (stops are [frame, speed, ease]).
        speed = sum(s[1] for s in cut["speed"]) / len(cut["speed"])
        shots.append((cut["at"], cut["clip"], cut["src"], cut["src"] + (end - cut["at"]) * speed))
    near = [
        (a[0], b[0], a[1])
        for i, a in enumerate(shots)
        for b in shots[i + 1 :]
        if b[0] - a[0] <= WITHIN_S
        and a[1] == b[1]
        and b[2] < a[3] + NEAR_S
        and a[2] < b[3] + NEAR_S
    ]
    print(
        f"{len(near)} near repeats in {len(cuts)} cuts:",
        [(round(x, 2), round(y, 2), c) for x, y, c in near],
    )


if __name__ == "__main__":
    main()
