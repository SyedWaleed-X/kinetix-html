# MONSTERS

A 47 s Attack on Titan x Demon Slayer edit on a 168 BPM drum and bass track, made through the
MCP tools only (see `BENCHMARKS.md`, "MONSTERS"). It is the bespoke-engine end of the
spectrum: where `draft` writes a data-driven first cut, this folder is one edit written as code.

- `make_plan.py` writes `plan.json`: 69 cuts placed in beats (8ths and quarters of a 168 BPM
  grid fitted to the track's onsets), 17 type moments, 60 sound effects. It checks the craft
  rules the lint enforces (no four equal shot lengths in a row) and that every shot stays
  inside its clip.
- `edit.html` is the engine: six transitions in one shader (whip, zoom-through, glitch slice,
  slash wipe, white flash, luma wipe), a grade per act, hit pulses (punch, shake, chromatic
  split), a red-ink manga impact frame ("kiai"), a letterbox that opens on the first drop, nine
  type styles, the subject redrawn over type through a rotoscope matte, and a falloff that
  darkens the picture only under the type.

The footage is not included (it belongs to its owners). To render it yourself, put clips
named as in `plan.json` (`aot5.mp4`, `ds86.mp4`, ...) in `clips/` here, then:

```bash
uv run kinetix fetch examples/monsters --id openverse:audio/fb84076f-09f8-4826-9d2e-ba34ef96808e
uv run python examples/monsters/make_plan.py
# optical flow for every clip (slow motion warps instead of blending):
uv run kinetix flow examples/monsters/clips/aot5.mp4 --out examples/monsters/flow/aot5.flow.mp4   # ...one per clip
uv run kinetix rotoscope examples/monsters/clips/aot5.mp4 "0.44,0.11;0.39,0.22;0.505,0.25;0.45,0.3;0.42,0.45;0.3,0.85;0.72,0.85;0.5,0.72" --exclude "0.8,0.3;0.06,0.4;0.2,0.08;0.95,0.7;0.62,0.12;0.3,0.25" --start 0 --end 118 --out examples/monsters/mattes/aot5.matte.mp4
uv run kinetix rotoscope examples/monsters/clips/ds86.mp4 "0.80,0.45;0.75,0.18;0.50,0.48;0.28,0.75;0.86,0.03" --exclude "0.45,0.92;0.20,0.32;0.05,0.6" --start 140 --end 200 --out examples/monsters/mattes/ds86.matte.mp4
uv run kinetix depth examples/monsters/clips/aot15.mp4 --start 0 --end 60 --out examples/monsters/depth/aot15.depth.mp4
uv run kinetix review examples/monsters
```

`flows.json` maps each clip to its flow video and frame ranges (whole clips here). Any
other footage works if you rename it and adjust the plan's source seconds.
