// needs: luma hash
// God rays (light shafts): every pixel gathers the highlights (luma above `threshold`) lying
// on the line from it towards `light` (uv; may sit outside 0..1, e.g. a sun above the frame),
// over `length` of that distance, each step weaker by `decay` (0.9..0.99). Returns light to
// ADD, tinted. 40 jittered taps: run it on a post pass, then grain hides the jitter.
vec3 kx_rays(vec2 uv, vec2 light, float threshold, float length, float decay, vec3 tint) {
  vec2 step = (light - uv) * length / 40.0;
  vec2 p = uv + step * kx_ign(gl_FragCoord.xy);
  vec3 acc = vec3(0.0);
  float w = 1.0, total = 0.0;
  for (int i = 0; i < 40; i++) {
    vec3 s = texc(p).rgb;
    acc += max(kx_luma(s) - threshold, 0.0) / max(1.0 - threshold, 1e-3) * s * w;
    total += w;
    w *= decay;
    p += step;
  }
  return acc / total * tint;
}
