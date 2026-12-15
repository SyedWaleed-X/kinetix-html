"""The taste linter flags what an editor would, with times and fixes, and spares good edits."""

import numpy as np

from kinetix import ears, taste

FPS = 60.0
BEATS = list(range(30, 30 + 30 * 20, 30))  # 120 BPM at 60 fps: a beat every 30 frames


def rules(found: list[taste.Finding]) -> list[str]:
    return [f.rule for f in found]


def test_cuts_on_beats_half_beats_and_drops_are_clean() -> None:
    cuts = [60, 105, 150, 197, 300, 330, 420]  # beat, half, beat, drop (off-grid), ...
    found = taste.rhythm(cuts, BEATS, [197], [0.1] * 600, FPS)
    assert found == [], found
    assert taste.score(found) == 100


def test_off_beat_cut_names_the_nearest_grid_frame() -> None:
    found = taste.rhythm([60, 125, 210, 300], BEATS, [], [0.1] * 600, FPS)
    assert rules(found) == ["off_beat_cut"]
    assert found[0].time_s == round(125 / FPS, 3) and "frame 120" in found[0].fix


def test_a_drop_without_a_cut_is_flagged() -> None:
    found = taste.rhythm([60, 120, 300], BEATS, [210], [0.1] * 600, FPS)
    assert rules(found) == ["drop_mid_shot"] and "frame 210" in found[0].fix


def test_a_visual_hit_on_the_drop_counts_without_a_cut() -> None:
    motion = [0.004] * 600
    motion[209:212] = [0.05, 0.03, 0.02]  # a punch-in on the drop at 210
    assert taste.rhythm([60, 120, 300], BEATS, [210], motion, FPS) == []
    motion[209:212] = [0.006, 0.005, 0.005]  # 1.5x the surroundings: nothing happened
    assert rules(taste.rhythm([60, 120, 300], BEATS, [210], motion, FPS)) == ["drop_mid_shot"]


def test_four_equal_shots_are_a_metronome_three_are_not() -> None:
    four = taste.rhythm([30, 60, 90, 120, 180, 270], BEATS, [], [0.1] * 600, FPS)
    assert rules(four) == ["equal_run"] and four[0].time_s == 0.0
    three = taste.rhythm([30, 60, 90, 150, 270], BEATS, [], [0.1] * 600, FPS)
    assert three == []


def test_frozen_picture_over_one_and_a_half_seconds() -> None:
    motion = [0.1] * 600
    motion[200:300] = [0.0] * 100  # 1.67 s still
    motion[400:460] = [0.0] * 60  # 1.0 s: a hold, fine
    found = taste.rhythm([], [], [], motion, FPS)
    assert rules(found) == ["frozen"] and found[0].time_s == round(200 / FPS, 3)


def test_code_rules_read_the_habits_skill_md_bans() -> None:
    source = """
    <style>
      h1 { font: 900 120px/1 "Archivo", sans-serif; }
      .cap { font-family: Arial, sans-serif; }
      @font-face { font-family: "Helvetica"; src: url(own.ttf); }
      .own { font-family: "Helvetica"; }
    </style>
    <script>
      gsap.from('.a', { opacity: 0, duration: 0.4, ease: 'power2.out' });
      gsap.from('.b', { y: 40, opacity: 0, ease: 'power2.out' });
      gsap.to('.c', { x: 10, ease: 'power2.out' });
      gsap.to('.d', { x: 10, ease: 'power2.out' });
      gsap.to('.e', { x: 10, ease: 'power2.out' });
    </script>"""
    found = taste.code(source, frozenset({"Archivo"}))
    assert sorted(rules(found)) == ["one_ease", "opacity_only", "system_font"]
    font = next(f for f in found if f.rule == "system_font")
    assert "Arial" in font.message and "Helvetica" not in font.message, "own file is a choice"
    fade = next(f for f in found if f.rule == "opacity_only")
    assert "line 9" in fade.message


def test_score_caps_each_rule() -> None:
    many = [taste.Finding("off_beat_cut", 1.0, "", "")] * 50
    assert taste.score(many) == 100 - taste.WEIGHTS["off_beat_cut"][1]


def test_pulse_tells_music_from_speech() -> None:
    on_grid = [b + d for b in BEATS for d in (0, 15)]  # every beat and half-beat
    assert taste.pulse(on_grid, BEATS, FPS) == 1.0
    scattered = [37 + i * 11 for i in range(50)]  # onsets ignoring the grid, like speech
    assert taste.pulse(scattered, BEATS, FPS) < taste.PULSE_MIN
    assert taste.pulse(on_grid, BEATS[:2], FPS) == 0.0, "two beats are not a grid"


def _flashing(per_second: float, seconds: float = 3.0, low: float = 0.02, high: float = 0.9):
    period = FPS / per_second  # frames per flash (one dark->bright->dark cycle)
    return [high if (i % period) < period / 2 else low for i in range(int(seconds * FPS))]


def _rows(light: list[float], region: int = 0) -> list[list[float]]:
    rows = []
    for value in light:
        row = [0.3] * 5
        row[region] = value
        if region:  # a quarter flashing moves the whole frame by a quarter of its swing
            row[0] = 0.3 * 0.75 + value * 0.25
        rows.append(row)
    return rows


def test_strobe_follows_wcag_three_flashes_a_second() -> None:
    assert rules(taste.strobe(_rows(_flashing(4)), FPS)) == ["strobe"]
    assert taste.strobe(_rows(_flashing(2)), FPS) == [], "2 flashes a second is allowed"
    bright = _flashing(5, low=0.85, high=0.98)
    assert taste.strobe(_rows(bright), FPS) == [], "both states above 0.8: not a flash"
    flicker = _flashing(6, low=0.40, high=0.46)
    assert taste.strobe(_rows(flicker), FPS) == [], "a 6 % swing is under the 10 % line"
    fade = [i / 180 for i in range(180)]
    assert taste.strobe(_rows(fade), FPS) == [], "a slow fade is one transition"


def test_strobe_in_one_quarter_is_caught_and_named() -> None:
    found = taste.strobe(_rows(_flashing(5), region=4), FPS)
    assert [f.rule for f in found] == ["strobe"] and "bottom-right" in found[0].message


def _sample(frame: int, ratio: float) -> dict[str, float]:
    return {"frame": frame, "coverage": 0.01, "text": 1.0, "plate": 0.7, "ratio": ratio}


def test_low_contrast_type_is_flagged_only_when_it_lasts() -> None:
    held = [_sample(f, 1.4) for f in range(0, 60, 15)] + [
        _sample(f, 8.0) for f in range(60, 120, 15)
    ]
    found = taste.contrast(held, FPS)
    assert rules(found) == ["low_contrast"] and "1.4:1" in found[0].message
    assert "darken the plate" in found[0].fix, "light type on a light plate"
    fading = [_sample(0, 1.5), *(_sample(f, 9.0) for f in range(15, 120, 15))]
    assert taste.contrast(fading, FPS) == [], "a quarter second during a fade-in"


def test_type_over_a_face_counts_only_when_it_stays() -> None:
    def at(frame: int, cover: float) -> dict[str, float]:
        return {"frame": frame, "coverage": 0.02, "ratio": 9.0, "face_cover": cover}

    held = [at(0, 0.4), at(30, 0.5), at(60, 0.0), at(90, 0.0)]
    found = taste.type_over_face(held, FPS)
    assert rules(found) == ["type_over_face"] and "50%" in found[0].message
    passing = [at(0, 0.0), at(30, 0.6), at(60, 0.0)]  # one 2 Hz sample: a word sliding past
    assert taste.type_over_face(passing, FPS) == []


def test_face_cover_counts_the_type_cells_on_the_face() -> None:
    from kinetix import api
    from kinetix.faces import Face

    face = Face(x=0.25, y=0.5, w=0.125, h=0.25, score=0.9)  # grid cells x 8..11, y 9..13
    left_half = {y * 32 + x for y in range(9, 14) for x in range(8, 10)}
    assert abs(api._face_cover(face, left_half) - 0.5) < 1e-9
    assert api._face_cover(face, {0, 1, 2}) == 0.0


def test_drops_have_hysteresis_so_a_re_encode_cannot_flip_the_verdict() -> None:
    from fractions import Fraction

    import numpy as np

    from kinetix import ears

    # Energy on the 20 Hz drop grid: a clear drop (rise 0.3) at 4 s and a borderline one
    # (rise 0.205, just past DROP_MIN_RISE) at 8 s.
    energy = np.full(240, 0.1)
    energy[80:] += 0.3
    energy[160:] += 0.205
    found = dict(ears.find_drops(energy, Fraction(20)))
    assert sorted(found) == [80, 160] and found[80] > ears.DROP_MIN_RISE + ears.DROP_MARGIN
    assert found[160] < ears.DROP_MIN_RISE + ears.DROP_MARGIN, "borderline: not firm"
    # The firm drop must be hit; a cut on the soft one (at 262: 7 frames from the half-beat
    # at 255, off the grid) counts as on it, and leaving the soft one alone is no dead drop.
    firm, soft = [120], [120, 262]
    missed = taste.rhythm([60, 150, 300], BEATS, firm, [0.1] * 600, FPS, soft)
    assert rules(missed) == ["drop_mid_shot"]
    on_soft = [60, 120, 262, 300]
    assert taste.rhythm(on_soft, BEATS, firm, [0.1] * 600, FPS, soft) == []
    assert rules(taste.rhythm(on_soft, BEATS, firm, [0.1] * 600, FPS)) == ["off_beat_cut"]


def test_a_music_edit_needs_space_and_a_signature_and_comments_do_not_count() -> None:
    flat = "const c = k.video('a.mp4'); k.scene('a', 0, 9, (s) => { s.draw(c, { x: 1 }); });"
    faked = flat + "\n// s.camera(k.move('dolly', 1)); w.dust('a.mp4')\n/* k.world(THREE) */"
    assert [f.rule for f in taste.dimension(flat)] == ["flat_edit", "no_signature"]
    assert [f.rule for f in taste.dimension(faked)] == ["flat_edit", "no_signature"]
    moving = flat.replace("{ x: 1 }", "{ z: 0, x: 1 }")
    assert [f.rule for f in taste.dimension(moving)] == ["no_signature"]
    signed = moving + "\nconst g = w.footage('a.mp4', { depth: 'd.mp4' });"
    assert taste.dimension(signed) == []
    blade = "s.camera(k.move('push', p)); k.transition(s, 'depth', q, a, b, { depth: d });"
    assert taste.dimension(blade) == []


def test_a_drop_is_the_downbeat_where_the_sub_enters() -> None:
    # Known answer: kicks every 0.5 s from 0 s; a 50 Hz sub starts at 4.0 s; downbeats each 2 s.
    rate = ears.SAMPLE_RATE
    t = np.arange(int(8.0 * rate)) / rate
    kick = np.zeros_like(t)
    for start in np.arange(0.0, 8.0, 0.5):
        i = int(start * rate)
        kick[i : i + 2000] += np.sin(2 * np.pi * 900 * t[:2000]) * np.exp(-t[:2000] * 60)
    sub = np.where(t >= 4.0, 0.8 * np.sin(2 * np.pi * 50 * t), 0.0)
    samples = (0.3 * kick + sub).astype(np.float32)
    firm, soft = ears.sub_drops(samples, np.array([0.0, 2.0, 4.0, 6.0]))
    assert firm == [4.0] and 4.0 in soft
    # The same song without the sub entering has no drop at all.
    none, _ = ears.sub_drops((0.3 * kick).astype(np.float32), np.array([0.0, 2.0, 4.0, 6.0]))
    assert none == []
    # A song that opens on the sub has nothing to rise from at 0 s: no drop there.
    loud = (0.3 * kick + 0.8 * np.sin(2 * np.pi * 50 * t)).astype(np.float32)
    opening, _ = ears.sub_drops(loud, np.array([0.0, 2.0, 4.0, 6.0]))
    assert opening == []


def test_an_even_pulse_is_music_and_a_ragged_one_is_not() -> None:
    even = np.arange(20, dtype=np.float64) * 0.64
    assert ears.steady_pulse(even)
    assert ears.steady_pulse(np.delete(even, 7))  # one missed beat is still music (robust)
    rng = np.random.default_rng(3)
    ragged = np.cumsum(rng.uniform(0.2, 1.2, 20))
    assert not ears.steady_pulse(ragged)
    assert not ears.steady_pulse(np.array([0.0, 0.6, 1.2]))  # too few to call


def test_a_lone_kick_after_a_quiet_bar_is_not_a_drop() -> None:
    # A 0.3 s 50 Hz kick on the 4 s downbeat rises 3x+ for half a second, then nothing: no
    # drop (a lo-fi cue got one per bar before drops had to hold for 2 s).
    rate = ears.SAMPLE_RATE
    t = np.arange(int(8.0 * rate)) / rate
    kick = np.where((t >= 4.0) & (t < 4.3), 0.9 * np.sin(2 * np.pi * 50 * t), 0.0)
    firm, _ = ears.sub_drops(kick.astype(np.float32), np.array([2.0, 4.0, 6.0]))
    assert firm == []


def test_a_slow_beat_counts_its_quarters_and_a_fast_one_does_not() -> None:
    motion = [0.05] * 600
    slow = list(range(0, 600, 48))  # 75 BPM at 60 fps: a half-time reading of 150
    on_eighth = [48 * 3 + 12]  # an eighth of the real 150 BPM
    assert not [
        f for f in taste.rhythm(on_eighth, slow, [], motion, FPS) if f.rule == "off_beat_cut"
    ]
    fast = list(range(0, 600, 30))  # 120 BPM: its quarter-beats are 16ths, not a cut grid
    off = taste.rhythm([30 * 3 + 7], fast, [], motion, FPS)
    assert [f.rule for f in off if f.rule == "off_beat_cut"] == ["off_beat_cut"]


def test_an_edit_made_from_nothing_is_judged_by_its_measured_motion_not_this_regex() -> None:
    # its camera may live in its own canvas code: edit_meter's every-second pass judges motion
    drawn = "const ink = k.canvas(el, { paint }); k.scene('a', 0, 9, (s) => { s.draw(ink); });"
    assert taste.dimension(drawn) == []
    reel = "const w = k.world(T); const r = w.reel([{ at: 0, src: 'a.jpg', depth: 'd.mp4' }]);"
    assert taste.dimension(reel) == []  # w.reel is space and a pass signature
    moving = "k.scene('a', 0, 9, (s) => { s.camera(k.move('push', p)); s.draw(ink, { z: 0 }); });"
    assert taste.dimension("const ink = k.canvas(el, { paint });" + moving) == []


def test_tiny_type_is_flagged_only_when_it_lasts() -> None:
    fps = 30.0
    tiny = [{"frame": f, "glyph": 16 / 1080} for f in range(0, 30, 5)]
    found = taste.tiny_type(tiny, fps)
    assert [f.rule for f in found] == ["tiny_type"] and "16 px" in found[0].message
    assert taste.tiny_type(tiny[:2], fps) == []  # a blink is not a label
    assert taste.tiny_type([{"frame": f, "glyph": 40 / 1080} for f in range(0, 30, 5)], fps) == []
    assert taste.tiny_type([{"frame": f, "glyph": 0} for f in range(0, 30, 5)], fps) == []


def test_a_cut_where_no_beat_is_heard_is_not_off_it() -> None:
    motion = [0.05] * 900
    # 120 BPM at 60 fps, then 5 s of free singing, then the beat again
    beats = [*range(0, 301, 30), *range(600, 900, 30)]
    inside, outside = 437, 217  # 437: in the free stretch; 217: 7 frames off a steady beat
    found = taste.rhythm([outside, inside], beats, [], motion, FPS)
    assert [f.time_s for f in found if f.rule == "off_beat_cut"] == [round(outside / FPS, 3)]
    # one missed beat is not free time: the cut is still judged
    missed = [b for b in range(0, 900, 30) if b != 450]
    late = taste.rhythm([457], missed, [], motion, FPS)
    assert [f.rule for f in late if f.rule == "off_beat_cut"] == ["off_beat_cut"]
