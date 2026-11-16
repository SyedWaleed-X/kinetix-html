// needs: hash
// Radial blur toward `center` (uv). amount 0..1 is the fraction of the distance travelled.
// Samples use texc() (clamped inside the picture): reading past the edge would return
// transparent pixels and darken the border.
vec4 kx_zoomblur(vec2 uv, vec2 center, float amount) {
  float jitter = kx_ign(gl_FragCoord.xy);
  vec4 acc = vec4(0.0);
  for (int i = 0; i < 16; i++) {
    float t = (float(i) + jitter) / 16.0;
    acc += texc(mix(uv, center, amount * t));
  }
  return acc / 16.0;
}
