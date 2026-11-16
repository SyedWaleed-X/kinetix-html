// needs: hash
// Radial anime speed lines converging on `center`. density ~90, amount 0..1. Returns
// 0..1 line coverage to mix in (lines are thin at the centre, wide at the edge).
float kx_speedlines(vec2 uv, vec2 center, float density, float amount) {
  vec2 d = (uv - center) * vec2(resolution.x / resolution.y, 1.0);
  float angle = atan(d.y, d.x) / 6.2831853 + 0.5;
  float slot = floor(angle * density);
  float keep = step(0.55, kx_hash(vec2(slot, floor(frame / 2.0))));
  float edge = smoothstep(0.18, 0.75, length(d));
  float line = 1.0 - abs(fract(angle * density) - 0.5) * 2.0;
  return keep * edge * smoothstep(0.75, 0.95, line) * amount;
}
