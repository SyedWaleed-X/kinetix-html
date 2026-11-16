// needs: luma
// Impact-frame looks for the 1-3 frames of a hit. Drive `amount` with K.pulse().
// Invert: a negative flash.
vec3 kx_invert(vec3 c, float amount) { return mix(c, 1.0 - c, amount); }
// Ink: hard black/white threshold, the manga impact-frame look. softness ~0.02.
vec3 kx_ink(vec3 c, float threshold, float softness, float amount) {
  float v = smoothstep(threshold - softness, threshold + softness, kx_luma(c));
  return mix(c, vec3(v), amount);
}
// Halftone dots of `cell` pixels, sized by darkness: printed-comic texture.
vec3 kx_halftone(vec3 c, float cell, float amount) {
  vec2 p = gl_FragCoord.xy / cell;
  vec2 f = fract(p) - 0.5;
  float r = sqrt(1.0 - kx_luma(c)) * 0.62;
  float dot_ = 1.0 - smoothstep(r - 0.06, r + 0.06, length(f));
  return mix(c, vec3(1.0 - dot_), amount);
}
