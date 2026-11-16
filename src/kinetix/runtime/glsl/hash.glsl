// Deterministic noise. Never use fract(sin(x)): it loses precision on pixel coordinates
// and shows diagonal banding.
float kx_hash(vec2 p) {
  vec3 q = fract(vec3(p.xyx) * 0.1031);
  q += dot(q, q.yzx + 33.33);
  return fract((q.x + q.y) * q.z);
}
// Interleaved gradient noise: per-pixel dither for sampling loops (hides tap banding).
float kx_ign(vec2 pixel) {
  return fract(52.9829189 * fract(dot(pixel, vec2(0.06711056, 0.00583715))));
}
