// needs: luma hash
// Anamorphic streak: highlights above `threshold` stretched sideways `width` px each way, a
// sharp core with a long tail, tinted (the cinema-lens blue: vec3(0.35, 0.55, 1.0)). Returns
// light to ADD. 49 jittered taps: wide streaks read as smooth light, not dotted.
vec3 kx_anamorph(vec2 uv, float threshold, float width, vec3 tint) {
  float jitter = kx_ign(gl_FragCoord.xy) - 0.5;
  vec3 acc = vec3(0.0);
  float total = 0.0;
  for (int i = -24; i <= 24; i++) {
    float t = (float(i) + jitter) / 24.0;
    float w = exp(-4.0 * abs(t));
    vec3 s = texc(uv + vec2(t * width / resolution.x, 0.0)).rgb;
    acc += max(kx_luma(s) - threshold, 0.0) / max(1.0 - threshold, 1e-3) * s * w;
    total += w;
  }
  return acc / total * tint;
}
