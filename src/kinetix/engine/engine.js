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
  // uvScale > 1 on an axis means the footage is narrower than the layer box there
  // ("contain"): outside the picture the layer is transparent, not smeared edge pixels.
  const VIDEO = `uniform sampler2D picture; uniform vec2 uvScale;
    vec4 layer(vec2 p) {
      vec2 q = 0.5 + (p - 0.5) * uvScale;
      if (any(lessThan(q, vec2(0.0))) || any(greaterThan(q, vec2(1.0)))) return vec4(0.0);
      return vec4(texture(picture, q).rgb, 1.0);
    }`;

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

  const programs = { solid: compile(SOLID), video: compile(VIDEO) };
  for (const [name, shader] of Object.entries(SHADERS)) programs[`shader:${name}`] = compile(shader.source);

  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), gl.STATIC_DRAW);
  gl.enableVertexAttribArray(0);
  gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);
  gl.enable(gl.BLEND);
  gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA); // premultiplied "over"

  // ---- video: any frame is one Range request + one decode ---------------------------
  // The proxy is an all-intra Annex B stream whose every frame carries its own SPS/PPS,
  // and ASSETS holds each frame's byte offset. So there is no container to demux and no
  // GOP to walk: frame k is bytes [offsets[k], offsets[k+1]) handed to a VideoDecoder.
  // Measured before building (bench/bench_video.py): 4.5 ms per random frame, 1500 fps
  // in order. That is why decode is simply one-frame-at-a-time with no lookahead queue.
  const BLOCK_FRAMES = 32; // frames fetched per Range request
  const MAX_BLOCKS = 6;    // per asset; bounds memory while scrubbing a long clip

  function videoSource(asset) {
    const blocks = new Map(); // block number -> Promise<{ bytes, base }>, oldest first
    const end = (k) => (k + 1 < asset.offsets.length ? asset.offsets[k + 1] : asset.size);
    function block(number) {
      if (!blocks.has(number)) {
        const first = number * BLOCK_FRAMES;
        const last = Math.min(first + BLOCK_FRAMES, asset.offsets.length) - 1;
        const base = asset.offsets[first];
        const request = fetch(asset.url, { headers: { Range: `bytes=${base}-${end(last) - 1}` } })
          .then((response) => {
            if (!response.ok) throw new Error(`${asset.url}: HTTP ${response.status}`);
            return response.arrayBuffer();
          })
          .then((buffer) => ({ bytes: new Uint8Array(buffer), base }));
        blocks.set(number, request);
        if (blocks.size > MAX_BLOCKS) blocks.delete(blocks.keys().next().value);
      }
      return blocks.get(number);
    }

    let deliver = null, failure = null;
    const decoder = new VideoDecoder({ output: (frame) => deliver(frame), error: (e) => { failure = e; } });
    decoder.configure({ codec: asset.codec, optimizeForLatency: true });
    let queue = Promise.resolve(); // the decoder has one output slot: decodes run one by one

    return {
      // Resolves to the VideoFrame for source frame k. The caller must close() it.
      frame(k) {
        const result = queue.then(async () => {
          const { bytes, base } = await block(Math.floor(k / BLOCK_FRAMES));
          const data = bytes.subarray(asset.offsets[k] - base, end(k) - base);
          const got = new Promise((resolve) => { deliver = resolve; });
          decoder.decode(new EncodedVideoChunk({ type: 'key', timestamp: k, data }));
          await decoder.flush();
          if (failure) throw failure;
          return got;
        });
        queue = result.catch(() => {}); // one failed frame must not poison later seeks
        return result;
      },
    };
  }

  const sources = {}; // asset id -> videoSource, created on first use
  const pictures = new Map(); // layer id -> { texture, shown: source frame in the texture }

  // Which source frame a video layer shows at timeline frame f. Integer arithmetic on the
  // two rational frame rates, so a 24000/1001 clip on a 60/1 timeline never drifts.
  function sourceFrame(layer, f) {
    const asset = ASSETS[layer.asset];
    const [tn, td] = TIMELINE.fps, [an, ad] = asset.fps;
    const k = (layer.srcIn || 0) + Math.floor(((f - layer.in) * an * td) / (ad * tn));
    return Math.min(Math.max(k, 0), asset.offsets.length - 1); // hold the last frame past the end
  }

  // Everything asynchronous a frame needs happens here, so render() can stay synchronous.
  async function prepare(f) {
    for (const layer of activeLayers(f)) {
      if (layer.type !== 'video') continue;
      const k = sourceFrame(layer, f);
      let picture = pictures.get(layer.id);
      if (!picture) {
        picture = { texture: gl.createTexture(), shown: -1 };
        gl.bindTexture(gl.TEXTURE_2D, picture.texture);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
        pictures.set(layer.id, picture);
      }
      // A 24 fps clip on a 60 fps timeline shows each source frame 2-3 times: skip the
      // decode and upload when the texture already holds the frame we need.
      if (picture.shown === k) continue;
      sources[layer.asset] ||= videoSource(ASSETS[layer.asset]);
      const frame = await sources[layer.asset].frame(k);
      gl.bindTexture(gl.TEXTURE_2D, picture.texture);
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, frame);
      frame.close();
      picture.shown = k;
    }
  }

  // How much of the layer box the picture covers on each axis, as a UV scale.
  function fitScale(layer, box) {
    const asset = ASSETS[layer.asset];
    const sx = box[0] / asset.width, sy = box[1] / asset.height;
    const fit = layer.fit || 'cover';
    if (fit === 'stretch') return [1, 1];
    const s = fit === 'cover' ? Math.max(sx, sy) : Math.min(sx, sy);
    return [sx / s, sy / s];
  }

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
    if (layer.type === 'video') {
      gl.bindTexture(gl.TEXTURE_2D, pictures.get(layer.id).texture);
      gl.uniform2fv(at('uvScale'), fitScale(layer, layer.size || [WIDTH, HEIGHT]));
    }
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
      await prepare(f);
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
    ready: Promise.resolve(), // video is fetched lazily per frame; nothing to preload yet
    frame: () => current,
    // Resolves once frame f is fully drawn. Calls must not overlap: await each one.
    async seekFrame(f) {
      const target = Math.max(0, Math.min(TIMELINE.durationFrames - 1, Math.round(f)));
      await prepare(target);
      render(target);
      current = target;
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
  // seekFrame is async once video is involved, and scrubbing asks for frames faster than
  // they can always be drawn. Latest-wins: while one seek runs, only the most recent
  // request is remembered, so the picture never lags behind a queue of stale frames.
  let wanted = 0, drawn = -1, seeking = false;
  async function show(f) {
    wanted = Math.max(0, Math.min(TIMELINE.durationFrames - 1, Math.round(f)));
    if (seeking) return;
    seeking = true;
    try {
      while (drawn !== wanted) {
        await kinetix.seekFrame(wanted);
        drawn = current;
        scrub.value = current;
        readout.textContent = `${String(current).padStart(5, '0')} / ${TIMELINE.durationFrames - 1}   ${(current / FPS).toFixed(2)}s`;
      }
    } finally {
      seeking = false;
    }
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
