// Kinetix fx: the named vocabulary of camera moves and transitions (ADR-122). Served inside
// /kinetix.js after space.js. Adds to the edit `k`:
//   k.move(name, p, {amount, at, seed}): a camera for s.camera, p 0..1 across the shot.
//   k.transition(s, name, q, [resA, optsA], [resB, optsB], {...}): two shots through a cut,
//     q 0..1 across the transition, the cut (first frame of B) at q = 0.5.
//   k.cuts(shots): the shot list -> which shot (or which transition) owns a frame, and
//     .draw(s, show) that draws either for you.
// Every name is a pure function of its arguments: same p/q, same picture.
(() => {
  'use strict';
  const K = window.Kinetix;
  const made = K.edit;
  const E = K.ease;
  const rad = (d) => (d * Math.PI) / 180;
  const clamp01 = (v) => Math.min(Math.max(v, 0), 1);
  const lerp = (a, b, t) => a + (b - a) * t;
  const num = (v, name, fallback) => {
    if (v === undefined) return fallback;
    if (typeof v !== 'number' || !Number.isFinite(v)) throw new Error(`${name}: expected a finite number, got ${JSON.stringify(v)}`);
    return v;
  };
  const known = (what, name, table) => {
    if (!Object.hasOwn(table, name)) throw new Error(`${what}: no ${JSON.stringify(name)} (known: ${Object.keys(table).join(', ')})`);
    return table[name];
  };

  K.edit = (config) => {
    const k = made(config);
    const W = k.width, H = k.height, ZOOM = k.camera().zoom;

    // ---- moves: p 0..1 across the shot (linear: each move eases itself) ------------------
    // amount scales the move (1 = the measured default, 0.5 gentle, 2 violent); at = the
    // point the camera frames, [x, y, z] in layer px (default the frame's centre on z 0).
    // Defaults stay inside what flat footage survives: orbits within ~5 deg, dollies within a
    // fifth of the camera distance (beyond that a 2D shot shows its edges; depth shots via
    // w.footage take about twice as much).
    const MOVES = {
      still: () => ({}),
      push: (p, a) => ({ dz: 160 * a * E.inOutCubic(p) }),                      // slow creep in
      dolly: (p, a) => ({ dz: 300 * a * E.outCubic(p) }),                       // decisive in, settles
      pull: (p, a) => ({ dz: -300 * a * E.outCubic(p) }),                       // back out, reveal
      rush: (p, a) => ({ dz: 650 * a * E.inCubic(p), roll: -3 * a * E.inCubic(p) }), // accelerates into the cut
      orbit: (p, a) => ({ yaw: lerp(-4.5, 4.5, E.inOutCubic(p)) * a, pitch: 2 * a }),
      arc: (p, a) => ({ yaw: lerp(8, -2, E.outCubic(p)) * a, pitch: 3 * a, dz: 150 * a * E.outCubic(p) }),
      vertigo: (p, a) => ({ dz: -900 * a * E.inOutCubic(p), hold: true }),     // dolly zoom: subject holds, world swims
      crane: (p, a) => ({ dy: lerp(120, -140, E.outCubic(p)) * a, look: -0.4 }),
      drop: (p, a) => ({ dy: lerp(-140, 120, E.outCubic(p)) * a, look: -0.4 }),
      truck: (p, a) => ({ dx: lerp(-120, 120, E.inOutCubic(p)) * a, look: -0.3 }),
      roll: (p, a) => ({ roll: lerp(-6, 6, E.inOutCubic(p)) * a, dz: 120 * a * p }),
      spiral: (p, a) => ({ roll: -14 * a * E.inCubic(p), dz: 520 * a * E.inCubic(p) }),
      float: (p, a, seed) => { // a handheld drift: slow smooth noise, never per-frame jitter
        const [x, y] = K.shake(p * 240, 14 * a, seed, 0.02), [r] = K.shake(p * 240, 0.7 * a, seed + 9, 0.015);
        return { dx: x, dy: y, roll: r, dz: 60 * a * p };
      },
    };
    function move(name, p, o = {}) {
      const fn = known('k.move', name, MOVES);
      const a = num(o.amount, 'move amount', 1), at = o.at ?? [W / 2, H / 2, 0];
      const m = fn(clamp01(num(p, 'move p', 0)), a, num(o.seed, 'move seed', 0));
      let pos;
      if (m.yaw !== undefined) {
        const d = ZOOM - (m.dz ?? 0), yaw = rad(m.yaw), pitch = rad(m.pitch ?? 0);
        pos = [at[0] + Math.sin(yaw) * Math.cos(pitch) * d, at[1] - Math.sin(pitch) * d, at[2] - Math.cos(yaw) * Math.cos(pitch) * d];
      } else {
        pos = [at[0] + (m.dx ?? 0), at[1] + (m.dy ?? 0), at[2] - ZOOM + (m.dz ?? 0)];
      }
      // look: how much of the camera's sideways travel its aim follows (0 = it keeps looking at
      // `at`, which turns the camera; -0.4 = aims a little against it, more parallax).
      const f = m.look ?? 0;
      const look = [at[0] + (m.dx ?? 0) * f, at[1] + (m.dy ?? 0) * f, at[2]];
      const cam = { pos, look, roll: m.roll ?? 0 };
      // The dolly zoom keeps the plane at `at` the same size: zoom grows with the distance.
      if (m.hold) cam.zoom = ZOOM * (ZOOM - m.dz) / ZOOM;
      return cam;
    }

    // ---- transitions -------------------------------------------------------------------
    // Each draws BOTH shots for one frame of the transition. q 0..1; the cut (the first frame
    // that belongs to B) is q = 0.5, so centre the transition on the beat. q = 0 is exactly A
    // and q = 1 exactly B. Linear q: each transition eases itself.
    const shaders = new Map();
    const lens = (body, uniforms = '') => {
      if (!shaders.has(body)) shaders.set(body, k.shader(`uniform float p; ${uniforms}\nvec4 pixel(vec2 uv) { return ${body}; }`));
      return shaders.get(body);
    };
    const mask = () => lens('tex(uv) * (side < 0.5 ? step(uv.x, 0.5) : step(0.5, uv.x))', 'uniform float side;');
    // A's source frame for the shader transitions (the outgoing shot is a texture of B's draw).
    const frameOf = (res, o, local) => {
      if (res.kind !== 'video') return undefined;
      if (o.frame !== undefined) return o.frame;
      if (o.time !== undefined) return Math.round(o.time * res.fps);
      return res.frameAt(local, o.start || 0);
    };
    const sizeOf = (o) => {
      const sc = o.scale === undefined ? [1, 1] : Array.isArray(o.scale) ? o.scale : [o.scale, o.scale];
      return [(o.w ?? W) * sc[0], (o.h ?? H) * sc[1]];
    };
    // A layer turned `deg` about a vertical hinge at its left (side -1) or right (+1) edge.
    const hinged = (o, deg, side) => {
      const [lw] = sizeOf(o), b = rad(deg), x = o.x ?? W / 2, z = o.z ?? 0;
      const hinge = x + side * lw / 2;
      return { x: hinge - side * (lw / 2) * Math.cos(b), z: z - side * (lw / 2) * Math.sin(b), ry: deg, zAbs: true };
    };
    const SHADED = { depth: 1, hold: 1, mosh: 1, glitch: 1, lens: 1, shockwave: 1, flash: 1, burn: 1, whip: 1, zoom: 1, luma: 1 };
    function shaderOf(name, o) {
      const v = (key, fallback) => num(o[key], `transition ${name} ${key}`, fallback);
      const c = o.color ?? [1, 0.92, 0.85];
      const vec3 = `vec3(${c.map((x) => num(x, `transition ${name} color`, 0).toFixed(4)).join(', ')})`;
      const xy = (key, fallback) => { const at = o[key] ?? fallback; return `vec2(${(at[0] / W).toFixed(4)}, ${(at[1] / H).toFixed(4)})`; };
      switch (name) {
        // A blade of light travels through A's real depth (its kinetix depth pass): what lies
        // behind the blade is already B, so the world turns over first and the subject last
        // (or the reverse with near: true). Iso-depth contour lines run ahead of the blade.
        case 'depth': return lens(`kx_depthsweep(uv, p, ${vec3}, ${o.near ? 1 : 0}.0, ${v('soft', 0.06).toFixed(4)}, ${v('across', 0.35).toFixed(4)}, ${(() => { const d = o.dir ?? [1, 0], l = Math.hypot(d[0], d[1]) || 1; return `vec2(${(d[0] / l).toFixed(4)}, ${(d[1] / l).toFixed(4)})`; })()})`,
          `uniform sampler2D fromDepth;
          float kx_fromDepth(vec2 p) { return texture(fromDepth, 0.5 + (clamp(p + fromShift, 0.0, 1.0) - 0.5) * fromFit).r; }
          vec4 kx_depthsweep(vec2 uv, float p, vec3 glow, float near, float soft, float across, vec2 dir) {
            float d = kx_fromDepth(uv);
            d = near > 0.5 ? 1.0 - d : d;
            // Part depth, part screen position along dir, so the blade also travels across a
            // flat background instead of flipping it in one frame.
            d = mix(d, dot(uv - 0.5, dir) + 0.5, across);
            float front = mix(-2.5 * soft, 1.0 + 2.5 * soft, clamp(p, 0.0, 1.0));
            float x = (front - d) / soft;                   // > 0: the blade has passed: B
            float edge = exp(-x * x * 1.5);
            vec2 g = vec2(dFdx(d), dFdy(d));
            vec2 q = uv - g * 12.0 * edge * kx_peak(p);     // the blade bends light across depth steps
            vec4 c = mix(kx_from(q), texc(q), smoothstep(-0.6, 0.6, x));
            float ahead = exp(-max(-x, 0.0) * 0.35) * step(x, 0.0);
            float lines = smoothstep(0.08, 0.0, abs(fract(d * 48.0) - 0.5) - 0.42) * ahead;
            c.rgb += glow * (edge * 1.8 + lines * 0.55) * kx_peak(p);
            return c;
          }`);
        // The subject of A (its roto matte, white = subject) stays, still moving, while the world
        // behind it turns into B at the cut; at `leave` (0.6-0.95) the subject goes too, through
        // a rim of light. Ours alone: it needs the matte pass.
        case 'hold': return lens(`kx_hold(uv, p, ${vec3}, ${v('leave', 0.85).toFixed(4)}, ${v('rim', 1).toFixed(4)})`,
          `uniform sampler2D fromMatte;
          float kx_fromMatte(vec2 p) { return texture(fromMatte, 0.5 + (clamp(p + fromShift, 0.0, 1.0) - 0.5) * fromFit).r; }
          float kx_holdNoise(vec2 uv) { // smooth value noise, two octaves: a ragged burn front
            vec2 g = uv * vec2(resolution.x / resolution.y, 1.0) * 6.0; float n = 0.0, a = 0.65;
            for (int o = 0; o < 2; o++) { vec2 i = floor(g), f = fract(g); f = f * f * (3.0 - 2.0 * f);
              n += a * mix(mix(kx_hash(i), kx_hash(i + vec2(1, 0)), f.x), mix(kx_hash(i + vec2(0, 1)), kx_hash(i + vec2(1, 1)), f.x), f.y);
              g *= 2.3; a *= 0.55; }
            return clamp(n, 0.0, 1.0);
          }
          vec4 kx_hold(vec2 uv, float p, vec3 glow, float leave, float rim) {
            float m = smoothstep(0.1, 0.9, kx_fromMatte(uv));
            // The subject burns away along a ragged front over the 0.25 before leave: by leave
            // it is gone (B exact at 1), before leave - 0.25 it is whole.
            float t = clamp((clamp(p, 0.0, 1.0) - (leave - 0.25)) / 0.25, 0.0, 1.0);
            float n = kx_holdNoise(uv) * 0.9 + 0.05;
            float keep = t <= 0.0 ? 1.0 : smoothstep(t - 0.03, t + 0.03, n) * step(t, 0.999);
            vec4 c = mix(kx_side(uv, p), kx_from(uv), m * keep);
            float edge = clamp(length(vec2(dFdx(m), dFdy(m))) * 6.0, 0.0, 1.0);
            float front = exp(-pow((n - t) / 0.022, 2.0)) * step(0.001, t) * step(t, 0.999) * m;
            c.rgb += glow * rim * (edge * keep * kx_peak(p) * 1.5 + front * 2.2);
            return c;
          }`);
        // Datamosh, the real thing: a codec that lost its keyframe moves the OLD picture with
        // the NEW shot's motion vectors. Here A's pixels are dragged along B's optical flow
        // (its kinetix flow pass), per 16 px macroblock, accumulating frame after frame, while
        // B bleeds in where it moves and takes over by the end. Before the cut A's blocks
        // start to break. Ours alone: it needs the flow pass.
        case 'mosh': return lens(`kx_mosh(uv, p, ${v('block', 16).toFixed(4)}, ${v('amount', 1).toFixed(4)})`,
          `uniform sampler2D moshFlow; uniform vec2 moshFlowPx; uniform float moshLen;
          vec2 kx_moshFlow(vec2 uv) { // B's flow F01 at uv, in uv units per frame (the runtime's decode)
            vec2 q = clamp(0.5 + (uv - 0.5) * srcScale, 0.0, 1.0);
            vec2 edge = 0.25 / moshFlowPx;
            vec2 at = clamp(q * 0.5, edge, 0.5 - edge);
            vec2 v = vec2(texture(moshFlow, at).r, texture(moshFlow, at + vec2(0.5, 0.0)).r) * (255.0 / 127.0) - 1.0;
            return sign(v) * v * v * (256.0 / moshFlowPx);
          }
          vec4 kx_mosh(vec2 uv, float p, float block, float amount) {
            vec2 cell = floor(uv * resolution / block);
            if (p < 0.5) { // A's macroblocks start to slip on the way into the cut
              float i = smoothstep(0.25, 0.5, p), stp = floor(p * 24.0);
              vec2 slip = (vec2(kx_hash(cell + stp), kx_hash(cell.yx + stp + 7.0)) - 0.5) * 2.0 * block / resolution;
              return kx_from(uv + slip * i * step(0.8, kx_hash(cell * 1.31 + 3.0)));
            }
            float t = (p - 0.5) * 2.0;
            vec2 f = kx_moshFlow((cell + 0.5) * block / resolution); // one vector per macroblock
            vec4 a = kx_from(uv - f * t * moshLen * 0.5 * amount);   // motion accumulated since the cut
            float moving = clamp(length(f * resolution) * 0.4, 0.0, 1.0);
            float bleed = clamp(smoothstep(0.55, 1.0, t) + moving * t * 0.4, 0.0, 1.0); // B exact at the end
            return mix(a, texc(uv), bleed);
          }`);
        case 'glitch': return lens(`kx_glitch(uv, p, ${v('amount', 1).toFixed(4)})`);
        case 'lens': return lens(`kx_lens(uv, p, ${v('amount', 0.6).toFixed(4)})`);
        case 'shockwave': return lens(`kx_shockwave(uv, p, ${xy('at', [W / 2, H / 2])}, ${v('width', 0.12).toFixed(4)}, ${v('amount', 0.05).toFixed(4)})`);
        case 'flash': return lens(`kx_flash(uv, p, ${vec3})`);
        case 'burn': return lens(`kx_burn(uv, p, ${o.color ? vec3 : 'vec3(1.0, 0.45, 0.12)'})`);
        case 'whip': return lens(`kx_whip(uv, p, ${v('angle', 0).toFixed(4)}, ${v('travel', 0.45).toFixed(4)})`);
        case 'zoom': return lens(`kx_zoomthrough(uv, p, ${xy('at', [W / 2, H / 2])}, ${v('amount', 2).toFixed(4)})`);
        case 'luma': return lens(`kx_lumawipe(uv, p, ${v('soft', 0.12).toFixed(4)}, ${v('invert', 0).toFixed(4)})`);
        default: throw new Error(`no shader transition ${name}`);
      }
    }
    // The 3D ones: poses for A and B as functions of q, in draw order (back to front).
    const POSED = {
      cut: (q) => (q < 0.5 ? [['a', {}]] : [['b', {}]]),
      cube: (q, o) => { const c = k.cube(E.inOutCubic(q), { dir: o.dir ?? 'left' }); return [['a', c.out], ['b', c.in]]; },
      flip: (q, o) => { const f = k.flip(E.inOutCubic(q), { axis: o.axis ?? 'y' }); return [['a', f.front], ['b', f.back]]; },
      // A flies past the lens and B was waiting behind it, far down the tunnel.
      tunnel: (q, o) => {
        const depth = num(o.depth, 'tunnel depth', 6);
        // B rushes up from far behind A and arrives exactly at the cut (no border ever shows),
        // then keeps a little forward drift that settles, so the flight does not stop dead.
        const u = clamp01(q / 0.5);
        const b = ['b', q < 0.5 ? { z: ZOOM * depth * (1 - E.inOutCubic(u)) } : { scale: 1 + 0.08 * (1 - E.outCubic((q - 0.5) * 2)) }];
        if (q >= 0.5) return [b];
        return [b, ['a', { z: -0.8 * ZOOM * E.inCubic(q * 2), opacity: 1 - clamp01((q - 0.46) / 0.04) }]];
      },
      // The frame spins out and the next spins in, scaled up so no corner ever shows.
      spin: (q, o) => {
        const dir = o.dir === 'left' ? -1 : 1, turns = num(o.angle, 'spin angle', 100);
        if (q < 0.5) { const t = E.inCubic(q * 2); return [['a', { rotation: dir * turns * t, scale: 1 + 1.2 * t }]]; }
        const t = 1 - E.outCubic((q - 0.5) * 2);
        return [['b', { rotation: -dir * turns * t, scale: 1 + 1.2 * t }]];
      },
      // A as two doors opening toward the camera onto B, which pushes in behind them.
      door: (q, o) => {
        const t = E.inOutCubic(q), open = num(o.angle, 'door angle', 105);
        return [['b', { z: 420 * (1 - E.outCubic(q)) }],
          ['a', { ...hinged(o.a, -open * t, -1), shader: mask(), uniforms: { side: 0 }, cull: true, shade: 0.6 }],
          ['a', { ...hinged(o.a, open * t, 1), shader: mask(), uniforms: { side: 1 }, cull: true, shade: 0.6 }]];
      },
      // A swings toward the camera on its left (or right) edge like a page; B is behind.
      swing: (q, o) => {
        const side = o.dir === 'right' ? 1 : -1, t = E.inCubic(Math.min(q / 0.75, 1));
        return [['b', { z: 300 * (1 - E.outCubic(q)) }], ['a', { ...hinged(o.a, side * num(o.angle, 'swing angle', 110) * t, side), cull: true, shade: 0.6 }]];
      },
      // A falls back on its bottom edge like a tipped card; B is behind.
      drop: (q, o) => {
        const t = E.inCubic(Math.min(q / 0.75, 1)), deg = num(o.angle, 'drop angle', 108) * t, [, lh] = sizeOf(o.a);
        const yb = (o.a.y ?? H / 2) + lh / 2;
        return [['b', { z: 300 * (1 - E.outCubic(q)) }],
          ['a', { y: yb - (lh / 2) * Math.cos(rad(deg)), z: (o.a.z ?? 0) + (lh / 2) * Math.sin(rad(deg)), rx: deg, cull: true, shade: 0.7, zAbs: true }]];
      },
      // A carousel turning a quarter: A goes round to the side, B comes round to the front.
      carousel: (q, o) => {
        const sign = o.dir === 'right' ? -1 : 1, angle = -90 * sign * E.inOutCubic(q), r = num(o.radius, 'carousel radius', W * 0.75);
        const A = k.ring(0, 4, { angle, radius: r }), B = k.ring(sign, 4, { angle, radius: r });
        const look = { cull: true, shade: 0.5, zAbs: true };
        return (A.z > B.z ? [['a', { ...A, ...look }], ['b', { ...B, ...look }]] : [['b', { ...B, ...look }], ['a', { ...A, ...look }]]);
      },
      // A recedes into depth while B slides in over it from the side.
      slide: (q, o) => {
        const s = o.dir === 'right' ? -1 : 1, t = E.inOutCubic(q);
        return [['a', { z: 900 * t, ry: -12 * s * t, shade: 0.5, opacity: 1 - 0.5 * t }],
          ['b', { x: W / 2 + s * W * 1.1 * (1 - t), z: 0, ry: -25 * s * (1 - t), shade: 0.5 }]];
      },
    };
    const NAMES = [...Object.keys(POSED), ...Object.keys(SHADED)];
    const asPair = (v, which) => {
      if (!Array.isArray(v) || !v[0] || !v[0].kind) throw new Error(`k.transition: shot ${which} must be [resource, drawOptions], e.g. [clip, { time: 2.5 }]`);
      return [v[0], { ...(v[1] || {}) }];
    };
    function transition(s, name, q, a, b, o = {}) {
      if (!NAMES.includes(name)) throw new Error(`k.transition: no ${JSON.stringify(name)} (known: ${NAMES.join(', ')})`);
      q = clamp01(num(q, `transition ${name} q`, 0));
      const A = asPair(a, 'a'), B = asPair(b, 'b');
      if (SHADED[name]) {
        // One draw: B through the transition shader, A as its `from` texture.
        if (B[1].shader) throw new Error(`k.transition('${name}'): shot b has its own shader; a ${name} transition IS the shader of b's draw. Grade in s.post (it covers both shots), or pick a 3D transition (${Object.keys(POSED).join(', ')}).`);
        const fromFrame = frameOf(A[0], A[1], s.frame), textures = { from: [A[0], fromFrame] };
        if (name === 'depth') {
          if (!o.depth || o.depth.kind !== 'video') throw new Error("k.transition('depth'): needs { depth: k.video('depth/a.mp4') }, the outgoing shot's kinetix depth pass (white = near); depthStart: its first source frame");
          textures.fromDepth = [o.depth, (fromFrame ?? 0) - num(o.depthStart, 'depth depthStart', 0)];
        }
        if (name === 'hold') {
          if (!o.matte || o.matte.kind !== 'video') throw new Error("k.transition('hold'): needs { matte: k.video('mattes/a.mp4') }, the outgoing shot's kinetix rotoscope matte (white = subject); matteStart: its first source frame");
          textures.fromMatte = [o.matte, (fromFrame ?? 0) - num(o.matteStart, 'hold matteStart', 0)];
        }
        const uniforms = { p: q };
        if (name === 'mosh') {
          if (!o.flow || o.flow.kind !== 'video') throw new Error("k.transition('mosh'): needs { flow: k.video('flow/b.mp4') }, the INCOMING shot's kinetix flow pass; flowStart: its first source frame; len: the transition's frames (k.cuts passes it)");
          const toFrame = frameOf(B[0], B[1], s.frame) ?? 0;
          textures.moshFlow = [o.flow, toFrame - num(o.flowStart, 'mosh flowStart', 0)];
          const [fw, fh] = o.flow.naturalSize || [W, H];
          Object.assign(uniforms, { moshFlowPx: [fw / 2, fh / 2], moshLen: num(o.len, 'mosh len', 12) });
        }
        s.draw(B[0], { motionBlur: true, ...B[1], shader: shaderOf(name, o), uniforms, textures });
        return;
      }
      const sides = { a: A, b: B };
      for (const [which, pose] of POSED[name](q, { ...o, a: A[1], b: B[1] })) {
        const [res, opts] = sides[which];
        if (pose.shader && opts.shader) throw new Error(`k.transition('${name}'): shot ${which} has its own shader and ${name} needs the draw's shader; grade in s.post instead`);
        // Poses offset the shot's own z, except the hinged and ring ones (already absolute).
        const { zAbs, ...rest } = pose;
        const out = { motionBlur: true, ...opts, ...rest, z: zAbs ? pose.z : (opts.z ?? 0) + (pose.z ?? 0) };
        if (pose.opacity !== undefined) out.opacity = (opts.opacity ?? 1) * pose.opacity;
        if (pose.scale !== undefined && opts.scale !== undefined) out.scale = (typeof opts.scale === 'number' ? opts.scale : 1) * pose.scale;
        s.draw(res, out);
      }
    }
    transition.names = NAMES;
    move.names = Object.keys(MOVES);

    // ---- cuts: the shot list as a function of the frame ----------------------------------
    // shots: [{ at: editFrame, ...anything }, ...] in order; a shot may say how it ARRIVES:
    // in: 'cube' | ['cube', { dir: 'left' }], len: frames of the transition (default 12),
    // centred on its `at` (so `at` is the beat the cut lands on).
    function cuts(shots, o = {}) {
      if (!Array.isArray(shots) || !shots.length) throw new Error('k.cuts: expected a non-empty array of { at: editFrame, ... }');
      const end = num(o.end, 'cuts end', k.frames);
      const list = shots.map((shot, i) => {
        if (!Number.isInteger(shot.at) || shot.at < 0) throw new Error(`k.cuts: shot ${i} needs at: an integer edit frame >= 0, got ${JSON.stringify(shot.at)}`);
        if (i && shot.at <= shots[i - 1].at) throw new Error(`k.cuts: shot ${i} (at ${shot.at}) must come after shot ${i - 1} (at ${shots[i - 1].at})`);
        const [name, opts] = Array.isArray(shot.in) ? shot.in : [shot.in, {}];
        if (name !== undefined && !NAMES.includes(name)) throw new Error(`k.cuts: shot ${i} in: no transition ${JSON.stringify(name)} (known: ${NAMES.join(', ')})`);
        const len = name ? num(shot.len, `k.cuts shot ${i} len`, 12) : 0;
        return { shot, name, opts: opts || {}, len, from: shot.at - Math.floor(len / 2), to: shot.at + Math.ceil(len / 2) };
      });
      const index = (f) => { let i = 0; while (i + 1 < list.length && list[i + 1].shot.at <= f) i++; return i; };
      const info = (i, f) => {
        const start = list[i].shot.at, stop = i + 1 < list.length ? list[i + 1].shot.at : end;
        return { i, shot: list[i].shot, since: f - start, len: stop - start, p: clamp01((f - start) / Math.max(stop - start - 1, 1)), transition: null };
      };
      // The shot that owns f, and, inside a transition window, the transition with both sides.
      function at(f) {
        const i = index(f), here = info(i, f);
        const near = [list[i], list[i + 1]].find((c) => c && c.name && f >= c.from && f < c.to);
        if (!near) return { ...here, t: null };
        const j = list.indexOf(near);
        return { ...here, t: { name: near.name, opts: near.opts, q: (f - near.shot.at + near.len / 2) / near.len, a: { ...info(j - 1, f), transition: near.name }, b: { ...info(j, f), transition: near.name } } };
      }
      // show(shot, since, info) -> [resource, drawOptions], or null when it drew the shot itself.
      // Inside a transition info.transition names it and show runs for BOTH shots: return a
      // pair for each (a flat k.video stand-in for a world shot); a null side makes it a cut.
      function draw(s, show) {
        const x = at(s.frame);
        if (!x.t) { const r = show(x.shot, x.since, x); if (r) s.draw(r[0], r[1] || {}); return x; }
        const ra = show(x.t.a.shot, x.t.a.since, x.t.a), rb = show(x.t.b.shot, x.t.b.since, x.t.b);
        if (ra && rb) transition(s, x.t.name, x.t.q, ra, rb, { len: list[x.t.b.i].len, ...x.t.opts });
        else { const r = x.t.q < 0.5 ? ra : rb; if (r) s.draw(r[0], r[1] || {}); }
        return x;
      }
      return { at, draw, shots: list.map((c) => c.shot) };
    }

    return Object.assign(k, { move, transition, cuts });
  };
})();
