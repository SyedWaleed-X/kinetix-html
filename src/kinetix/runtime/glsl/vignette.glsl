// Darken toward the corners. amount 0..1; softness 0.2 (tight) .. 1.0 (broad). Corrected
// for aspect ratio so it is round, not stretched to the frame.
vec3 kx_vignette(vec3 c, vec2 uv, float amount, float softness) {
  vec2 d = (uv - 0.5) * vec2(resolution.x / resolution.y, 1.0);
  float v = smoothstep(0.85, 0.85 - softness, length(d));
  return c * mix(1.0 - amount, 1.0, v);
}
