// needs: hash luma
// Film grain on a colour. Strongest in mid-tones, weaker in deep shadows and highlights
// like real stock. amount 0.03 is subtle, 0.08 is gritty (std at mid-grey = amount * 0.29).
// Re-seeded every frame through a hashed offset (adding frame * constant directly would
// crawl diagonally). Grain is smooth noise on a lattice of ~2.7 px at 1080p (height / 400,
// never under 2 px), not one value per pixel: the export's H.264 kept 6 % of per-pixel
// grain at 12 Mbps and ~72 % of this (bench/grain_spike.py), and film grain at 1080p is
// clumps of a few pixels anyway. 1.35 rescales the lattice noise to the same std as the
// uniform per-pixel noise it replaced, so amounts keep their meaning.
float kx_grainNoise(vec2 p, float cell, vec2 jump) {
  vec2 q = p / cell, i = floor(q), f = q - i;
  f = f * f * (3.0 - 2.0 * f);
  float a = kx_hash(i + jump), b = kx_hash(i + vec2(1.0, 0.0) + jump);
  float c = kx_hash(i + vec2(0.0, 1.0) + jump), d = kx_hash(i + vec2(1.0, 1.0) + jump);
  return (mix(mix(a, b, f.x), mix(c, d, f.x), f.y) - 0.5) * 1.35;
}

vec3 kx_grain(vec3 c, float amount) {
  vec2 jump = vec2(kx_hash(vec2(frame, 7.0)), kx_hash(vec2(3.0, frame))) * 917.0;
  float n = kx_grainNoise(gl_FragCoord.xy, max(2.0, resolution.y / 400.0), jump);
  float l = kx_luma(c);
  return c + n * amount * (0.35 + 0.65 * 4.0 * l * (1.0 - l));
}
