// KinetixHTML engine. Inlined into every edit.html after `TIMELINE` and `SHADERS`.
//
// The one rule: a frame's pixels are a pure function of (frame index, TIMELINE, assets).
// Nothing in render() may read a clock, a random number, or state left by another frame.
// Live preview and export both call render(f); there is no second code path to drift.
(() => {
  'use strict';

  const [WIDTH, HEIGHT] = TIMELINE.size;
  const FPS = TIMELINE.fps[0] / TIMELINE.fps[1];
  const canvas = document.getElementById('stage');
  canvas.width = WIDTH;
  canvas.height = HEIGHT;
  const gl = canvas.getContext('webgl2', { alpha: false, antialias: false, premultipliedAlpha: true });
  if (!gl) throw new Error('WebGL2 is not available');

  // ---- animation -------------------------------------------------------------------
  // An ease describes the move ARRIVING at its keyframe, so "outExpo" on a keyframe means
  // "decelerate into this pose" regardless of what came before.
  const EASE = {
    linear: (t) => t,
    inCubic: (t) => t * t * t,
    outCubic: (t) => 1 - (1 - t) ** 3,
    inOutCubic: (t) => (t < 0.5 ? 4 * t * t * t : 1 - (-2 * t + 2) ** 3 / 2),
    inQuint: (t) => t ** 5,
    outQuint: (t) => 1 - (1 - t) ** 5,
    outExpo: (t) => (t >= 1 ? 1 : 1 - 2 ** (-10 * t)),
    outBack: (t) => 1 + 2.70158 * (t - 1) ** 3 + 1.70158 * (t - 1) ** 2,
  };

  const mix = (a, b, t) => (typeof a === 'number' ? a + (b - a) * t : a.map((x, i) => x + (b[i] - x) * t));

  // value is a constant (number or number[]) or keyframes [{f, v, ease?}] sorted by f.
  function sample(value, f, fallback) {
    if (value === undefined) return fallback;
    if (typeof value === 'number' || typeof value[0] === 'number') return value;
    if (f <= value[0].f) return value[0].v;
    const last = value[value.length - 1];
    if (f >= last.f) return last.v;
    let lo = 0, hi = value.length - 1; // invariant: value[lo].f <= f < value[hi].f
    while (hi - lo > 1) {
      const mid = (lo + hi) >> 1;
      if (value[mid].f <= f) lo = mid; else hi = mid;
    }
    const a = value[lo], b = value[hi];
    return mix(a.v, b.v, EASE[b.ease || 'linear']((f - a.f) / (b.f - a.f)));
  }

  // ---- which layers are alive at frame f -------------------------------------------
  // The active set only changes at a layer's in/out frame. Between two such change points
  // it is constant, so it is computed once per span and reused: playback costs one range
  // check per frame instead of a scan of every layer, and z-order (array order) is kept.
  const changePoints = [...new Set(TIMELINE.layers.flatMap((l) => [l.in, l.out]))].sort((a, b) => a - b);
  let span = { from: 0, to: -1, layers: [] };
  function activeLayers(f) {
    if (f >= span.from && f < span.to) return span.layers;
    let lo = 0, hi = changePoints.length; // first change point strictly after f
    while (lo < hi) {
      const mid = (lo + hi) >> 1;
      if (changePoints[mid] <= f) lo = mid + 1; else hi = mid;
    }
    span = {
      from: lo > 0 ? changePoints[lo - 1] : -Infinity,
      to: lo < changePoints.length ? changePoints[lo] : Infinity,
      layers: TIMELINE.layers.filter((l) => l.in <= f && f < l.out),
    };
    return span.layers;
  }

  // ---- GPU programs ----------------------------------------------------------------
  const VERTEX = `#version 300 es
    in vec2 corner;            // unit quad, -1..1
    uniform mat3 toClip;       // layer space -> clip space
    out vec2 uv;
    void main() {
      uv = corner * 0.5 + 0.5;
      gl_Position = vec4((toClip * vec3(corner, 1.0)).xy, 0.0, 1.0);
    }`;
  const FRAGMENT_HEAD = `#version 300 es
    precision highp float;
    in vec2 uv;
    uniform float frame;
    uniform float opacity;
    uniform vec2 resolution;
    out vec4 outColor;`;
  // Every layer writes premultiplied alpha, so one blend equation composites them all.
  const FRAGMENT_TAIL = `
    void main() { vec4 c = layer(uv); outColor = vec4(c.rgb * c.a, c.a) * opacity; }`;
  const SOLID = 'uniform vec4 color; vec4 layer(vec2 p) { return color; }';

  function compile(body) {
    const program = gl.createProgram();
    for (const [type, source] of [[gl.VERTEX_SHADER, VERTEX], [gl.FRAGMENT_SHADER, FRAGMENT_HEAD + body + FRAGMENT_TAIL]]) {
      const shader = gl.createShader(type);
      gl.shaderSource(shader, source);
      gl.compileShader(shader);
      if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(shader));
      gl.attachShader(program, shader);
    }
    gl.bindAttribLocation(program, 0, 'corner');
    gl.linkProgram(program);
    if (!gl.getProgramParameter(program, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(program));
    return program;
  }

  const programs = { solid: compile(SOLID) };
  for (const [name, shader] of Object.entries(SHADERS)) programs[`shader:${name}`] = compile(shader.source);

  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), gl.STATIC_DRAW);
  gl.enableVertexAttribArray(0);
  gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);
  gl.enable(gl.BLEND);
  gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA); // premultiplied "over"

  // Layer space is pixels, origin top-left, y down. Column-major mat3 for GLSL.
  function toClip(position, size, scale, rotationDeg) {
    const r = (rotationDeg * Math.PI) / 180, cos = Math.cos(r), sin = Math.sin(r);
    const hx = (size[0] / 2) * scale[0], hy = (size[1] / 2) * scale[1];
    const sx = 2 / WIDTH, sy = -2 / HEIGHT; // pixels -> clip, flipping y
    return [
      cos * hx * sx, sin * hx * sy, 0,
      -sin * hy * sx, cos * hy * sy, 0,
      position[0] * sx - 1, position[1] * sy + 1, 1,
    ];
  }

  function drawLayer(layer, f) {
    const program = programs[layer.type === 'shader' ? `shader:${layer.shader}` : layer.type];
    gl.useProgram(program);
    const at = (name) => gl.getUniformLocation(program, name);
    const scale = sample(layer.scale, f, 1);
    gl.uniformMatrix3fv(at('toClip'), false, toClip(
      sample(layer.position, f, [WIDTH / 2, HEIGHT / 2]),
      layer.size || [WIDTH, HEIGHT],
      typeof scale === 'number' ? [scale, scale] : scale,
      sample(layer.rotation, f, 0),
    ));
    gl.uniform1f(at('frame'), f - layer.in); // layer-local time: moving a layer keeps its look
    gl.uniform1f(at('opacity'), sample(layer.opacity, f, 1));
    gl.uniform2f(at('resolution'), WIDTH, HEIGHT);
    if (layer.type === 'solid') gl.uniform4fv(at('color'), sample(layer.color, f));
    if (layer.type === 'shader') {
      for (const name of SHADERS[layer.shader].uniforms) {
        gl.uniform1f(at(name), sample((layer.params || {})[name], f, 0));
      }
    }
    gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
  }

  function render(f) {
    const [r, g, b] = TIMELINE.background || [0, 0, 0];
    gl.viewport(0, 0, WIDTH, HEIGHT);
    gl.clearColor(r, g, b, 1);
    gl.clear(gl.COLOR_BUFFER_BIT);
    for (const layer of activeLayers(f)) drawLayer(layer, f);
  }

  // ---- export: one independent Annex B stream per segment (ADR-017) ----------------
  async function encodeSegment({ start, end, name }, options) {
    const parts = [];
    let failure = null;
    const encoder = new VideoEncoder({
      output: (chunk) => { const b = new Uint8Array(chunk.byteLength); chunk.copyTo(b); parts.push(b); },
      error: (e) => { failure = e; },
    });
    // A fresh encoder per segment is what makes segments splice-able: its first frame is
    // an IDR carrying SPS/PPS and nothing in it can reference another segment.
    encoder.configure({
      codec: 'avc1.64002A', width: WIDTH, height: HEIGHT, framerate: FPS,
      bitrate: options.bitrate, hardwareAcceleration: options.hardwareAcceleration,
      latencyMode: 'quality', avc: { format: 'annexb' },
    });
    for (let f = start; f < end; f++) {
      if (failure) throw failure;
      render(f);
      const frame = new VideoFrame(canvas, { timestamp: Math.round(((f - start) * 1e6) / FPS) });
      encoder.encode(frame, { keyFrame: f === start });
      frame.close();
      if (encoder.encodeQueueSize > 8) { // backpressure: queued frames are held in VRAM
        await new Promise((resolve) => encoder.addEventListener('dequeue', resolve, { once: true }));
      }
    }
    await encoder.flush();
    encoder.close();
    if (failure) throw failure;
    const response = await fetch(`/__sink/${name}`, { method: 'PUT', body: new Blob(parts) });
    if (!response.ok) throw new Error(`sink rejected ${name}: HTTP ${response.status}`);
    return { name, frames: end - start, bytes: parts.reduce((n, p) => n + p.byteLength, 0) };
  }

  async function exportSegments(segments, options) {
    const config = { codec: 'avc1.64002A', width: WIDTH, height: HEIGHT, framerate: FPS, bitrate: options.bitrate };
    let hardwareAcceleration = 'prefer-hardware';
    if (!(await VideoEncoder.isConfigSupported({ ...config, hardwareAcceleration })).supported) {
      hardwareAcceleration = 'prefer-software';
      if (!(await VideoEncoder.isConfigSupported({ ...config, hardwareAcceleration })).supported) {
        throw new Error('this browser has no H.264 WebCodecs encoder');
      }
    }
    const started = performance.now();
    const done = [];
    for (const segment of segments) done.push(await encodeSegment(segment, { ...options, hardwareAcceleration }));
    return { hardwareAcceleration, ms: performance.now() - started, segments: done };
  }

  async function frameHash() {
    const pixels = new Uint8Array(WIDTH * HEIGHT * 4);
    gl.readPixels(0, 0, WIDTH, HEIGHT, gl.RGBA, gl.UNSIGNED_BYTE, pixels);
    const digest = await crypto.subtle.digest('SHA-256', pixels);
    return [...new Uint8Array(digest)].map((b) => b.toString(16).padStart(2, '0')).join('');
  }

  let current = 0;
  const kinetix = {
    timeline: TIMELINE,
    ready: Promise.resolve(), // becomes a real wait once video/font assets exist
    frame: () => current,
    async seekFrame(f) {
      current = Math.max(0, Math.min(TIMELINE.durationFrames - 1, Math.round(f)));
      render(current);
    },
    renderAtTime: (t) => kinetix.seekFrame(t * FPS),
    frameHash,
    exportSegments,
  };
  window.__kinetix = kinetix;

  // ---- live player: UI only. It chooses WHICH frame to show; render() never sees a clock.
  const scrub = document.getElementById('scrub');
  const readout = document.getElementById('readout');
  const toggle = document.getElementById('toggle');
  scrub.max = TIMELINE.durationFrames - 1;
  function show(f) {
    kinetix.seekFrame(f);
    scrub.value = current;
    readout.textContent = `${String(current).padStart(5, '0')} / ${TIMELINE.durationFrames - 1}   ${(current / FPS).toFixed(2)}s`;
  }
  let playing = null; // { startedAt, fromFrame } while playing
  function tick(now) {
    if (!playing) return;
    const f = playing.fromFrame + Math.floor(((now - playing.startedAt) / 1000) * FPS);
    if (f >= TIMELINE.durationFrames) { playing = null; toggle.textContent = 'play'; return; }
    show(f);
    requestAnimationFrame(tick);
  }
  function setPlaying(on) {
    playing = on ? { startedAt: performance.now(), fromFrame: current >= TIMELINE.durationFrames - 1 ? 0 : current } : null;
    toggle.textContent = on ? 'pause' : 'play';
    if (on) requestAnimationFrame(tick);
  }
  toggle.addEventListener('click', () => setPlaying(!playing));
  scrub.addEventListener('input', () => { setPlaying(false); show(Number(scrub.value)); });
  addEventListener('keydown', (e) => {
    if (e.code === 'Space') { e.preventDefault(); setPlaying(!playing); }
    if (e.code === 'ArrowRight') { setPlaying(false); show(current + 1); }
    if (e.code === 'ArrowLeft') { setPlaying(false); show(current - 1); }
  });
  show(0);
})();
