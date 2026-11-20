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
