// Kinetix runtime: the SDK an edit.html is written against. Served at /kinetix.js.
//
// An edit is ordinary HTML + CSS + JS + GLSL. Each frame, the author's scene callbacks run
// and issue draw commands (immediate mode); the runtime records them, then executes them
// on one WebGL2 canvas. Three things fall out of recording commands instead of drawing
// directly:
//   1. Determinism: a frame is whatever its commands say. Nothing else can leak in.
//   2. Async stays out of author code: video decode and DOM snapshots are resolved by the
//      runtime between "record" and "execute", so callbacks are plain synchronous code.
//   3. Exact dirty-segment caching for arbitrary code: a segment's cache key is the hash
//      of its frames' command streams (shader text, uniform values, which source frame,
//      the DOM's content). Change one easing constant and only the segments whose commands
//      changed re-render. No declared dependencies, no source-file hashing.
//
// The contract an edit must keep: a scene callback is a pure function of its frame.
//
// The runtime owns time, so ordinary web animation code is frame-exact too: CSS
// @keyframes/transitions and element.animate() are paused and seeked to the frame, a GSAP
// global timeline is driven to the frame, and performance.now(), Date.now(),
// requestAnimationFrame and Math.random() are virtual (the clock reads the frame being
// rendered, rAF callbacks run once per rendered frame, random is reseeded per frame).
// Everything seekable (scene callbacks, CSS, WAAPI, GSAP) can be rendered in any order;
// code that accumulates state in rAF callbacks is exact only when rendered from frame 0.
(() => {
  'use strict';

  // three.js by its documented names (ADR-119): `import * as THREE from 'three'` and
  // 'three/addons/...' resolve to the pinned copies under /lib. Inserted while this classic
  // script runs, before any module script of the edit starts loading (a later map is
  // ignored). An edit that brings its own import map keeps it.
  if (document.currentScript && !document.querySelector('script[type="importmap"]')) {
    const map = document.createElement('script');
    map.type = 'importmap';
    map.textContent = JSON.stringify({ imports: { three: '/lib/three.module.min.js', 'three/addons/': '/lib/three/addons/' } });
    document.currentScript.after(map);
  }

  // Errors the edit's own scripts throw, kept for hosts (the Studio shows them on the
  // picture): a script that stops before Kinetix.edit() leaves no __kinetix to ask.
  const thrown = window.__kinetixErrors = [];
  // The server writes its token here as it serves this file: an upload says it (ADR-111).
  const SINK = { 'X-Kinetix-Token': '%%KX_TOKEN%%' };
  window.addEventListener('error', (e) => thrown.push(String((e.error && e.error.stack)
    || `${e.message} (${e.filename}:${e.lineno})`)));
  window.addEventListener('unhandledrejection', (e) => thrown.push(String((e.reason && e.reason.stack) || e.reason)));

  // ---- time: the runtime owns the clock --------------------------------------------------
  // Installed the moment this script runs, i.e. before any library the edit loads after it:
  // a GSAP timeline or a Lottie player created at load sees time 0, not page-load jitter.
  const real = {
    now: performance.now.bind(performance),
    raf: window.requestAnimationFrame.bind(window),
    timeout: window.setTimeout.bind(window),
    interval: window.setInterval.bind(window),
    clear: window.clearTimeout.bind(window),
    Date: window.Date,
  };
  const EPOCH_MS = Date.UTC(2026, 0, 1);
  const clock = { ms: 0, frame: 0, planning: false };
  let rafQueue = new Map(), rafId = 0, seed = 0x2545f491;
  performance.now = () => clock.ms;
  const today = () => EPOCH_MS + Math.round(clock.ms);
  window.Date = new Proxy(real.Date, { // new Date(), Date() and Date.now() read the frame's clock
    construct: (D, args, as) => Reflect.construct(D, args.length ? args : [today()], as),
    apply: () => new real.Date(today()).toString(),
    get: (D, name) => (name === 'now' ? today : D[name]),
  });
  let pumped = -1; // last frame whose rAF ticks have run
  window.requestAnimationFrame = (callback) => { rafQueue.set(++rafId, callback); return rafId; };
  window.cancelAnimationFrame = (id) => { rafQueue.delete(id); };
  Math.random = () => { // mulberry32: deterministic, and reseeded on every frame
    seed = (seed + 0x6d2b79f5) | 0;
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
  // ---- what a layer's pixels depend on besides its markup --------------------------------
  // Style rules, shadow roots, scroll offsets can change without any markup changing (F-05).
  // Reading them all on every frame would cost more than drawing: the calls that change them
  // are noted instead, so an unchanged page pays a comparison.
  const cssom = { version: 0, live: false }; // live: some code holds a rule's style object
  const roots = new Set(); // every shadow root, open or closed
  const scrolled = new Set(); // elements something has scrolled
  function after(proto, names, note) {
    for (const name of names) {
      const call = proto && proto[name];
      if (typeof call !== 'function') continue;
      proto[name] = function (...args) { const out = call.apply(this, args); note(this, out); return out; };
    }
  }
  function onSet(proto, name, note) {
    const it = proto && Object.getOwnPropertyDescriptor(proto, name);
    if (it && it.set) Object.defineProperty(proto, name, { ...it, set(value) { it.set.call(this, value); note(this); } });
  }
  function onGet(proto, name, note) {
    const it = proto && Object.getOwnPropertyDescriptor(proto, name);
    if (it && it.get) Object.defineProperty(proto, name, { ...it, get() { note(this); return it.get.call(this); } });
  }
  const restyled = (_, out) => {
    cssom.version++;
    if (out && out.then) out.then(() => { cssom.version++; }, () => {}); // sheet.replace()
  };
  const protoOf = (name) => window[name] && window[name].prototype;
  after(protoOf('CSSStyleSheet'), ['insertRule', 'deleteRule', 'addRule', 'removeRule', 'replace', 'replaceSync'], restyled);
  for (const name of ['CSSGroupingRule', 'CSSStyleRule']) after(protoOf(name), ['insertRule', 'deleteRule'], restyled);
  after(protoOf('CSSKeyframesRule'), ['appendRule', 'deleteRule'], restyled);
  onSet(protoOf('CSSStyleRule'), 'selectorText', restyled);
  for (const name of ['CSSStyleRule', 'CSSKeyframeRule', 'CSSNestedDeclarations', 'CSSPageRule']) {
    for (const part of ['style', 'styleMap']) onGet(protoOf(name), part, () => { cssom.live = true; });
  }
  after(Element.prototype, ['attachShadow'], (_, root) => { roots.add(root); });
  const moved = (el) => { scrolled.add(el); };
  after(Element.prototype, ['scroll', 'scrollTo', 'scrollBy'], moved);
  after(Element.prototype, ['scrollIntoView'], (el) => { for (let e = el; e; e = e.parentElement) scrolled.add(e); });
  for (const name of ['scrollTop', 'scrollLeft']) onSet(Element.prototype, name, moved);

  // Timers fire by the frame's clock, like rAF ticks: never while planning, in due order on the
  // way to a frame. Real time is left to a 0 ms timer ("next task") and a pinned library's
  // housekeeping (Lottie polls the load state) while the page loads, and to timers no script of
  // the page asked for (a driving test, devtools).
  const timers = new Map(); // id -> { due, every (0 = once), call, args }
  let timerId = 2 ** 30, settled = false, timersRan = false;
  const SHORTEST_MS = 1;
  function addTimer(call, delay, every, args) {
    const ms = Math.max(0, Number(delay) || 0);
    const { stack } = new Error();
    const hosted = !stack.split(`${location.origin}/`).slice(1).some((frame) => !frame.startsWith('kinetix.js'));
    const housekeeping = hosted || (!settled && ((ms === 0 && !every) || /\/lib\/[^\n]*\.js/.test(stack)));
    if (typeof call !== 'function' || housekeeping) return (every ? real.interval : real.timeout)(call, ms, ...args);
    const id = ++timerId, wait = Math.max(ms, SHORTEST_MS);
    timers.set(id, { due: clock.ms + wait, every: every ? Math.max(wait, 4) : 0, call, args });
    return id;
  }
  const dropTimer = (id) => { if (!timers.delete(id)) real.clear(id); };
  window.setTimeout = (call, delay, ...args) => addTimer(call, delay, false, args);
  window.setInterval = (call, delay, ...args) => addTimer(call, delay, true, args);
  window.clearTimeout = window.clearInterval = dropTimer;
  function fireTimers(until) {
    for (let fired = 0; ; fired++) {
      let id = 0, next = null;
      for (const [i, timer] of timers) if (timer.due <= until && (!next || timer.due < next.due)) { id = i; next = timer; }
      if (!next) return;
      if (fired > 10000) throw new Error(`more than 10000 timers are due by ${until.toFixed(0)} ms: a timer re-arms itself endlessly`);
      clock.ms = Math.max(clock.ms, next.due);
      if (next.every) next.due += next.every; else timers.delete(id);
      timersRan = true;
      next.call(...next.args);
    }
  }
  const born = new WeakMap(); // Animation -> clock.ms when the runtime first saw it
  let gsapTaken = false, gsapMs = 0; // gsapMs: the time its timelines stand at
  // Move every time source to frame f (at fps rate) before the frame is recorded.
  function setClock(f, rate, planning) {
    clock.frame = f; clock.ms = (f * 1000) / rate; clock.planning = planning;
    // CSS animations/transitions and element.animate(): paused, then seeked. One created
    // later (a class added at frame 120) counts from the frame it appeared on.
    const animations = document.getAnimations();
    for (const root of roots) animations.push(...root.getAnimations());
    for (const animation of animations) {
      if (!born.has(animation)) { born.set(animation, clock.ms); animation.pause(); }
      animation.currentTime = clock.ms - born.get(animation);
    }
    // GSAP: render its root timeline at exactly this time (works backwards too; its own
    // ticker would smooth "lag" and refuse to run time backwards).
    const gsap = window.gsap;
    if (gsap && gsap.updateRoot && gsap.ticker) {
      if (!gsapTaken) {
        // The root drops finished children by default: an export plans every frame first,
        // then renders from frame 0, and a dropped tween could never be rewound. Its ticker
        // is put to sleep: it would otherwise count as rAF-driven (stateful) code.
        gsap.globalTimeline.autoRemoveChildren = false;
        gsap.ticker.remove(gsap.updateRoot); gsap.ticker.lagSmoothing(0); gsap.ticker.sleep();
        gsapTaken = true;
      }
      // Backwards goes through 0. Rewound straight to t, a second fromTo() on a property leaves
      // ITS start there instead of the first one's end: after planning, a re-exported segment
      // showed type the full export hides (F-56). From 0, frame t is what playing to it shows.
      if (clock.ms < gsapMs) gsap.updateRoot(0);
      gsapMs = clock.ms;
      gsap.updateRoot(clock.ms / 1000);
      // A timeline made inside a scene wakes the ticker again: an export's second plan (and
      // every scrub) then took the edit for rAF-driven code.
      gsap.ticker.sleep();
    }
    // rAF callbacks are code that carries state from frame to frame (a particle system).
    // They never run while planning, and a render runs every tick since the last one, in
    // order, so frame f sees the same state as a straight run from frame 0.
    if (!planning) {
      for (let g = pumped + 1; g <= f; g++) {
        seed = (Math.imul(g + 1, 0x9e3779b1) ^ 0x2545f491) | 0;
        clock.ms = (Math.max(g - 1, 0) * 1000) / rate;
        fireTimers((g * 1000) / rate);
        clock.ms = (g * 1000) / rate;
        const due = rafQueue; rafQueue = new Map();
        for (const callback of due.values()) callback(clock.ms);
      }
      pumped = Math.max(pumped, f);
      clock.ms = (f * 1000) / rate;
    }
    seed = (Math.imul(f + 1, 0x9e3779b1) ^ 0x2545f491) | 0;
  }
  // True when the edit runs rAF-driven code. Planning never runs rAF ticks and every
  // export / render_frames opens a freshly loaded page, so renders only ever move forward
  // from a clean state. Going backwards cannot un-run code: the live player reloads and
  // replays from frame 0, and the host API refuses (tests/test_preview.py measured the
  // player showing other frames than the export when it did neither).
  // (A live rAF loop always has its next tick queued; GSAP's ticker sleeps after takeover.)
  const stateful = () => rafQueue.size > 0 || timers.size > 0 || timersRan;
  // What an HTML layer looks like beyond its markup: the progress of every animation in it.
  // Progress (not time) so a finished animation stops changing the frame's identity.
  function animationState(animations) {
    let state = '';
    for (const animation of animations) {
      const timing = animation.effect ? animation.effect.getComputedTiming() : null;
      state += timing ? `${timing.progress};${timing.currentIteration}|` : '?|';
    }
    return state;
  }

  // ---- pure helpers (exposed on Kinetix) ----------------------------------------------
  // The keyframe math lives in ease.js (served first, in this very file): the Studio's curve
  // editor runs the same functions without running an edit's code (ADR-111).
  const { ease, clamp, lerp, remap, key } = window.KinetixEase;

  // Deterministic noise in [0, 1): same inputs, same value, on every machine and run.
  function random(...seed) {
    let h = 1779033703;
    for (const s of seed) { // a word is a seed too: 'leaf' * 1000 was NaN, so every word gave the same numbers
      const n = typeof s === 'string' ? hash53(s) : Math.round(s * 1000);
      if (Number.isNaN(n)) throw new Error(`K.random: ${shown(s)} is not a seed (numbers and words are)`);
      h = Math.imul(h ^ n, 3432918353); h = (h << 13) | (h >>> 19);
    }
    h = Math.imul(h ^ (h >>> 16), 2246822507); h = Math.imul(h ^ (h >>> 13), 3266489909);
    return ((h ^= h >>> 16) >>> 0) / 4294967296;
  }

  // Envelope for hits: 1 on a hit frame, falling to 0 over `tail` frames (curve `power`),
  // 0 before it. `hits` must be sorted (analyze output is). Binary search, so a 20-minute
  // beat list costs the same as three hits.
  function pulse(f, hits, tail = 12, power = 3) {
    let lo = 0, hi = hits.length; // first hit strictly after f
    while (lo < hi) { const mid = (lo + hi) >> 1; if (hits[mid] <= f) lo = mid + 1; else hi = mid; }
    if (lo === 0) return 0;
    const since = f - hits[lo - 1];
    return since < tail ? (1 - since / tail) ** power : 0;
  }

  // Where f sits in a sorted beat list: { index (-1 before the first), phase 0..1 through
  // the current beat, since / until (frames to the last / next beat), length }. Drive
  // anything rhythmic: scale = 1 + 0.04 * (1 - beat.phase) ** 3 pumps on every beat.
  function beat(f, beats) {
    let lo = 0, hi = beats.length; // first beat strictly after f
    while (lo < hi) { const mid = (lo + hi) >> 1; if (beats[mid] <= f) lo = mid + 1; else hi = mid; }
    const prev = lo > 0 ? beats[lo - 1] : null, next = lo < beats.length ? beats[lo] : null;
    const length = prev !== null && next !== null ? next - prev
      : beats.length > 1 ? (beats[beats.length - 1] - beats[0]) / (beats.length - 1) : Infinity;
    const since = prev === null ? Infinity : f - prev;
    return { index: lo - 1, phase: prev === null ? 0 : Math.min(since / length, 1), since,
      until: next === null ? Infinity : next - f, length };
  }

  // The caption on screen at `t` seconds, from the `captions` capability's phrases (times
  // in the same clock as t: add your offset). null between phrases. Each word: text,
  // state 'past' | 'active' | 'future', p (0..1 through the word).
  // in / out: seconds since the phrase appeared / until it goes (drive entrances and exits).
  function caption(t, phrases) {
    let lo = 0, hi = phrases.length; // first phrase starting after t
    while (lo < hi) { const mid = (lo + hi) >> 1; if (phrases[mid].start_s <= t) lo = mid + 1; else hi = mid; }
    const phrase = phrases[lo - 1];
    if (!phrase || t >= phrase.until_s) return null;
    const words = phrase.words.map((w) => ({
      text: w.text,
      state: t >= w.end_s ? 'past' : t >= w.start_s ? 'active' : 'future',
      p: clamp((t - w.start_s) / Math.max(w.end_s - w.start_s, 1e-3)),
    }));
    return { index: lo - 1, text: phrase.text, words, in: t - phrase.start_s, out: phrase.until_s - t };
  }

  // Write a caption into an element as <span class="w" data-state=... data-w=...> words,
  // with --p per word and --in, --out on the element, so the whole design is CSS (weight/
  // width axes on [data-state=active], transforms from calc(var(--in))). data-w is the word
  // lowercased without punctuation: emphasise by meaning with .w[data-w="faster"]. Drive
  // motion from these variables, not CSS animations on inserted spans: those would start
  // when the span is created, which differs between render orders. Values are rounded to
  // 1/100 so an unchanged caption is the same markup (a cached layer).
  const esc = (text) => text.replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]);
  const r2 = (x) => Math.round(x * 100) / 100;
  function captionInto(el, cap) {
    if (!cap) { // only what this function wrote: the author's own inline styles stay
      if (el.innerHTML) el.innerHTML = '';
      el.style.removeProperty('--in'); el.style.removeProperty('--out');
      return;
    }
    el.style.setProperty('--in', r2(Math.min(cap.in, 9)));
    el.style.setProperty('--out', r2(Math.min(cap.out, 9)));
    const html = cap.words.map((w, i) => `<span class="w" data-i="${i}" data-state="${w.state}" `
      + `data-w="${esc(w.text.toLowerCase().replace(/[^\p{L}\p{N}']+/gu, ''))}" `
      + `style="--p:${r2(w.p)}">${esc(w.text)}</span>`).join(' ');
    if (el.innerHTML !== html) el.innerHTML = html;
  }

  // Camera-shake offset [dx, dy] in pixels: smooth value noise (not per-frame jitter, which
  // reads as a glitch), `amount` px peak, `speed` = noise cycles per frame. 0.18 is ~11 Hz
  // at 60 fps, the range real impact shake lives in; 0.35 already reads as vibration.
  // Multiply amount by a pulse() for an impulse that decays into stillness.
  function shake(f, amount, seed = 0, speed = 0.18) {
    const x = f * speed, i = Math.floor(x), t = x - i, s = t * t * (3 - 2 * t);
    const axis = (k) => {
      const a = random(i, seed, k) * 2 - 1, b = random(i + 1, seed, k) * 2 - 1;
      return (a + (b - a) * s) * amount;
    };
    return [axis(1), axis(2)];
  }

  // Edit frame for a frame of a clip at another rate (analyze reports clip frames).
  const toFrame = (clipFrame, clipFps, editFps) => Math.round((clipFrame * editFps) / clipFps);

  // cyrb53: a fast 53-bit string hash. Two seeds are chained for the segment keys below.
  function hash53(text, seed = 0) {
    let h1 = 0xdeadbeef ^ seed, h2 = 0x41c6ce57 ^ seed;
    for (let i = 0; i < text.length; i++) {
      const c = text.charCodeAt(i);
      h1 = Math.imul(h1 ^ c, 2654435761); h2 = Math.imul(h2 ^ c, 1597334677);
    }
    h1 = Math.imul(h1 ^ (h1 >>> 16), 2246822507) ^ Math.imul(h2 ^ (h2 >>> 13), 3266489909);
    h2 = Math.imul(h2 ^ (h2 >>> 16), 2246822507) ^ Math.imul(h1 ^ (h1 >>> 13), 3266489909);
    return 4294967296 * (2097151 & h2) + (h1 >>> 0);
  }

  // ---- a wrong word is an error (F-12): nothing an author passes is ignored or guessed ------
  const shown = (v) => (typeof v === 'string' ? JSON.stringify(v) : Array.isArray(v) ? `[${v.map(shown).join(', ')}]`
    : v && typeof v === 'object' ? `{${Object.keys(v).join(', ')}}` : String(v));
  const finite = (v) => typeof v === 'number' && Number.isFinite(v);
  const NUMBER = [finite, 'a finite number'];
  const OBJECT = [(v) => typeof v === 'object' && !Array.isArray(v), 'an object'];
  const oneOf = (...names) => [(v) => names.includes(v), names.map((n) => `'${n}'`).join(', ')];
  const isKey = (v) => (Array.isArray(v) ? v.every(isKey) : typeof v === 'number' ? !Number.isNaN(v) : typeof v === 'string' || typeof v === 'boolean');
  // Every name in `given` is one of `known` and holds what it says; undefined and null are "not given".
  function check(call, given, known) {
    for (const name in given) {
      const rule = known[name];
      if (!rule) throw new Error(`${call}: unknown option "${name}" (known: ${Object.keys(known).join(', ')})`);
      const v = given[name];
      if (v !== undefined && v !== null && !rule[0](v)) throw new Error(`${call}: ${name} is ${shown(v)}, expected ${rule[1]}`);
    }
  }

  let created = false;

  function edit(config) {
    if (created) throw new Error('Kinetix.edit() may be called once per page');
    check('Kinetix.edit', config, {
      size: [(v) => Array.isArray(v) && v.length === 2 && v.every((n) => Number.isInteger(n) && n > 0), '[width, height] in whole pixels'],
      fps: [(v) => (Array.isArray(v) ? v.length === 2 && v.every((n) => Number.isInteger(n) && n > 0) : finite(v) && v > 0), 'frames per second, or [numerator, denominator]'],
      frames: [(v) => Number.isInteger(v) && v > 0, 'a positive integer'],
    });
    created = true;
    const [WIDTH, HEIGHT] = config.size;
    const FPS = Array.isArray(config.fps) ? config.fps : [config.fps, 1];
    const RATE = FPS[0] / FPS[1];
    const FRAMES = config.frames;
    if (!(WIDTH % 2 === 0 && HEIGHT % 2 === 0)) {
      // H.264 4:2:0 halves chroma both ways: odd sizes cannot be encoded. Name the fix exactly.
      const down = [WIDTH - (WIDTH % 2), HEIGHT - (HEIGHT % 2)], up = [WIDTH + (WIDTH % 2), HEIGHT + (HEIGHT % 2)];
      throw new Error(`size [${WIDTH}, ${HEIGHT}] must be even (H.264 4:2:0): use size: [${down}] or [${up}] in Kinetix.edit`);
    }
    if (!Number.isInteger(FRAMES) || FRAMES <= 0) throw new Error('frames must be a positive integer');

    // ---- page scaffolding: the author writes content, never the stage or the player ---
    const style = document.createElement('style');
    style.textContent = `
      html, body { margin: 0; height: 100%; background: #0b0b0c; overflow: hidden; }
      #k-fit { position: fixed; inset: 0 0 44px 0; overflow: hidden; }
      #k-stage { position: absolute; left: 50%; top: 50%; width: ${WIDTH}px; height: ${HEIGHT}px;
        transform-origin: center; }
      #k-bar { position: fixed; left: 0; right: 0; bottom: 0; height: 44px; display: flex; gap: 14px;
        align-items: center; padding: 0 14px; color: #c9c9c4; background: #0b0b0c;
        font: 12px/1 ui-monospace, "Cascadia Mono", Menlo, monospace; }
      #k-scrub { flex: 1; accent-color: #c9c9c4; }
      #k-toggle { all: unset; cursor: pointer; width: 5ch; }
      #k-readout { white-space: pre; font-variant-numeric: tabular-nums; }
      #k-error { position: fixed; left: 14px; top: 14px; right: 14px; color: #ff8a6b; white-space: pre-wrap;
        font: 13px/1.4 ui-monospace, monospace; pointer-events: none; }
      #k-strict { position: fixed; left: 14px; right: 14px; bottom: 58px; padding: 10px 14px; color: #1a0d00;
        background: #ffb454; font: 13px/1.4 ui-monospace, monospace; pointer-events: none; }`;
    document.head.append(style);
    const fit = document.createElement('div'); fit.id = 'k-fit';
    const canvas = document.createElement('canvas');
    canvas.id = 'k-stage'; canvas.width = WIDTH; canvas.height = HEIGHT;
    // content="drawable": children are laid out (so CSS works on them) but painted INTO the
    // canvas by us instead of onto the page. This is what makes live DOM a texture.
    canvas.setAttribute('content', 'drawable');
    fit.append(canvas);
    const bar = document.createElement('div'); bar.id = 'k-bar';
    bar.innerHTML = '<button id="k-toggle">play</button><input id="k-scrub" type="range" min="0" value="0" step="1"><span id="k-readout"></span>';
    const errorBox = document.createElement('div'); errorBox.id = 'k-error';
    const strictBox = document.createElement('div'); strictBox.id = 'k-strict'; strictBox.hidden = true;
    // The canvas keeps its true pixel size in layout (DOM snapshots depend on it) and is
    // only visually scaled to fit the window.
    const refit = () => {
      const s = Math.min(fit.clientWidth / WIDTH, fit.clientHeight / HEIGHT, 1);
      // Centred by translate, not grid centring: a stage wider than the window grew its
      // grid track and scaled about a centre off to the right (any window under 1920 px).
      canvas.style.transform = `translate(-50%, -50%) scale(${s})`;
    };
    // A script in <head>, or a page with no body markup, runs before <body> exists; the
    // stage is mounted once the document is parsed. DOM layers wait for this (see ready).
    const mounted = new Promise((resolve) => {
      const mount = () => {
        document.body.append(fit, bar, errorBox, strictBox);
        new ResizeObserver(refit).observe(fit); refit();
        resolve();
      };
      if (document.body) mount();
      else document.addEventListener('DOMContentLoaded', mount, { once: true });
    });

    const gl = canvas.getContext('webgl2', { alpha: false, antialias: false, premultipliedAlpha: true });
    // A software rasteriser (no usable GPU, or KINETIX_BROWSER_ARGS=--disable-gpu): correct
    // pixels, but every shader runs per pixel on the CPU. Exports say so (see exportSegments).
    const RENDERER = (() => {
      const info = gl && gl.getExtension('WEBGL_debug_renderer_info');
      return String(gl ? gl.getParameter(info ? info.UNMASKED_RENDERER_WEBGL : gl.RENDERER) : 'none');
    })();
    const SOFTWARE_GL = /swiftshader|llvmpipe|software|basic render/i.test(RENDERER);
    if (!gl) throw new Error('WebGL2 is not available');
    // A GPU reset (driver crash, TDR, sleep) turns every later GL call into a silent no-op: an
    // export went black from there on and succeeded (F-02). Nothing may deliver a frame drawn
    // on a lost context: renderFrame, every segment's end and every read-back check this.
    canvas.addEventListener('webglcontextlost', (event) => {
      event.preventDefault();
      errorBox.textContent = 'the GPU was reset (WebGL context lost): reload the page';
    });
    function gpuAlive(f) {
      if (!gl.isContextLost()) return;
      const error = new Error(`the GPU was reset (WebGL context lost) at frame ${f}`);
      error.gpuReset = f;
      throw error;
    }
    // isContextLost() only knows what the GPU process has already reported; getError() is a
    // round trip, so a loss at any earlier draw or capture is known once it returns.
    function gpuConfirmed(f) { gl.getError(); gpuAlive(f); }
    const HTML_IN_CANVAS = typeof gl.texElementSubImage2D === 'function' && typeof canvas.requestPaint === 'function';
    // Without HTML-in-Canvas a canvas's children are fallback content and get no layout:
    // every layer measured 0x0 and its frame failed (any browser but the export's Chrome,
    // e.g. a plain preview or the Studio, B1). They live in an invisible box the canvas's
    // size instead: laid out exactly as inside the canvas, never painted on the page.
    const offstage = document.createElement('div');
    offstage.style.cssText = `position: fixed; left: 0; top: 0; width: ${WIDTH}px; height: ${HEIGHT}px; `
      + 'visibility: hidden; pointer-events: none; overflow: hidden; z-index: -1;';
    if (!HTML_IN_CANVAS) fit.append(offstage);

    // ---- GPU plumbing ------------------------------------------------------------------
    const VERTEX = `#version 300 es
      in vec2 corner;         // unit quad, -1..1; (-1,-1) is the quad's TOP-left
      uniform mat3 toClip;    // corner -> clip (x, y, w): affine in 2D, a homography in 3D
      out vec2 uv;            // 0..1 across the quad, origin top-left (perspective-correct)
      // The frame position times w, and w: divided per pixel it is linear on the screen,
      // as screen must be, under a perspective quad too. In 2D w = 1 and nothing changes.
      out vec3 kxScreen;
      void main() {
        uv = corner * 0.5 + 0.5;
        vec3 c = toClip * vec3(corner, 1.0);
        kxScreen = vec3(c.x * 0.5 + 0.5 * c.z, 0.5 * c.z - c.y * 0.5, c.z);
        // z 0 with w <= 0 is clipped: what is behind the camera is never drawn.
        gl_Position = vec4(c.xy, 0.0, c.z);
      }`;
    // What every fragment shader gets. Authors write only `vec4 pixel(vec2 uv)` and return
    // PREMULTIPLIED colour; tex() is the one correct way to read the source (it applies the
    // fit and hides that render targets are stored bottom-up while uploads are top-down).
    const HEAD = `#version 300 es
      precision highp float;
      in vec2 uv; in vec3 kxScreen;
      #define screen (kxScreen.xy / kxScreen.z)
      uniform float kxShade; // 1 = lit; a 3D layer's { shade } darkens it as it turns away
      uniform sampler2D src; uniform bool srcFlip; uniform vec2 srcScale;
      uniform sampler2D srcNext; uniform float srcMix; // fractional source frame: the next one
      // The flow pass's frame for this pair (kinetix flow): four quadrants, F01.x F01.y over
      // F10.x F10.y, sqrt-companded codes 0..254 around 127, |flow| <= 256 quadrant px.
      // srcFlowPx = one quadrant's size in px; x = 0 means no flow (plain blend).
      uniform sampler2D srcFlow; uniform vec2 srcFlowPx;
      uniform float frame; uniform float time; uniform float opacity; uniform vec2 resolution;
      out vec4 outColor;
      vec2 srcFlowAt(vec2 q, float row) { // flow at q in source uv units; row 0 = F01, 0.5 = F10
        vec2 edge = 0.25 / srcFlowPx; // half a texel of the whole flow frame: no quadrant bleed
        vec2 p = clamp(q * 0.5, edge, 0.5 - edge) + vec2(0.0, row);
        vec2 v = vec2(texture(srcFlow, p).r, texture(srcFlow, p + vec2(0.5, 0.0)).r) * (255.0 / 127.0) - 1.0;
        return sign(v) * v * v * (256.0 / srcFlowPx);
      }
      vec4 tex(vec2 p) {
        vec2 q = 0.5 + (p - 0.5) * srcScale;
        if (any(lessThan(q, vec2(0.0))) || any(greaterThan(q, vec2(1.0)))) return vec4(0.0);
        if (srcFlip) q.y = 1.0 - q.y;
        // Uniform branches: free when the draw is on a whole frame (srcMix = 0).
        if (srcMix > 0.0 && srcFlowPx.x > 0.0) {
          // Warp both neighbours to time t with both flows read at the target pixel (Super
          // SloMo's linear approximation; a fragment shader cannot splat forward). Measured on
          // real 50 fps footage vs plain blending: +2.8 to +5.6 dB (bench/flow_spike.py).
          float t = srcMix;
          vec2 f01 = srcFlowAt(q, 0.0), f10 = srcFlowAt(q, 0.5);
          vec2 t0 = -(1.0 - t) * t * f01 + t * t * f10;
          vec2 t1 = (1.0 - t) * (1.0 - t) * f01 - t * (1.0 - t) * f10;
          vec4 warped = mix(texture(src, q + t0), texture(srcNext, q + t1), t);
          // Where forward and backward flow disagree (occlusion, water, flashes) the warp is
          // a guess: fade to the blend. Tolerance 2 px + half the motion, in quadrant px: the
          // best setting tried: +0.1 to +0.25 dB on park_joy and ducks, -0.03 on old_town_cross.
          vec2 e0 = (f01 + srcFlowAt(q + f01, 0.5)) * srcFlowPx, e1 = (f10 + srcFlowAt(q + f10, 0.0)) * srcFlowPx;
          float err = max(length(e0) / (1.0 + 0.5 * length(f01 * srcFlowPx)), length(e1) / (1.0 + 0.5 * length(f10 * srcFlowPx)));
          return mix(mix(texture(src, q), texture(srcNext, q), t), warped, clamp(1.0 - err / 2.0, 0.0, 1.0));
        }
        vec4 c = texture(src, q);
        return srcMix > 0.0 ? mix(c, texture(srcNext, q), srcMix) : c;
      }
      // tex() with coordinates held inside the picture. Use it for anything that samples
      // around the pixel (blurs, splits, glows): past the edge tex() is transparent, which
      // darkens or tints the border.
      vec4 texc(vec2 p) { return tex(clamp(p, 0.5 / resolution, 1.0 - 0.5 / resolution)); }
      // An extra texture passed with { textures: { name: ... } }, declared by the author as
      // "uniform sampler2D name;", read with the same fit as tex(): a matte of the same
      // clip lines up pixel for pixel with the clip.
      vec4 texOf(sampler2D s, vec2 p) {
        vec2 q = 0.5 + (p - 0.5) * srcScale;
        if (any(lessThan(q, vec2(0.0))) || any(greaterThan(q, vec2(1.0)))) return vec4(0.0);
        return texture(s, q);
      }`;
    const TAIL = `
      void main() { vec4 c = pixel(uv); outColor = vec4(c.rgb * kxShade, c.a) * opacity; }`;
    // Motion blur (draw option motionBlur): the quad covers where the layer is AND where it
    // was during the shutter; each pixel averages the author's own pixel() at the layer
    // positions that passed over it. kxNow / kxPrev map the covering quad's uv to the layer's
    // uv now and at the shutter's open (frame f - shutter); pixels off the layer add nothing.
    const BLUR_TAIL = `
      uniform mat3 kxNow; uniform mat3 kxPrev; uniform int kxTaps;
      void main() {
        vec3 a3 = kxNow * vec3(uv, 1.0), b3 = kxPrev * vec3(uv, 1.0); // homogeneous in 3D
        vec2 a = a3.xy / a3.z, b = b3.xy / b3.z;
        vec4 sum = vec4(0.0);
        for (int i = 0; i < 64; i++) {
          if (i >= kxTaps) break;
          vec2 p = mix(a, b, (float(i) + 0.5) / float(kxTaps));
          if (all(greaterThanEqual(p, vec2(0.0))) && all(lessThanEqual(p, vec2(1.0)))) sum += pixel(p);
        }
        sum /= float(kxTaps);
        outColor = vec4(sum.rgb * kxShade, sum.a) * opacity;
      }`;
    const PASS_THROUGH = 'vec4 pixel(vec2 uv) { return tex(uv); }';

    // Linking a program blocks the page for as long as the driver compiles (one ANGLE link of
    // a showcase shader took 20-30 s), but only when its status is read. So programs are
    // STARTED without reading anything (the driver compiles them all at once, on its own
    // threads) and read when first needed (ADR-103). Never polled: a program whose
    // COMPLETION_STATUS_KHR is polled until it is done is not written to Chrome's disk cache
    // (measured on 158: 24 s again in every process, 0.1 s when LINK_STATUS alone waits;
    // bench/v11_11_spike.py).
    const programs = new Map(); // tail + shader source -> { program, shaders, source, linked, locations }
    const programId = (source, tail) => (tail === TAIL ? '' : 'blur:') + source;
    function startProgram(source, tail = TAIL) {
      const id = programId(source, tail);
      let entry = programs.get(id);
      if (entry) return entry;
      const program = gl.createProgram();
      const shaders = [[gl.VERTEX_SHADER, VERTEX], [gl.FRAGMENT_SHADER, HEAD + source + tail]].map(([type, text]) => {
        const shader = gl.createShader(type);
        gl.shaderSource(shader, text); gl.compileShader(shader);
        gl.attachShader(program, shader);
        return shader;
      });
      gl.bindAttribLocation(program, 0, 'corner');
      gl.linkProgram(program);
      entry = { program, shaders, source, linked: false, locations: new Map(), given: new Set(), bound: new Set() };
      programs.set(id, entry);
      return entry;
    }
    function finishProgram(entry) { // blocks until the driver is done
      if (entry.linked) return entry;
      if (!gl.getProgramParameter(entry.program, gl.LINK_STATUS)) {
        const bad = entry.shaders.find((shader) => !gl.getShaderParameter(shader, gl.COMPILE_STATUS));
        throw new Error(bad ? `GLSL error: ${gl.getShaderInfoLog(bad)}\n--- your shader ---\n${entry.source}`
          : `GLSL link error: ${gl.getProgramInfoLog(entry.program)}\n--- your shader ---\n${entry.source}`);
      }
      for (const shader of entry.shaders) gl.deleteShader(shader);
      entry.linked = true;
      return entry;
    }
    const programFor = (source, tail = TAIL) => finishProgram(startProgram(source, tail));
    const locate = (entry, name) => {
      if (!entry.locations.has(name)) entry.locations.set(name, gl.getUniformLocation(entry.program, name));
      return entry.locations.get(name);
    };

    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), gl.STATIC_DRAW);
    gl.enableVertexAttribArray(0);
    gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);
    gl.enable(gl.BLEND);

    function newTexture() {
      const texture = gl.createTexture();
      gl.bindTexture(gl.TEXTURE_2D, texture);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
      return texture;
    }
    // Everything composited is premultiplied (BLENDS, HEAD), but an upload is converted to
    // STRAIGHT alpha unless told otherwise: every translucent DOM or canvas pixel was drawn at
    // full colour (rgba(255,90,20,.25) on black gave (255,92,20), truth (64,23,5); F-01).
    // Never for video: it is opaque, and the flag would take it off the GPU-copy path.
    function uploading(texture, premultiply) {
      gl.bindTexture(gl.TEXTURE_2D, texture);
      gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, premultiply);
    }
    // Two full-frame targets. Draws accumulate in one; a post pass reads it and writes the
    // other, then they swap. The canvas itself is only written once, at the end.
    const targets = [0, 1].map(() => {
      const texture = newTexture();
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA8, WIDTH, HEIGHT, 0, gl.RGBA, gl.UNSIGNED_BYTE, null);
      const fbo = gl.createFramebuffer();
      gl.bindFramebuffer(gl.FRAMEBUFFER, fbo);
      gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, texture, 0);
      return { texture, fbo };
    });

    const BLENDS = { // all for premultiplied colour
      normal: [gl.ONE, gl.ONE_MINUS_SRC_ALPHA],
      add: [gl.ONE, gl.ONE],
      screen: [gl.ONE, gl.ONE_MINUS_SRC_COLOR],
      multiply: [gl.DST_COLOR, gl.ONE_MINUS_SRC_ALPHA],
    };

    // Layer space is pixels, origin top-left, y down. Column-major mat3 for GLSL.
    function toClip(x, y, w, h, scale, rotationDeg) {
      const r = (rotationDeg * Math.PI) / 180, cos = Math.cos(r), sin = Math.sin(r);
      const [sx0, sy0] = typeof scale === 'number' ? [scale, scale] : scale;
      const hx = (w / 2) * sx0, hy = (h / 2) * sy0, sx = 2 / WIDTH, sy = -2 / HEIGHT;
      return [cos * hx * sx, sin * hx * sy, 0, -sin * hy * sx, cos * hy * sy, 0, x * sx - 1, y * sy + 1, 1];
    }
    const FULL = toClip(WIDTH / 2, HEIGHT / 2, WIDTH, HEIGHT, 1, 0);

    // ---- 3D: every layer in one camera space (ADR-119) -----------------------------------
    // Space is layer space made deep, as in After Effects: x right, y down (px), z away from
    // the viewer. The default camera sits `zoom` px in front of the frame, aimed at its
    // centre, so a layer at z 0 with no x/y rotation lands exactly where the 2D path puts it.
    // zoom = focal length in px; lens = mm on 36 mm film across the width (AE's default 50).
    const zoomOf = (mm) => (WIDTH * mm) / 36;
    const v3 = { // tiny vector maths on [x, y, z]
      sub: (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]],
      dot: (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2],
      cross: (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]],
      scale: (a, k) => [a[0] * k, a[1] * k, a[2] * k],
      unit: (a) => { const n = Math.hypot(...a); return [a[0] / n, a[1] / n, a[2] / n]; },
    };
    const isTriple = (v) => Array.isArray(v) && v.length === 3 && v.every(finite);
    const CAMERA = {
      pos: [isTriple, '[x, y, z] in px (z < 0 is in front of the frame)'],
      look: [isTriple, '[x, y, z]: the point it aims at'],
      roll: NUMBER, zoom: [(v) => finite(v) && v > 0, 'focal length in px > 0'],
      lens: [(v) => finite(v) && v > 0, 'mm on 36 mm film across the width (50 = the default)'],
    };
    // A camera as plain numbers: what a draw command carries and its hash prints.
    function cameraOf(o = {}) {
      check('camera', o, CAMERA);
      if (o.zoom !== undefined && o.lens !== undefined) throw new Error('camera: give zoom or lens, not both');
      const zoom = o.zoom ?? zoomOf(o.lens ?? 50);
      const pos = o.pos ?? [WIDTH / 2, HEIGHT / 2, -zoom], look = o.look ?? [WIDTH / 2, HEIGHT / 2, 0];
      if (!(Math.hypot(...v3.sub(look, pos)) > 1e-6)) throw new Error(`camera: pos and look are the same point ${shown(pos)}`);
      return { pos, look, roll: o.roll ?? 0, zoom };
    }
    const DEFAULT_CAMERA = cameraOf();
    // The camera's right, down and forward unit vectors. Down is the world's +y made
    // perpendicular to forward (world +z when looking straight up or down); roll turns the
    // picture clockwise, like a layer's rotation.
    function basisOf(cam) {
      const f = v3.unit(v3.sub(cam.look, cam.pos));
      const world = Math.abs(f[1]) > 0.999999 ? [0, 0, 1] : [0, 1, 0];
      const d0 = v3.unit(v3.sub(world, v3.scale(f, v3.dot(world, f)))), r0 = v3.cross(d0, f);
      const a = (cam.roll * Math.PI) / 180, c = Math.cos(a), s = Math.sin(a);
      return { r: v3.sub(v3.scale(r0, c), v3.scale(d0, s)), d: [0, 1, 2].map((i) => d0[i] * c + r0[i] * s), f };
    }
    // Layer rotation R = Rx * Ry * Rz (z turns first), all in degrees, y down: rotation
    // turns clockwise, ry > 0 swings the right edge away, rx > 0 tips the top edge away.
    function rotationOf(rx, ry, rz) {
      const [a, b, g] = [rx, ry, rz].map((d) => (d * Math.PI) / 180);
      const [ca, sa, cb, sb, cg, sg] = [Math.cos(a), Math.sin(a), Math.cos(b), Math.sin(b), Math.cos(g), Math.sin(g)];
      const Rz = [[cg, -sg, 0], [sg, cg, 0], [0, 0, 1]], Ry = [[cb, 0, -sb], [0, 1, 0], [sb, 0, cb]], Rx = [[1, 0, 0], [0, ca, sa], [0, -sa, ca]];
      const mul = (A, B) => A.map((row) => [0, 1, 2].map((j) => row[0] * B[0][j] + row[1] * B[1][j] + row[2] * B[2][j]));
      return mul(Rx, mul(Ry, Rz));
    }
    const applyR = (R, v) => R.map((row) => row[0] * v[0] + row[1] * v[1] + row[2] * v[2]);
    const is3d = (p) => p.z !== undefined || p.rx !== undefined || p.ry !== undefined || p.cam !== undefined;
    // A camera-space point -> homogeneous clip (x, y, w).
    const toClipH = (cam, b, q) => [(2 * cam.zoom / WIDTH) * v3.dot(b.r, q), (-2 * cam.zoom / HEIGHT) * v3.dot(b.d, q), v3.dot(b.f, q)];
    // A layer's pose in space -> its corner->clip homography (column-major mat3), the layer's
    // front normal (it faces -z at rest) and its centre in camera space.
    function pose3(p, w, h) {
      const cam = p.cam || DEFAULT_CAMERA, b = basisOf(cam);
      const [sx, sy] = typeof (p.scale ?? 1) === 'number' ? [p.scale ?? 1, p.scale ?? 1] : p.scale;
      const R = rotationOf(p.rx ?? 0, p.ry ?? 0, p.rotation ?? 0);
      const centre = [p.x ?? WIDTH / 2, p.y ?? HEIGHT / 2, p.z ?? 0], rel = v3.sub(centre, cam.pos);
      const A = toClipH(cam, b, applyR(R, [(w / 2) * sx, 0, 0])), B = toClipH(cam, b, applyR(R, [0, (h / 2) * sy, 0]));
      const C = toClipH(cam, b, rel);
      let m = [...A, ...B, ...C];
      // w = 1 at the centre when it is in front: the 2D path's scale, and the blur box maths.
      if (C[2] > 0) m = m.map((v) => v / C[2]);
      const normal = applyR(R, [0, 0, -1]);
      const toCam = Math.hypot(...rel);
      return { matrix: m, facing: toCam > 0 ? -v3.dot(normal, rel) / toCam : 1, depth: v3.dot(b.f, rel) };
    }
    // A world point -> [x, y] on the frame in px and its depth along the camera (> 0 in front).
    function projectPoint(cam, point) {
      const b = basisOf(cam), q = toClipH(cam, b, v3.sub(point, cam.pos));
      return [(q[0] / q[2] + 1) * WIDTH / 2, (1 - q[1] / q[2]) * HEIGHT / 2, q[2]];
    }

    // GLSL type -> [numbers each, the gl.uniform call]. A sampler is bound by { textures }.
    const UNIFORMS = { float: [1, '1fv'], int: [1, '1iv'], bool: [1, '1iv'], uint: [1, '1uiv'] };
    for (const n of [2, 3, 4]) {
      Object.assign(UNIFORMS, { [`vec${n}`]: [n, `${n}fv`], [`ivec${n}`]: [n, `${n}iv`], [`bvec${n}`]: [n, `${n}iv`],
        [`uvec${n}`]: [n, `${n}uiv`], [`mat${n}`]: [n * n, `Matrix${n}fv`] });
    }
    // name -> { type, size, count } of the uniforms a shader declares (count: array length, 1 for
    // a plain one, 0 when it is an expression).
    function declarations(source) {
      const found = new Map();
      const code = source.replace(/\/\/[^\n]*|\/\*[\s\S]*?\*\//g, ' ');
      for (const [, type, names] of code.matchAll(/\buniform\s+(?:(?:lowp|mediump|highp)\s+)?(\w+)\s+([^;]+);/g)) {
        for (const part of names.split(',')) {
          const m = /^\s*(\w+)\s*(?:\[\s*(\w+)\s*\])?\s*$/.exec(part);
          if (m) found.set(m[1], { type, size: (UNIFORMS[type] || [1])[0], count: m[2] === undefined ? 1 : Number(m[2]) || 0 });
        }
      }
      return found;
    }
    const flatten = (v) => (typeof v === 'number' || typeof v === 'boolean' ? [Number(v)]
      : Array.isArray(v) || ArrayBuffer.isView(v) ? Array.from(v).flatMap(flatten) : [NaN]);
    function checkUniforms(call, sh, uniforms) {
      if (!uniforms) return;
      if (!sh) throw new Error(`${call}: uniforms need a shader to go to: pass { shader }`);
      for (const name in uniforms) {
        const it = sh.declared.get(name), value = uniforms[name];
        if (!it || it.type.includes('sampler')) {
          const known = [...sh.declared].filter(([, d]) => !d.type.includes('sampler')).map(([n]) => n);
          throw new Error(`${call}: the shader has no uniform "${name}"${it ? ' (a sampler: pass it in textures)' : ''} (it declares: ${known.join(', ') || 'none'})`);
        }
        if (it.size === 1 && it.type === 'float' && it.count === 1 && finite(value)) continue; // the common case
        const list = flatten(value), whole = /^(u?int|[iu]vec)/.test(it.type);
        const fits = it.count ? list.length === it.size * it.count : list.length > 0 && list.length % it.size === 0;
        if (!fits || !list.every(whole ? Number.isInteger : Number.isFinite)) {
          throw new Error(`${call}: uniform ${name} is ${shown(value)}, expected ${it.type}${it.count === 1 ? '' : `[${it.count || ''}]`}`);
        }
      }
    }
    // A program keeps its uniforms between draws: one left out would hold whatever the last draw
    // (the last FRAME drawn) gave it. Left out means 0, as in a fresh program.
    function setUniforms(entry, sh, uniforms) {
      for (const name of entry.given) if (!uniforms || !(name in uniforms)) setUniform(entry, sh, name, null);
      for (const name in uniforms) setUniform(entry, sh, name, uniforms[name]);
    }
    function setUniform(entry, sh, name, value) {
      const at = locate(entry, name);
      if (at === null) return; // declared but unused uniforms are optimised away by GLSL
      const it = sh.declared.get(name);
      entry.given.add(name);
      if (it.type === 'float' && typeof value === 'number') { gl.uniform1f(at, value); return; }
      const list = value === null ? new Array(it.size * (it.count || 1)).fill(0) : flatten(value);
      const call = `uniform${UNIFORMS[it.type][1]}`;
      if (it.type.startsWith('mat')) gl[call](at, false, list); else gl[call](at, list);
    }

    // ---- resources -----------------------------------------------------------------------
    let nextId = 0;
    const resources = [];
    const pending = []; // promises that must settle before the edit is ready (asset lookups)
    const audioTracks = [];
    const dataSources = []; // k.data files: what a canvas draws from them, its key must say

    // Video: the proxy (proxy.py) is a raw H.264 stream with a keyframe every few frames and
    // an index of frame offsets and keyframes. Frame k decodes from the keyframe at or before
    // it: one Range request, a few in-order decodes (ADR-044).
    const BLOCK_FRAMES = 32, MAX_BLOCKS = 6, POOL = 4;
    let loaded = false; // set once the edit is ready: resources declared later never load
    const declareFirst = (call) => {
      if (loaded) throw new Error(`${call} was called after the edit started: declare clips, audio and data at the top `
        + 'of the script (const clip = k.video(...)), then use them inside scenes');
    };
    function video(src) {
      declareFirst(`k.video('${src}')`);
      const resource = { kind: 'video', id: nextId++, src, asset: null, pool: [], naturalSize: [WIDTH, HEIGHT] };
      resources.push(resource);
      pending.push(fetch(`/__kinetix/asset?src=${encodeURIComponent(src)}&height=${HEIGHT}`).then(async (response) => {
        if (!response.ok) throw new Error(`video ${src}: ${await response.text()}`);
        const asset = await response.json();
        resource.asset = asset;
        resource.naturalSize = [asset.width, asset.height];
        resource.fps = asset.fps[0] / asset.fps[1];
        resource.frames = asset.offsets.length;
        const keys = asset.keys, isKey = new Set(keys);
        const keyBefore = (k) => { // binary search: the last keyframe <= k
          let lo = 0, hi = keys.length;
          while (hi - lo > 1) { const mid = (lo + hi) >> 1; if (keys[mid] <= k) lo = mid; else hi = mid; }
          return keys[lo];
        };
        const blocks = new Map(); // block number -> Promise<{ bytes, base }>, oldest first
        const end = (k) => (k + 1 < asset.offsets.length ? asset.offsets[k + 1] : asset.size);
        const block = (number) => {
          if (!blocks.has(number)) {
            const first = number * BLOCK_FRAMES, last = Math.min(first + BLOCK_FRAMES, asset.offsets.length) - 1;
            const base = asset.offsets[first];
            blocks.set(number, fetch(asset.url, { headers: { Range: `bytes=${base}-${end(last) - 1}` } })
              .then((r) => { if (!r.ok) throw new Error(`${asset.url}: HTTP ${r.status}`); return r.arrayBuffer(); })
              .then((buffer) => ({ bytes: new Uint8Array(buffer), base })));
            if (blocks.size > MAX_BLOCKS) blocks.delete(blocks.keys().next().value);
          }
          return blocks.get(number);
        };
        // Lookahead decoding. Decoding one frame per flush() costs a round trip to the GPU
        // process per frame, which all tabs share: a 1080p export stalled at ~70 fps however
        // many tabs rendered (bench/bench_parallel.py). Frames are mostly asked for in order,
        // so the decoder is kept LOOKAHEAD chunks ahead and frames are taken as they come out.
        // A backward jump resets it; a forward jump past the next keyframe skips ahead to the
        // keyframe before the target. Frame k is always the k-th decode output (no B-frames):
        // only timing depends on the pipeline, never pixels.
        const LOOKAHEAD = 6, KEEP = 2, STALL_MS = 25;
        const ready = new Map(); // frame -> decoded VideoFrame not yet taken
        const waiting = new Map(); // frame -> { resolve, reject }
        const inFlight = new Set(); // fed to the decoder, not yet output
        let fed = 0, floor = 0, failure = null, decoder = null, queue = Promise.resolve();
        let flushed = false; // after flush() the decoder accepts only a keyframe next
        const open = () => {
          decoder = new VideoDecoder({
            output: (frame) => {
              const k = frame.timestamp;
              inFlight.delete(k);
              // Close what the timeline has already moved past on arrival: a hardware decoder
              // has a small pool of output frames and stops (and flush() never returns) when
              // they are all held. That hung an edit that asked for frame 10 first.
              // A re-decode after a flush can deliver a frame that is already waiting: keep one.
              if (k < floor || ready.has(k)) { frame.close(); return; }
              const waiter = waiting.get(k);
              if (waiter) { waiting.delete(k); waiter.resolve(frame); } else ready.set(k, frame);
            },
            error: (e) => {
              failure = e;
              for (const waiter of waiting.values()) waiter.reject(e);
              waiting.clear();
            },
          });
          // colorSpace overrides what the bitstream says (or does not say): the host read it
          // from the source, so untagged SD is BT.601, not Chrome's BT.709 guess.
          decoder.configure({ codec: asset.codec, optimizeForLatency: true, colorSpace: asset.colorSpace });
        };
        const restart = (k) => {
          if (decoder.state !== 'closed') decoder.close(); // drops in-flight decodes
          for (const frame of ready.values()) frame.close();
          ready.clear(); inFlight.clear();
          failure = null; fed = k; flushed = false;
          open();
        };
        const feed = async (until) => {
          // Chrome refuses a delta chunk after flush(): go back to the keyframe and decode
          // forward again (frames already taken are below the floor and closed on arrival).
          if (flushed && fed < until && !isKey.has(fed)) fed = keyBefore(fed);
          flushed = false;
          for (until = Math.min(until, resource.frames); fed < until; fed++) {
            const { bytes, base } = await block(Math.floor(fed / BLOCK_FRAMES));
            inFlight.add(fed);
            decoder.decode(new EncodedVideoChunk({
              type: isKey.has(fed) ? 'key' : 'delta', timestamp: fed,
              data: bytes.subarray(asset.offsets[fed] - base, end(fed) - base),
            }));
          }
        };
        const take = async (k) => {
          floor = k - KEEP;
          for (const [j, frame] of ready) if (j < floor) { frame.close(); ready.delete(j); }
          if (ready.has(k)) { const frame = ready.get(k); ready.delete(k); return frame; }
          if (failure || (k < fed && !inFlight.has(k))) restart(keyBefore(k));
          // A forward jump feeds from the keyframe before k when that is ahead of the feed;
          // frames before k come out, are below the floor and are closed on arrival.
          if (k > fed && keyBefore(k) > fed) fed = keyBefore(k);
          const got = new Promise((resolve, reject) => waiting.set(k, { resolve, reject }));
          await feed(k + 1 + LOOKAHEAD);
          // A hardware decoder may hold its last frames until more input or a flush: when
          // nothing arrives for STALL_MS, flush to release them.
          while (waiting.has(k)) {
            const stalled = await Promise.race([
              got.then(() => false, () => false),
              new Promise((resolve) => real.timeout(() => resolve(true), STALL_MS)),
            ]);
            if (stalled && waiting.has(k)) { await decoder.flush(); flushed = true; }
          }
          return got;
        };
        open();
        // Calls are serialised per clip: the decoder is a single in-order pipeline.
        resource.decode = (k) => {
          // A frame the clip does not have never arrives: say so instead of waiting.
          if (!(Number.isInteger(k) && k >= 0 && k < resource.frames)) {
            return Promise.reject(new Error(`video ${src}: frame ${k} is outside 0..${resource.frames - 1}`));
          }
          const result = queue.then(() => take(k));
          queue = result.catch(() => {}); // one failed frame must not poison later seeks
          return result;
        };
      }));
      // Source seconds -> source frame position, fractional (for time remaps and slow motion).
      resource.frameOf = (seconds) => (seconds * resource.asset.fps[0]) / resource.asset.fps[1];
      // Source frame shown at a given edit-local frame, by exact rational arithmetic.
      resource.frameAt = (localFrame, start = 0) => {
        const [an, ad] = resource.asset.fps;
        const k = start + Math.floor((localFrame * an * FPS[1]) / (ad * FPS[0]));
        return Math.min(Math.max(k, 0), resource.frames - 1); // hold the last frame past the end
      };
      return resource;
    }

    // HTML: a live element becomes a texture. It is re-snapshotted only on frames where its
    // content actually changed, so a static title animated by transforms costs one upload.
    function html(target) {
      const el = typeof target === 'string' ? document.querySelector(target) : target;
      if (!el) throw new Error(`html(${JSON.stringify(target)}): no such element`);
      el.setAttribute('drawable', '');
      (HTML_IN_CANVAS ? canvas : offstage).append(el);
      const resource = { kind: 'html', id: nextId++, el, texture: null, uploaded: null, naturalSize: [0, 0] };
      resources.push(resource);
      return resource;
    }

    // Any other canvas (three.js, Pixi, 2D, a second WebGL context) as a layer. Its pixels
    // are opaque to the runtime, so pass { key } to s.draw when you want segment caching to
    // know when it changed; without it the layer is treated as changing on every edit.
    // { paint }: an async function run right before the layer's pixels are read, on frames
    // that draw it (never while planning): render there what needs decoded video (K.world).
    function fromCanvas(source, options = {}) {
      check('k.canvas', options, { paint: [(v) => typeof v === 'function', 'an async function'] });
      const resource = { kind: 'canvas', id: nextId++, source, texture: null, naturalSize: [source.width, source.height], paint: options.paint };
      resources.push(resource);
      return resource;
    }

    // Prepend the toolkit files whose kx_* functions the shader calls, dependencies first.
    // The full text is what gets hashed, so editing a snippet re-renders what uses it.
    function withLibrary(source) {
      const lib = window.Kinetix.glsl || { files: {}, functions: {} };
      const order = [];
      const visit = (file) => {
        if (order.includes(file)) return;
        for (const dep of lib.files[file].needs) visit(dep);
        order.push(file);
      };
      for (const [, name] of source.matchAll(/\b(kx_\w+)\s*\(/g)) {
        if (lib.functions[name]) { visit(lib.functions[name]); continue; }
        const ownDefinition = new RegExp(`\\b(?:void|float|int|bool|vec[234]|mat[234])\\s+${name}\\s*\\(`);
        if (!ownDefinition.test(source)) {
          throw new Error(`GLSL toolkit has no function ${name}; available: ${Object.keys(lib.functions).join(', ')}`);
        }
      }
      return order.map((file) => lib.files[file].code).join('\n') + '\n' + source;
    }

    function shader(source) {
      const full = withLibrary(source);
      return { kind: 'shader', source: full, key: hash53(full).toString(36), declared: declarations(full) };
    }

    // Audio is mixed into the export by ffmpeg and played in preview. at: the edit frame it
    // starts on; from: seconds into the file to start from; length: edit frames it plays
    // (default: to its end); gain: a number, or [[editFrame, gain], ...] joined linearly
    // (hold before the first and after the last): ducking music under speech, fades.
    function audio(src, options = {}) {
      const { at = 0, gain = 1, from = 0, length } = options;
      declareFirst(`k.audio('${src}')`);
      const bad = (what) => { throw new Error(`k.audio('${src}'): ${what}`); };
      for (const name in options) if (!['at', 'gain', 'from', 'length'].includes(name)) bad(`unknown option "${name}" (known: at, gain, from, length)`);
      if (!Number.isInteger(at) || at < 0) bad('at must be an edit frame (an integer >= 0)');
      if (!(finite(from) && from >= 0)) bad('from must be seconds into the file (>= 0)');
      if (length !== undefined && !(Number.isInteger(length) && length > 0)) bad('length must be edit frames (an integer > 0)');
      const stops = finite(gain) ? null : gain;
      if (stops !== null && !(Array.isArray(stops) && stops.length && stops.every((s, i) => Array.isArray(s)
        && Number.isFinite(s[0]) && Number.isFinite(s[1]) && s[1] >= 0 && (i === 0 || s[0] > stops[i - 1][0])))) {
        bad('gain must be a number or [[editFrame, gain >= 0], ...] with rising frames');
      }
      audioTracks.push({ src, at, gain, from, length: length ?? null });
    }
    // A track's gain at edit frame f: the same piecewise-linear curve the export mixes.
    function gainAt(track, f) {
      const g = track.gain;
      if (typeof g === 'number') return g;
      if (f <= g[0][0]) return g[0][1];
      for (let i = 1; i < g.length; i++) {
        if (f < g[i][0]) return g[i - 1][1] + (g[i][1] - g[i - 1][1]) * (f - g[i - 1][0]) / (g[i][0] - g[i - 1][0]);
      }
      return g[g.length - 1][1];
    }
    const audible = (track, f) => f >= track.at && (track.length === null || f < track.at + track.length);

    // ---- scenes and the per-frame recorder ---------------------------------------------
    const scenes = [];
    function scene(name, start, end, draw) {
      if (!(Number.isInteger(start) && Number.isInteger(end) && 0 <= start && start < end && end <= FRAMES)) {
        throw new Error(`scene ${name}: need integers 0 <= start < end <= ${FRAMES}`);
      }
      if (typeof draw !== 'function') throw new Error(`scene ${name}: the fourth argument must be the function that draws a frame, not ${shown(draw)}`);
      scenes.push({ name, start, end, draw });
    }

    // { matte: matteVideo } or { matte: [matteVideo, sourceFrame] } -> bound samplers. A bare
    // video follows the scene's local frame; the array form picks the exact source frame
    // (e.g. clipFrame - matte.start, to keep a matte in step with its clip).
    function extras(textures, local) {
      if (!textures) return [];
      return Object.entries(textures).map(([name, value]) => {
        const [resource, frame] = Array.isArray(value) ? value : [value, undefined];
        if (!resource || !resource.kind) throw new Error(`textures.${name}: expected a resource from k.video/k.html/k.canvas`);
        // An explicit frame holds the clip's last frame past its end, like a draw's frame.
        // Unclamped, a whip whose outgoing shot ran to its clip's end asked the decoder for
        // frame 327 of a 327-frame clip and the export waited forever (ADR-053).
        const sourceFrame = resource.kind === 'video'
          ? (frame === undefined ? resource.frameAt(local, 0) : Math.min(Math.max(Math.round(frame), 0), resource.frames - 1))
          : undefined;
        return { name, resource, sourceFrame, key: undefined };
      });
    }
    // A source position (frames, may be fractional) -> the frame to show plus, between two
    // frames, the next one and how far towards it. Slow motion and speed ramps blend
    // neighbouring frames instead of repeating one (a 4x slow-mo would otherwise judder at
    // 15 fps). The mix is quantised to 1/256 so identical positions hash identically.
    function between(resource, exact) {
      const last = resource.frames - 1;
      const at = Math.min(Math.max(exact, 0), last);
      const k = Math.floor(at + 1 / 512);
      const mix = Math.round((at - k) * 256) / 256;
      if (mix <= 0 || mix >= 1 || k >= last) return { sourceFrame: Math.min(Math.round(at), last), next: null, mix: 0 };
      return { sourceFrame: k, next: { name: 'srcNext', resource, sourceFrame: k + 1, key: undefined }, mix };
    }
    // { flow: [flowVideo, start] } -> the flow frame for the pair being mixed, or undefined
    // (a whole frame, or outside the flow's range: those draws blend as before). start = the
    // clip frame of the flow video's frame 0 (the flow capability's `start`), or the result's
    // `ranges`, [[start, end, offset], ...] sorted: clip frames [start, end) are flow frames
    // offset.. (one flow video holding many ranges, as drafts write it).
    function flowFor(value, o) {
      const [resource, at] = Array.isArray(value) ? value : [];
      const ranges = Number.isInteger(at) ? [[at, Infinity, 0]] : at;
      if (!resource || resource.kind !== 'video' || !Array.isArray(ranges)) {
        throw new Error('flow: expected [k.video(flowFile), start] or [k.video(flowFile), ranges] from the flow result');
      }
      if (!o.next) return undefined;
      const k = o.sourceFrame;
      let lo = 0, hi = ranges.length; // binary search: the last range starting at or before k
      while (hi - lo > 1) { const mid = (lo + hi) >> 1; if (ranges[mid][0] <= k) lo = mid; else hi = mid; }
      const [start, end, offset] = ranges[lo] || [];
      const j = offset + k - start;
      if (!(k >= start && k < end) || j >= resource.frames) return undefined;
      return { name: 'srcFlow', resource, sourceFrame: j, key: undefined };
    }
    // Draws with motionBlur need the same draw's pose one frame earlier. The edit is code, so
    // the only source of truth is running it: frame f - 1 is recorded (as planning: no rAF
    // ticks, which only ever run forward), then frame f again so GSAP, CSS and the DOM end
    // on f. Frames in order reuse the one before; only a jump to one with motionBlur pays.
    let recorded = { f: -1, commands: [] }; // the last frame recorded: the next one's previous
    function record(f, planning = false) {
      let { commands: earlier } = recorded, commands = recordOnce(f, planning);
      const known = recorded.f === f - 1;
      recorded = { f, commands };
      if (f === 0 || !commands.some((c) => c.motionBlur)) return commands;
      if (!known) {
        earlier = recordOnce(f - 1, true);
        commands = recordOnce(f, planning);
        recorded = { f, commands };
      }
      const before = new Map(earlier.filter((c) => c.op === 'draw').map((c) => [c.slot, c]));
      for (const c of commands) {
        const p = c.motionBlur && before.get(c.slot);
        if (p && p.resource === c.resource) {
          c.prev = { x: p.x, y: p.y, w: p.w, h: p.h, scale: p.scale, rotation: p.rotation, z: p.z, rx: p.rx, ry: p.ry, cam: p.cam };
        }
      }
      return commands;
    }
    const isShader = (v) => Boolean(v) && v.kind === 'shader';
    const isPair = (v) => Array.isArray(v) && v.length === 2 && v.every(finite);
    const BLEND = oneOf(...Object.keys(BLENDS));
    const FILL = { blend: BLEND, opacity: NUMBER, textures: OBJECT };
    const DRAW = {
      x: NUMBER, y: NUMBER, w: NUMBER, h: NUMBER, rotation: NUMBER, opacity: NUMBER,
      scale: [(v) => finite(v) || isPair(v), 'a finite number or [x, y]'],
      fit: oneOf('cover', 'contain', 'stretch'), blend: BLEND, shader: [isShader, 'a k.shader(...)'], uniforms: OBJECT,
      textures: OBJECT, frame: NUMBER, start: NUMBER, time: NUMBER,
      key: [isKey, 'numbers, strings, booleans, or an array of them'],
      flow: [(v) => v === false || Array.isArray(v), '[k.video(flowFile), start]'],
      motionBlur: [(v) => typeof v === 'boolean' || finite(v), 'true, false, or the fraction of a frame the shutter is open'],
      z: NUMBER, rx: NUMBER, ry: NUMBER,
      camera: [(v) => v === false, 'false: drawn in frame pixels whatever the scene camera (a title over a 3D shot)'],
      cull: [(v) => typeof v === 'boolean', 'true (skip the layer while its back faces the camera) or false'],
      shade: [(v) => finite(v) && v >= 0 && v <= 1, '0..1: how much it darkens as it turns away from the camera'],
    };
    const unit = (v) => finite(v) && v >= 0 && v <= 1;
    const BLOOM = {
      threshold: [unit, '0..1 (luma above it glows)'], knee: [unit, '0..1 (soft edge of the threshold)'],
      intensity: [(v) => finite(v) && v >= 0, 'a number >= 0'], radius: [unit, '0..1 (how far the glow reaches)'],
      tint: [isTriple, '[r, g, b]'],
    };
    const needShader = (call, sh) => { if (!isShader(sh)) throw new Error(`${call}: the first argument must be a k.shader(...), not ${shown(sh)}`); };
    function recordOnce(f, planning) {
      setClock(f, RATE, planning);
      const commands = [];
      for (const sc of scenes) {
        if (f < sc.start || f >= sc.end) continue;
        const local = f - sc.start;
        let drawn = 0; // a draw's slot (scene + order) finds the same draw in another frame
        let cam; // set by s.camera: this scene's draws after it are in 3D through it
        const s = {
          frame: local, globalFrame: f, t: local / RATE, duration: sc.end - sc.start,
          progress: local / Math.max(sc.end - sc.start - 1, 1), width: WIDTH, height: HEIGHT,
          // True while the exporter is only hashing commands (every frame of the edit, no
          // pixels). Skip expensive work that does not change the commands, e.g. a
          // three.js render() whose canvas you draw with an explicit { key }.
          planning,
          // A camera for this scene's later draws (ADR-119): { pos, look, roll, zoom | lens }.
          // Returns it as plain numbers (pos, look, roll, zoom): K.world reads the same one.
          camera(o = {}) { cam = cameraOf(o); return cam; },
          get view() { return cam || DEFAULT_CAMERA; }, // the camera this scene draws through now
          // A point in space -> [x, y] px on the frame and its depth (> 0: in front of the camera).
          project(point) {
            if (!isTriple(point)) throw new Error(`project: expected [x, y, z], got ${shown(point)}`);
            return projectPoint(cam || DEFAULT_CAMERA, point);
          },
          clear(r = 0, g = 0, b = 0) {
            if (![r, g, b].every(finite)) throw new Error(`clear: expected three finite numbers, got ${shown([r, g, b])}`);
            commands.push({ op: 'clear', scene: sc.name, color: [r, g, b] });
          },
          // Draw a resource. opts: x, y (centre, px), w, h, scale, rotation (deg), opacity,
          // fit ('cover'|'contain'|'stretch'), blend, shader, uniforms, frame (video source
          // frame), start (video source offset), key (canvas change key), flow ([flowVideo,
          // start]: slow motion warps instead of blending), motionBlur (true = a 180 degree
          // shutter, or the fraction of a frame the shutter is open: blur from the layer's
          // own move since the previous frame).
          draw(resource, opts = {}) {
            if (!resource || !['video', 'html', 'canvas'].includes(resource.kind)) {
              throw new Error(`draw: ${shown(resource)} is not a layer: make one at the top with k.video(src), k.html(element) or k.canvas(element)`);
            }
            check('draw', opts, DRAW);
            checkUniforms('draw', opts.shader, opts.uniforms);
            const slot = `${sc.name}#${drawn++}`;
            const o = { op: 'draw', scene: sc.name, resource, ...opts, slot, local, extra: extras(opts.textures, local) };
            if (cam && opts.camera !== false) o.cam = cam;
            if (resource.kind === 'video') {
              const exact = opts.time !== undefined ? resource.frameOf(opts.time)
                : opts.frame ?? resource.frameAt(local, opts.start || 0);
              Object.assign(o, between(resource, exact));
              if (opts.flow) o.flow = flowFor(opts.flow, o);
            }
            commands.push(o);
          },
          // A full-frame procedural shader with no source texture (extra textures allowed).
          fill(sh, uniforms, opts = {}) {
            needShader('fill', sh);
            check('fill', opts, FILL);
            checkUniforms('fill', sh, uniforms);
            commands.push({ op: 'fill', scene: sc.name, shader: sh, uniforms, ...opts, local, extra: extras(opts.textures, local) });
          },
          // Glow over everything drawn so far (ADR-120): light above `threshold` (soft `knee`)
          // spreads through a 6-level half-float mip chain and is added back, `intensity` x
          // `tint`; `radius` 0..1 weighs the wide levels (0.4 tight, 0.85 a haze). ~1 ms at 1080p.
          bloom(o = {}) {
            check('bloom', o, BLOOM);
            const tint = o.tint ?? [1, 1, 1];
            commands.push({ op: 'bloom', scene: sc.name, local, uniforms: {
              threshold: o.threshold ?? 0.7, knee: o.knee ?? 0.2, intensity: o.intensity ?? 0.8, radius: o.radius ?? 0.7, tint } });
          },
          // A full-frame pass over everything drawn so far in this frame; tex(uv) reads it.
          post(sh, uniforms, opts) {
            needShader('post', sh);
            check('post', opts, {});
            checkUniforms('post', sh, uniforms);
            commands.push({ op: 'post', scene: sc.name, shader: sh, uniforms, local });
          },
        };
        try {
          sc.draw(s);
        } catch (error) {
          throw new Error(`scene "${sc.name}" failed at frame ${f}: ${error.message}`);
        }
      }
      return commands;
    }

    // ---- what an HTML layer looks like, and which files it can see (F-04, F-05) -----------
    let sheets = null;
    // Same-origin paths an attribute or a stylesheet names, as the server knows them.
    const CSS_URL = /url\(\s*(?:&quot;|["'])?(.*?)(?:&quot;|["'])?\s*\)/g;
    const ATTRIBUTE = /\b(src|href|poster|data|background|srcset)="([^"]+)"/g;
    function pathOf(raw, base) {
      const text = raw.replaceAll('&amp;', '&').trim();
      if (!text || text[0] === '#' || /^(data|blob|javascript|mailto):/i.test(text)) return null;
      try {
        const url = new URL(text, base);
        return url.origin === location.origin ? url.pathname : url.href;
      } catch { return null; } // not a URL: it loads nothing
    }
    const cssUrls = (text, base) => [...text.matchAll(CSS_URL)].map((m) => pathOf(m[1], base)).filter(Boolean);
    const unquoted = (family) => family.replace(/["']/g, '').trim();

    // The document's stylesheets: one key for all of them, plus the rules that name files.
    function readSheets() {
      const list = [...document.styleSheets, ...document.adoptedStyleSheets];
      const length = (sheet) => { try { return sheet.cssRules.length; } catch { return sheet.href; } };
      const seen = cssom.version + list.map((s) => `|${s.disabled ? 1 : 0}${length(s)}${s.media.mediaText}`).join('');
      // An edited <style> is another sheet object; a rule edited in place is cssom's.
      if (sheets && !cssom.live && seen === sheets.seen && list.every((s, i) => s === sheets.list[i])) return sheets;
      const out = { seen, list, key: '', rules: [], faces: [], everywhere: [], siblings: false, has: false };
      const texts = [];
      const walk = (sheet) => {
        let rules;
        try { rules = sheet.cssRules; } catch { texts.push(sheet.href || ''); return; } // cross-origin
        visit(rules, sheet.href || document.baseURI);
      };
      const visit = (rules, base) => {
        for (const rule of rules) {
          const text = rule.cssText;
          if (rule instanceof CSSImportRule) {
            texts.push(text);
            if (rule.styleSheet) walk(rule.styleSheet);
          } else if (rule.selectorText === undefined && rule.cssRules && !(rule instanceof CSSKeyframesRule)) {
            texts.push(text.slice(0, text.indexOf('{'))); // @media, @layer, @supports, @container
            visit(rule.cssRules, base);
          } else {
            texts.push(text);
            if (rule instanceof CSSFontFaceRule) {
              const family = /font-family:\s*([^;]+);/.exec(text);
              if (family) out.faces.push({ family: unquoted(family[1]), urls: cssUrls(text, base) });
            } else if (rule.selectorText !== undefined) {
              if (/[~+]/.test(text.slice(0, text.lastIndexOf('{')))) out.siblings = true;
              if (text.includes(':has(')) out.has = true;
              const selector = rule.selectorText.replace(/::?(before|after|first-line|first-letter|marker|backdrop|selection|placeholder)\b/g, '');
              out.rules.push({ selector, text, urls: cssUrls(text, base) });
            } else out.everywhere.push(...cssUrls(text, base)); // @keyframes, @property...
          }
        }
      };
      for (const sheet of list) {
        // The library typefaces: pinned by sha256, and their list is in the runtime's hash.
        const owner = sheet.ownerNode;
        if (sheet.disabled || (owner && owner.dataset && owner.dataset.kinetix === 'fonts')) continue;
        texts.push(sheet.media.mediaText);
        walk(sheet);
      }
      out.rules = out.rules.filter((r) => r.urls.length || out.faces.some((face) => r.text.includes(face.family)));
      out.key = hash53(texts.join('\n')).toString(36);
      sheets = out;
      return sheets;
    }

    const attributes = (el, skip = '') => {
      let text = el.tagName;
      for (const { name, value } of el.attributes) if (!skip.includes(`|${name}|`)) text += `;${name}=${value}`;
      return text;
    };
    // Does layer el hold node, through any number of shadow roots?
    function holds(el, node) {
      for (let n = node; n; n = n.getRootNode().host) if (el === n || el.contains(n)) return true;
      return false;
    }
    const ours = (el) => el.tagName === 'SCRIPT' || el === fit || el === bar || el === errorBox || el === strictBox;
    const LIVE = 'canvas, video, iframe, object, embed';
    // Everything that decides an HTML layer's pixels: its markup with its inline styles (GSAP
    // and style writes land there), its shadow roots, form values and scroll offsets, animation
    // progress, the stylesheets, and what its ancestors (and, when a selector asks, its
    // siblings) hand down. A layer holding pixels no markup describes (a canvas, a video, a
    // nested page) is tied to the frame and to every file the edit loaded, like k.canvas
    // without a key. Returns the identity, that flag, and the paths of the files it can see.
    function layerState(r, f) {
      const { el } = r, parent = el.parentElement, css = readSheets(), root = document.documentElement;
      let markup = el.outerHTML, opaque = el.querySelector(LIVE);
      for (const shadow of roots) {
        if (!holds(el, shadow.host)) continue;
        markup += `#shadow ${shadow.innerHTML}`;
        for (const sheet of shadow.adoptedStyleSheets) for (const rule of sheet.cssRules) markup += rule.cssText;
        markup += animationState(shadow.getAnimations());
        opaque ||= shadow.querySelector(LIVE);
      }
      for (const field of el.querySelectorAll('input, textarea, select')) {
        markup += `#${field.value}${field.checked ? 1 : 0}${field.indeterminate ? 1 : 0}`;
      }
      for (const node of scrolled) if (holds(el, node)) markup += `#${node.scrollLeft},${node.scrollTop}`;
      if (opaque) {
        // Measured: a 1080p layer holding a canvas snapshotted every frame cost 10.5 ms/frame;
        // the same canvas as its own k.canvas() layer, 3.6 (88 -> 170 fps).
        const name = el.id ? `#${el.id}` : el.tagName.toLowerCase();
        hints.add(`html layer ${name} contains a <${opaque.tagName.toLowerCase()}>, so the whole layer is `
          + 're-snapshotted every frame; draw that element as its own layer (k.canvas(el) / k.video(src)) '
          + 'and keep k.html() for markup: measured ~1.9x faster export at 1080p');
      }
      let above = css.key + attributes(root) + attributes(document.body)
        + attributes(fit, '|style|') + attributes(parent, '|style|width|height|');
      if (css.siblings || css.has) {
        for (const near of [...parent.children, ...document.body.children]) {
          if (near !== el && !ours(near)) above += css.has ? near.outerHTML : attributes(near);
        }
      }
      const same = markup + above;
      if (r.seenIn !== same) {
        r.seenIn = same;
        const paths = new Set(css.everywhere);
        for (const [, name, value] of markup.matchAll(ATTRIBUTE)) {
          const list = name === 'srcset' ? value.split(',').map((part) => part.trim().split(/\s+/)[0]) : [value];
          for (const one of list) { const path = pathOf(one, document.baseURI); if (path) paths.add(path); }
        }
        for (const path of cssUrls(same, document.baseURI)) paths.add(path);
        const families = css.faces.filter((face) => same.includes(face.family));
        for (const rule of css.rules) {
          let sees = true; // a selector this browser cannot match: assume it applies
          try { sees = el.closest(rule.selector) !== null || el.querySelector(rule.selector) !== null; } catch (error) { if (error.name !== 'SyntaxError') throw error; }
          if (!sees) continue;
          for (const path of rule.urls) paths.add(path);
          families.push(...css.faces.filter((face) => rule.text.includes(face.family)));
        }
        for (const face of families) for (const path of face.urls) paths.add(path);
        r.paths = [...paths];
      }
      const progress = animationState(el.getAnimations({ subtree: true }))
        + animationState([...root.getAnimations(), ...document.body.getAnimations(), ...parent.getAnimations()]);
      return { id: same + progress + (opaque ? `@${f}` : ''), opaque: Boolean(opaque), paths: r.paths };
    }
    const hints = new Set(); // performance advice the exporter hands back to the author

    // The identity of a frame: every value that can change its pixels, as one string.
    // `sees` collects what no command spells out: the files a layer can see (the host binds the
    // segment to their bytes), whether a canvas was drawn (code), and whether something was
    // that only the whole edit explains (all).
    // `bare` is [scene, hash, ...]: what each scene asked for in plain numbers, without what
    // its layers look like. GSAP leaves other markup behind after a rewind for the same
    // picture, so markup can not tell a pure scene from an impure one; these numbers (and
    // the drawn pixels) can.
    // `still` is the same without the frame number every command carries: two frames with the
    // same `still` must look the same (a shader that reads frame/time keeps its number).
    const layerId = (r, f, sees) => {
      const { id, opaque, paths } = layerState(r, f);
      for (const path of paths) sees.paths.add(path);
      sees.html = true;
      if (opaque) sees.all = true;
      return `h${hash53(id).toString(36)}`;
    };
    const canvasKey = (key, f, sees) => {
      if (key === undefined || key === null) { sees.all = true; return `opaque.${f}`; }
      sees.code = true; // the key says which image; the code (and its textures) what it looks like
      return `${key}`;
    };
    const readsClock = (sh) => Boolean(sh) && (sh.clock ??= /\b(?:frame|time)\b/.test(sh.source));
    function describe(commands, f, sees) {
      const parts = [], still = [], bare = [];
      let own = '', who = null;
      const flush = () => { if (who !== null) bare.push(who, hash53(own)); };
      // id: what is drawn; plain: the same where it is plain numbers (a video's frame).
      const put = (c, id, plain, make) => {
        const rest = make(c.local);
        parts.push(id + rest); still.push(id + (readsClock(c.shader) ? rest : make('')));
        if (c.scene !== who) { flush(); who = c.scene; own = ''; }
        own += plain + rest + '\n';
      };
      const num = (v, d) => v ?? d; // a pair prints as "a,b"
      const cams = (cam) => (cam ? `${cam.pos}/${cam.look}/${cam.roll}/${cam.zoom}` : '');
      const space = (p) => (is3d(p) ? `|3d${num(p.z, 0)},${num(p.rx, 0)},${num(p.ry, 0)},${cams(p.cam)},${p.cull ? 1 : 0},${num(p.shade, 0)}` : '');
      for (const c of commands) {
        if (c.op === 'clear') { put(c, '', '', () => `C${c.color}`); continue; }
        const sh = c.shader ? c.shader.key : '-';
        const un = c.uniforms ? Object.entries(c.uniforms).map(([k, v]) => `${k}=${v}`).join(';') : '';
        // outerHTML carries text, attributes and inline styles (which is where GSAP and
        // direct style writes land); the stylesheet hash covers everything class-driven.
        const what = (r, sourceFrame, key) => (r.kind === 'video' ? `v${r.asset.key}@${sourceFrame}`
          : r.kind === 'html' ? layerId(r, f, sees) : `c${r.id}:${canvasKey(key, f, sees)}`);
        const ex = (c.extra || []).map((e) => `${e.name}=${what(e.resource, e.sourceFrame, e.key)}`).join(';');
        if (c.op !== 'draw') { put(c, ex, '', (local) => `${c.op}|${sh}|${un}|${local}|${c.blend || ''}|${num(c.opacity, 1)}`); continue; }
        const mixed = (c.next ? `~${c.mix}` : '') + (c.flow ? `~${what(c.flow.resource, c.flow.sourceFrame)}` : '')
          + (c.prev ? `~mb${shutterOf(c)}:${['x', 'y', 'w', 'h', 'scale', 'rotation'].map((k) => num(c.prev[k], k)).join(',')}${space(c.prev)}` : '');
        const id = what(c.resource, c.sourceFrame, c.key); // once: an html layer's is its whole markup
        put(c, `${id}|${ex}|`, c.resource.kind === 'video' ? id : '', (local) => `D|${mixed}|${num(c.x, 'x')}|${num(c.y, 'y')}|${num(c.w, 'w')}|`
          + `${num(c.h, 'h')}|${num(c.scale, 1)}|${num(c.rotation, 0)}|${num(c.opacity, 1)}|${c.fit || ''}|`
          + `${c.blend || ''}|${sh}|${un}|${local}${space(c)}`);
      }
      flush();
      return { text: parts.join('\n'), still: still.join('\n'), bare };
    }
    // Nothing but (near) black can come out of these commands: the edit asked for black.
    const declaresBlack = (commands) => {
      const last = commands.findLast((c) => c.op === 'clear');
      return (!last || Math.max(...last.color) <= 0.06)
        && commands.every((c) => c.op === 'clear' || (c.op !== 'post' && c.opacity === 0));
    };

    // ---- execute: resolve async inputs, then draw ----------------------------------------
    // One browser rendering update: drawable children are re-snapshotted, then `paint` fires.
    const painted = () => new Promise((resolve) => { canvas.onpaint = () => resolve(); canvas.requestPaint(); });

    // Fallback for browsers without HTML-in-Canvas: serialise the element into an SVG
    // <foreignObject> and decode it as an image (about half the speed, no external
    // resources). Reported in info.htmlMode so nobody is surprised by it.
    async function rasterise(el, w, h) {
      const css = [...document.querySelectorAll('style')].map((s) => s.textContent).join('\n');
      const body = new XMLSerializer().serializeToString(el);
      const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="${w}" height="${h}"><foreignObject width="100%" height="100%">`
        + `<div xmlns="http://www.w3.org/1999/xhtml"><style>${css}</style>${body}</div></foreignObject></svg>`;
      const image = new Image();
      image.src = `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`;
      await image.decode();
      return image;
    }

    // Where export time goes, per phase (ms), so a slow export says why. A few real.now()
    // calls per frame: negligible next to any phase measured.
    const PHASES = ['compile', 'record', 'video', 'dom', 'draw', 'capture', 'wait', 'probe'];
    let prof = Object.fromEntries(PHASES.map((k) => [k, 0]));
    let repaint = 0; // alternates: see the nudges below
    async function prepare(commands) {
      const stale = [], painting = new Set(); // a canvas paints once a frame, however often drawn
      // Every texture a frame needs: each draw's source plus every extra sampler.
      const uses = [];
      for (const c of commands) {
        if (c.op === 'draw') uses.push(c);
        if (c.next) uses.push(c.next);
        if (c.flow) uses.push(c.flow);
        for (const e of c.extra || []) uses.push(e);
      }
      for (const u of uses) {
        const r = u.resource;
        if (r.kind === 'video') {
          let slot = r.pool.find((p) => p.frame === u.sourceFrame);
          if (!slot) {
            // A small pool, not one texture: echo/trail effects draw several frames of the
            // same clip at once. The least recently used slot is recycled.
            slot = r.pool.length < POOL ? { texture: newTexture(), frame: -1, used: 0 } : r.pool.reduce((a, b) => (a.used <= b.used ? a : b));
            if (!r.pool.includes(slot)) r.pool.push(slot);
            const t0 = real.now();
            const frame = await r.decode(u.sourceFrame);
            uploading(slot.texture, false);
            gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, frame);
            frame.close();
            prof.video += real.now() - t0;
            slot.frame = u.sourceFrame;
          }
          slot.used = real.now();
          u.texture = slot.texture;
        } else if (r.kind === 'html') {
          const content = layerState(r, clock.frame).id;
          if (content !== r.uploaded && !stale.includes(r)) { stale.push(r); r.next = content; }
        } else {
          // A canvas layer (k.world's three.js, a 2D canvas): its paint and upload count as
          // waiting for pictures, like a video frame (they were in no phase: a world edit
          // reported 2.3 ms of a 7.8 ms frame).
          const t0 = real.now();
          if (r.paint && !painting.has(r)) { painting.add(r); await r.paint(); }
          r.texture ||= newTexture();
          uploading(r.texture, true);
          gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, r.source);
          u.texture = r.texture;
          prof.video += real.now() - t0;
        }
      }
      if (stale.length) {
        const t0 = real.now();
        // Chrome bakes the layer's own opacity and transform into its snapshot when it PAINTS the
        // element, and a change of only those does not paint: a fade froze at its second frame, a
        // move at whatever it was when something else last changed (F-55). An invisible outline
        // that alternates forces the paint; as an animation it starts no CSS transition and
        // leaves the author's styles alone. One already outlined alternates its shadow.
        repaint = 1 - repaint;
        const nudges = !HTML_IN_CANVAS ? [] : stale.map(({ el }) => {
          const look = { outline: `1px solid rgba(${repaint},0,0,0)` }, alone = getComputedStyle(el).outlineStyle === 'none';
          const frame = alone ? look : { boxShadow: `0 0 0 0 rgba(${repaint},0,0,0)` };
          const nudge = el.animate([frame, frame], { duration: 1000, fill: 'both' });
          nudge.pause();
          return nudge;
        });
        if (HTML_IN_CANVAS) await painted(); // one rendering update snapshots every element
        for (const r of stale) {
          // Layout sizes are fractional (a 215.19 px tall line box is normal) and the
          // snapshot is the size rounded UP. A texture one pixel short makes the upload
          // fail with GL_INVALID_VALUE and the layer silently vanish, so always ceil.
          const box = HTML_IN_CANVAS && canvas.getElementImageDefaultSize
            ? canvas.getElementImageDefaultSize(r.el) : { width: r.el.offsetWidth, height: r.el.offsetHeight };
          const w = Math.ceil(box.width), h = Math.ceil(box.height);
          if (!w || !h) throw new Error('an html layer has zero size: give the element a width/height or content');
          r.texture ||= newTexture();
          uploading(r.texture, true);
          if (r.naturalSize[0] !== w || r.naturalSize[1] !== h) {
            gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, w, h, 0, gl.RGBA, gl.UNSIGNED_BYTE, null);
            r.naturalSize = [w, h];
          }
          if (HTML_IN_CANVAS) gl.texElementSubImage2D(gl.TEXTURE_2D, 0, 0, 0, r.el);
          else gl.texSubImage2D(gl.TEXTURE_2D, 0, 0, 0, gl.RGBA, gl.UNSIGNED_BYTE, await rasterise(r.el, w, h));
          const problem = gl.getError(); // GL fails silently; a lost layer must be loud
          if (problem !== gl.NO_ERROR) throw new Error(`html layer upload failed (GL error 0x${problem.toString(16)})`);
          r.uploaded = r.next;
        }
        for (const nudge of nudges) nudge.cancel();
        prof.dom += real.now() - t0;
      }
      for (const u of uses) if (u.resource.kind === 'html') u.texture = u.resource.texture;
    }

    function fitScale(fit, box, natural) {
      if (fit === 'stretch' || !fit && box[0] === natural[0] && box[1] === natural[1]) return [1, 1];
      const sx = box[0] / natural[0], sy = box[1] / natural[1];
      const s = fit === 'contain' ? Math.min(sx, sy) : Math.max(sx, sy); // default: cover
      return [sx / s, sy / s];
    }

    // ---- motion blur geometry (3x3, column-major like toClip) ------------------------------
    const mul3 = (a, b) => Array.from({ length: 9 }, (_, i) => {
      const col = Math.floor(i / 3), row = i % 3;
      return a[row] * b[col * 3] + a[3 + row] * b[col * 3 + 1] + a[6 + row] * b[col * 3 + 2];
    });
    function inv3(m) { // adjugate / determinant, read and written column-major
      const [a, b, c, d, e, f, g, h, k] = m; // rows of the matrix: (a d g), (b e h), (c f k)
      const adj = [e * k - h * f, c * h - b * k, b * f - c * e,
        g * f - d * k, a * k - c * g, c * d - a * f,
        d * h - g * e, b * g - a * h, a * e - b * d];
      const det = a * adj[0] + d * adj[1] + g * adj[2];
      return adj.map((v) => v / det);
    }
    const UV_TO_CORNER = [2, 0, 0, 0, 2, 0, -1, -1, 1];
    const CORNER_TO_UV = [0.5, 0, 0, 0, 0.5, 0, 0.5, 0.5, 1];
    const CORNERS = [[-1, -1], [1, -1], [-1, 1], [1, 1]];
    const apply3 = (m, [x, y]) => { // homogeneous: divides by w (1 in 2D)
      const w = m[2] * x + m[5] * y + m[8];
      return [(m[0] * x + m[3] * y + m[6]) / w, (m[1] * x + m[4] * y + m[7]) / w, w];
    };
    const shutterOf = (c) => (c.motionBlur === true ? 0.5 : Math.min(Math.max(Number(c.motionBlur) || 0, 0), 1));
    // Now and previous layer->clip matrices -> the quad covering both and the uv maps, or
    // null when the move is under ~1.5 px (no visible blur: draw as usual, no extra cost).
    function blurOf(now, prev, shutter) {
      const open = now.map((v, i) => v + (prev[i] - v) * shutter); // the pose at the shutter's open
      const a = CORNERS.map((p) => apply3(now, p)), b = CORNERS.map((p) => apply3(open, p));
      // A corner at or behind the camera has no place on the frame: draw it sharp.
      if ([...a, ...b].some((p) => !(p[2] > 1e-6))) return null;
      const px = Math.max(...a.map(([x, y], i) => Math.hypot((x - b[i][0]) * WIDTH / 2, (y - b[i][1]) * HEIGHT / 2)));
      if (!(px >= 1.5)) return null;
      const xs = [...a, ...b].map((p) => p[0]), ys = [...a, ...b].map((p) => p[1]);
      const x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys);
      // Corner (-1,-1) is the quad's top-left, which is the larger clip y.
      const box = [(x1 - x0) / 2, 0, 0, 0, -(y1 - y0) / 2, 0, (x0 + x1) / 2, (y0 + y1) / 2, 1];
      const toLayer = (m) => mul3(CORNER_TO_UV, mul3(inv3(m), mul3(box, UV_TO_CORNER)));
      return { box, now: toLayer(now), prev: toLayer(open), taps: Math.min(64, Math.ceil(px / 1.5)) };
    }

    function run(entry, c, f, matrix, texture, flip, scaleUv, blur) {
      gl.useProgram(entry.program);
      if (blur) {
        gl.uniformMatrix3fv(locate(entry, 'kxNow'), false, blur.now);
        gl.uniformMatrix3fv(locate(entry, 'kxPrev'), false, blur.prev);
        gl.uniform1i(locate(entry, 'kxTaps'), blur.taps);
      }
      gl.uniformMatrix3fv(locate(entry, 'toClip'), false, matrix);
      gl.uniform1f(locate(entry, 'frame'), c.local);
      gl.uniform1f(locate(entry, 'time'), c.local / RATE);
      gl.uniform1f(locate(entry, 'opacity'), c.opacity ?? 1);
      gl.uniform1f(locate(entry, 'kxShade'), c.lit ?? 1);
      gl.uniform2f(locate(entry, 'resolution'), WIDTH, HEIGHT);
      gl.uniform1i(locate(entry, 'srcFlip'), flip ? 1 : 0);
      gl.uniform2fv(locate(entry, 'srcScale'), scaleUv);
      gl.bindTexture(gl.TEXTURE_2D, texture);
      for (const name of entry.bound) { // a sampler left out reads src, as in a fresh program
        if (!(c.extra || []).some((e) => e.name === name)) gl.uniform1i(locate(entry, name), 0);
      }
      (c.extra || []).forEach((e, i) => {
        entry.bound.add(e.name);
        gl.activeTexture(gl.TEXTURE1 + i);
        gl.bindTexture(gl.TEXTURE_2D, e.texture);
        const at = locate(entry, e.name);
        if (at === null) throw new Error(`textures.${e.name}: declare \`uniform sampler2D ${e.name};\` in the shader and use it`);
        gl.uniform1i(at, 1 + i);
        // Its own fit for the layer's box: a 3:2 clip under a 16:9 one must not stretch.
        const fitAt = locate(entry, `${e.name}Fit`);
        if (fitAt !== null) gl.uniform2fv(fitAt, fitScale(c.fit, c.box || [WIDTH, HEIGHT], e.resource.naturalSize));
      });
      const unit = 1 + (c.extra || []).length;
      const mixAt = locate(entry, 'srcMix');
      if (mixAt !== null) gl.uniform1f(mixAt, c.next ? c.mix : 0);
      if (c.next) {
        gl.activeTexture(gl.TEXTURE0 + unit);
        gl.bindTexture(gl.TEXTURE_2D, c.next.texture);
        gl.uniform1i(locate(entry, 'srcNext'), unit);
      }
      const flowPxAt = locate(entry, 'srcFlowPx');
      if (flowPxAt !== null) {
        const size = c.flow ? c.flow.resource.naturalSize : [0, 0];
        gl.uniform2f(flowPxAt, size[0] / 2, size[1] / 2);
      }
      if (c.flow) {
        gl.activeTexture(gl.TEXTURE0 + unit + 1);
        gl.bindTexture(gl.TEXTURE_2D, c.flow.texture);
        gl.uniform1i(locate(entry, 'srcFlow'), unit + 1);
      }
      gl.activeTexture(gl.TEXTURE0);
      setUniforms(entry, c.shader, c.uniforms);
      gl.blendFunc(...BLENDS[c.blend || 'normal']);
      gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
    }

    function poseOf(resource, p) { // a draw's layer->clip matrix, its box in px, and its 3D pose
      const natural = resource.naturalSize, full = resource.kind !== 'html';
      const w = p.w ?? (full ? WIDTH : natural[0]), h = p.h ?? (full ? HEIGHT : natural[1]);
      if (is3d(p)) { const pose = pose3(p, w, h); return [pose.matrix, w, h, pose]; }
      return [toClip(p.x ?? WIDTH / 2, p.y ?? HEIGHT / 2, w, h, p.scale ?? 1, p.rotation ?? 0), w, h, null];
    }

    // The programs a frame's commands run, as programs-map ids (known from planning alone).
    function programsOf(commands, into) {
      into.set(programId(PASS_THROUGH, TAIL), [PASS_THROUGH, TAIL]);
      for (const c of commands) {
        if (c.op === 'clear') continue;
        const source = c.shader ? c.shader.source : PASS_THROUGH;
        // An html layer's size is unknown until its first snapshot: then either may run.
        const html = c.op === 'draw' && c.resource.kind === 'html';
        const blur = c.prev && (html
          || blurOf(poseOf(c.resource, c)[0], poseOf(c.resource, c.prev)[0], shutterOf(c)));
        if (blur) into.set(programId(source, BLUR_TAIL), [source, BLUR_TAIL]);
        if (!blur || html) into.set(programId(source, TAIL), [source, TAIL]);
      }
    }

    // ---- bloom: a mip chain (ADR-120) -------------------------------------------------------
    // Down: 4 bilinear taps (a 16-texel box) per half-size level, the first one thresholded.
    // Up: a 9-tap tent of each smaller level added into the next bigger one, then onto the
    // frame. Every render target is stored bottom-up, so every read flips (as post does).
    // Half-float levels where the GPU renders them: the sum of six levels passes 1.0.
    const BLOOM_LEVELS = 6, bloomLevels = [];
    let bloomShaders = null;
    function bloomTarget(i) {
      if (!bloomLevels[i]) {
        const w = Math.max(1, WIDTH >> (i + 1)), h = Math.max(1, HEIGHT >> (i + 1));
        const half = Boolean(gl.getExtension('EXT_color_buffer_float'));
        const texture = newTexture();
        gl.texImage2D(gl.TEXTURE_2D, 0, half ? gl.RGBA16F : gl.RGBA8, w, h, 0, gl.RGBA, half ? gl.HALF_FLOAT : gl.UNSIGNED_BYTE, null);
        const fbo = gl.createFramebuffer();
        gl.bindFramebuffer(gl.FRAMEBUFFER, fbo);
        gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, texture, 0);
        bloomLevels[i] = { texture, fbo, w, h };
      }
      return bloomLevels[i];
    }
    function bloomPass(c, f, main) {
      bloomShaders ||= {
        down: shader(`uniform vec2 kxTexel; uniform float threshold; uniform float knee; uniform float first;
          vec4 pixel(vec2 uv) {
            vec2 d = kxTexel;
            vec3 c = 0.25 * (texc(uv - d).rgb + texc(uv + d).rgb + texc(uv + vec2(d.x, -d.y)).rgb + texc(uv + vec2(-d.x, d.y)).rgb);
            if (first > 0.5) { // soft-knee threshold on the brightest channel
              float l = max(c.r, max(c.g, c.b));
              float s = clamp(l - threshold + knee, 0.0, 2.0 * knee);
              // Normalised over what lies above it (as kx_halation): in an 8-bit frame white is
              // 1.0, and a plain subtraction left a white dot 0.2 of its light (measured: no glow).
              c *= max(s * s / (4.0 * knee + 1e-4), l - threshold) / max(1.0 - threshold, 1e-4) / max(l, 1e-4);
            }
            return vec4(c, 1.0);
          }`),
        up: shader(`uniform vec2 kxTexel; uniform vec3 gain;
          vec4 pixel(vec2 uv) {
            vec2 d = kxTexel;
            vec3 s = 4.0 * texc(uv).rgb
              + 2.0 * (texc(uv + vec2(d.x, 0.0)).rgb + texc(uv - vec2(d.x, 0.0)).rgb + texc(uv + vec2(0.0, d.y)).rgb + texc(uv - vec2(0.0, d.y)).rgb)
              + texc(uv + d).rgb + texc(uv - d).rgb + texc(uv + vec2(d.x, -d.y)).rgb + texc(uv + vec2(-d.x, d.y)).rgb;
            return vec4(s / 16.0 * gain, 0.0);
          }`),
      };
      const { down, up } = bloomShaders, u = c.uniforms;
      const pass = (sh, uniforms, from, to, blend) => {
        gl.bindFramebuffer(gl.FRAMEBUFFER, to.fbo);
        gl.viewport(0, 0, to.w, to.h);
        if (blend) gl.enable(gl.BLEND); else gl.disable(gl.BLEND);
        run(programFor(sh.source), { local: c.local, shader: sh, uniforms, blend: 'add' }, f, FULL, from.texture, true, [1, 1]);
      };
      const mainLevel = { texture: main.texture, fbo: main.fbo, w: WIDTH, h: HEIGHT };
      let from = mainLevel;
      for (let i = 0; i < BLOOM_LEVELS; i++) {
        const to = bloomTarget(i);
        pass(down, { kxTexel: [1 / from.w, 1 / from.h], // one source texel: 4 bilinear taps = a 4x4 box
          threshold: u.threshold, knee: u.knee, first: i === 0 ? 1 : 0 }, from, to, false);
        from = to;
      }
      // The wide levels count `radius` each: 0 keeps the glow tight, 1 lets it carry far.
      for (let i = BLOOM_LEVELS - 1; i > 0; i--) {
        const small = bloomTarget(i), big = bloomTarget(i - 1);
        pass(up, { kxTexel: [1 / small.w, 1 / small.h], gain: [u.radius, u.radius, u.radius] }, small, big, true);
      }
      const first = bloomTarget(0);
      pass(up, { kxTexel: [1 / first.w, 1 / first.h], gain: u.tint.map((t) => t * u.intensity) }, first, mainLevel, true);
      gl.viewport(0, 0, WIDTH, HEIGHT);
      gl.bindFramebuffer(gl.FRAMEBUFFER, main.fbo);
      gl.enable(gl.BLEND);
    }

    function execute(commands, f) {
      let current = 0;
      gl.viewport(0, 0, WIDTH, HEIGHT);
      gl.bindFramebuffer(gl.FRAMEBUFFER, targets[0].fbo);
      gl.clearColor(0, 0, 0, 1); gl.clear(gl.COLOR_BUFFER_BIT);
      for (const c of commands) {
        if (c.op === 'clear') {
          gl.clearColor(...c.color, 1); gl.clear(gl.COLOR_BUFFER_BIT);
        } else if (c.op === 'fill') {
          run(programFor(c.shader.source), c, f, FULL, null, false, [1, 1]);
        } else if (c.op === 'bloom') {
          bloomPass(c, f, targets[current]);
        } else if (c.op === 'post') {
          // Read what has been drawn, write the other target, swap. Blending is off for the
          // pass itself: it replaces the frame, it does not composite onto it.
          gl.bindFramebuffer(gl.FRAMEBUFFER, targets[1 - current].fbo);
          gl.disable(gl.BLEND);
          run(programFor(c.shader.source), c, f, FULL, targets[current].texture, true, [1, 1]);
          gl.enable(gl.BLEND);
          current = 1 - current;
        } else {
          const natural = c.resource.naturalSize;
          const [matrix, w, h, pose] = poseOf(c.resource, c);
          if (pose && c.cull && pose.facing <= 0) continue; // its back faces the camera
          c.lit = pose ? 1 - (c.shade ?? 0) * (1 - Math.abs(pose.facing)) : 1;
          c.box = [w, h];
          const scaleUv = c.resource.kind === 'html' ? [1, 1] : fitScale(c.fit, [w, h], natural);
          const source = c.shader ? c.shader.source : PASS_THROUGH;
          const blur = c.prev && blurOf(matrix, poseOf(c.resource, c.prev)[0], shutterOf(c));
          if (blur) run(programFor(source, BLUR_TAIL), c, f, blur.box, c.texture, false, scaleUv, blur);
          else run(programFor(source), c, f, matrix, c.texture, false, scaleUv);
        }
      }
      gl.bindFramebuffer(gl.FRAMEBUFFER, null);
      gl.disable(gl.BLEND);
      run(programFor(PASS_THROUGH), { local: 0 }, f, FULL, targets[current].texture, true, [1, 1]);
      gl.enable(gl.BLEND);
    }

    async function renderFrame(f) { // returns the commands it drew
      let commands;
      try {
        let t = real.now();
        commands = record(f);
        prof.record += real.now() - t;
        await prepare(commands);
        t = real.now();
        execute(commands, f);
        prof.draw += real.now() - t;
      } catch (error) {
        gpuAlive(f); // a lost context fails as "upload failed" or "GLSL error: null": name the cause
        throw error;
      }
      gpuAlive(f);
      return commands;
    }

    // H.264 level (hex, for the avc1 codec string) that fits a size and rate: the smallest
    // whose frame size and macroblock rate limits hold (H.264 Table A-1). One fixed level 4.2
    // (1080p60's ceiling) made every 4K export fail as "no H.264 encoder".
    function avcLevel(width, height, fps) {
      const frame = Math.ceil(width / 16) * Math.ceil(height / 16);
      const LEVELS = [[0x28, 8192, 245760], [0x2A, 8704, 522240], [0x32, 22080, 589824],
        [0x33, 36864, 983040], [0x34, 36864, 2073600], [0x3C, 139264, 4177920],
        [0x3D, 139264, 8355840], [0x3E, 139264, 16711680]];
      const level = LEVELS.find(([, maxFrame, maxRate]) => frame <= maxFrame && frame * fps <= maxRate);
      return (level ? level[0] : 0x3E).toString(16).toUpperCase().padStart(2, '0');
    }

    // ---- host interface (export, planning, inspection) ------------------------------------
    let currentFrame = -1;
    // ---- purity (F-08): a frame drawn twice, after different frames, is the same frame ------
    let plannedBare = []; // per frame: what plan() recorded, `bare`
    const plain = (commands, f) => describe(commands, f, { paths: new Set() }).bare;
    function pixelsNow(f) {
      const pixels = new Uint32Array(WIDTH * HEIGHT);
      gl.readPixels(0, 0, WIDTH, HEIGHT, gl.RGBA, gl.UNSIGNED_BYTE, new Uint8Array(pixels.buffer));
      gpuConfirmed(f);
      return pixels;
    }
    const differing = (a, b) => { // the scenes whose plain numbers differ
      const guilty = [];
      for (let i = 0; i < Math.max(a.length, b.length); i += 2) {
        if (a[i] === b[i] && a[i + 1] === b[i + 1]) continue;
        guilty.push(...[a[i], b[i]].filter((name) => name !== undefined));
        if (a[i] !== b[i]) break; // one of the two drew nothing: the rest no longer lines up
      }
      return guilty;
    };
    // The same picture, drawn twice? Measured on pure edits: Chrome rasterises the very same type
    // up to a pixel elsewhere after a rewind (an animated font-stretch), and a decoded frame can
    // move one level. So a pixel counts as different only when no pixel of the other picture
    // within 2 px is within 3 levels of it, or brackets it with another one. An edge may slide
    // that little; a flat area may not change.
    function samePicture(a, b) {
      const A = new Uint8Array(a.buffer), B = new Uint8Array(b.buffer);
      const odd = (from, other, i) => {
        const x = i % WIDTH, y = (i - x) / WIDTH;
        for (let ch = 0; ch < 3; ch++) {
          const v = from[i * 4 + ch];
          let lo = 255, hi = 0;
          for (let yy = Math.max(0, y - 2); yy <= Math.min(HEIGHT - 1, y + 2); yy++) {
            for (let xx = Math.max(0, x - 2); xx <= Math.min(WIDTH - 1, x + 2); xx++) {
              const w = other[(yy * WIDTH + xx) * 4 + ch];
              if (w < lo) lo = w;
              if (w > hi) hi = w;
            }
          }
          if (v < lo - 3 || v > hi + 3) return true;
        }
        return false;
      };
      let different = 0;
      for (let i = 0; i < a.length; i++) {
        if (a[i] === b[i]) continue;
        // 16 stray pixels are nobody's scene; a real change is thousands.
        if ((odd(A, B, i) || odd(B, A, i)) && ++different > 16) return false;
      }
      return true;
    }
    // What is impure about frame f, given its first drawing and a second one ('' = nothing).
    function impurity(f, first, second) {
      let guilty = differing(first.bare, second.bare);
      if (!guilty.length && plannedBare[f]) guilty = differing(plannedBare[f], first.bare);
      if (!guilty.length) {
        if (samePicture(first.pixels, second.pixels)) return '';
        // The same numbers, another picture: a layer whose content depends on what was drawn before.
        const active = scenes.filter((sc) => f >= sc.start && f < sc.end);
        const layered = new Set(second.commands.filter((c) => c.op === 'draw' && c.resource.kind !== 'video').map((c) => c.scene));
        guilty = (layered.size ? active.filter((sc) => layered.has(sc.name)) : active).map((sc) => sc.name);
      }
      return `scene ${[...new Set(guilty)].map((n) => `"${n}"`).join(', ')} is not a function of its frame: `
        + `frame ${f} came out differently when it was drawn again after other frames`;
    }
    const planned = []; // what plan() learned: { start, end, needs: id -> [source, tail] } per segment
    // The page's own preview draw and the host's draws share textures, the clock and the canvas:
    // overlapped, one recycles a texture the other is about to draw (an export's frame 0 showed
    // the wrong clip frames, intermittently). Every draw runs alone, in the order asked, and
    // a host's call cancels the page's first preview draw if it has not started (nobody looks
    // at an export's page, and on rAF code it would rewind).
    let lane = Promise.resolve(); // settles when the last draw queued is done; never rejects
    const alone = (work) => {
      const done = lane.then(work);
      lane = done.then(() => {}, () => {}); // the failure is the caller's, not the next one's
      return done;
    };
    const hosted = (work) => { real.clear(firstShow); return alone(work); };
    let firstShow = 0; // timer of the page's first preview draw
    async function seek(f) {
      const target = clamp(Math.round(f), 0, FRAMES - 1);
      if (target < pumped && stateful()) {
        throw new Error(`frame ${target} is behind frame ${pumped}, and this edit runs requestAnimationFrame code `
          + 'that carries state, which cannot run backwards: render it from a freshly loaded page (export and '
          + 'render_frames do), or keep its state a function of the frame');
      }
      await renderFrame(target);
      currentFrame = target;
    }
    async function exportRun(jobs, options) {
      // No wait in an export may be open-ended. A GPU-side failure left a decode or the
      // encoder's 'dequeue' pending forever (a draft hung > 10 minutes; an ae_showcase export
      // sat 200 minutes). One watchdog covers every await: nothing moving for STALL_MS fails
      // the export, naming the stage it stalled in (V11-00).
      const STALL_MS = options.stallMs || 30000;
      let stage = 'checking the encoder', beat = real.now(), settled = false, stalled = null;
      const step = (what) => { stage = what; beat = real.now(); };
      const watchdog = new Promise((_, reject) => { stalled = reject; });
      watchdog.catch(() => {});
      let due = 0;
      const arm = (ms) => { due = real.now() + ms; real.timeout(tick, ms); };
      const tick = () => {
        if (settled) return;
        // A timer this late means the page itself was busy, in practice linking a program
        // (one took 29.98 s; F-07): that is work, not a wait nobody answers.
        const late = real.now() - due;
        if (late > 100) beat += late;
        const idle = real.now() - beat;
        if (idle < STALL_MS) { arm(Math.min(1000, STALL_MS - idle + 1)); return; }
        stalled(new Error(`export stalled: nothing moved for ${(idle / 1000).toFixed(0)} s while ${stage} `
          + '(a video decode or the GPU stopped answering); render that frame alone with '
          + 'kinetix render-frames <edit> <frame> to see its error'));
      };
      arm(Math.min(1000, STALL_MS));
      const guard = (promise) => Promise.race([promise, watchdog]);
      try {
        const config = options.config || await guard(host.encoderConfig(options.bitrate, options.latencyMode));
        const started = real.now();
        prof = Object.fromEntries(PHASES.map((k) => [k, 0]));
        // One encoder for the whole run, an IDR forced at each segment's first frame. A fresh
        // encoder per segment (configure + flush + close) cost ~120 ms per 1 s segment: 88 fps
        // vs 138 at 3 s segments (bench/bench_parallel.py). An IDR resets every reference, so
        // all of a segment's bytes come out before the next segment's IDR: a segment is
        // complete, and uploads while the next renders, as soon as a later chunk arrives.
        // Each IDR carries its own SPS/PPS (checked in tests), so segments still splice by
        // byte concat and any cached segment can start a file.
        const stamp = (f) => Math.round((f * 1e6) / RATE);
        let wake = null; // resolves a pending wait when the encoder fails
        const ordered = [...jobs].sort((a, b) => a.start - b.start);
        // Every program of every job is started now, none is waited for until the segment
        // that needs it: the driver compiles the slow ones while earlier segments render.
        const needs = ordered.map(({ start, end }) => planned.filter((p) => p.start < end && start < p.end)
          .flatMap((p) => [...p.needs.values()]));
        for (const list of needs) for (const [source, tail] of list) startProgram(source, tail);
        const compile = async (list) => {
          const t = real.now();
          for (const [source, tail] of list) {
            const entry = startProgram(source, tail);
            if (entry.linked) continue;
            step('compiling shaders');
            finishProgram(entry);
            await new Promise((resolve) => { real.timeout(resolve, 0); });
          }
          prof.compile += real.now() - t;
        };
        const owner = (timestamp) => {
          for (let i = ordered.length - 1; i >= 0; i--) if (timestamp >= stamp(ordered[i].start)) return i;
          return 0;
        };
        const parts = ordered.map(() => []);
        const uploads = [];
        let open = 0, failure = null, colorSpace = null;
        const upload = (i) => {
          const { name } = ordered[i];
          uploads.push(fetch(`/__sink/${name}`, { method: 'PUT', headers: SINK, body: new Blob(parts[i]) }).then((response) => {
            if (!response.ok) throw new Error(`sink rejected ${name}: HTTP ${response.status}`);
          }));
          parts[i] = null;
        };
        const encoder = new VideoEncoder({
          output: (chunk, metadata) => {
            // What the encoder wrote, which its stream no longer says: Chrome 158's hardware
            // encoder writes full-range BT.709 and no colour VUI at all (measured).
            if (!colorSpace && metadata && metadata.decoderConfig && metadata.decoderConfig.colorSpace) {
              colorSpace = metadata.decoderConfig.colorSpace;
            }
            const i = owner(chunk.timestamp);
            while (open < i) upload(open++);
            const bytes = new Uint8Array(chunk.byteLength); chunk.copyTo(bytes); parts[i].push(bytes);
          },
          error: (e) => { failure = e; if (wake) wake(); },
        });
        encoder.configure(config);
        const segmentMs = [];
        // Frames to draw a second time once the run is done (rAF and timer code cannot run
        // backwards: the runtime replays it in order instead).
        const probe = new Map((stateful() ? [] : options.probe || []).map((f) => [f, null]));
        let lost = null; // the GPU reset that ended this run early
        try {
          for (const [i, { start, end }] of ordered.entries()) {
            const segmentStarted = real.now();
            await compile(needs[i]);
            for (let f = start; f < end; f++) {
              if (failure) throw failure;
              step(`rendering frame ${f}`);
              const commands = await guard(renderFrame(f));
              let t = real.now();
              if (probe.has(f)) {
                probe.set(f, { bare: plain(commands, f), pixels: pixelsNow(f) });
                prof.probe += real.now() - t;
                t = real.now();
              }
              const frame = new VideoFrame(canvas, { timestamp: stamp(f) });
              encoder.encode(frame, { keyFrame: f === start });
              frame.close();
              prof.capture += real.now() - t;
              if (encoder.encodeQueueSize > 8) { // backpressure: queued frames are held in VRAM
                t = real.now();
                step(`waiting for the encoder after frame ${f}`);
                await guard(new Promise((resolve) => {
                  wake = resolve;
                  encoder.addEventListener('dequeue', resolve, { once: true });
                }));
                wake = null;
                if (failure) throw failure;
                prof.wait += real.now() - t;
              }
            }
            // Before any later segment opens (which uploads this one): no frame of it was
            // captured from a lost context.
            gpuConfirmed(end - 1);
            segmentMs.push(Math.round(real.now() - segmentStarted));
          }
        } catch (error) {
          let cause = error; // the encoder may be the first to notice a dead GPU process
          if (cause.gpuReset === undefined) {
            try { gpuConfirmed(ordered[segmentMs.length].start); } catch (reset) { cause = reset; }
          }
          if (cause.gpuReset === undefined) throw error;
          lost = { frame: cause.gpuReset, message: cause.message };
        }
        step('flushing the encoder');
        if (lost) {
          // Keep what finished before the reset: the host resumes after it. The encoder may
          // have died with the GPU; then only what already came out is kept.
          if (encoder.state === 'configured') {
            const flushed = encoder.flush().catch((e) => { lost.message += ` (the encoder too: ${e.message})`; });
            await Promise.race([flushed, new Promise((resolve) => { real.timeout(resolve, 5000); })]);
          }
          if (encoder.state !== 'closed') encoder.close();
          const whole = failure ? open : segmentMs.length;
          while (open < whole) upload(open++);
          const refused = (await guard(Promise.allSettled(uploads))).find((r) => r.status === 'rejected');
          if (refused) throw refused.reason;
          return { lost, colorSpace };
        }
        // The second drawing overlaps the encoder's flush: the GPU has nothing else to do.
        const flushed = encoder.flush().then(() => {
          encoder.close();
          if (failure) throw failure;
          while (open < ordered.length) upload(open++);
          return Promise.all(uploads);
        });
        flushed.catch(() => {}); // awaited below
        const phases = { ...prof }, probed = real.now();
        let impure = '';
        if (!stateful()) { // a timer or rAF loop born inside a scene: see above
          // Descending: ascending is one decoder reset instead of three, but repeats the run's own
          // order and misses what depends on it (a CSS transition; mutant-tested).
          for (const f of [...probe.keys()].sort((a, b) => b - a)) {
            step(`drawing frame ${f} a second time`);
            const commands = await guard(renderFrame(f));
            const why = impurity(f, probe.get(f), { commands, bare: plain(commands, f), pixels: pixelsNow(f) });
            impure ||= why;
          }
        }
        phases.probe += real.now() - probed;
        step('flushing the encoder and uploading the segments');
        await guard(flushed);
        if (impure) throw new Error(impure); // after the last upload: the host deletes what came
        if (SOFTWARE_GL) {
          hints.add(`rendering on the CPU (${RENDERER}): no usable GPU, so every shader pass runs per pixel `
            + 'in software (measured at 1080p: simple edits 17-42 fps, blur/halation-heavy edits ~1.4 fps); '
            + 'export at 720p, drop passes nobody sees, or fix the GPU driver (uv run kinetix doctor)');
        }
        const { hardwareAcceleration } = config;
        return { hardwareAcceleration, colorSpace, ms: real.now() - started - phases.probe, phases, segmentMs, hints: [...hints] };
      } finally {
        settled = true;
      }
    }
    async function measure(frames, plates) {
      const W = WIDTH, H = HEIGHT, STRIDE = 3, BINS = 1024, GRID_X = 32, GRID_Y = 18;
      const full = new Uint8Array(W * H * 4), plate = new Uint8Array(W * H * 4), glyphs = new Uint8Array(W * H * 4), inked = new Uint8Array(W * H * 4);
      const linear = Float32Array.from({ length: 256 }, (_, i) => {
        const c = i / 255;
        return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
      });
      const isHtml = (c) => c.op === 'draw' && c.resource.kind === 'html';
      const lum = (px, i) => 0.2126 * linear[px[i]] + 0.7152 * linear[px[i + 1]] + 0.0722 * linear[px[i + 2]];
      const median = (hist, count) => {
        let seen = 0;
        for (let i = 0; i < BINS; i++) { seen += hist[i]; if (seen * 2 >= count) return (i + 0.5) / BINS; }
        return 1;
      };
      const results = [];
      for (const [f, wantPlate] of frames) {
        const commands = record(f);
        if (!commands.some(isHtml)) continue;
        await prepare(commands);
        execute(commands, f);
        gl.readPixels(0, 0, W, H, gl.RGBA, gl.UNSIGNED_BYTE, full);
        execute(commands.filter((c) => !isHtml(c)), f);
        gl.readPixels(0, 0, W, H, gl.RGBA, gl.UNSIGNED_BYTE, plate);
        // Where the glyphs are: the type layers alone over black, no passes. Light the type
        // drives elsewhere (bloom, rays, a glow pass) differs between full and plate too, but
        // it is not type: counting it scored a lit title behind a cut-out as dim (2026-12-13).
        // Over black and over white: light ink shows on one, dark ink on the other.
        execute([{ op: 'clear', color: [0, 0, 0] }, ...commands.filter(isHtml)], f);
        gl.readPixels(0, 0, W, H, gl.RGBA, gl.UNSIGNED_BYTE, glyphs);
        execute([{ op: 'clear', color: [1, 1, 1] }, ...commands.filter(isHtml)], f);
        gl.readPixels(0, 0, W, H, gl.RGBA, gl.UNSIGNED_BYTE, inked);
        gpuConfirmed(f);
        const textHist = new Uint32Array(BINS), plateHist = new Uint32Array(BINS);
        const grid = new Uint32Array(GRID_X * GRID_Y);
        let count = 0, samples = 0;
        for (let y = 0; y < H; y += STRIDE) {
          for (let x = 0; x < W; x += STRIDE) {
            const i = (y * W + x) * 4;
            samples++;
            if (glyphs[i] + glyphs[i + 1] + glyphs[i + 2] < 60 && inked[i] + inked[i + 1] + inked[i + 2] > 705) continue; // not on a glyph
            // ~20 levels per channel: type cores, not a halo of glow or anti-aliasing.
            if (Math.abs(full[i] - plate[i]) + Math.abs(full[i + 1] - plate[i + 1])
              + Math.abs(full[i + 2] - plate[i + 2]) < 60) continue;
            textHist[Math.min(BINS - 1, Math.floor(lum(full, i) * BINS))]++;
            plateHist[Math.min(BINS - 1, Math.floor(lum(plate, i) * BINS))]++;
            // readPixels rows run bottom-up: flip to the picture's top-down rows.
            const row = Math.min(GRID_Y - 1, Math.floor(((H - 1 - y) / H) * GRID_Y));
            grid[row * GRID_X + Math.min(GRID_X - 1, Math.floor((x / W) * GRID_X))]++;
            count++;
          }
        }
        if (!count) continue;
        const text = median(textHist, count), under = median(plateHist, count);
        // How big the smallest type on screen is: the rows holding glyph pixels form spans,
        // one per line of type (italics and hairlines do not matter: a row counts if any glyph
        // touches it); a span is a line when its densest row crosses >= 4 separate strokes
        // (letters, not a rule or a dot). The smallest line's height, as a share of the frame's
        // SHORT side (phones show that side across their width). A 24 px tagline under a 172 px
        // title read as fine to every check, and nobody can read it on a phone (cold ad, 2026-12-14).
        const onGlyph = (i) => !(glyphs[i] + glyphs[i + 1] + glyphs[i + 2] < 60 && inked[i] + inked[i + 1] + inked[i + 2] > 705)
          && Math.abs(full[i] - plate[i]) + Math.abs(full[i + 1] - plate[i + 1]) + Math.abs(full[i + 2] - plate[i + 2]) >= 60;
        let smallest = 0, top = -1, best = 0;
        const strokes = (y) => {
          let n = 0, was = false;
          for (let x = 0; x < W; x += 2) { const on = onGlyph((y * W + x) * 4); if (on && !was) n++; was = on; }
          return n;
        };
        let densest = -1, most = 0;
        for (let y = 0; y <= H; y++) {
          let count = 0;
          if (y < H) for (let x = 0; x < W; x += STRIDE) if (onGlyph((y * W + x) * 4)) count++;
          if (count && top < 0) { top = y; densest = y; most = count; }
          else if (count && count > most) { densest = y; most = count; }
          if (!count && top >= 0) {
            const height = y - top;
            if (height >= 3 && strokes(densest) >= 4 && (!smallest || height < smallest)) smallest = height;
            top = -1; most = 0;
          }
        }
        best = smallest;
        // A cell is type when a tenth of its samples are: anti-aliased edges do not count.
        const perCell = (W / STRIDE / GRID_X) * (H / STRIDE / GRID_Y);
        const cells = [];
        grid.forEach((n, cell) => { if (n >= perCell * 0.1) cells.push(cell); });
        let plateFile = '';
        if (plates && wantPlate) {
          plateFile = `${plates}-f${f}.jpg`; // the sink takes one folder level
          const bitmap = await createImageBitmap(new ImageData(new Uint8ClampedArray(plate.buffer), W, H),
            { imageOrientation: 'flipY', resizeWidth: 640, resizeHeight: Math.round(640 * H / W) });
          const small = new OffscreenCanvas(bitmap.width, bitmap.height);
          small.getContext('2d').drawImage(bitmap, 0, 0);
          const blob = await small.convertToBlob({ type: 'image/jpeg', quality: 0.85 });
          const response = await fetch(`/__sink/${plateFile}`, { method: 'PUT', headers: SINK, body: blob });
          if (!response.ok) throw new Error(`sink rejected ${plateFile}: HTTP ${response.status}`);
        }
        results.push({
          frame: f, coverage: count / samples, text, plate: under,
          ratio: (Math.max(text, under) + 0.05) / (Math.min(text, under) + 0.05),
          cells, plateFile, glyph: best / Math.min(W, H), // the smallest line's height, share of the short side
        });
      }
      currentFrame = -1; // the canvas holds a measurement, not a seeked frame
      return results;
    }
    const host = {
      info: { width: WIDTH, height: HEIGHT, fps: FPS, frames: FRAMES, htmlMode: HTML_IN_CANVAS ? 'html-in-canvas' : 'foreignObject' },
      ready: null,
      driven: false,
      // Every media file the edit reads, so the host can notice one changing on disk.
      mediaSources: () => [...resources.filter((r) => r.kind === 'video').map((r) => r.src), ...audioTracks.map((t) => t.src)],
      // Resolves once frame f is fully drawn.
      seekFrame: (f) => hosted(() => seek(f)),
      // Cache keys for every segment WITHOUT rendering anything: run the callbacks, hash the
      // commands. Microseconds per frame, so a 20-minute edit plans in seconds.
      plan(segmentFrames) {
        const segments = [];
        real.clear(firstShow);
        planned.length = 0;
        plannedBare = [];
        const black = [], moved = []; // runs [start, end): asked-for black; frames unlike the one before
        const extend = (runs, f) => {
          const run = runs[runs.length - 1];
          if (run && run[1] === f) run[1]++; else runs.push([f, f + 1]);
        };
        let before = null;
        let live = null; // rAF-driven code: known once frame 0 has run (after GSAP's takeover)
        for (let start = 0; start < FRAMES; start += segmentFrames) {
          const end = Math.min(start + segmentFrames, FRAMES);
          let a = 0, b = 0;
          const needs = new Map();
          const sees = { paths: new Set(), html: false, code: false, all: false };
          for (let f = start; f < end; f++) {
            const commands = record(f, true);
            programsOf(commands, needs);
            let { text, still, bare } = describe(commands, f, sees);
            plannedBare[f] = bare;
            if (live === null) live = stateful();
            // No command describes what rAF code drew: such frames are tied to the files.
            if (live) { text += `\nR${f}`; sees.all = true; }
            if (live || still !== before) extend(moved, f);
            if (!live && declaresBlack(commands)) extend(black, f);
            before = still;
            a = hash53(text, a); b = hash53(text, b ^ 0x9e3779b9);
          }
          planned.push({ start, end, needs });
          segments.push({ start, end, hash: a.toString(36) + b.toString(36), ...sees, paths: [...sees.paths].sort() });
        }
        return {
          ...host.info, segments, audio: audioTracks, stateful: Boolean(live), black, moved,
          scenes: scenes.map(({ name, start, end }) => ({ name, start, end })),
          faces: readSheets().faces.flatMap((face) => face.urls),
          data: dataSources,
        };
      },
      // The encoder an export uses, resolved before anything renders: with the browser build
      // it is part of every segment's cache key, so two encoders' output never splices into
      // one stream (Chrome 158 changed its SPS and its colour range, ADR-098).
      async encoderConfig(bitrate, latencyMode) {
        const config = { codec: `avc1.6400${avcLevel(WIDTH, HEIGHT, RATE)}`, width: WIDTH, height: HEIGHT, framerate: RATE, bitrate };
        for (const hardwareAcceleration of ['prefer-hardware', 'prefer-software']) {
          if ((await VideoEncoder.isConfigSupported({ ...config, hardwareAcceleration })).supported) {
            return { ...config, hardwareAcceleration, latencyMode: latencyMode || 'quality', avc: { format: 'annexb' } };
          }
        }
        throw new Error(`no H.264 encoder for ${WIDTH}x${HEIGHT} at ${RATE.toFixed(2)} fps (${config.codec}) in this browser: `
          + 'check with uv run kinetix doctor; a smaller size or frame rate may fit');
      },
      exportSegments: (jobs, options) => hosted(() => exportRun(jobs, options)),
      async frameHash() {
        const pixels = new Uint8Array(WIDTH * HEIGHT * 4);
        gl.readPixels(0, 0, WIDTH, HEIGHT, gl.RGBA, gl.UNSIGNED_BYTE, pixels);
        gpuConfirmed(currentFrame);
        const digest = await crypto.subtle.digest('SHA-256', pixels);
        return [...new Uint8Array(digest)].map((b) => b.toString(16).padStart(2, '0')).join('');
      },
      // Type contrast, for lint: each of `frames` ([frame, wantPlate] pairs, ascending) that
      // draws an HTML layer is drawn twice, with and without its HTML layers. Pixels that change are the type;
      // the same pixels in the second image are the plate under it. Returns only numbers:
      // median relative luminance of each, their WCAG ratio, and the type's coverage.
      // Also where the type is (`cells`: indices into a GRID_X x GRID_Y grid, row-major
      // from the top-left, of cells the type covers) and, for frames with wantPlate, the
      // plate as a small JPEG in the sink folder `plates`, for a face check. The host picks
      // the frames, so it can re-measure only the segments that changed.
      measureType: (frames, plates = '') => hosted(() => measure(frames, plates)),
      // Many frames from one loaded page, scaled to `width`, as base64 JPEGs in the order
      // given (ascending: rAF state only runs forward). One page load for the batch: a page
      // load per frame (savePng, one page per frame) measured 550 ms a frame, this ~70 ms.
      snapshots: (frames, width) => hosted(async () => {
        const w = Math.max(16, Math.round(width)), h = Math.max(16, Math.round((w * HEIGHT) / WIDTH / 2) * 2);
        const small = new OffscreenCanvas(w, h);
        const ctx = small.getContext('2d');
        const out = [];
        for (const f of frames) {
          await seek(f);
          // Same task as the draw: a WebGL drawing buffer is cleared once it is composited.
          ctx.drawImage(canvas, 0, 0, w, h);
          gpuConfirmed(f);
          const bytes = new Uint8Array(await (await small.convertToBlob({ type: 'image/jpeg', quality: 0.9 })).arrayBuffer());
          let text = '';
          for (let i = 0; i < bytes.length; i += 0x8000) text += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
          out.push(btoa(text));
        }
        return out;
      }),
      // Render one frame and hand it to the host as a PNG, so an agent can look at its work.
      savePng: (f, name) => hosted(async () => {
        await seek(f);
        const blob = await new Promise((resolve) => canvas.toBlob(resolve, 'image/png'));
        gpuConfirmed(f);
        const response = await fetch(`/__sink/${name}`, { method: 'PUT', headers: SINK, body: blob });
        if (!response.ok) throw new Error(`sink rejected ${name}: HTTP ${response.status}`);
      }),
    };
    window.__kinetix = host;

    // ---- live player: UI only. It picks WHICH frame to show; rendering never sees a clock.
    // Looked up on `bar`, not `document`: the bar may not be mounted yet (see `mounted`).
    const scrub = bar.querySelector('#k-scrub'), readout = bar.querySelector('#k-readout');
    const toggle = bar.querySelector('#k-toggle');
    scrub.max = FRAMES - 1;
    // Latest-wins: scrubbing can ask for frames faster than they draw. While one seek runs,
    // only the newest request is kept, so the picture never trails a queue of stale frames.
    let wanted = 0, drawn = -1, seeking = false;
    async function show(f) {
      real.clear(firstShow); // whoever asks first decides what is shown
      wanted = clamp(Math.round(f), 0, FRAMES - 1);
      if (wanted < pumped && stateful()) {
        // rAF state cannot run backwards: reload and replay up to the frame, so what is on
        // screen is what the export holds (~1 s; edits without rAF state seek instantly).
        sessionStorage.setItem(RESUME, JSON.stringify({ frame: wanted, playing: Boolean(playing) }));
        location.reload();
        return;
      }
      if (seeking) return;
      seeking = true;
      try {
        while (drawn !== wanted) {
          await alone(() => seek(wanted));
          drawn = currentFrame;
          scrub.value = drawn;
          readout.textContent = `${String(drawn).padStart(5, '0')} / ${FRAMES - 1}   ${(drawn / RATE).toFixed(2)}s`;
          errorBox.textContent = '';
        }
      } catch (error) {
        errorBox.textContent = error.message;
        drawn = wanted;
      } finally {
        seeking = false;
      }
      real.clear(strictLook);
      if (!window.Kinetix.strict || Number(strictBox.dataset.frame) !== drawn) strictBox.hidden = true;
      if (window.Kinetix.strict && !playing && drawn === wanted) strictLook = real.timeout(strictCheck, 250, drawn);
    }
    // Kinetix.strict: while nobody plays or scrubs, the frame on screen is drawn again after
    // another one. Not the same picture: the scene is named on it, before an export refuses it.
    let strictLook = 0;
    const strictCheck = (f) => alone(async () => {
      if (stateful() || wanted !== f || playing) return;
      const look = async (at) => { const commands = await renderFrame(at); return { commands, bare: plain(commands, at), pixels: pixelsNow(at) }; };
      try {
        const first = await look(f);
        await renderFrame((f + Math.ceil(FRAMES / 2)) % FRAMES);
        const why = impurity(f, first, await look(f));
        strictBox.textContent = why && `${why}: an export would refuse it`;
        strictBox.hidden = !why;
        strictBox.dataset.frame = f;
      } catch (error) {
        errorBox.textContent = error.message;
      }
    });
    const RESUME = `kinetix:resume:${location.pathname}`;
    const players = []; // <audio> elements, created when the edit is ready
    let playing = null;
    function setPlaying(on) {
      const from = drawn >= FRAMES - 1 ? 0 : Math.max(drawn, 0);
      playing = on ? { startedAt: real.now(), from } : null;
      toggle.textContent = on ? 'pause' : 'play';
      for (const { element, track } of players) {
        if (!on || !audible(track, from)) { element.pause(); continue; }
        element.currentTime = track.from + (from - track.at) / RATE;
        element.volume = clamp(gainAt(track, from));
        element.play().catch(() => {});
      }
      if (on) real.raf(tick);
    }
    function tick(now) {
      if (!playing) return;
      const f = playing.from + Math.floor(((now - playing.startedAt) / 1000) * RATE);
      if (f >= FRAMES) { setPlaying(false); return; }
      // Tracks that start later begin when the playhead reaches them, stop after their
      // length, and follow their gain curve (preview clamps gain to 1; the export does not).
      for (const { element, track } of players) {
        if (!audible(track, f)) { if (!element.paused) element.pause(); continue; }
        element.volume = clamp(gainAt(track, f));
        if (element.paused && f < track.at + 2) {
          element.currentTime = track.from + (f - track.at) / RATE;
          element.play().catch(() => {});
        }
      }
      show(f);
      real.raf(tick);
    }
    toggle.addEventListener('click', () => setPlaying(!playing));
    scrub.addEventListener('input', () => { setPlaying(false); show(Number(scrub.value)); });
    addEventListener('keydown', (e) => {
      if (e.code === 'Space') { e.preventDefault(); setPlaying(!playing); }
      if (e.code === 'ArrowRight') { setPlaying(false); show(drawn + 1); }
      if (e.code === 'ArrowLeft') { setPlaying(false); show(drawn - 1); }
    });

    // The edit is ready one task after the author's script finishes declaring things.
    host.ready = new Promise((resolve, reject) => {
      real.timeout(async () => {
        try {
          await Promise.all([mounted, ...pending]);
          // Web fonts must be loaded before the first DOM snapshot, or frame 0 is drawn in a
          // fallback font and later frames in the real one. Library faces load up front too:
          // text that first appears at frame 300 (or gets its font from JS) must not be
          // captured in a fallback font while the real one is still loading.
          // Every face counts, not only the library's: an author's own @font-face (or a
          // FontFace added from JS) is lazy and invisible while loading, so text that first
          // appears mid-edit was captured blank (measured: 0.7% ink vs 10.8%).
          await Promise.all([...document.fonts].map((face) => face.load().catch(() => {
            const src = [...document.styleSheets].flatMap((sheet) => {
              try { return [...sheet.cssRules]; } catch { return []; } // cross-origin sheet
            }).find((rule) => rule instanceof CSSFontFaceRule
              && rule.style.getPropertyValue('font-family').replace(/["']/g, '') === face.family.replace(/["']/g, ''));
            const where = src ? ` from ${src.style.getPropertyValue('src')}` : '';
            throw new Error(`font "${face.family.replace(/["']/g, '')}" failed to load${where}: `
              + 'put the font file at that path, relative to edit.html');
          })));
          await document.fonts.ready;
          if (!scenes.length) throw new Error('the edit declares no scenes: call k.scene(name, start, end, draw)');
          for (const track of audioTracks) {
            const element = new Audio(`/__kinetix/media?src=${encodeURIComponent(track.src)}`);
            element.volume = clamp(gainAt(track, track.at)); element.preload = 'auto';
            players.push({ element, track });
          }
          loaded = settled = true;
          for (const el of document.querySelectorAll('*')) if (el.shadowRoot) roots.add(el.shadowRoot); // declarative
          resolve();
          const resume = JSON.parse(sessionStorage.getItem(RESUME) || 'null');
          sessionStorage.removeItem(RESUME);
          // A host that drives the page says so (`driven`): its plan must be the first to run a
          // scene, or what an impure one does first depends on a race. Otherwise long enough for
          // a plan() to arrive first, too short to see.
          if (!host.driven) firstShow = real.timeout(async () => {
            await show(resume ? resume.frame : 0);
            if (resume && resume.playing) setPlaying(true);
          }, 50);
        } catch (error) {
          errorBox.textContent = error.message;
          reject(error);
        }
      }, 0);
    });
    host.ready.catch(() => {}); // surfaced on screen and to the exporter; not an unhandled rejection

    // JSON from the edit's folder (captions, cut lists, analysis), loaded before frame 0:
    // const lines = k.data('captions.json'); then read lines.value inside scenes. Data too
    // big for an agent's context lives in a file, not pasted into edit.html.
    function data(src) {
      declareFirst(`k.data('${src}')`);
      const holder = { value: undefined };
      // 'a#b.json' is a file name, not a path with a fragment (F-37).
      const url = new URL(src.split('/').map(encodeURIComponent).join('/'), document.baseURI);
      dataSources.push(url.pathname);
      pending.push(fetch(url).then(async (response) => {
        if (!response.ok) throw new Error(`k.data('${src}'): ${response.status} ${response.statusText} (paths are relative to edit.html)`);
        holder.value = await response.json();
      }));
      return holder;
    }

    // Speed ramp: stops [[editFrame, speed, ease?], ...] (speed 1 = real time, 0.25 = 4x
    // slow motion, 3 = fast; ease = how the speed ARRIVES, like K.key). Returns t(f): source
    // seconds elapsed by edit frame f (fractional f fine). Draw with
    // s.draw(clip, { time: from + ramp(s.frame) }). Integrated once with the midpoint rule
    // into prefix sums up to the last stop (constant speed after it: closed form), so any
    // frame costs O(1) and memory is the ramp's length, not the edit's: a 20-minute draft
    // with a ramp per shot would otherwise hold ~230 MB of sums.
    function ramp(stops) {
      if (!Array.isArray(stops) || !stops.length) throw new Error('k.ramp: expected [[frame, speed, ease?], ...]');
      const last = Math.max(0, Math.ceil(stops[stops.length - 1][0]));
      const sums = new Float64Array(last + 2);
      for (let i = 0; i <= last; i++) sums[i + 1] = sums[i] + key(i + 0.5, stops) / RATE;
      const tail = stops[stops.length - 1][1] / RATE;
      return (f) => {
        if (f < 0) return f * stops[0][1] / RATE;
        if (f > last + 1) return sums[last + 1] + (f - last - 1) * tail;
        const i = Math.floor(f);
        return sums[i] + (f - i) * key(i + 0.5, stops) / RATE;
      };
    }

    // Hold frame 0 until a promise settles (a font, a model, an import): call it at the top.
    function wait(promise) {
      declareFirst('k.wait(...)');
      pending.push(Promise.resolve(promise));
      return promise;
    }

    // camera: a camera as plain numbers; k.camera() is the default one (its zoom, its pos).
    return { width: WIDTH, height: HEIGHT, fps: RATE, frames: FRAMES, video, html, canvas: fromCanvas, shader, audio, scene, ramp, data, wait, camera: cameraOf };
  }

  // Kinetix.time: the frame being rendered, for code outside scene callbacks (an rAF loop,
  // a library hook). planning = only hashing commands: skip heavy rendering then.
  const time = {
    get frame() { return clock.frame; },
    get seconds() { return clock.ms / 1000; },
    get planning() { return clock.planning; },
  };
  // Typefaces from the pinned library (vendor.toml [fonts]), declared by family name so an
  // edit just writes font-family: "Archivo". Called once by the served runtime.
  const fonts = [];
  // `named`: families the edit's files name. They are loaded here and now (a synchronous request
  // on loopback, a few ms each): a script that measures type (getBBox, offsetWidth, a GSAP
  // origin) before its typeface arrived planned other segments in a fresh browser than in a
  // warm one. The rest load by @font-face before frame 0.
  function declareFonts(faces, named = []) {
    for (const face of faces.filter((f) => named.includes(f.family))) {
      const request = new XMLHttpRequest();
      request.open('GET', face.src, false);
      request.overrideMimeType('text/plain; charset=x-user-defined'); // a synchronous request has no arraybuffer
      request.send();
      const text = request.responseText, bytes = new Uint8Array(text.length);
      for (let i = 0; i < text.length; i++) bytes[i] = text.charCodeAt(i); // the low byte is the byte
      document.fonts.add(new FontFace(face.family, bytes, { style: face.style, weight: face.weight, stretch: face.stretch, display: 'block' }));
    }
    const css = faces.filter((f) => !named.includes(f.family)).map((f) => `@font-face{font-family:"${f.family}";src:url("${f.src}") format("truetype");`
      + `font-style:${f.style};font-weight:${f.weight};font-stretch:${f.stretch};font-display:block}`).join('');
    const style = document.createElement('style');
    style.dataset.kinetix = 'fonts';
    style.textContent = css;
    (document.head || document.documentElement).append(style);
    fonts.push(...faces);
  }
  // ---- the Studio's player (ADR-111): the Studio frames this page from ANOTHER origin, so an
  // edit's code can never call the Studio's routes or read its page. It drives the player
  // through these messages only, from the origin named in `?studio=` and nowhere else.
  const STUDIO = new URLSearchParams(location.search).get('studio') || '';
  if (window.parent !== window && /^http:\/\/(127\.0\.0\.1|localhost):\d+$/.test(STUDIO)) {
    const tell = (message) => window.parent.postMessage({ kinetix: true, ...message }, STUDIO);
    const $ = (selector) => document.querySelector(selector);
    const text = (error) => String((error && error.stack) || error);
    const typing = (el) => el && (el.isContentEditable || el.tagName === 'TEXTAREA'
      || (el.tagName === 'INPUT' && !['range', 'button', 'checkbox'].includes(el.type)));
    // Keys inside the player are the Studio's (captured before the page's own handlers): one
    // owner of the playhead, so nothing steps twice.
    window.addEventListener('keydown', (e) => {
      if (typing(e.target)) return;
      e.stopImmediatePropagation();
      e.preventDefault();
      const { key, code, ctrlKey, metaKey, shiftKey, altKey, repeat } = e;
      tell({ type: 'key', key, code, ctrlKey, metaKey, shiftKey, altKey, repeat });
    }, true);
    let last = '';
    const report = () => { // what the Studio follows: the player's frame, play state, picture box
      const scrub = $('#k-scrub'), stage = $('#k-stage');
      const box = stage ? stage.getBoundingClientRect() : null;
      const state = {
        frame: scrub ? Number(scrub.value) : -1,
        playing: ($('#k-toggle') || {}).textContent === 'pause',
        stage: box && { left: box.left, top: box.top, width: box.width, height: box.height,
          pixels: [stage.width, stage.height] },
      };
      const now = JSON.stringify(state);
      if (now !== last) { last = now; tell({ type: 'state', ...state }); }
      real.raf(report);
    };
    window.addEventListener('load', () => {
      window.addEventListener('error', (e) => tell({ type: 'error',
        text: text(e.error || `${e.message} (${e.filename}:${e.lineno})`) }));
      window.addEventListener('unhandledrejection', (e) => tell({ type: 'error', text: text(e.reason) }));
      const kx = window.__kinetix;
      tell({ type: 'load', errors: thrown.slice(), started: Boolean(kx), runtime: Boolean(window.Kinetix) });
      if (!kx) return;
      const scrub = $('#k-scrub');
      // A person dragging the player's own slider moves the playhead; the Studio's seeks
      // dispatch untrusted input events and are already the playhead.
      if (scrub) scrub.addEventListener('input', (e) => { if (e.isTrusted) tell({ type: 'scrubbed', frame: Number(scrub.value) }); });
      kx.ready.then(() => { tell({ type: 'ready', effects: Object.keys(window.kxEffects || {}) }); report(); },
        (error) => tell({ type: 'failed', text: text(error) }));
    });
    window.addEventListener('message', async (e) => {
      if (e.source !== window.parent || e.origin !== STUDIO || !e.data || !e.data.kinetix) return;
      const order = e.data;
      if (order.type === 'seek') {
        const scrub = $('#k-scrub');
        if (scrub) { scrub.value = order.frame; scrub.dispatchEvent(new Event('input')); }
      } else if (order.type === 'toggle') {
        const toggle = $('#k-toggle');
        if (toggle) toggle.click();
      } else if (order.type === 'strict') {
        window.Kinetix.strict = Boolean(order.on);
      } else if (order.type === 'reload') {
        // The page resumes at this frame after the reload (RESUME, in the live player).
        sessionStorage.setItem(`kinetix:resume:${location.pathname}`,
          JSON.stringify({ frame: order.frame, playing: false }));
        location.reload();
      } else if (order.type === 'snapshot') {
        // The edit's own picture at a frame, `width` wide: read in the same task seekFrame
        // resolves in, since a WebGL drawing buffer is cleared once it is composited.
        const kx = window.__kinetix, stage = $('#k-stage');
        try {
          if (!kx || !stage) throw new Error('the edit is not ready');
          await kx.seekFrame(order.frame);
          const c = document.createElement('canvas');
          c.width = order.width; c.height = Math.round(order.width * stage.height / stage.width);
          c.getContext('2d').drawImage(stage, 0, 0, c.width, c.height);
          tell({ type: 'snapshot', id: order.id, url: c.toDataURL('image/png') });
        } catch (error) {
          tell({ type: 'snapshot', id: order.id, error: text(error) });
        }
      }
    });
  }

  window.Kinetix = {
    strict: false, // the Studio sets it: see strictCheck
    edit, ease, key, lerp, clamp, remap, random, pulse, beat, caption, captionInto, shake, toFrame, time,
    hash: hash53,
    fonts, declareFonts,
  };
})();
