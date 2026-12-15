// needs: luma
// Lift / gamma / gain (per channel, neutral = 0, 1, 1) then saturation (1 = unchanged).
vec3 kx_grade(vec3 c, vec3 lift, vec3 gamma, vec3 gain, float saturation) {
  c = max(c * gain + lift * (1.0 - c), 0.0);
  c = pow(c, 1.0 / max(gamma, vec3(1e-3)));
  return mix(vec3(kx_luma(c)), c, saturation);
}
// S-curve contrast around mid-grey. amount 0 = unchanged, 0.3 = punchy.
vec3 kx_contrast(vec3 c, float amount) {
  // The curve lives on 0..1: above 1 the cubic falls and turned bloomed highlights inside out
  // (a whole export solarised, 2026-12-15). Light over 1 keeps its excess; amount is 0..1.
  vec3 k = clamp(c, 0.0, 1.0);
  return c + (k * k * (3.0 - 2.0 * k) - k) * clamp(amount, 0.0, 1.0);
}
