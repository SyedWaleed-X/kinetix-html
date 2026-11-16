// needs: hash
// Motion blur along a straight line, centred on the pixel. `dir` is the full blur vector
// in uv units, e.g. flow direction * strength. 16 taps, dithered per pixel so long blurs
// read as smooth streaks instead of 16 stacked copies.
vec4 kx_dirblur(vec2 uv, vec2 dir) {
  float jitter = kx_ign(gl_FragCoord.xy) - 0.5;
  vec4 acc = vec4(0.0);
  for (int i = 0; i < 16; i++) {
    float t = (float(i) + 0.5 + jitter) / 16.0 - 0.5;
    acc += texc(uv + dir * t);
  }
  return acc / 16.0;
}
// Same, from an angle in degrees (0 = right, 90 = down, like analyze's flow_dir_deg) and a
// length in pixels.
vec4 kx_dirblur_deg(vec2 uv, float degrees, float pixels) {
  float a = radians(degrees);
  return kx_dirblur(uv, vec2(cos(a), sin(a)) * pixels / resolution);
}
