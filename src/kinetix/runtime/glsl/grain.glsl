// needs: hash luma
// Film grain on a colour. Strongest in mid-tones, weaker in deep shadows and highlights
// like real stock. amount 0.03 is subtle, 0.08 is gritty. Re-seeded every frame through a
// hashed offset (adding frame * constant directly would crawl diagonally).
vec3 kx_grain(vec3 c, float amount) {
  vec2 jump = vec2(kx_hash(vec2(frame, 7.0)), kx_hash(vec2(3.0, frame))) * 917.0;
  float n = kx_hash(floor(gl_FragCoord.xy) + jump) - 0.5;
  float l = kx_luma(c);
  return c + n * amount * (0.35 + 0.65 * 4.0 * l * (1.0 - l));
}
