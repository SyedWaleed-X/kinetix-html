"""K.rig (ADR-126) in the page, against answers worked out by hand: forward kinematics of a
known pose, mirroring, pose blending and keying with eases, the rubber-hose curve passing
through the elbow, and smear ghosts only when a hand or foot actually travels."""

import pytest
from playwright.sync_api import Page

from conftest import in_page

pytestmark = pytest.mark.slow

PAGE = """<!doctype html><meta charset="utf-8">
<script src="/kinetix.js"></script>
<script>
  const K = Kinetix;
  const k = K.edit({ size: [320, 240], fps: 30, frames: 2 });
  k.scene('a', 0, 2, (s) => { s.clear(0, 0, 0); });
</script>"""


@pytest.fixture(scope="module")
def got(tmp_path_factory: pytest.TempPathFactory) -> dict:
    folder = tmp_path_factory.mktemp("rig")
    (folder / "edit.html").write_text(PAGE, encoding="utf-8")

    def ask(page: Page) -> dict:
        return page.evaluate(
            """() => {
              const K = Kinetix, r = K.rig({ scale: 1, width: 10 });
              const straight = { spine: 0, neck: 0, armF: [90, 0], armB: [0, 0],
                                 legF: [0, 0], legB: [0, 0] };
              const j = r.solve(straight, { x: 100, y: 200 });
              const m = r.solve(straight, { x: 100, y: 200, facing: -1 });
              const lean = r.solve({ ...straight, spine: 90, armF: [0, 0] }, { x: 100, y: 200 });
              const half = K.rig.blend({ ...straight, armF: [0, 0] }, straight, 0.5);
              const keyed = K.rig.key(5,
                [[0, { ...straight, armF: [0, 0] }], [10, straight, 'linear']]);
              const held = K.rig.key(99, [[0, 'stand'], [10, 'guard']]);
              const counted = (prev) => {
                const c = document.createElement('canvas').getContext('2d');
                let strokes = 0; const real = c.stroke.bind(c);
                c.stroke = () => { strokes++; real(); };
                r.draw(c, 'punch', { x: 100, y: 200, prev });
                return strokes;
              };
              let bad = '';
              try { K.rig.key(0, [[0, 'moonwalk']]); } catch (e) { bad = e.message; }
              const bent = (f) => {
                try { return K.key(5, [[0, 0], [10, 1, f]]); } catch (e) { return e.message; }
              };
              // Every library pose on a floor at 500: its lowest drawn point, and its guard's fist.
              const library = Object.entries(K.rig.poses);
              const low = Object.fromEntries(library.map(([name, pose]) => {
                const q = r.solve(name, { x: 0, floor: 500 });
                const limbs = ['armF', 'armB', 'legF', 'legB'].flatMap((n) => q[n]);
                const ends = [q.hips, q.chest, ...limbs].map((p) => p[1] + 5);
                return [name, [Math.max(q.head[1] + 15, ...ends), pose.up ?? 0]];
              }));
              const flat = r.solve({ ...straight, rot: 90 }, { x: 100, y: 200 });
              const ahead = r.solve({ ...straight, x: 30, up: 10 }, { x: 100, y: 200, facing: -1 });
              return { low, fists: r.solve('guard', { floor: 500 }), flat, ahead,
                       mine: bent((u) => u * u), named: bent('inOutQuad'), unknown: bent('bounce'),
                       j, m, lean, half: half.armF, keyed: keyed.armF, held: held.armF,
                       still: counted('punch'), fast: counted('windup'), bad,
                       guard: K.rig.poses.guard.armF };
            }"""
        )

    return in_page(folder, ask)


def test_forward_kinematics_of_a_known_pose(got: dict) -> None:
    j = got["j"]
    assert j["hips"] == [100, 200]
    assert j["chest"] == pytest.approx([100, 152])  # spine 48 px straight up
    assert j["head"] == pytest.approx([100, 125])  # neck 12 + head radius 15
    # the front arm at 90 deg from "down": straight ahead (+x), upper 30 + fore 28
    assert j["armF"][1] == pytest.approx([130, 152]) and j["armF"][2] == pytest.approx([158, 152])
    assert j["legF"][2] == pytest.approx([100, 276])  # thigh 38 + shin 38 straight down


def test_a_positive_spine_leans_forward_and_the_arms_turn_with_it(got: dict) -> None:
    lean = got["lean"]
    assert lean["chest"] == pytest.approx([148, 200])  # 90 deg forward: the chest is ahead
    # arm "down" turns with the torso: at spine 90 it hangs straight back (-x) from the chest
    assert lean["armF"][2] == pytest.approx([148 - 58, 200])


def test_facing_mirrors_about_the_hips(got: dict) -> None:
    assert got["m"]["armF"][2] == pytest.approx([42, 152])


def test_blend_and_key_interpolate_each_joint(got: dict) -> None:
    assert got["half"] == pytest.approx([45, 0])
    assert got["keyed"] == pytest.approx([45, 0])  # linear, halfway
    assert got["held"] == got["guard"]  # after the last key: held
    assert "moonwalk" in got["bad"] and "guard" in got["bad"]


def test_smear_ghosts_only_when_a_limb_travels(got: dict) -> None:
    # one figure: back leg, back arm, spine, front leg, front arm = 5 strokes
    assert got["still"] == 5
    assert got["fast"] == 5 * 5  # 4 ghosts + the figure


def test_every_pose_stands_on_the_floor_or_flies_exactly_its_height(got: dict) -> None:
    assert len(got["low"]) >= 25
    for name, (lowest, up) in got["low"].items():
        assert lowest == pytest.approx(500 - up), name


def test_a_guard_holds_its_fists_up_in_front(got: dict) -> None:
    """The first library bent every elbow backwards: a guard's forearm pointed down."""
    fists = got["fists"]
    for arm in ("armF", "armB"):
        shoulder, elbow, hand = fists[arm]
        assert hand[0] > elbow[0] > shoulder[0] - 1, arm  # in front
        assert hand[1] < elbow[1], arm  # raised


def test_the_whole_body_turns_travels_and_flies(got: dict) -> None:
    assert got["flat"]["chest"] == pytest.approx([148, 200])  # rot 90: head first, forward
    assert got["flat"]["legF"][2] == pytest.approx([100 - 76, 200])
    assert got["ahead"]["hips"] == pytest.approx([70, 190])  # facing left, 30 forward is -x


def test_an_ease_is_a_name_a_function_or_a_loud_error(got: dict) -> None:
    assert got["mine"] == pytest.approx(0.25) and got["named"] == pytest.approx(0.5)
    assert "bounce" in got["unknown"] and "outExpo" in got["unknown"]
