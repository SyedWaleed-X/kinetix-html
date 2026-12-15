## 3. This is FOOTAGE: the film is hiding in the clips
- `kinetix ingest <folder>`: every clip's shots, beats and drops plus a contact sheet. Look at the sheets, then
  `kinetix inspect-frames <clip> "f,f,f"` where a shot matters. Copy or hard-link clips to `<edit>/clips/`.
- Find the thread first: which face, gesture, colour or direction recurs? Cut on that. Match action
  across clips (a fall here lands there). Between films, rhyme eyes, hands, fire, doors.
- The song decides time: hard cuts on measured beats, the best shot on the drop, one long breath before it.
  Keep cuts as data `[[editFrame, clip, sourceFrame], ...]` and draw with `{frame: src + (f - at)}`.
- Signature moves from the footage itself: `kinetix rotoscope <clip> "x,y" --start a --end b --out m.mp4` (type or a
  drawing behind someone), `kinetix depth <clip>` (light or fog through the shot), `kinetix flow <clip>` (true slow motion).
  Wiring: SKILL 6.4, 6.11. One or two in the film, on the turn.
