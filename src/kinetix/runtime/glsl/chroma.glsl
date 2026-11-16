// Lens-style chromatic split: red pushed out from `center`, blue pulled in. amount in uv
// units at the frame edge (0.004 is subtle, 0.02 is loud).
vec4 kx_chroma(vec2 uv, vec2 center, float amount) {
  vec2 d = (uv - center) * amount;
  vec4 c = tex(uv);
  return vec4(texc(uv + d).r, c.g, texc(uv - d).b, c.a);
}
