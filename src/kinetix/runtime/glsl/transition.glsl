// needs: hash luma
// Transitions between two shots in ONE draw: draw the incoming clip with the shader and pass
// the outgoing one as the texture named `from`:
//   s.draw(b, { shader, uniforms: { p }, textures: { from: [a, frameOfA] } })
// (this file declares `from`; do not declare it again). p runs 0..1 across the transition and
// the cut (the frame that changes shots) is p = 0.5: put p = 0.5 on the beat. p = 0 is exactly
// the outgoing frame and p = 1 exactly the incoming one, so the cut points stay clean.
uniform sampler2D from;
uniform vec2 fromFit; // set by the runtime: the outgoing clip's own cover fit (any aspect)
// Where the outgoing shot was framed relative to the incoming one, in uv (0 = the same):
// a reframed vertical draft slides each shot to its subject, and without it the outgoing
// shot jumped to the incoming crop for the whip's first half (lint saw a cut 5 frames early).
uniform vec2 fromShift;

// The outgoing shot at p, fitted on its own and held inside the picture.
vec4 kx_from(vec2 p) {
  vec2 q = 0.5 + (clamp(p + fromShift, 0.5 / resolution, 1.0 - 0.5 / resolution) - 0.5) * fromFit;
  return texture(from, q);
}

// Whip pan: the picture flies toward `degrees` (0 = right, 90 = down), the direction the
// CONTENT travels, so a motivated whip passes the outgoing shot's flow_dir_deg straight
// from analyze (a camera panning right moves content left: flow 180). The outgoing shot
// accelerates out, the cut hides in the peak blur, the next shot decelerates in from the
// side it is travelling from. `travel`: distance in frame widths at the cut (0.3-0.6).
vec4 kx_whip(vec2 uv, float p, float degrees, float travel) {
  float a = radians(degrees);
  vec2 dir = vec2(cos(a), sin(a)) * vec2(1.0, resolution.x / resolution.y);
  float out_ = pow(clamp(p / 0.5, 0.0, 1.0), 3.0);         // accelerating away
  float in_ = pow(clamp((1.0 - p) / 0.5, 0.0, 1.0), 3.0);  // decelerating in
  float blur = travel * 0.8 * pow(sin(3.14159265 * clamp(p, 0.0, 1.0)), 2.0);
  float jitter = kx_ign(gl_FragCoord.xy) - 0.5;
  vec4 acc = vec4(0.0);
  for (int i = 0; i < 24; i++) {
    float t = ((float(i) + 0.5 + jitter) / 24.0 - 0.5) * blur;
    acc += p < 0.5 ? kx_from(uv - dir * (travel * out_ + t))
                   : texc(uv + dir * (travel * in_ - t));
  }
  return acc / 24.0;
}

// Zoom through: punch into `center` (uv) on the outgoing shot, cut at the peak, and settle
// out of an over-scaled incoming shot. `depth` is the extra scale at the cut (1-3).
vec4 kx_zoomthrough(vec2 uv, float p, vec2 center, float depth) {
  float out_ = pow(clamp(p / 0.5, 0.0, 1.0), 3.0);
  float in_ = pow(clamp((1.0 - p) / 0.5, 0.0, 1.0), 3.0);
  float scale = 1.0 + depth * (p < 0.5 ? out_ : in_);
  vec2 q = center + (uv - center) / scale;
  float blur = 0.35 * pow(sin(3.14159265 * clamp(p, 0.0, 1.0)), 2.0);
  float jitter = kx_ign(gl_FragCoord.xy);
  vec4 acc = vec4(0.0);
  for (int i = 0; i < 16; i++) {
    vec2 r = mix(q, center, blur * (float(i) + jitter) / 16.0);
    acc += p < 0.5 ? kx_from(r) : texc(r);
  }
  return acc / 16.0;
}

// Luma wipe: the incoming shot appears through the outgoing shot's darkest areas first and
// floods into its highlights (or the reverse with `invert` = 1). `soft` is the edge width
// in luma (0.05 hard, 0.3 smoky). Not a fixed-centre cut: p = 0.5 is half revealed.
vec4 kx_lumawipe(vec2 uv, float p, float soft, float invert) {
  vec4 a = kx_from(uv);
  float l = mix(kx_luma(a.rgb), 1.0 - kx_luma(a.rgb), invert);
  float edge = mix(-soft, 1.0 + soft, clamp(p, 0.0, 1.0));
  return mix(a, tex(uv), 1.0 - smoothstep(edge - soft, edge + soft, l));
}

// The two shots at the cut: the outgoing one before p = 0.5, the incoming one from it.
vec4 kx_side(vec2 q, float p) { return p < 0.5 ? kx_from(q) : texc(q); }
// How hard a transition hits at p: 0 at both ends, 1 on the cut.
float kx_peak(float p) { float s = sin(3.14159265 * clamp(p, 0.0, 1.0)); return s * s; }

// Datamosh glitch: horizontal bands tear sideways with an RGB split, in steps (12 per
// transition, so it jitters like a bad signal, not a smooth slide), and near the cut some
// bands already show the other shot. `amount` 0.5 subtle, 1 hard.
vec4 kx_glitch(vec2 uv, float p, float amount) {
  float i = kx_peak(p) * amount;
  float stp = floor(clamp(p, 0.0, 0.999) * 12.0);
  float band = floor(uv.y * mix(9.0, 31.0, kx_hash(vec2(stp, 7.0))));
  float r = kx_hash(vec2(band, stp));
  float tear = step(1.0 - 0.55 * i, r) * (kx_hash(vec2(band, stp + 31.0)) - 0.5) * 0.22 * i;
  float split = 0.012 * i + abs(tear) * 0.35;
  float q = p + (step(0.82, r) * (kx_hash(vec2(band, stp + 3.0)) - 0.5)) * i; // bands swap early or late
  vec2 at = vec2(uv.x + tear, uv.y);
  return vec4(kx_side(at + vec2(split, 0.0), q).r, kx_side(at, q).g, kx_side(at - vec2(split, 0.0), q).b, 1.0);
}

// Lens punch: the frame bulges out of a barrel lens toward the cut (fisheye at the peak,
// edges stretched and fringed), cuts inside the bulge and relaxes back flat. `strength`
// 0.3 subtle, 1 extreme.
vec4 kx_lens(vec2 uv, float p, float strength) {
  float i = kx_peak(p) * strength;
  vec2 d = (uv - 0.5) * vec2(resolution.x / resolution.y, 1.0);
  float r2 = dot(d, d);
  float k = 1.0 / (1.0 + i * 1.6 * r2) / (1.0 + 0.35 * i); // barrel, scaled in so no edge shows
  vec2 q = 0.5 + (uv - 0.5) * k;
  vec2 fringe = (uv - 0.5) * 0.006 * i * r2;
  return vec4(kx_side(q + fringe, p).r, kx_side(q, p).g, kx_side(q - fringe, p).b, 1.0);
}

// Shockwave: a ring of refracted light expands from `center` (uv) and the incoming shot is
// inside it. `width` of the ring in frame heights (0.05-0.2), `strength` its bend (0.02-0.08).
vec4 kx_shockwave(vec2 uv, float p, vec2 center, float width, float strength) {
  vec2 asp = vec2(resolution.x / resolution.y, 1.0);
  vec2 d = (uv - center) * asp;
  float dist = length(d);
  float reach = length(max(abs(center - 0.5) + 0.5, vec2(0.0)) * asp) + width; // the farthest corner
  // From a ring width before the centre to a ring width past the corner: p = 0 is all A and
  // p = 1 all B, with no stray pixel of the other shot.
  float front = mix(-width, reach + width, clamp(p, 0.0, 1.0));
  float x = (dist - front) / width;
  float ring = exp(-x * x * 4.0);
  vec2 q = uv - normalize(d + 1e-6) / asp * ring * strength * kx_peak(p);
  // Inside the front is the new shot; the ring itself refracts both and glows.
  vec4 c = mix(kx_from(q), texc(q), smoothstep(width * 0.6, -width * 0.6, dist - front));
  return vec4(c.rgb * (1.0 + 0.8 * ring * kx_peak(p)), 1.0);
}

// Flash: an overexposure blowing out to `color` at the cut (not a fade to white: highlights
// burn first and the incoming shot is born out of the glare).
vec4 kx_flash(vec2 uv, float p, vec3 color) {
  float i = pow(kx_peak(p), 1.5);
  vec3 c = kx_side(uv, p).rgb;
  vec3 hot = c * (1.0 + 6.0 * i) + color * i * 1.2;
  return vec4(mix(c, 1.0 - exp(-hot), i), 1.0);
}

// Film burn: the outgoing shot burns away from its brightest areas, with a hot `color`
// edge that eats inward (the light leak of a reel catching fire).
vec4 kx_burn(vec2 uv, float p, vec3 color) {
  vec4 a = kx_from(uv);
  // Smooth value noise (two octaves) so the burn front is ragged, not pixel dither.
  vec2 g = uv * vec2(resolution.x / resolution.y, 1.0) * 5.0;
  float n2 = 0.0, amp = 0.65;
  for (int o = 0; o < 2; o++) {
    vec2 c0 = floor(g), f = fract(g); f = f * f * (3.0 - 2.0 * f);
    n2 += amp * mix(mix(kx_hash(c0), kx_hash(c0 + vec2(1, 0)), f.x), mix(kx_hash(c0 + vec2(0, 1)), kx_hash(c0 + vec2(1, 1)), f.x), f.y);
    g *= 2.3; amp *= 0.55;
  }
  float n = kx_luma(a.rgb) * 0.6 + 0.4 * n2 / 1.0;
  float edge = clamp(p, 0.0, 1.0) * 1.3 - 0.15;
  float burnt = smoothstep(edge - 0.02, edge + 0.02, 1.0 - n);
  float rim = exp(-pow((1.0 - n - edge) / 0.08, 2.0));
  vec3 c = mix(tex(uv).rgb, a.rgb, burnt) + color * rim * 2.2 * kx_peak(p);
  return vec4(c, 1.0);
}
