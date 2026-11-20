// needs: hash
// Depth effects. `depth` is a depth video from `kinetix depth` passed as an extra texture
// ({ textures: { depth: [d, sourceFrame - start] } }); its red channel is 1 = near, 0 = far.
float kx_depth(sampler2D depth, vec2 uv) { return texOf(depth, uv).r; }

// Atmospheric fog: things farther than `near` fade toward `fog`, fully by `far` (both are
// depth values, so near > far, e.g. 0.6 and 0.1). amount 0..1.
vec3 kx_depthfog(vec3 c, float d, float near, float far, vec3 fog, float amount) {
  return mix(c, fog, amount * (1.0 - smoothstep(far, near, d)));
}

// Blur radius in pixels of a pixel at depth d (the lens's circle of confusion).
float kx_coc(float d, float focus, float range, float maxPx) {
  return clamp((abs(d - focus) - range) * 4.0, 0.0, 1.0) * maxPx;
}

// Focus pull through fog: each tap is fogged by its OWN depth before the lens blurs it, as
// in a real scene. Fogging the blurred picture by this pixel's depth instead left a hard
// ring where an out-of-focus subject's spill crossed the depth map's edge (fogged outside
// it, not inside: D2 wolf rack focus). fogAmount 0 = kx_focus exactly.
vec4 kx_focusfog(vec2 uv, sampler2D depth, float focus, float range, float maxPx,
                 float near, float far, vec3 fog, float fogAmount) {
  vec4 centre = texc(uv);
  float d0 = kx_depth(depth, uv);
  centre.rgb = kx_depthfog(centre.rgb, d0, near, far, fog, fogAmount);
  if (maxPx < 0.5) return centre;
  float coc = kx_coc(d0, focus, range, maxPx);
  float spin = kx_ign(gl_FragCoord.xy) * 6.2831853;
  vec4 acc = centre;
  float total = 1.0;
  for (int i = 0; i < 32; i++) {
    float r = sqrt((float(i) + 0.5) / 32.0) * maxPx;
    float a = float(i) * 2.3999632 + spin;
    vec2 p = uv + vec2(cos(a), sin(a)) * r / resolution;
    float d = kx_depth(depth, p);
    float tapCoc = kx_coc(d, focus, range, maxPx);
    float reach = d > d0 ? tapCoc : min(tapCoc, coc);
    float w = smoothstep(r - 1.0, r + 1.0, reach);
    vec4 tap = texc(p);
    tap.rgb = kx_depthfog(tap.rgb, d, near, far, fog, fogAmount);
    acc += tap * w;
    total += w;
  }
  return acc / total;
}

// Focus pull / depth of field. Pixels whose depth is within `range` of `focus` stay sharp;
// the blur grows with the distance, up to `maxPx` pixels. 32 golden-angle taps over the
// full maxPx disc, each one scattering onto this pixel only as far as its own blur reaches
// (scatter-as-gather). Gathering within this pixel's own radius instead leaves a bright
// outline where a blurred dark subject meets a brighter background. A tap behind this pixel
// reaches no further than this pixel's blur, so a soft background never smears over a
// sharp subject.
vec4 kx_focus(vec2 uv, sampler2D depth, float focus, float range, float maxPx) {
  return kx_focusfog(uv, depth, focus, range, maxPx, 1.0, 0.0, vec3(0.0), 0.0);
}
