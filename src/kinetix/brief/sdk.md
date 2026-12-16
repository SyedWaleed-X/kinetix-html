## 4. The SDK (an edit is one `edit.html`; write any HTML, CSS, canvas, GLSL or three.js)
**Create `edit.html` with your Write tool, in one go. The shell refuses a file this long, and every agent
that tried had to write it all twice.**
```html
<!doctype html><meta charset="utf-8">
<style>#line { width: 1400px; font: 400 120px/1 "Abril Fatface"; color: #1c1a17; }</style>
<div id="line">a line of type</div>
<script src="/kinetix.js"></script>
<script>
  const K = Kinetix, W = 1920, H = 1080, FPS = 60, BPM = 120, N = 600;
  const B = (beat) => Math.round((beat * 60 / BPM) * FPS);          // beat -> frame
  const k = K.edit({ size: [W, H], fps: FPS, frames: N });
  k.audio(`music:bright?bpm=${BPM}&bars=5&drop=2`, { at: 0, gain: 0.8 });
  const line = k.html('#line');                                      // live DOM as a texture
  const cv = Object.assign(document.createElement('canvas'), { width: W, height: H });
  const paper = k.canvas(cv), c = cv.getContext('2d');               // draw anything by hand
  const grade = k.shader(`uniform float amt;
    vec4 pixel(vec2 uv) { vec4 c = tex(uv); c.rgb = kx_grain(kx_vignette(c.rgb, uv, amt, 0.5), 0.03); return c; }`);
  k.scene('film', 0, N, (s) => {                                     // [start, end) in frames
    const f = s.frame;
    c.fillStyle = '#efe6d2'; c.fillRect(0, 0, W, H);                 // repaint it all: a pure function of f
    c.fillStyle = '#d2452d'; c.beginPath();
    c.arc(K.key(f, [[0, 300], [B(4), 1300, 'outExpo']]), 620, 130, 0, 7); c.fill();
    s.draw(paper, { key: [f] });                                     // key: whatever decides its pixels
    s.draw(line, { x: 960, y: 300, scale: 1 + 0.06 * K.pulse(f, [B(4), B(6)]), motionBlur: true });
    s.post(grade, { amt: 0.35 });
  });
</script>
```
- **Pure:** a scene is a function of its frame; never count up or keep state between frames (export refuses it).
  CSS animations, GSAP (`/lib/gsap.min.js`, after kinetix.js), `Math.random`, `Date.now` are frame-exact.
  Declare `k.video/audio/data/html` at the top, never in a scene. Paths are relative to the edit.
- **Units:** `at`, `length`, scene ranges and key frames are edit FRAMES; `from` is SECONDS into the file:
  `k.audio(src, {at, gain, from, length})`. `s.frame` starts at 0 in every scene, `s.globalFrame` is the edit's,
  `s.t` seconds. Rotations are degrees.
- `s.draw(res, {x, y (centre), w, h, scale, rotation, opacity, fit, blend: 'add|screen|multiply', shader,
  uniforms, textures, motionBlur, z, rx, ry})`; `s.fill(shader, uniforms)`; `s.post(shader, uniforms)`;
  `s.clear(r, g, b)`. Draw order is z-order. `k.video('a.mp4' | 'photo.jpg')`: pick frames with
  `{start}` or `{frame}`.
- `K.key(f, [[frame, value, ease], ...])` (ease = how it arrives: linear, in|out|inOut Quad Cubic Quint,
  inExpo, outExpo, inBack, outBack, outElastic, 'cubic-bezier(...)'), `K.pulse(f, hits)`, `K.shake(f, px, seed)` -> [dx, dy], `K.random(seed, i)`,
  `K.lerp/clamp/remap`.
- GLSL: `vec4 pixel(vec2 uv)`, premultiplied; `tex(uv)`, `texc(p)` (clamped: use it whenever you bend or
  shift uv, outside 0..1 `tex` is black), `screen`, `frame`, `time`,
  `resolution`. `kx_contrast/vignette/grain/halftone/ink/invert` take and return `vec3`; `kx_chroma/
  zoomblur/dirblur/glitch/lens` return `vec4`.
- **Camera over 2D layers:** `s.camera(k.move('push', p, {amount: 1}))`, p 0..1 over the shot: still push dolly
  pull rush orbit arc vertigo crane drop truck roll spiral float; layers with `z` get real parallax;
  `camera: false` pins a title. Motion blur on every fast move.
- **Figures:** `const red = K.rig({color, width, scale})`; `red.draw(ctx, K.rig.key(f, [[frame, pose, ease], ...]),
  {x, floor, facing, prev})`. Poses `stand walk1 walk2 run1 run2 jump crouch kneel sit cheer sad point wave
  guard windup punch cross uppercut chamber kick flykick sweep block dodge slash hit fall ko`, or your own:
  `{spine, neck, armF: [shoulder, elbow], armB, legF: [hip, knee], legB, rot, x, up}`, degrees, + is forward
  (elbows bend +, knees -). `red.solve(pose, at)` gives the joints, for swords, hats and sparks.
- **Type:** any library face by name, no link. Big enough for a phone: nothing under 40 px at 1080p.
- More, only when the plan needs it: `SKILL.md` 6.5 (GLSL), 6.10 (3D), 6.11 (moves, transitions), 6.13 (rig).
