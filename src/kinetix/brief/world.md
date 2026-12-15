- **3D:** `<script type="module">`, `import * as THREE from 'three'`, `const w = k.world(THREE)`. Units are px at z 0,
  y up, origin at the frame's centre. Add meshes to `w.scene`, set them per frame, then `w.draw(s, {motionBlur:
  true})`. `w.renderer.shadowMap`, spot lights and ACES all work. `w.stage({key, rim, glow})` lights type and
  models; `w.letters(text, {font: 'Anton', size, depth})` gives one mesh per letter (`.children`, home in
  `userData.home`); `w.particles('sparks|embers|dust|bokeh', {at: [x, y, z<0], count, seed})` with `.time` in
  seconds; `w.shatter(texture, {at})`; `w.writeOn(text, {font, size, width: 6})` with `.progress`;
  `s.bloom({threshold: 0.8, intensity: 0.5})`, white type after it. A numeric look (exposure, samples)
  belongs in one constant, so you can preview cheap and export rich.
