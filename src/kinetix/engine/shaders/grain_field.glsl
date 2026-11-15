// uniforms: drift warmth
// A slow, warm, domain-warped field with fine film grain: a background that breathes
// instead of a flat fill. `drift` = travel in field units per frame, `warmth` 0..1.
uniform float drift;
uniform float warmth;

float hash(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }

float noise(vec2 p) {
  vec2 i = floor(p), u = fract(p);
  u = u * u * (3.0 - 2.0 * u);
  return mix(mix(hash(i), hash(i + vec2(1, 0)), u.x), mix(hash(i + vec2(0, 1)), hash(i + vec2(1, 1)), u.x), u.y);
}

vec4 layer(vec2 p) {
  vec2 q = p * vec2(resolution.x / resolution.y, 1.0) * 2.5 + vec2(frame * drift, 0.0);
  float field = noise(q + 1.7 * vec2(noise(q + 3.1), noise(q - 5.3)));
  vec3 shadow = mix(vec3(0.05, 0.06, 0.08), vec3(0.09, 0.06, 0.05), warmth);
  vec3 light = mix(vec3(0.42, 0.47, 0.52), vec3(0.62, 0.48, 0.36), warmth);
  vec3 color = mix(shadow, light, smoothstep(0.15, 0.95, field));
  // Grain is keyed on the frame index, not a clock: frame f always gets the same grain.
  color += (hash(gl_FragCoord.xy + frame * 17.0) - 0.5) * 0.035;
  return vec4(color, 1.0);
}
