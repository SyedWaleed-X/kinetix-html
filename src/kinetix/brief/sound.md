## 5. Sound is half of it
- **Write the music for this film** (30 seconds of work, and it is what makes a film feel made): a `tune.json`
  beside the edit, `k.audio('score:tune.json', {at: 0, gain: 0.8})`, real sampled instruments, beat i exactly at
  `i * 60 / bpm` s. Melody someone could hum, a bass, one colour; leave bars empty; change something at the turn.
```json
{ "bpm": 92, "meter": "4/4", "swing": 0, "reverb": 0.3, "dynamics": {"1": 0.6, "5": 1}, "end": "ring",
  "tracks": [
    { "instrument": "music box", "pan": -0.2, "notes": "E5:1 G5:.5 C6:.5 B5:2 | A5:1 C6:.5 E6:.5 D6:2 | % | [E5 G5 C6]:4@.5" },
    { "instrument": "acoustic bass", "notes": "C3:3 G2:1 | F2:4 | % | C2:4" },
    { "instrument": "strings", "volume": 0.4, "notes": "-:4 | % | [A3 C4 F4]:4 | [G3 C4 E4]:4" },
    { "instrument": "brush drums", "grid": { "kick": "x---x---", "snare": "--x---x-", "ride": "x-xox-xo" } } ] }
```
  A token is `PITCH:BEATS@VELOCITY`, chords `[C3 E3 G3]`, rest `-`, hold `~`, `|` ends a bar, `%` repeats the last.
  Instruments: the 128 General MIDI ones by plain name (piano, rhodes, celesta, harp, cello, pizzicato, choir,
  trumpet, flute, koto, kalimba, saw lead, warm pad, taiko...). Grid lines: kick snare hat open hat clap rim
  tom crash ride shaker tambourine cowbell conga claves triangle. `"end": "cut"` stops dead, `"reverse": true` plays
  the recording backwards. Two scores joined on a bar line change the mood.
- **In a hurry, or electronic:** `'music:dark?bpm=140&bars=16&drop=8&seed=2'` (dark, epic, bright, drive, chill),
  the drop at `drop * 4` beats. A supplied song is sacred: never re-time it.
- **Effects:** `k.audio('sfx:impact?seed=3', {at: frame, gain: 0.7})`: impact, sub, riser (ends on the hit: at = hit -
  seconds * fps), whoosh (centre it on the move), reverse, braam, shing, glitch, click, pop, bonk, chirp,
  squelch, horn, powerup, powerdown. Vary `seed`. Real ones: `kinetix gather <edit> "door creak; cat meow" --kind audio`.
- **Voice:** `kinetix voice <edit>/script.txt <edit>/vo.wav --voice am_michael` (af_heart, af_bella, am_fenrir,
  bm_george, bf_emma) speaks offline: one breath per line, and a line that begins `@7.2 ` starts at 7.2 s, so
  ONE call puts the whole narration on its pictures. It returns every line's start and end; word times are
  in `vo.captions.json`. Duck music to 0.25-0.35 under it: `gain: [[a, 0.8], [b, 0.3]]` (a, b are
  EDIT frames, not frames of the sound). Write it as someone
  would say it: short, odd, specific.
- A hit needs its picture on the same frame. Leave one real hole of silence.
