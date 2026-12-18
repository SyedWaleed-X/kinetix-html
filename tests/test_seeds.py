"""`K.random`: any seed made of numbers and words gives its own steady, even scatter."""

from pathlib import Path

import numpy as np
import pytest
from playwright.sync_api import Page

from conftest import in_page

pytestmark = pytest.mark.slow

PAGE = """<!doctype html><meta charset="utf-8"><script src="/kinetix.js"></script>
<script>
  const k = Kinetix.edit({ size: [64, 64], fps: 30, frames: 1 });
  k.scene('a', 0, 1, (s) => s.clear(0, 0, 0));
</script>"""


def test_words_are_seeds_and_neighbours_do_not_rhyme(tmp_path: Path) -> None:
    (tmp_path / "edit.html").write_text(PAGE, encoding="utf-8")

    def ask(page: Page) -> dict:
        return page.evaluate(
            """() => {
              const run = (...seed) =>
                Array.from({ length: 4000 }, (_, i) => Kinetix.random(...seed, i));
              let bad = '';
              try { Kinetix.random(undefined, 1); } catch (e) { bad = e.message; }
              const u = run('leaf', 'u'), v = run('leaf', 'v'), again = run('leaf', 'u');
              return { u, v, again, one: run(1), bad };
            }"""
        )

    got = in_page(tmp_path, ask)
    u, v, one = (np.array(got[k]) for k in ("u", "v", "one"))
    assert got["again"] == got["u"]
    # two words used to be the same seed: u == v drew a scatter as a ribbon
    assert abs(np.corrcoef(u, v)[0, 1]) < 0.06
    for run in (u, v, one):
        assert abs(np.corrcoef(run[:-1], run[1:])[0, 1]) < 0.06  # a number and the next one's
        assert np.histogram(run, 10, (0, 1))[0].min() > 320  # 400 a tenth, evenly
    assert "undefined is not a seed" in got["bad"]
