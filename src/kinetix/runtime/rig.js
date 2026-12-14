// Kinetix rig (ADR-126): a 2D figure as a skeleton of joint angles, for animation made from
// nothing (a stickman fight, an explainer's character). Served after fx.js. Pure functions of
// their arguments: K.rig.key(f, keys) is a pose at frame f, rig.solve(pose) its joints, and
// rig.draw(ctx, pose, o) paints it on a 2D canvas (inside a k.canvas paint, keyed on f).
// Why: a cold agent's ink fight drew limbs as rigid straight sticks with no arcs or smears
// (2026-12-14); animators bend limbs through the elbow (rubber hose), smear fast ones and
// squash on landing. Angles in degrees: spine 0 = straight up, every other bone 0 = straight
// down from its parent's joint, positive = towards the figure's front (it faces +x; `facing:
// -1` mirrors it). Lengths in px at scale 1 (a figure ~190 px tall).
(() => {
  'use strict';
  const K = window.Kinetix;
  const rad = (d) => (d * Math.PI) / 180;
  const BONES = { spine: 48, neck: 12, head: 15, upper: 30, fore: 28, thigh: 38, shin: 38 };

  // The pose library: a fighter's vocabulary. Joints: spine, neck, and [root, mid] pairs for
  // armF/armB (front/back arm: shoulder, elbow) and legF/legB (hip, knee). `y`: hips lift (px).
  const POSES = {
    stand: { spine: 0, neck: 0, armF: [10, -10], armB: [-10, -10], legF: [6, 0], legB: [-6, 0] },
    guard: { spine: 8, neck: -6, armF: [70, -110], armB: [40, -120], legF: [24, -16], legB: [-22, -8], y: -6 },
    windup: { spine: -14, neck: 6, armF: [-40, -60], armB: [60, -100], legF: [30, -20], legB: [-30, -10], y: -8 },
    punch: { spine: 18, neck: -10, armF: [92, -4], armB: [-30, -90], legF: [34, -10], legB: [-34, 0], y: -4 },
    uppercut: { spine: -6, neck: -14, armF: [160, -40], armB: [-20, -100], legF: [20, -30], legB: [-40, 0], y: -18 },
    kick: { spine: -22, neck: 10, armF: [-60, -40], armB: [60, -50], legF: [100, -6], legB: [-8, 0], y: -10 },
    run1: { spine: 16, neck: -10, armF: [-50, -80], armB: [60, -90], legF: [50, -70], legB: [-40, -20], y: -12 },
    run2: { spine: 16, neck: -10, armF: [60, -90], armB: [-50, -80], legF: [-40, -20], legB: [50, -70], y: -12 },
    jump: { spine: 6, neck: -4, armF: [140, -30], armB: [120, -40], legF: [70, -120], legB: [40, -110], y: -60 },
    hit: { spine: -30, neck: 24, armF: [-40, 20], armB: [-70, 30], legF: [20, 10], legB: [-30, -20], y: -4 },
    fall: { spine: -80, neck: 20, armF: [-120, 20], armB: [-150, 10], legF: [60, -20], legB: [30, -40], y: 40 },
    ko: { spine: -90, neck: 0, armF: [-170, 0], armB: [-150, -10], legF: [80, 0], legB: [70, -10], y: 80 },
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
        const ease = typeof e === 'function' ? e : (K.ease[e ?? 'inOutCubic'] || K.ease.inOutCubic);
        return blend(p0, p1, ease((f - f0) / Math.max(f1 - f0, 1e-9)));
      }
    }
    const last = keys[keys.length - 1][1];
    return blend(last, last, 0);
  }

  function rig(o = {}) {
    const scale = o.scale ?? 1, color = o.color ?? '#111', width = (o.width ?? 9) * scale;
    const len = Object.fromEntries(Object.entries(BONES).map(([k, v]) => [k, v * scale]));
    // Joint positions of a pose with the hips at (x, y): forward kinematics, pure.
    function solve(pose, at = {}) {
      const p = { ...POSES.stand, ...asPose(pose) };
      const face = at.facing ?? 1, x = at.x ?? 0, y = (at.y ?? 0) + (p.y ?? 0) * scale;
      const go = (from, deg, l) => [from[0] + face * Math.sin(rad(deg)) * l, from[1] + Math.cos(rad(deg)) * l];
      const hips = [x, y];
      // spine 0 points up (180 from "down"); positive leans towards the front (+x when facing 1)
      const up = 180 - p.spine;
      const chest = go(hips, up, len.spine);
      const head = go(chest, up - p.neck, len.neck + len.head);
      const limb = (root, base, [a, b], l1, l2) => {
        const mid = go(root, base + a, l1);
        return [root, mid, go(mid, base + a + b, l2)];
      };
      // Arms hang from the chest and turn with the torso ("down" for them is -spine); legs
      // hang from the hips, measured from true down.
      return {
        hips, chest, head,
        armF: limb(chest, -p.spine, p.armF, len.upper, len.fore), armB: limb(chest, -p.spine, p.armB, len.upper, len.fore),
        legF: limb(hips, 0, p.legF, len.thigh, len.shin), legB: limb(hips, 0, p.legB, len.thigh, len.shin),
      };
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
    // draw(ctx, pose, {x, y, facing, prev, smear, bend}): `prev` = the pose a frame earlier; when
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
