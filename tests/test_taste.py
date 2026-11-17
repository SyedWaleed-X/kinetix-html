"""The taste linter flags what an editor would, with times and fixes, and spares good edits."""

from kinetix import taste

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
