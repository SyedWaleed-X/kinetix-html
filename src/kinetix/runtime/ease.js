// Pure keyframe math shared by the runtime (kinetix.js, which this file precedes) and the
// Studio's speed-curve editor, which may not reach into the edit's page: the edit plays on its
// own origin (ADR-111). No side effects but one global.
window.KinetixEase = (() => {
  'use strict';

  const ease = {
    linear: (t) => t,
    inQuad: (t) => t * t,
    outQuad: (t) => 1 - (1 - t) ** 2,
    inOutQuad: (t) => (t < 0.5 ? 2 * t * t : 1 - 2 * (1 - t) ** 2),
    inCubic: (t) => t ** 3,
    outCubic: (t) => 1 - (1 - t) ** 3,
    inOutCubic: (t) => (t < 0.5 ? 4 * t ** 3 : 1 - (-2 * t + 2) ** 3 / 2),
    inQuint: (t) => t ** 5,
    outQuint: (t) => 1 - (1 - t) ** 5,
    inOutQuint: (t) => (t < 0.5 ? 16 * t ** 5 : 1 - 16 * (1 - t) ** 5),
    inExpo: (t) => (t <= 0 ? 0 : 2 ** (10 * t - 10)),
    outExpo: (t) => (t >= 1 ? 1 : 1 - 2 ** (-10 * t)),
    inBack: (t) => 2.70158 * t ** 3 - 1.70158 * t ** 2,
    outBack: (t) => 1 + 2.70158 * (t - 1) ** 3 + 1.70158 * (t - 1) ** 2,
    outElastic: (t) => (t <= 0 ? 0 : t >= 1 ? 1 : 2 ** (-10 * t) * Math.sin((t * 10 - 0.75) * 2.0944) + 1),
  };
  const clamp = (x, lo = 0, hi = 1) => Math.min(hi, Math.max(lo, x));
  const lerp = (a, b, t) => (typeof a === 'number' ? a + (b - a) * t : a.map((v, i) => v + (b[i] - v) * t));
  const remap = (x, a, b, c, d) => c + (d - c) * clamp((x - a) / (b - a));

  // CSS cubic-bezier(x1, y1, x2, y2) as an ease name (ADR-060). director.py's `bezier` does
  // the same operations in the same order, so Python's speed math gets the page's doubles.
  // Newton from t = u (8 steps), bisection where the slope is too flat for it.
  function bezier(x1, y1, x2, y2, u) {
    const cx = 3 * x1, bx = 3 * (x2 - x1) - cx, ax = 1 - cx - bx;
    const cy = 3 * y1, by = 3 * (y2 - y1) - cy, ay = 1 - cy - by;
    let t = u;
    for (let i = 0; i < 8; i++) {
      const x = ((ax * t + bx) * t + cx) * t - u;
      if (Math.abs(x) < 1e-12) return ((ay * t + by) * t + cy) * t;
      const d = (3 * ax * t + 2 * bx) * t + cx;
      if (Math.abs(d) < 1e-6) break;
      t -= x / d;
    }
    let lo = 0, hi = 1;
    t = u;
    for (let i = 0; i < 60; i++) {
      const x = ((ax * t + bx) * t + cx) * t;
      if (Math.abs(x - u) < 1e-12) break;
      if (x < u) lo = t; else hi = t;
      t = (lo + hi) / 2;
    }
    return ((ay * t + by) * t + cy) * t;
  }
  const NUM = '\\s*(-?\\d*\\.?\\d+(?:[eE][-+]?\\d+)?)\\s*';
  const BEZIER = new RegExp(`^cubic-bezier\\(${NUM},${NUM},${NUM},${NUM}\\)$`);
  const parsedEases = new Map(); // name -> function: parsed once, not per frame
  function easeOf(name = 'linear') {
    if (typeof name === 'function') return name;
    if (Object.hasOwn(ease, name)) return ease[name]; // not ease["toString"]
    let fn = parsedEases.get(name);
    if (!fn) {
      const [x1, y1, x2, y2] = (BEZIER.exec(name) ?? []).slice(1).map(Number);
      if (!(x1 >= 0 && x1 <= 1 && x2 >= 0 && x2 <= 1)) throw new Error(`no ease "${name}" (known: ${Object.keys(ease).join(', ')}, cubic-bezier(x1, y1, x2, y2) with x1 and x2 in 0..1)`);
      fn = (u) => bezier(x1, y1, x2, y2, u);
      parsedEases.set(name, fn);
    }
    return fn;
  }

  // key(f, [[frame, value, ease?], ...]): keyframes. The ease names the move ARRIVING at its
  // stop, so [30, 1, 'outExpo'] reads "decelerate into 1 by frame 30". An ease is a name in
  // `ease` or 'cubic-bezier(x1, y1, x2, y2)' as in CSS (x1, x2 in 0..1), or a
  // function; an unknown name throws with the list.
  function key(f, stops) {
    if (f <= stops[0][0]) return stops[0][1];
    const last = stops[stops.length - 1];
    if (f >= last[0]) return last[1];
    let lo = 0, hi = stops.length - 1; // invariant: stops[lo][0] <= f < stops[hi][0]
    while (hi - lo > 1) {
      const mid = (lo + hi) >> 1;
      if (stops[mid][0] <= f) lo = mid; else hi = mid;
    }
    const [fa, va] = stops[lo], [fb, vb, name] = stops[hi];
    return lerp(va, vb, easeOf(name)((f - fa) / (fb - fa)));
  }

  return Object.freeze({ ease, clamp, lerp, remap, key });
})();
