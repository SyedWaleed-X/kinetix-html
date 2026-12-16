// Kinetix rig (ADR-126): a 2D figure as a skeleton of joint angles, so a fight or a walk is written
// as poses on beats. Served after fx.js. Pure functions of their arguments: K.rig.key(f, keys) is
// the pose at frame f, rig.solve(pose, at) its joints, rig.draw(ctx, pose, at) paints it on a 2D
// canvas (a k.canvas keyed on f). Angles in degrees: spine 0 = straight up, every other bone 0 =
// straight down from its parent's joint, positive = towards the front (the figure faces +x;
// `facing: -1` mirrors it). So elbows bend with a positive number and knees with a negative one.
// Lengths in px at scale 1 (a figure ~190 px tall).
(() => {
  'use strict';
  const K = window.Kinetix;
  const rad = (d) => (d * Math.PI) / 180;
  const BONES = { spine: 48, neck: 12, head: 15, upper: 30, fore: 28, thigh: 38, shin: 38 };

  // Joints: spine, neck, and [root, mid] pairs for armF/armB (front/back arm: shoulder, elbow) and
  // legF/legB (hip, knee). Whole body: `rot` (deg about the hips, + towards the front: a flip),
  // `x` (px travelled forward), `up` (px off the floor). `stand` fills whatever a pose leaves out.
  const POSES = {
    stand: { spine: 0, neck: 0, armF: [14, 6], armB: [-14, 6], legF: [8, 0], legB: [-8, 0], rot: 0, x: 0, up: 0 },
    walk1: { spine: 5, neck: 0, armF: [-38, 14], armB: [34, 14], legF: [30, -4], legB: [-30, -8] },
    walk2: { spine: 5, neck: 0, armF: [34, 14], armB: [-38, 14], legF: [-30, -8], legB: [30, -4] },
    run1: { spine: 24, neck: -12, armF: [-48, 82], armB: [62, 88], legF: [66, -58], legB: [-36, -46], up: 6 },
    run2: { spine: 24, neck: -12, armF: [62, 88], armB: [-48, 82], legF: [-36, -46], legB: [66, -58], up: 6 },
    jump: { spine: 18, neck: -8, armF: [130, 40], armB: [-44, 20], legF: [96, -112], legB: [40, -110], up: 70 },
    crouch: { spine: 44, neck: -26, armF: [40, 10], armB: [-64, -6], legF: [102, -128], legB: [8, -100] },
    kneel: { spine: 30, neck: 34, armF: [12, 6], armB: [4, 6], legF: [88, -92], legB: [-4, -88] },
    sit: { spine: -6, neck: 4, armF: [34, 20], armB: [-20, 10], legF: [92, -86], legB: [84, -84] },
    cheer: { spine: -6, neck: -10, armF: [160, 14], armB: [-160, -14], legF: [14, 0], legB: [-14, 0] },
    sad: { spine: 16, neck: 42, armF: [8, 6], armB: [-2, 6], legF: [6, -4], legB: [-8, -2] },
    point: { spine: 2, neck: 0, armF: [90, 0], armB: [-14, 6], legF: [10, 0], legB: [-12, 0] },
    wave: { spine: -2, neck: 4, armF: [140, 36], armB: [-12, 6], legF: [8, 0], legB: [-8, 0] },
    guard: { spine: 12, neck: -4, armF: [56, 82], armB: [28, 112], legF: [40, -42], legB: [-20, -30] },
    windup: { spine: -14, neck: 8, armF: [-55, 105], armB: [62, 72], legF: [46, -42], legB: [-12, -50] },
    punch: { spine: 26, neck: -16, armF: [116, 0], armB: [-36, 100], legF: [54, -48], legB: [-48, -4] },
    cross: { spine: 32, neck: -20, armF: [-24, 112], armB: [122, 0], legF: [58, -54], legB: [-52, -2] },
    uppercut: { spine: -14, neck: -12, armF: [186, 0], armB: [-34, 62], legF: [22, -62], legB: [-18, 0], up: 24 },
    chamber: { spine: -14, neck: 4, armF: [10, 92], armB: [56, 90], legF: [98, -118], legB: [-4, -14] },
    kick: { spine: -38, neck: 22, armF: [-34, 40], armB: [54, 70], legF: [98, 0], legB: [-6, -6] },
    flykick: { spine: -52, neck: 30, armF: [-40, 30], armB: [62, 60], legF: [90, 0], legB: [70, -125], up: 70 },
    sweep: { spine: 8, neck: 4, armF: [60, 40], armB: [-70, -4], legF: [80, 0], legB: [58, -138] },
    block: { spine: -8, neck: 8, armF: [82, 72], armB: [62, 88], legF: [32, -46], legB: [-32, -22] },
    dodge: { spine: -42, neck: 18, armF: [30, 92], armB: [-10, 80], legF: [44, -32], legB: [6, -50] },
    slash: { spine: 30, neck: -18, armF: [112, 0], armB: [94, 22], legF: [56, -50], legB: [-50, -4] },
    hit: { spine: -36, neck: -22, armF: [86, 10], armB: [60, 12], legF: [34, -10], legB: [4, -22] },
    fall: { spine: -20, neck: 14, armF: [116, 10], armB: [92, 20], legF: [78, -20], legB: [46, -34], rot: -50, up: 30 },
    ko: { spine: 0, neck: 4, armF: [32, 0], armB: [-40, 6], legF: [10, -14], legB: [-6, -4], rot: -90 },
  };

  const PAIRS = ['armF', 'armB', 'legF', 'legB'];
  const asPose = (p, name) => {
    const pose = typeof p === 'string' ? POSES[p] : p;
    if (!pose || typeof pose !== 'object') throw new Error(`K.rig: no pose ${JSON.stringify(name ?? p)} (known: ${Object.keys(POSES).join(', ')})`);
    return pose;
  };
  // Per joint, per number: a + (b - a) * t (missing joints read as `stand`).
  function blend(a, b, t) {
    const pa = { ...POSES.stand, ...asPose(a) }, pb = { ...POSES.stand, ...asPose(b) };
    const out = {};
    for (const k of new Set([...Object.keys(pa), ...Object.keys(pb)])) {
      const va = pa[k] ?? 0, vb = pb[k] ?? 0;
      out[k] = Array.isArray(va) ? va.map((v, i) => v + (vb[i] - v) * t) : va + (vb - va) * t;
    }
    return out;
  }
  // keys: [[frame, pose | name, ease?], ...] in frame order; the ease is how a pose ARRIVES
  // (like K.key). Before the first key / after the last: held.
  function key(f, keys) {
    if (!Array.isArray(keys) || !keys.length) throw new Error('K.rig.key: expected [[frame, pose, ease?], ...]');
    if (f <= keys[0][0]) return blend(keys[0][1], keys[0][1], 0);
    for (let i = 1; i < keys.length; i++) {
      const [f0, p0] = keys[i - 1], [f1, p1, e] = keys[i];
      if (f < f1) {
        const t = K.key(f, [[f0, 0], [f1, 1, e ?? 'inOutCubic']]);
        return blend(p0, p1, t);
      }
    }
    const last = keys[keys.length - 1][1];
    return blend(last, last, 0);
  }

  function rig(o = {}) {
    const scale = o.scale ?? 1, color = o.color ?? '#111', width = (o.width ?? 9) * scale;
    const len = Object.fromEntries(Object.entries(BONES).map(([k, v]) => [k, v * scale]));
    // Joint positions (forward kinematics, pure). `at.y` puts the hips there; `at.floor` stands the
    // figure on that line instead: its lowest point touches it, `up` px above while it flies, so no
    // pose ever sinks into the ground or hovers.
    function solve(pose, at = {}) {
      const p = { ...POSES.stand, ...asPose(pose) };
      const face = at.facing ?? 1, turn = p.rot;
      const go = (from, deg, l) => [from[0] + face * Math.sin(rad(deg - turn)) * l, from[1] + Math.cos(rad(deg - turn)) * l];
      const limb = (root, base, [a, b], l1, l2) => {
        const mid = go(root, base + a, l1);
        return [root, mid, go(mid, base + a + b, l2)];
      };
      const hips = [0, 0];
      const up = 180 - p.spine; // from "down"; a positive spine leans to the front
      const chest = go(hips, up, len.spine), head = go(chest, up - p.neck, len.neck + len.head);
      const j = { // arms hang from the chest and turn with the torso; legs hang from true down
        hips, chest, head,
        armF: limb(chest, -p.spine, p.armF, len.upper, len.fore), armB: limb(chest, -p.spine, p.armB, len.upper, len.fore),
        legF: limb(hips, 0, p.legF, len.thigh, len.shin), legB: limb(hips, 0, p.legB, len.thigh, len.shin),
      };
      const ends = [hips, chest, ...PAIRS.flatMap((n) => j[n].slice(1))];
      const lowest = Math.max(head[1] + len.head, ...ends.map(([, y]) => y + width / 2));
      const dx = (at.x ?? 0) + face * p.x * scale;
      const dy = at.floor === undefined ? (at.y ?? 0) - p.up * scale : at.floor - p.up * scale - lowest;
      const put = ([x, y]) => [x + dx, y + dy];
      return Object.fromEntries(Object.entries(j).map(([k, v]) => [k, Array.isArray(v[0]) ? v.map(put) : put(v)]));
    }
    // One figure: back limbs first (darker), body, head, front limbs. `bend` 0 = straight
    // sticks, 1 = a rubber-hose curve through each elbow/knee (the default 0.6).
    function paint(ctx, j, alpha, bend) {
      ctx.save();
      ctx.globalAlpha = alpha;
      ctx.lineCap = 'round';
      ctx.lineJoin = 'round';
      ctx.strokeStyle = ctx.fillStyle = color;
      ctx.lineWidth = width;
      const limb = ([a, m, b], shade) => {
        // A curve through the joint: the control point is pushed past the elbow so the curve
        // passes through it at t = 0.5 (exact for a quadratic: c = 2m - (a + b) / 2).
        const c = [2 * m[0] - (a[0] + b[0]) / 2, 2 * m[1] - (a[1] + b[1]) / 2];
        const k = [m[0] + (c[0] - m[0]) * bend, m[1] + (c[1] - m[1]) * bend];
        ctx.globalAlpha = alpha * shade;
        ctx.beginPath();
        ctx.moveTo(a[0], a[1]);
        if (bend > 0) ctx.quadraticCurveTo(k[0], k[1], b[0], b[1]);
        else { ctx.lineTo(m[0], m[1]); ctx.lineTo(b[0], b[1]); }
        ctx.stroke();
      };
      limb(j.legB, 0.75); limb(j.armB, 0.75);
      ctx.globalAlpha = alpha;
      ctx.beginPath(); ctx.moveTo(j.hips[0], j.hips[1]); ctx.lineTo(j.chest[0], j.chest[1]); ctx.stroke();
      ctx.beginPath(); ctx.arc(j.head[0], j.head[1], len.head, 0, Math.PI * 2); ctx.fill();
      limb(j.legF, 1); limb(j.armF, 1);
      ctx.restore();
    }
    // draw(ctx, pose, {x, floor | y, facing, prev, smear, bend}): `prev` = the pose a frame earlier; when
    // a hand or foot moved more than 1.5 limb widths since, `smear` (default 4) ghosts fill the
    // gap, fading back: the eye reads speed, not a jump. Returns the joints drawn.
    function draw(ctx, pose, at = {}) {
      const j = solve(pose, at), bend = at.bend ?? 0.6;
      if (at.prev) {
        const before = solve(at.prev, at);
        const tips = (q) => PAIRS.map((n) => q[n][2]);
        const moved = Math.max(...tips(j).map((t, i) => Math.hypot(t[0] - tips(before)[i][0], t[1] - tips(before)[i][1])));
        const n = moved > width * 1.5 ? (at.smear ?? 4) : 0;
        for (let i = 1; i <= n; i++) paint(ctx, solve(blend(at.prev, pose, i / (n + 1)), at), 0.12 + 0.3 * (i / n), bend);
      }
      paint(ctx, j, 1, bend);
      return j;
    }
    return { solve, draw, bones: len };
  }

  K.rig = Object.assign(rig, { key, blend, poses: POSES });
})();
