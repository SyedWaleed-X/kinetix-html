// needs: luma
// Film halation: light from highlights above `threshold` bleeds outward by `radius` pixels,
// tinted (classic halation is warm: vec3(1.0, 0.45, 0.25)). Returns light to ADD to the
// pixel. 24 taps on a golden-angle spiral: smooth and roughly round in one pass.
vec3 kx_halation(vec2 uv, float threshold, float radius, vec3 tint) {
  vec3 acc = vec3(0.0);
  float weight = 0.0;
  for (int i = 0; i < 24; i++) {
    float r = sqrt((float(i) + 0.5) / 24.0);
    float a = float(i) * 2.39996323;
    vec2 offset = vec2(cos(a), sin(a)) * r * radius / resolution;
    vec3 s = texc(uv + offset).rgb;
    float w = 1.0 - r * 0.6;  // closer samples count more: a soft falloff, not a disc
    acc += max(kx_luma(s) - threshold, 0.0) / max(1.0 - threshold, 1e-3) * s * w;
    weight += w;
  }
  return acc / weight * tint;
}
