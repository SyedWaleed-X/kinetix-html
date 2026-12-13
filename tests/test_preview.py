"""Preview == export: what you scrub to is exactly what the MP4 holds, in any order.

The live player draws through the same host.seekFrame the exporter does, so the risk is not
a second render path: it is ORDER. A player jumps (scrubs, drops frames while playing); an
export walks forward. State that leaks between frames would make the two disagree. Measured:
video, speed ramps (blended frames), GSAP and DOM are order-free; an rAF loop is not (it
cannot run backwards), so the player replays it and the host API refuses to fake it.
"""

from pathlib import Path
from shutil import which

import numpy as np
import pytest
from playwright.sync_api import Page

from conftest import in_page
from kinetix import api, cache, eyes
from kinetix.proc import run

pytestmark = pytest.mark.slow

FRAMES = 60
RAF = "requestAnimationFrame(count);"
PAGE = """<!doctype html><meta charset="utf-8">
<style>#stage { width: 640px; height: 360px; position: relative; }
  #box { position: absolute; left: 0; top: 140px; width: 60px; height: 60px; background: #fff; }
  #n { position: absolute; right: 20px; top: 20px; font: 900 48px/1 "Archivo"; color: #fff; }
</style>
<div id="stage"><div id="box"></div><div id="n">0</div></div>
<script src="/kinetix.js"></script><script src="/lib/gsap.min.js"></script>
<script>
  const K = Kinetix;
  const k = K.edit({ size: [640, 360], fps: 30, frames: 60 });
  const clip = k.video('clip.mp4');
  const t = k.ramp([[0, 0.4], [30, 1.6, 'inCubic'], [59, 0.7]]);  // fractional: blended frames
  gsap.to('#box', { x: 560, duration: 2, ease: 'power2.inOut' });
  let ticks = 0;  // an rAF loop carrying state from frame to frame
  const count = () => {
    ticks++; document.getElementById('n').textContent = ticks; requestAnimationFrame(count);
  };
  RAF_START
  const stage = k.html('#stage');
  k.scene('a', 0, 60, (s) => { s.draw(clip, { time: t(s.frame) }); s.draw(stage); });
</script>"""
SCRUB = [45, 3, 59, 20, 21, 7, 33, 33, 12, 58]


def write(folder: Path, clip: Path, *, raf: bool) -> Path:
    folder.mkdir()
    (folder / "clip.mp4").write_bytes(clip.read_bytes())
    page = PAGE.replace("RAF_START", RAF if raf else "")
    (folder / "edit.html").write_text(page, encoding="utf-8")
    return folder


@pytest.fixture(scope="module")
def clip(tmp_path_factory: pytest.TempPathFactory) -> Path:
    ffmpeg = which("ffmpeg")
    if ffmpeg is None:
        pytest.skip("needs ffmpeg")
    out = tmp_path_factory.mktemp("preview") / "clip.mp4"
    made = run(
        [ffmpeg, "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i",
         "testsrc2=size=640x360:rate=30:duration=3", "-c:v", "libx264", "-pix_fmt", "yuv420p",
         "-y", str(out)],
        timeout=60.0,
    )  # fmt: skip
    assert made.ok, made.stderr
    return out


HASH_AT = """async (order) => {
  const out = [];
  for (const f of order) {
    await window.__kinetix.seekFrame(f); out.push(await window.__kinetix.frameHash());
  }
  return out;
}"""


def hashes(edit: Path, order: list[int]) -> dict[int, str]:
    # Seek and hash in ONE evaluate: between two calls the browser may composite, and a
    # WebGL drawing buffer is cleared after compositing (the first version hashed blanks).
    digests: list[str] = in_page(edit, lambda page: page.evaluate(HASH_AT, order))
    found: dict[int, str] = {}
    for frame, digest in zip(order, digests, strict=True):
        assert found.setdefault(frame, digest) == digest, f"frame {frame} changed on revisit"
    return found


def test_scrubbing_shows_the_frames_an_export_renders(clip: Path, tmp_path: Path) -> None:
    pure = write(tmp_path / "pure", clip, raf=False)
    scrubbed = hashes(pure, SCRUB)
    walked = hashes(pure, list(range(FRAMES)))
    assert {f: walked[f] for f in SCRUB} == scrubbed


def test_rewinding_raf_state_is_refused_not_faked(clip: Path, tmp_path: Path) -> None:
    from playwright.sync_api import Error as PageError

    stateful = write(tmp_path / "raf", clip, raf=True)
    with pytest.raises(PageError, match=r"frame 3 is behind frame 45.*requestAnimationFrame"):
        hashes(stateful, [45, 3])


SCRUB_TO = """f => { const bar = document.querySelector('#k-scrub');
  bar.value = f; bar.dispatchEvent(new Event('input')); }"""
# Null-safe: while the player reloads there is no readout yet, and a predicate that throws
# fails the wait instead of waiting (seen under a loaded GPU, 2026-12-13).
SHOWING = """f => { const r = document.querySelector('#k-readout');
  return Boolean(r) && r.textContent.startsWith(String(f).padStart(5, '0')); }"""


def test_the_player_replays_raf_state_when_scrubbing_back(clip: Path, tmp_path: Path) -> None:
    # Through the player UI, as a person scrubs: forward to 45, back to 3. The player
    # reloads and replays, so frame 3 is the frame an export renders.
    stateful = write(tmp_path / "raf", clip, raf=True)
    walked = hashes(stateful, list(range(FRAMES)))

    # polling in ms: Playwright polls with requestAnimationFrame by default, and the runtime
    # owns rAF (virtual time), so a default wait never polls.
    def scrub_back(page: Page) -> str:
        page.evaluate(SCRUB_TO, 45)
        page.wait_for_function(SHOWING, arg=45, polling=50)
        page.evaluate(SCRUB_TO, 3)  # reloads the page
        page.wait_for_function(SHOWING, arg=3, polling=50, timeout=30_000)
        return page.evaluate(HASH_AT, [3])[0]

    shown = in_page(stateful, scrub_back)
    assert shown == walked[3]


def test_the_mp4_holds_each_frame_at_its_own_index(clip: Path, tmp_path: Path) -> None:
    edit = write(tmp_path / "mp4", clip, raf=True)
    made = api.export(str(edit), bitrate_mbps=8.0)
    encoded = [g.astype(np.float64) for g in eyes.gray_frames(Path(made.path))]
    assert len(encoded) == FRAMES
    shots = cache.folder("frames")
    picks = (1, 17, 30, 44, 58)  # forward, as an export renders

    def save(page: Page) -> None:
        for frame in picks:
            page.evaluate(
                "job => window.__kinetix.savePng(job.f, job.name)",
                {"f": frame, "name": f"frames/preview-{tmp_path.name}-{frame}.png"},
            )

    in_page(edit, save)
    for frame in picks:
        png = shots / f"preview-{tmp_path.name}-{frame}.png"
        shown = next(iter(eyes.gray_frames(png))).astype(np.float64)
        diffs = {k: np.abs(shown - encoded[k]).mean() for k in (frame - 1, frame, frame + 1)}
        # The same index is closest, and close in absolute terms (encoding noise only).
        assert min(diffs, key=diffs.__getitem__) == frame and diffs[frame] < 3, (frame, diffs)


def test_colours_survive_the_round_trip(clip: Path, tmp_path: Path) -> None:
    # Untagged SD video is BT.601 by every player's convention; Chrome decoded it as
    # BT.709 (pure green 254 rendered 216). And exports carried no colour tags at all.
    import json

    import cv2

    ffmpeg = which("ffmpeg")
    assert ffmpeg is not None
    edit = write(tmp_path / "colour", clip, raf=False)
    reference = tmp_path / "source.png"
    made = run(
        [ffmpeg, "-hide_banner", "-loglevel", "error", "-i", str(clip),
         "-vf", r"select=eq(n\,7),format=rgb24", "-frames:v", "1", "-y", str(reference)],
        timeout=60.0,
    )  # fmt: skip
    assert made.ok, made.stderr
    # Edit frame 7 at 0.4x from frame 0 is source frame ~2.8; the bars do not move, so any
    # frame works. Sample plain bars near the bottom: the gradient band moves, the box and
    # the checkers sit higher.
    shot = cv2.imread(api.render_frames(str(edit), "7").path)
    source = cv2.imread(str(reference))
    assert shot is not None and source is not None
    for x in (50, 160, 270, 600):
        assert np.abs(shot[340, x].astype(int) - source[340, x].astype(int)).max() <= 4, x
    exported = api.export(str(edit), bitrate_mbps=4.0)
    probe = run(
        ["ffprobe", "-v", "error", "-select_streams", "v", "-show_entries",
         "stream=color_space,color_primaries,color_transfer,color_range", "-of", "json",
         exported.path],
        timeout=30.0,
    )  # fmt: skip
    tags = json.loads(probe.stdout)["streams"][0]
    # The range is whatever the encoder wrote (Chrome 158's hardware encoder: full; earlier
    # builds and its software encoder: limited). A wrong range tag crushes or lifts every
    # level, so the decoded export must match the source as the render does.
    assert tags.pop("color_range") in ("tv", "pc")
    assert tags == {"color_space": "bt709", "color_transfer": "bt709", "color_primaries": "bt709"}
    decoded = tmp_path / "export.png"
    made = run(
        [ffmpeg, "-hide_banner", "-loglevel", "error", "-i", exported.path,
         "-vf", r"select=eq(n\,7),format=rgb24", "-frames:v", "1", "-y", str(decoded)],
        timeout=60.0,
    )  # fmt: skip
    assert made.ok, made.stderr
    back = cv2.imread(str(decoded))
    assert back is not None
    for x in (50, 160, 270, 600):
        assert np.abs(back[340, x].astype(int) - source[340, x].astype(int)).max() <= 6, x
