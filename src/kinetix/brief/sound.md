## 5. Sound is half of it
- **Music:** `k.audio('music:dark?bpm=140&bars=16&drop=8&seed=2', {at: 0, gain: 0.8})`, offline and
  exact: beat i is at `i * 60 / bpm` s, the drop at `drop * 4` beats. Moods dark, epic, bright, drive,
  chill. Cut and hit on those beats. A supplied song is sacred: never re-time it.
- **Effects:** `k.audio('sfx:impact?seed=3', {at: frame, gain: 0.7})`: impact, sub, riser (ends on the
  hit: at = hit - seconds * fps), whoosh (centre it on the move), glitch, reverse, braam, shing.
  Vary `seed`; never the same sample twice. Real sounds: `kinetix gather <edit> "door creak; cat meow" --kind audio`.
- **Voice:** `kinetix voice "<script>" --out <edit>/vo.wav` speaks offline and returns every word's time
  (also in `vo.captions.json`); let pictures land on words. Duck music to 0.25-0.35 under it:
  `gain: [[a, 0.8], [b, 0.3]]`. Write it as someone would say it: short, odd, specific.
- A hit needs its picture on the same frame. Leave one real hole of silence.
