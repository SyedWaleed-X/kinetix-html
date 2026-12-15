## 3. This is PHOTOS: each one is a place you have not walked into yet
- `kinetix depth <photo> --out <edit>/depth/x.mp4` for each one you use (send them together), then
  `w.reel([{at: 0, src: 'photos/a.jpg', depth: 'depth/a.mp4', move: 'dolly', amount: 1.5}, {at: 96, src: ..., move:
  'arc', in: ['depth'], len: 14}])` and `reel.draw(s)` in the scene: the camera travels through each photo and
  cuts on your frames. Needs `const w = k.world(THREE)` (below). One grade for all in `s.post`.
- Photos hold light: relight them (a shader that brightens a lamp's own pixels on a note), remove a person
  with a mask and let them walk back in, draw on them. A slow zoom on a flat photo is the banned version.
- Use the few best, never repeat one, and give them an order that is a story (arrive, lose, find), not a tour.
  Faces stay sharp: low `amount` on portraits.
