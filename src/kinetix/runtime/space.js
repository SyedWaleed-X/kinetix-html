// Kinetix space: 3D on top of the runtime's camera (ADR-119). Served inside /kinetix.js,
// after the runtime. Adds to the edit `k`:
//   k.cube(p, {dir}) / k.flip(p, {axis}): transition poses, spread into s.draw.
//   k.orbit({...}): a camera circling a point, for s.camera.
//   k.ring(i, n, {...}): card i of n on a carousel / tunnel ring.
//   k.world(THREE, {...}): a three.js scene seen through the scene's own camera, so meshes,
//     3D type, models and particles line up with footage layers to the pixel. Footage can be
//     a texture on any mesh (frame-exact). Its cache key is made from the scene graph.
// Everything here is a pure function of its arguments, or of the three.js scene graph
// as the scene callback left it for this frame.
(() => {
  'use strict';
  const K = window.Kinetix;
  const made = K.edit;
  const rad = (d) => (d * Math.PI) / 180;
  const num = (v, name, fallback) => {
    if (v === undefined) return fallback;
    if (typeof v !== 'number' || !Number.isFinite(v)) throw new Error(`${name}: expected a finite number, got ${JSON.stringify(v)}`);
    return v;
  };

  K.edit = (config) => {
    const k = made(config);
    const W = k.width, H = k.height, ZOOM = k.camera().zoom;

    // A cube turning a quarter between two shots. p 0..1 (ease it yourself: K.ease.inOutCubic).
    // dir: where the picture moves ('left' | 'right' | 'up' | 'down'). push: px the cube
    // backs away at mid-turn (default a quarter of its width). Returns { out, in }: draw the
    // outgoing shot with ...out and the incoming one with ...in (both cull their backs).
    function cube(p, o = {}) {
      const dir = o.dir ?? 'left';
      if (!['left', 'right', 'up', 'down'].includes(dir)) throw new Error(`cube: dir is left, right, up or down, not ${JSON.stringify(dir)}`);
      p = num(p, 'cube p', 0);
      const across = dir === 'left' || dir === 'right';
      const size = across ? num(o.w, 'cube w', W) : num(o.h, 'cube h', H), half = size / 2;
      const cx = num(o.x, 'cube x', W / 2), cy = num(o.y, 'cube y', H / 2);
      const push = num(o.push, 'cube push', size * 0.25) * Math.sin(Math.PI * Math.min(Math.max(p, 0), 1));
      const shade = num(o.shade, 'cube shade', 0.55);
      const sign = dir === 'left' || dir === 'up' ? 1 : -1;
      const face = (deg) => {
        const a = rad(deg), z = half - Math.cos(a) * half + push;
        return across
          ? { x: cx + Math.sin(a) * half, y: cy, z, ry: deg, cull: true, shade }
          : { x: cx, y: cy - Math.sin(a) * half, z, rx: deg, cull: true, shade };
      };
      // left: the front face swings its left edge away (ry < 0), the right face comes round.
      const turn = across ? -sign * 90 * p : sign * 90 * p;
      return { out: face(turn), in: face(turn + (across ? sign * 90 : -sign * 90)) };
    }

    // A card flipping over: { front, back } poses (both cull, so draw both).
    function flip(p, o = {}) {
      const axis = o.axis ?? 'y';
      if (axis !== 'x' && axis !== 'y') throw new Error(`flip: axis is 'x' or 'y', not ${JSON.stringify(axis)}`);
      p = num(p, 'flip p', 0);
      const push = num(o.push, 'flip push', (axis === 'y' ? W : H) * 0.2) * Math.sin(Math.PI * Math.min(Math.max(p, 0), 1));
      const base = { x: num(o.x, 'flip x', W / 2), y: num(o.y, 'flip y', H / 2), z: push, cull: true, shade: num(o.shade, 'flip shade', 0.4) };
      const r = axis === 'y' ? 'ry' : 'rx';
      return { front: { ...base, [r]: 180 * p }, back: { ...base, [r]: 180 * p - 180 } };
    }

    // A camera on a sphere around a point: yaw > 0 moves it right, pitch > 0 up (looking
    // down), distance in px (default: the default camera's). Spread into s.camera.
    function orbit(o = {}) {
      const at = o.around ?? [W / 2, H / 2, 0];
      const d = num(o.distance, 'orbit distance', ZOOM), yaw = rad(num(o.yaw, 'orbit yaw', 0)), pitch = rad(num(o.pitch, 'orbit pitch', 0));
      const pos = [at[0] + Math.sin(yaw) * Math.cos(pitch) * d, at[1] - Math.sin(pitch) * d, at[2] - Math.cos(yaw) * Math.cos(pitch) * d];
      const cam = { pos, look: at, roll: num(o.roll, 'orbit roll', 0) };
      if (o.zoom !== undefined) cam.zoom = o.zoom;
      if (o.lens !== undefined) cam.lens = o.lens;
      return cam;
    }

    // Card i of n on a ring around `center` (default: the frame's centre pushed back by the
    // radius, so card 0 sits at z 0 facing the camera). angle turns the whole ring (deg).
    // axis 'y': a carousel; 'x': a wheel turning over the top. Sort by s.project(...)[2],
    // far first, or cull, when cards overlap.
    function ring(i, n, o = {}) {
      const radius = num(o.radius, 'ring radius', W * 0.6), axis = o.axis ?? 'y';
      const c = o.center ?? [W / 2, H / 2, radius];
      const deg = num(o.angle, 'ring angle', 0) + (360 * i) / n, a = rad(deg);
      return axis === 'y'
        ? { x: c[0] + Math.sin(a) * radius, y: c[1], z: c[2] - Math.cos(a) * radius, ry: deg }
        : { x: c[0], y: c[1] - Math.sin(a) * radius, z: c[2] - Math.cos(a) * radius, rx: deg };
    }

    // ---- k.world: three.js in the edit's camera space ------------------------------------
    // Coordinates are three's own: origin at the frame's centre on the z 0 plane, y up, +z
    // towards the viewer, 1 unit = 1 px at z 0. w.at(x, y, z) converts layer space (px, y
    // down, z away) to it, so a mesh can sit exactly on a footage card.
    function world(THREE, o = {}) {
      if (!THREE || !THREE.WebGLRenderer) throw new Error("k.world(THREE): pass the module: import * as THREE from 'three'");
      const canvas = document.createElement('canvas');
      canvas.width = W; canvas.height = H;
      const renderer = new THREE.WebGLRenderer({
        canvas, alpha: true, premultipliedAlpha: true, preserveDrawingBuffer: true,
        antialias: o.antialias ?? true, powerPreference: 'high-performance',
      });
      renderer.setPixelRatio(1);
      renderer.setSize(W, H, false);
      renderer.setClearColor(0x000000, 0);
      renderer.outputColorSpace = THREE.SRGBColorSpace;
      renderer.toneMapping = THREE.NoToneMapping; // footage textures come out as they went in
      const scene = new THREE.Scene();
      const camera = new THREE.PerspectiveCamera(50, W / H, num(o.near, 'world near', 5), num(o.far, 'world far', 200000));
      const at = (x, y, z = 0) => new THREE.Vector3(x - W / 2, H / 2 - y, -z);
      const videos = []; // { texture, clip, start, frame }
      const covers = []; // forms that fit a clip's picture once its size is known
      const loads = []; // fonts, models, the environment: all in before the compile
      const load = (promise) => { loads.push(promise); return promise; };
      // Compile every material before frame 0, on the driver's threads: compiled at first use,
      // a PBR scene cost ~10 ms a frame over a 240-frame export (measured). Runs once the
      // edit's script has finished adding objects (a microtask after it) and loads are in.
      k.wait(Promise.resolve().then(async () => {
        await Promise.all(loads);
        syncCamera(k.camera());
        scene.updateMatrixWorld(true);
        await renderer.compileAsync(scene, camera);
      }));

      // The default studio light: an image-based room, so MeshStandardMaterial looks right
      // with no lights placed. light: false for none.
      let dim; // w.stage()'s ambient: the room loads later and must not undo it
      if (o.light !== false) {
        load(import('three/addons/environments/RoomEnvironment.js').then(({ RoomEnvironment }) => {
          const pmrem = new THREE.PMREMGenerator(renderer);
          scene.environment = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;
          scene.environmentIntensity = dim ?? (o.light === undefined || o.light === true ? 1 : num(o.light, 'world light', 1));
          pmrem.dispose();
        }));
      }

      // A clip as a texture that follows the scene like a k.video draw would: source frame
      // clip.frameAt(s.frame, start), or set texture.userData.frame yourself each frame.
      // A decoded frame goes up as plain RGBA8 (the fast path: into three's SRGB8_ALPHA8 a
      // 1080p VideoFrame cost ~10 ms, measured) and one GPU pass decodes it into an sRGB,
      // mipmapped render target: materials sample it like any sRGB map, sharp at any angle.
      const convert = { scene: null, camera: null, material: null };
      function video(src, v = {}) {
        const clip = k.video(src);
        const raw = new THREE.Texture();
        raw.colorSpace = THREE.NoColorSpace;
        raw.flipY = false; // a VideoFrame with UNPACK_FLIP_Y is slow too: the pass flips it
        raw.generateMipmaps = false;
        raw.minFilter = THREE.LinearFilter;
        // data: a depth or matte video: values kept as they are (no colour decode, no sRGB target).
        const target = new THREE.WebGLRenderTarget(2, 2, { colorSpace: v.data ? THREE.NoColorSpace : THREE.SRGBColorSpace, depthBuffer: false });
        target.texture.generateMipmaps = true;
        target.texture.minFilter = THREE.LinearMipmapLinearFilter;
        target.texture.anisotropy = renderer.capabilities.getMaxAnisotropy();
        const entry = { raw, target, clip, start: num(v.start, 'video start', 0), frame: 0, data: Boolean(v.data) };
        target.texture.userData.kxVideo = entry;
        videos.push(entry);
        return target.texture;
      }
      function toSrgbTarget(entry, frame) {
        if (!convert.scene) {
          convert.material = new THREE.ShaderMaterial({
            uniforms: { raw: { value: null }, decode: { value: 1 } },
            vertexShader: 'varying vec2 vUv; void main() { vUv = uv; gl_Position = vec4(position.xy, 0.0, 1.0); }',
            // Rows arrive top first: flip. Decode sRGB here; the sRGB target encodes on write.
            fragmentShader: `uniform sampler2D raw; uniform float decode; varying vec2 vUv;
              void main() {
                vec3 c = texture2D(raw, vec2(vUv.x, 1.0 - vUv.y)).rgb;
                vec3 linear = mix(c / 12.92, pow((c + 0.055) / 1.055, vec3(2.4)), step(0.04045, c));
                gl_FragColor = vec4(mix(c, linear, decode), 1.0);
              }`,
            depthTest: false, depthWrite: false,
          });
          convert.scene = new THREE.Scene();
          convert.scene.add(new THREE.Mesh(new THREE.PlaneGeometry(2, 2), convert.material));
          convert.camera = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1);
        }
        const width = frame.displayWidth, height = frame.displayHeight;
        if (entry.target.width !== width || entry.target.height !== height) entry.target.setSize(width, height);
        entry.raw.image = frame;
        entry.raw.needsUpdate = true;
        convert.material.uniforms.raw.value = entry.raw;
        convert.material.uniforms.decode.value = entry.data ? 0 : 1;
        renderer.setRenderTarget(entry.target);
        renderer.render(convert.scene, convert.camera);
        renderer.setRenderTarget(null);
      }

      // 3D type: an extruded, bevelled mesh, centred on its origin, filled in when the font
      // has loaded (before frame 0). font: a library family ('Anton', 'Bebas Neue', ...)
      // or a .ttf beside edit.html. Variable fonts extrude their default instance.
      const fonts = new Map();
      function fontOf(name) {
        if (!fonts.has(name)) {
          const face = (K.fonts || []).find((f) => f.family === name && (f.style ?? 'normal') === 'normal');
          const url = /\.(ttf|otf)$/i.test(name) ? name : face && face.src;
          if (!url) throw new Error(`world.text: no font ${JSON.stringify(name)}: a library family (${[...new Set((K.fonts || []).map((f) => f.family))].join(', ')}) or a .ttf path`);
          fonts.set(name, Promise.all([import('three/addons/loaders/TTFLoader.js'), import('three/addons/loaders/FontLoader.js')])
            .then(async ([{ TTFLoader }, { Font }]) => new Font(await new TTFLoader().loadAsync(url))));
        }
        return fonts.get(name);
      }
      function text(string, t = {}) {
        const material = t.material ?? new THREE.MeshStandardMaterial({ color: t.color ?? 0xf1ece4, metalness: t.metalness ?? 0.2, roughness: t.roughness ?? 0.35 });
        const mesh = new THREE.Mesh(new THREE.BufferGeometry(), material);
        load(Promise.all([fontOf(t.font ?? 'Anton'), import('three/addons/geometries/TextGeometry.js')]).then(([font, { TextGeometry }]) => {
          const size = num(t.size, 'text size', 160);
          const geometry = new TextGeometry(String(string), {
            font, size, depth: num(t.depth, 'text depth', size * 0.25), curveSegments: t.curveSegments ?? 8,
            bevelEnabled: t.bevel !== 0, bevelThickness: num(t.bevel, 'text bevel', size * 0.03), bevelSize: num(t.bevel, 'text bevel', size * 0.03) * 0.7, bevelSegments: 4,
          });
          geometry.center();
          mesh.geometry.dispose();
          mesh.geometry = geometry;
        }));
        scene.add(mesh);
        return mesh;
      }

      // A glTF/GLB model beside edit.html, filled in before frame 0. Animations play by
      // seeking: w.pose(model, 'Run', seconds) (or the first clip when no name is given).
      function model(src) {
        const group = new THREE.Group();
        load(import('three/addons/loaders/GLTFLoader.js').then(async ({ GLTFLoader }) => {
          const gltf = await new GLTFLoader().loadAsync(src);
          group.add(gltf.scene);
          group.userData.clips = gltf.animations;
          group.userData.mixer = new THREE.AnimationMixer(gltf.scene);
        }));
        scene.add(group);
        return group;
      }
      function pose(group, name, seconds) {
        const { clips, mixer } = group.userData;
        if (!mixer) throw new Error('world.pose: not a w.model(...) group (or it has not loaded: call it inside a scene)');
        const clip = name ? clips.find((c) => c.name === name) : clips[0];
        if (!clip) throw new Error(`world.pose: no animation ${JSON.stringify(name)}; the model has ${clips.map((c) => c.name).join(', ') || 'none'}`);
        mixer.stopAllAction();
        mixer.clipAction(clip).play();
        mixer.setTime(num(seconds, 'pose seconds', 0));
      }

      // ---- particles: sparks, embers, dust, bokeh in the camera's space ----------------------
      // A GPU system with no state: each particle's place is a closed form of (its seed,
      // time), so any frame renders alone and exactly (seek-safe, cacheable by `time`). Drawn
      // as streaks along their screen motion (`streak` = shutter seconds), defocused by their
      // distance from `focus` (px from the camera: bokeh that dims as it grows), coloured hot
      // -> cold over life, added as light (alpha 0: it brightens, never darkens; bloom it).
      // Layer-space inputs: at [x, y, z] px, box [w, h, d] px, dir [x, y, z] (y down),
      // gravity px/s^2 down (negative rises). Set `p.time` (seconds) in the scene each frame.
      const PRESETS = {
        sparks: { mode: 'burst', count: 520, speed: [300, 2600], spread: 180, dir: [0, -1, 0], gravity: 1500, drag: 1.6,
          life: [0.35, 1.5], size: [0.9, 3.2], streak: 1 / 30, hot: 0xffe9c2, cold: 0xff5a0a, cooling: 0.18, intensity: 2.2, turbulence: 0, blur: 9, box: [6, 6, 6] },
        embers: { mode: 'stream', count: 320, speed: [15, 70], spread: 50, dir: [0, -1, 0], gravity: -25, drag: 0.2,
          life: [3, 7], size: [1.4, 3.6], streak: 1 / 60, hot: 0xffd28c, cold: 0xff3c0c, intensity: 1.7, turbulence: 45, blur: 16, box: [W * 1.8, H * 1.4, 2600] },
        dust: { mode: 'stream', count: 600, speed: [2, 14], spread: 180, dir: [0, -1, 0], gravity: 0, drag: 0.1,
          life: [6, 12], size: [0.7, 1.8], streak: 0, hot: 0xf1f4f8, cold: 0xb9c3cf, intensity: 0.7, turbulence: 22, blur: 12, box: [W * 1.8, H * 1.4, 3000] },
        bokeh: { mode: 'stream', count: 70, speed: [4, 20], spread: 180, dir: [0, -1, 0], gravity: 0, drag: 0.1,
          life: [5, 9], size: [2.5, 6], streak: 0, hot: 0xffe2b0, cold: 0xffb070, intensity: 0.55, turbulence: 60, blur: 70, box: [W * 2.2, H * 1.6, 1800] },
      };
      const rgbOf = (hex) => [(hex >> 16 & 255) / 255, (hex >> 8 & 255) / 255, (hex & 255) / 255];
      function particles(kind, o = {}) {
        const base = PRESETS[kind];
        if (!base) throw new Error(`world.particles: kind is ${Object.keys(PRESETS).join(', ')}, not ${JSON.stringify(kind)}`);
        const p = { ...base, ...o };
        const pair = (v, name) => (Array.isArray(v) && v.length === 2 && v.every(Number.isFinite) ? v
          : (() => { throw new Error(`world.particles ${name}: expected [min, max], got ${JSON.stringify(v)}`); })());
        const triple = (v, name) => (Array.isArray(v) && v.length === 3 && v.every(Number.isFinite) ? v
          : (() => { throw new Error(`world.particles ${name}: expected [x, y, z], got ${JSON.stringify(v)}`); })());
        const count = Math.round(num(p.count, 'particles count', 0));
        if (!(count > 0 && count <= 200000)) throw new Error(`world.particles count: 1..200000, got ${p.count}`);
        const at3 = at(...triple(p.at ?? [W / 2, H / 2, 0], 'at')), d = triple(p.dir, 'dir'), box = triple(p.box, 'box');
        // Seeds from the particles' own generator (mulberry32 on `seed`), not Math.random:
        // the same edit always throws the same sparks.
        let s = (num(p.seed, 'particles seed', 1) * 2654435761) >>> 0;
        const rand = () => { s = (s + 0x6d2b79f5) | 0; let t = Math.imul(s ^ (s >>> 15), 1 | s); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
        const seeds = new Float32Array(count * 8);
        for (let i = 0; i < seeds.length; i++) seeds[i] = rand();
        const geometry = new THREE.InstancedBufferGeometry();
        geometry.setAttribute('position', new THREE.BufferAttribute(new Float32Array([-1, -1, 0, 1, -1, 0, -1, 1, 0, 1, 1, 0]), 3));
        geometry.setIndex([0, 1, 2, 2, 1, 3]);
        geometry.setAttribute('aSeed', new THREE.InstancedBufferAttribute(seeds.subarray(0, count * 4), 4));
        geometry.setAttribute('aSeed2', new THREE.InstancedBufferAttribute(seeds.subarray(count * 4), 4));
        geometry.instanceCount = count;
        const [life0, life1] = pair(p.life, 'life'), [speed0, speed1] = pair(p.speed, 'speed'), [size0, size1] = pair(p.size, 'size');
        const material = new THREE.ShaderMaterial({
          uniforms: {
            time: { value: 0 }, mode: { value: p.mode === 'burst' ? 0 : 1 },
            origin: { value: at3 }, box: { value: new THREE.Vector3(...box) },
            dir: { value: new THREE.Vector3(d[0], -d[1], -d[2]).normalize() }, spread: { value: rad(num(p.spread, 'spread', 30)) },
            gravity: { value: new THREE.Vector3(0, -num(p.gravity, 'gravity', 0), 0) }, drag: { value: num(p.drag, 'drag', 0) },
            life: { value: new THREE.Vector2(life0, life1) }, speed: { value: new THREE.Vector2(speed0, speed1) },
            size: { value: new THREE.Vector2(size0, size1) }, streak: { value: num(p.streak, 'streak', 0) },
            turbulence: { value: num(p.turbulence, 'turbulence', 0) }, focus: { value: num(p.focus, 'focus', ZOOM) },
            blur: { value: num(p.blur, 'blur', 0) }, intensity: { value: num(p.intensity, 'intensity', 1) },
            cooling: { value: num(p.cooling ?? 0.7, 'cooling', 0.7) }, hot: { value: new THREE.Vector3(...rgbOf(p.hot)) }, cold: { value: new THREE.Vector3(...rgbOf(p.cold)) },
          },
          vertexShader: `
            uniform float time, mode, spread, drag, streak, turbulence, focus, blur;
            uniform vec3 origin, box, dir, gravity; uniform vec2 life, speed, size;
            attribute vec4 aSeed, aSeed2;
            varying vec2 vQ; varying float vHl, vR, vU, vEnergy;
            vec3 cone(vec3 d, float a, float b, float half_angle) { // uniform over a cone around d
              float c = mix(1.0, cos(half_angle), a), s = sqrt(max(0.0, 1.0 - c * c)), ph = 6.2831853 * b;
              vec3 t = normalize(abs(d.y) < 0.99 ? cross(d, vec3(0.0, 1.0, 0.0)) : cross(d, vec3(1.0, 0.0, 0.0)));
              return normalize(d * c + (t * cos(ph) + cross(d, t) * sin(ph)) * s);
            }
            void main() {
              float L = mix(life.x, life.y, aSeed.x);
              // burst: all born at 0 (60 ms of jitter); stream: each recycles on its own phase,
              // so the stream is already full on its first frame.
              float age = mode < 0.5 ? time - aSeed.y * 0.06 : mod(time + aSeed.y * L, L);
              float u = age / L;
              if (age < 0.0 || u > 1.0) { gl_Position = vec4(2.0, 2.0, 2.0, 1.0); return; }
              vec3 v0 = cone(dir, aSeed.z, aSeed.w, spread) * mix(speed.x, speed.y, aSeed2.x);
              float k = max(drag, 1e-4), e = exp(-k * age);
              vec3 p = origin + (aSeed2.yzw - 0.5) * box + v0 * (1.0 - e) / k + 0.5 * gravity * age * age;
              vec3 vel = v0 * e + gravity * age;
              vec3 ph = aSeed2.wyz * 43.98;
              p += turbulence * vec3(sin(age * 1.3 + ph.x) + 0.5 * sin(age * 2.9 + ph.y),
                sin(age * 1.1 + ph.y) + 0.5 * sin(age * 3.7 + ph.z), sin(age * 1.7 + ph.z) + 0.5 * sin(age * 2.3 + ph.x));
              vec4 view = modelViewMatrix * vec4(p, 1.0);
              vec3 vv = (modelViewMatrix * vec4(vel, 0.0)).xyz;
              float r0 = mix(size.x, size.y, fract(aSeed.x * 7.13 + aSeed2.x));
              float r = r0 + blur * abs(-view.z - focus) / 1000.0; // circle of confusion, px
              float lv = length(vv.xy);
              vec2 along = lv > 1e-3 ? vv.xy / lv : vec2(1.0, 0.0), across = vec2(-along.y, along.x);
              float hl = r + 0.5 * lv * streak;
              vec2 q = vec2(position.x * hl, position.y * r);
              view.xy += along * q.x + across * q.y;
              gl_Position = projectionMatrix * view;
              vQ = q; vHl = hl; vR = r; vU = u;
              // The same light over a bigger disc or a longer streak: dimmer per pixel.
              vEnergy = (r0 * r0) / (r * r) * mix(1.0, r / hl, 0.5);
            }`,
          fragmentShader: `
            uniform vec3 hot, cold; uniform float intensity, cooling;
            varying vec2 vQ; varying float vHl, vR, vU, vEnergy;
            void main() {
              float d = length(vec2(max(abs(vQ.x) - (vHl - vR), 0.0), vQ.y)) / vR;
              if (d > 1.0) discard;
              float a = exp(-4.0 * d * d) * (1.0 - smoothstep(0.75, 1.0, d));
              float fade = smoothstep(0.0, 0.04, vU) * (1.0 - smoothstep(0.55, 1.0, vU));
              vec3 c = mix(hot, cold, smoothstep(0.0, cooling, vU)); // white-hot, then its colour
              gl_FragColor = vec4(c * (a * fade * vEnergy * intensity), 0.0);
            }`,
          transparent: true, depthWrite: false, depthTest: true,
          blending: THREE.CustomBlending, blendEquation: THREE.AddEquation,
          blendSrc: THREE.OneFactor, blendDst: THREE.OneFactor, blendSrcAlpha: THREE.ZeroFactor, blendDstAlpha: THREE.OneFactor,
        });
        const mesh = new THREE.Mesh(geometry, material);
        mesh.frustumCulled = false; // instances move in the shader: the geometry's bounds mean nothing
        Object.defineProperty(mesh, 'time', { get: () => material.uniforms.time.value, set: (t) => { material.uniforms.time.value = num(t, 'particles time', 0); } });
        scene.add(mesh);
        return mesh;
      }

      // ---- forms: footage made 3D, shattered, light written, type by the letter --------------
      // All closed forms of their uniforms (time, progress): seekable like particles.
      const mulberry = (seed) => {
        let s = (seed * 2654435761) >>> 0;
        return () => { s = (s + 0x6d2b79f5) | 0; let t = Math.imul(s ^ (s >>> 15), 1 | s); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
      };
      // A clip's picture covering a w x h card (uv scale + offset for a 'cover' fit).
      const coverOf = (entry, w, h) => {
        const n = entry.clip.naturalSize, a = n[0] / n[1], b = w / h;
        return a > b ? new THREE.Vector4(b / a, 1, (1 - b / a) / 2, 0) : new THREE.Vector4(1, a / b, 0, (1 - a / b) / 2);
      };
      const entryOf = (texture, name) => {
        const entry = texture && texture.userData.kxVideo;
        if (!entry) throw new Error(`${name}: expected a texture from w.video(src)`);
        return entry;
      };

      // Footage as real geometry: a grid displaced towards the camera by its depth pass
      // (kinetix depth: white = near), so the camera can orbit, dolly and fly into a flat
      // shot. Where depth jumps (an outline) the stretched triangles are dropped and a far,
      // dilated copy behind fills the tear. amount: px between depth 0 and 1. cut: the depth
      // step per grid cell treated as a tear (0.04-0.1). Keep orbits within ~8-12 degrees.
      function footage(src, o = {}) {
        if (!o.depth) throw new Error("world.footage: needs { depth: 'depth/x.mp4' } (kinetix depth); for a flat card use a k.video draw");
        const color = video(src, { start: o.start ?? 0 }), depthTex = video(o.depth, { start: o.depthStart ?? 0, data: true });
        // Overscan: an orbit or a dolly shows past the frame's edge (12 % covers ~10 degrees).
        const over = num(o.overscan, 'footage overscan', 1.12), w = num(o.w, 'footage w', W) * over, h = num(o.h, 'footage h', H) * over;
        const cols = Math.round(num(o.grid, 'footage grid', 320)), rows = Math.max(2, Math.round(cols * h / w));
        const geometry = new THREE.PlaneGeometry(w, h, cols, rows);
        const uniforms = {
          map: { value: color }, depth: { value: depthTex }, amount: { value: num(o.amount, 'footage amount', 420) },
          cut: { value: num(o.cut, 'footage cut', 0.06) }, cell: { value: new THREE.Vector2(1 / cols, 1 / rows) },
          cover: { value: new THREE.Vector4(1, 1, 0, 0) }, far: { value: 0 }, exposure: { value: num(o.exposure, 'footage exposure', 1) },
          texel: { value: new THREE.Vector2(1 / 1024, 1 / 576) },
          saturation: { value: num(o.saturation, 'footage saturation', 1) }, tint: { value: new THREE.Vector3(1, 1, 1) }, rolloff: { value: 0 },
        };
        const vertexShader = `
          uniform sampler2D depth; uniform float amount, cut, far; uniform vec2 cell; uniform vec4 cover;
          varying vec2 vUv; varying float vTear;
          float d(vec2 uv) { return texture2D(depth, cover.xy * uv + cover.zw).r; }
          void main() {
            vUv = cover.xy * uv + cover.zw;
            float c = d(uv);
            // The steepest step to a neighbour: an outline, where the mesh would stretch.
            float step = max(max(abs(d(uv + vec2(cell.x, 0.0)) - c), abs(d(uv - vec2(cell.x, 0.0)) - c)),
                             max(abs(d(uv + vec2(0.0, cell.y)) - c), abs(d(uv - vec2(0.0, cell.y)) - c)));
            vTear = step / cut;
            // The far copy: every point pushed to the shot's farthest depth around it (dilated
            // background), so tears show what plausibly lies behind, not black.
            float z = far > 0.5 ? min(min(d(uv + 6.0 * cell), d(uv - 6.0 * cell)), c) - 0.05 : c;
            vec3 p = position + vec3(0.0, 0.0, (z - 0.5) * amount);
            gl_Position = projectionMatrix * modelViewMatrix * vec4(p, 1.0);
          }`;
        const fragmentShader = `
          uniform sampler2D map; uniform sampler2D depth; uniform float far, exposure, cut, saturation, rolloff; uniform vec2 texel; uniform vec3 tint;
          varying vec2 vUv; varying float vTear;
          void main() {
            if (far < 0.5 && vTear > 0.5) {
              // Per pixel, not per grid cell: drop exactly where the depth image itself jumps,
              // so a torn outline follows the subject, not a staircase of triangles.
              float c0 = texture2D(depth, vUv).r;
              float step = max(max(abs(texture2D(depth, vUv + vec2(texel.x, 0.0)).r - c0), abs(texture2D(depth, vUv - vec2(texel.x, 0.0)).r - c0)),
                               max(abs(texture2D(depth, vUv + vec2(0.0, texel.y)).r - c0), abs(texture2D(depth, vUv - vec2(0.0, texel.y)).r - c0)));
              if (step > cut * 0.35) discard;
            }
            // The far copy is what lies behind: soft (a blurred mip) as a long lens would see it.
            vec4 c = far > 0.5 ? texture2D(map, vUv, 3.5) * 0.85 : texture2D(map, vUv);
            vec3 g = mix(vec3(dot(c.rgb, vec3(0.2126, 0.7152, 0.0722))), c.rgb, saturation);
            g *= exposure * tint;
            g = g / (1.0 + rolloff * g) * (1.0 + rolloff); // highlights roll off instead of clipping
            gl_FragColor = vec4(g, 1.0);
            #include <colorspace_fragment>
          }`;
        const make = (isFar) => {
          const material = new THREE.ShaderMaterial({ uniforms: THREE.UniformsUtils.clone(uniforms), vertexShader, fragmentShader });
          material.uniforms.map.value = color; material.uniforms.depth.value = depthTex; material.uniforms.far.value = isFar ? 1 : 0;
          return new THREE.Mesh(geometry, material);
        };
        const group = new THREE.Group();
        const back = make(true), front = make(false);
        back.position.z = -2; // a hair behind: never fights the front copy
        group.add(back, front);
        group.userData.kxCover = () => {
          const cover = coverOf(entryOf(color, 'world.footage'), w, h);
          const n = entryOf(depthTex, 'world.footage').clip.naturalSize;
          for (const m of [back, front]) { m.material.uniforms.cover.value.copy(cover); m.material.uniforms.texel.value.set(2 / n[0], 2 / n[1]); }
        };
        covers.push(group.userData.kxCover);
        Object.defineProperty(group, 'amount', { get: () => front.material.uniforms.amount.value,
          set: (v) => { for (const m of [back, front]) m.material.uniforms.amount.value = num(v, 'footage amount', 0); } });
        Object.assign(group.userData, { color, depth: depthTex });
        // A grade for this shot alone (linear light): group.look({ exposure, saturation, tint: [r, g, b],
        // rolloff }) (rolloff 0..3: how softly highlights compress instead of clipping).
        group.look = (l = {}) => {
          for (const m of [back, front]) {
            const u = m.material.uniforms;
            if (l.exposure !== undefined) u.exposure.value = num(l.exposure, 'look exposure', 1);
            if (l.saturation !== undefined) u.saturation.value = num(l.saturation, 'look saturation', 1);
            if (l.tint !== undefined) u.tint.value.set(...l.tint);
            if (l.rolloff !== undefined) u.rolloff.value = num(l.rolloff, 'look rolloff', 0);
          }
          return group;
        };
        scene.add(group); // every w.* form is in w.scene already: show and hide it with .visible
        return group;
      }

      // Footage as a cloud of points in its own depth that lets go and blows away as glowing
      // dust (progress 0: the whole picture; 1: all gone). Draw the next shot BEFORE w.draw:
      // it shows through the holes. A ragged front sweeps along `dir` (layer axes, [1, 0] =
      // left to right) and near things go first; each grain heats to `glow` as it breaks, then
      // drifts on a curling wind toward the lens and cools out. step: px between points (2
      // = 518K points at 1080p). amount: depth relief in px. wind: px the dust travels.
      function dust(src, o = {}) {
        if (!o.depth) throw new Error("world.dust: needs { depth: 'depth/x.mp4' } (kinetix depth)");
        const color = video(src, { start: o.start ?? 0 }), depthTex = video(o.depth, { start: o.depthStart ?? 0, data: true });
        const step = num(o.step, 'dust step', 2), w = num(o.w, 'dust w', W), h = num(o.h, 'dust h', H);
        const cols = Math.round(w / step), rows = Math.round(h / step), n = cols * rows;
        if (!(n > 0 && n <= 2500000)) throw new Error(`world.dust: ${n} points; step ${step} is too fine (max 2.5M)`);
        const rand = mulberry(Math.round(num(o.seed, 'dust seed', 1)));
        const grid = new Float32Array(n * 2), rnd = new Float32Array(n * 3);
        for (let j = 0, i = 0; j < rows; j++) for (let c = 0; c < cols; c++, i++) {
          grid[i * 2] = (c + 0.5) / cols; grid[i * 2 + 1] = 1 - (j + 0.5) / rows;
          rnd[i * 3] = rand(); rnd[i * 3 + 1] = rand(); rnd[i * 3 + 2] = rand();
        }
        const geometry = new THREE.BufferGeometry();
        geometry.setAttribute('position', new THREE.BufferAttribute(new Float32Array(n * 3), 3)); // placed in the shader
        geometry.setAttribute('grid', new THREE.BufferAttribute(grid, 2));
        geometry.setAttribute('rnd', new THREE.BufferAttribute(rnd, 3));
        geometry.boundingSphere = new THREE.Sphere(new THREE.Vector3(), 1e7); // moves in the shader: never frustum-culled
        const dir = o.dir ?? [1, 0], len = Math.hypot(dir[0], dir[1]) || 1;
        const glow = rgbOf(o.glow ?? 0xff7a2a);
        const material = new THREE.ShaderMaterial({
          transparent: true, depthWrite: false, premultipliedAlpha: true,
          uniforms: {
            map: { value: color }, depth: { value: depthTex }, cover: { value: new THREE.Vector4(1, 1, 0, 0) },
            progress: { value: 0 }, amount: { value: num(o.amount, 'dust amount', 360) }, size: { value: new THREE.Vector2(w, h) },
            dir: { value: new THREE.Vector2(dir[0] / len, -dir[1] / len) }, wind: { value: num(o.wind, 'dust wind', 900) },
            glow: { value: new THREE.Vector3(...glow) }, pointPx: { value: step * 1.5 * ZOOM }, exposure: { value: num(o.exposure, 'dust exposure', 1) },
          },
          vertexShader: `
            attribute vec2 grid; attribute vec3 rnd;
            uniform sampler2D map, depth; uniform vec4 cover; uniform float progress, amount, wind, pointPx, exposure;
            uniform vec2 size, dir; uniform vec3 glow;
            varying vec3 vColor; varying float vAlpha, vLife;
            float vnoise(vec2 x) { vec2 i = floor(x), f = fract(x); f = f * f * (3.0 - 2.0 * f);
              float a = fract(sin(dot(i, vec2(127.1, 311.7))) * 43758.5453), b = fract(sin(dot(i + vec2(1, 0), vec2(127.1, 311.7))) * 43758.5453);
              float c = fract(sin(dot(i + vec2(0, 1), vec2(127.1, 311.7))) * 43758.5453), d = fract(sin(dot(i + vec2(1, 1), vec2(127.1, 311.7))) * 43758.5453);
              return mix(mix(a, b, f.x), mix(c, d, f.x), f.y); }
            void main() {
              vec2 uv = cover.xy * grid + cover.zw;
              float dep = texture2D(depth, uv).r;
              vec3 p = vec3((grid - 0.5) * size, (dep - 0.5) * amount);
              // When this grain lets go: a ragged front along dir, near things a little first.
              float order = dot(grid - 0.5, dir) + 0.5;
              order = clamp(order * 0.72 + (vnoise(grid * 7.0) - 0.5) * 0.22 + rnd.x * 0.08 - dep * 0.1 + 0.1, 0.0, 1.0);
              float life = clamp((progress * 1.45 - order * 0.95 - 0.05) / 0.5, 0.0, 1.0);
              float e = life * life;
              // A coherent curling wind (no per-grain randomness in its direction): neighbours
              // move together and stretch into wisps; each grain's own speed spreads the wisp.
              float ang = 6.2832 * vnoise(grid * 3.0 + vec2(life * 0.8, 0.0)) + 1.2 * vnoise(grid * 11.0);
              vec3 swirl = vec3(cos(ang), sin(ang), 0.0) * wind * 0.5;
              vec3 drift = vec3(dir * wind, wind * 0.7) + vec3(0.0, wind * 0.2, 0.0);
              float ember = step(0.86, rnd.z); // 14 % embers: bright, long-lived; the rest is fine ash
              p += (swirl + drift) * e * (0.35 + 1.1 * rnd.x) * (1.0 + 0.5 * ember);
              vec4 mv = modelViewMatrix * vec4(p, 1.0);
              gl_Position = projectionMatrix * mv;
              vec3 c = texture2D(map, uv).rgb * exposure;
              float heat = smoothstep(0.0, 0.06, life) * (1.0 - smoothstep(0.08, 0.5 + 0.4 * ember, life));
              vec3 hot = mix(glow * 1.2 + c * 0.3, glow * 2.0 + vec3(0.25), ember);
              // Ash darkens as it cools; embers keep their glow.
              vColor = mix(c * (1.0 - 0.7 * smoothstep(0.05, 0.5, life) * (1.0 - ember)), hot, heat);
              vAlpha = 1.0 - smoothstep(0.08 + 0.45 * ember, 0.45 + 0.55 * ember, life);
              vLife = life;
              gl_PointSize = pointPx / max(-mv.z, 1.0) * mix(1.0 - 0.6 * smoothstep(0.0, 0.3, life), 1.4, ember * step(0.001, life));
            }`,
          fragmentShader: `
            varying vec3 vColor; varying float vAlpha, vLife;
            void main() {
              float r = length(gl_PointCoord - 0.5) * 2.0;
              // Whole: square grains that tile the picture. Free: soft round motes.
              float shape = vLife > 0.0 ? 1.0 - smoothstep(0.4, 1.0, r) : 1.0;
              float a = vAlpha * shape;
              if (a < 0.003) discard;
              // Premultiplied; a breaking grain adds light (alpha below its colour).
              gl_FragColor = vec4(vColor * a, a * (vLife > 0.0 ? 0.8 : 1.0));
              #include <colorspace_fragment>
            }`,
        });
        const points = new THREE.Points(geometry, material);
        points.frustumCulled = false;
        points.renderOrder = num(o.order, 'dust order', 5);
        points.userData.kxCover = () => { material.uniforms.cover.value.copy(coverOf(entryOf(color, 'world.dust'), w, h)); };
        covers.push(points.userData.kxCover);
        Object.defineProperty(points, 'progress', { get: () => material.uniforms.progress.value,
          set: (v) => { material.uniforms.progress.value = Math.min(Math.max(num(v, 'dust progress', 0), 0), 1); } });
        Object.assign(points.userData, { color, depth: depthTex });
        scene.add(points);
        return points;
      }

      // Footage (or any texture) broken into thick Voronoi shards that fly from `at` (layer px)
      // at `time` 0 (before 0: whole). pieces 40-300; force px/s; spin turns/s; gravity px/s^2.
      // The front face shows the picture; the edges are dark glass that catches the light.
      function shatter(texture, o = {}) {
        const w = num(o.w, 'shatter w', W), h = num(o.h, 'shatter h', H), n = Math.round(num(o.pieces, 'shatter pieces', 120));
        if (!(n >= 2 && n <= 2000)) throw new Error(`world.shatter pieces: 2..2000, got ${o.pieces}`);
        const rand = mulberry(num(o.seed, 'shatter seed', 7));
        const hit = o.at ? [o.at[0] - W / 2, H / 2 - o.at[1]] : [0, 0]; // impact, in the card's plane
        // Seeds denser near the impact: small shards where it broke, big ones far away.
        const seeds = [];
        for (let i = 0; i < n; i++) {
          const r = Math.pow(rand(), 0.6) * Math.hypot(w, h) * 0.6, a = rand() * Math.PI * 2;
          seeds.push([K.clamp(hit[0] + Math.cos(a) * r, -w / 2, w / 2), K.clamp(hit[1] + Math.sin(a) * r, -h / 2, h / 2)]);
        }
        // Each cell = the card clipped by the half-planes nearer its seed (O(n^2), done once).
        const clip = (poly, [nx, ny, c]) => {
          const out = [];
          for (let i = 0; i < poly.length; i++) {
            const a = poly[i], b = poly[(i + 1) % poly.length];
            const da = nx * a[0] + ny * a[1] - c, db = nx * b[0] + ny * b[1] - c;
            if (da <= 0) out.push(a);
            if ((da <= 0) !== (db <= 0)) { const t = da / (da - db); out.push([a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t]); }
          }
          return out;
        };
        const thick = num(o.thickness, 'shatter thickness', 18);
        const pos = [], uv = [], nrm = [], centre = [], rnd = [];
        seeds.forEach((s, i) => {
          let poly = [[-w / 2, -h / 2], [w / 2, -h / 2], [w / 2, h / 2], [-w / 2, h / 2]];
          seeds.forEach((q, j) => {
            if (i === j || poly.length < 3) return;
            const nx = q[0] - s[0], ny = q[1] - s[1];
            poly = clip(poly, [nx, ny, (nx * (q[0] + s[0]) + ny * (q[1] + s[1])) / 2]);
          });
          if (poly.length < 3) return;
          const cx = poly.reduce((v, p) => v + p[0], 0) / poly.length, cy = poly.reduce((v, p) => v + p[1], 0) / poly.length;
          const r4 = [rand(), rand(), rand(), rand()];
          const push = (p, z, nv) => {
            pos.push(p[0], p[1], z); uv.push(p[0] / w + 0.5, p[1] / h + 0.5); nrm.push(...nv); centre.push(cx, cy, 0); rnd.push(...r4);
          };
          for (let k2 = 1; k2 < poly.length - 1; k2++) { // the picture face (fan), and its back
            for (const p of [poly[0], poly[k2], poly[k2 + 1]]) push(p, 0, [0, 0, 1]);
            for (const p of [poly[0], poly[k2 + 1], poly[k2]]) push(p, -thick, [0, 0, -1]);
          }
          for (let k2 = 0; k2 < poly.length; k2++) { // the edges
            const a = poly[k2], b = poly[(k2 + 1) % poly.length];
            const e = [b[0] - a[0], b[1] - a[1]], len = Math.hypot(...e) || 1, nv = [e[1] / len, -e[0] / len, 0];
            for (const [p, z] of [[a, 0], [b, 0], [b, -thick], [a, 0], [b, -thick], [a, -thick]]) push(p, z, nv);
          }
        });
        const geometry = new THREE.BufferGeometry();
        geometry.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
        geometry.setAttribute('uv', new THREE.Float32BufferAttribute(uv, 2));
        geometry.setAttribute('normal', new THREE.Float32BufferAttribute(nrm, 3));
        geometry.setAttribute('aCentre', new THREE.Float32BufferAttribute(centre, 3));
        geometry.setAttribute('aRand', new THREE.Float32BufferAttribute(rnd, 4));
        const material = new THREE.ShaderMaterial({
          uniforms: {
            map: { value: texture }, time: { value: -1 }, hit: { value: new THREE.Vector2(...hit) },
            force: { value: num(o.force, 'shatter force', 900) }, spin: { value: num(o.spin, 'shatter spin', 1.2) },
            gravity: { value: num(o.gravity, 'shatter gravity', 900) }, toward: { value: num(o.toward, 'shatter toward', 0.6) },
            cover: { value: new THREE.Vector4(1, 1, 0, 0) }, edge: { value: new THREE.Vector3(...rgbOf(o.edge ?? 0x9fb4c8)) },
          },
          vertexShader: `
            uniform float time, force, spin, gravity, toward; uniform vec2 hit; uniform vec4 cover;
            attribute vec3 aCentre; attribute vec4 aRand;
            varying vec2 vUv; varying vec3 vN; varying float vFace;
            vec3 turn(vec3 v, vec3 axis, float a) { return v * cos(a) + cross(axis, v) * sin(a) + axis * dot(axis, v) * (1.0 - cos(a)); }
            void main() {
              vUv = cover.xy * uv + cover.zw; vFace = normal.z;
              float t = max(time, 0.0);
              vec2 away = aCentre.xy - hit; float dist = length(away) + 40.0;
              // Near the impact: faster. Some shards come at the camera (toward), all fall.
              vec3 vel = vec3(normalize(away + 1e-3) * force * (0.5 + aRand.x) * (260.0 / dist + 0.35),
                              force * toward * (0.3 + aRand.y) * (260.0 / dist + 0.2));
              vec3 axis = normalize(aRand.yzw - 0.5 + 1e-3);
              float a = spin * 6.2831853 * t * (0.4 + aRand.x);
              vec3 local = turn(position - aCentre, axis, a);
              vec3 p = aCentre + local + vel * t + vec3(0.0, -0.5 * gravity * t * t, 0.0);
              vN = normalize(normalMatrix * turn(normal, axis, a));
              gl_Position = projectionMatrix * modelViewMatrix * vec4(p, 1.0);
            }`,
          fragmentShader: `
            uniform sampler2D map; uniform vec3 edge; varying vec2 vUv; varying vec3 vN; varying float vFace;
            void main() {
              vec3 l = normalize(vec3(-0.4, 0.6, 0.7));
              float lit = 0.55 + 0.45 * max(dot(vN, l), 0.0), rim = pow(1.0 - abs(vN.z), 3.0);
              vec3 c = vFace > 0.5 ? texture2D(map, vUv).rgb * mix(1.0, lit, 0.6) : edge * (0.06 + 0.3 * lit);
              gl_FragColor = vec4(c + edge * rim * 0.25, 1.0);
              #include <colorspace_fragment>
            }`,
        });
        const mesh = new THREE.Mesh(geometry, material);
        mesh.frustumCulled = false;
        if (texture.userData.kxVideo) covers.push(() => material.uniforms.cover.value.copy(coverOf(texture.userData.kxVideo, w, h)));
        Object.defineProperty(mesh, 'time', { get: () => material.uniforms.time.value, set: (t) => { material.uniforms.time.value = num(t, 'shatter time', 0); } });
        scene.add(mesh);
        return mesh;
      }

      // Light that writes itself: every glyph outline of `text` traced in order as glowing
      // strokes (Saber / Trim Paths). progress 0..1 = how much is drawn; a white-hot tip leads.
      // font: a library family or a .ttf; size px; width px; colour hex. Bloom it.
      function writeOn(string, o = {}) {
        const size = num(o.size, 'writeOn size', 220), widthPx = num(o.width, 'writeOn width', 3);
        const segs = []; // [x0, y0, x1, y1, s0, s1]: three's axes, arc length 0..1
        const mesh = new THREE.Mesh(new THREE.InstancedBufferGeometry(), null);
        const material = new THREE.ShaderMaterial({
          uniforms: { progress: { value: 0 }, width: { value: widthPx }, color: { value: new THREE.Vector3(...rgbOf(o.color ?? 0xffc878)) },
            tip: { value: num(o.tip, 'writeOn tip', 0.03) }, intensity: { value: num(o.intensity, 'writeOn intensity', 1.6) } },
          vertexShader: `
            uniform float progress, width; attribute vec4 aSeg; attribute vec2 aArc;
            varying vec2 vQ; varying float vLen, vArc;
            void main() {
              vec2 a = aSeg.xy, b = aSeg.zw, d = b - a; float len = max(length(d), 1e-3);
              vec2 along = d / len, across = vec2(-along.y, along.x);
              // Cut the segment where the writing has got to.
              float f = clamp((progress - aArc.x) / max(aArc.y - aArc.x, 1e-6), 0.0, 1.0);
              if (f <= 0.0) { gl_Position = vec4(2.0, 2.0, 2.0, 1.0); return; }
              b = a + d * f; len *= f;
              vec2 mid = (a + b) * 0.5;
              vec2 q = vec2(position.x * (len * 0.5 + width), position.y * width);
              vec4 p = vec4(mid + along * q.x + across * q.y, 0.0, 1.0);
              vQ = q; vLen = len * 0.5; vArc = mix(aArc.x, aArc.y, f * (position.x * 0.5 + 0.5));
              gl_Position = projectionMatrix * modelViewMatrix * p;
            }`,
          fragmentShader: `
            uniform float progress, width, tip, intensity; uniform vec3 color;
            varying vec2 vQ; varying float vLen, vArc;
            void main() {
              float dd = length(vec2(max(abs(vQ.x) - vLen, 0.0), vQ.y)) / width;
              if (dd > 1.0) discard;
              float core = exp(-3.0 * dd * dd), hot = smoothstep(tip, 0.0, progress - vArc);
              vec3 c = mix(color, vec3(1.0), 0.35 * core + 0.65 * hot) * core * intensity * (1.0 + 2.0 * hot);
              gl_FragColor = vec4(c, 0.0);
            }`,
          transparent: true, depthWrite: false,
          blending: THREE.CustomBlending, blendEquation: THREE.AddEquation, blendSrc: THREE.OneFactor, blendDst: THREE.OneFactor,
          blendSrcAlpha: THREE.ZeroFactor, blendDstAlpha: THREE.OneFactor,
        });
        mesh.material = material;
        mesh.frustumCulled = false;
        load(Promise.all([fontOf(o.font ?? 'Instrument Serif')]).then(([font]) => {
          // Outlines from the font's own glyph shapes, flattened to short segments.
          const shapes = font.generateShapes(String(string), size);
          const lines = [];
          for (const shape of shapes) for (const path of [shape, ...shape.holes]) lines.push(path.getSpacedPoints(Math.max(24, Math.round(path.getLength() / 6))));
          const box = new THREE.Box2();
          for (const pts of lines) for (const p of pts) box.expandByPoint(p);
          const c = box.getCenter(new THREE.Vector2());
          // Centred on its own ink: position is the text's centre; .userData.size = [w, h] px
          // (known once fonts load: after k.wait or inside a scene) to place it by its edges.
          mesh.userData.size = [box.max.x - box.min.x, box.max.y - box.min.y];
          let total = 0;
          for (const pts of lines) for (let i = 1; i < pts.length; i++) total += pts[i].distanceTo(pts[i - 1]);
          let run = 0;
          for (const pts of lines) for (let i = 1; i < pts.length; i++) {
            const l = pts[i].distanceTo(pts[i - 1]);
            segs.push([pts[i - 1].x - c.x, pts[i - 1].y - c.y, pts[i].x - c.x, pts[i].y - c.y, run / total, (run + l) / total]);
            run += l;
          }
          const g = mesh.geometry;
          g.setAttribute('position', new THREE.BufferAttribute(new Float32Array([-1, -1, 0, 1, -1, 0, -1, 1, 0, 1, 1, 0]), 3));
          g.setIndex([0, 1, 2, 2, 1, 3]);
          g.setAttribute('aSeg', new THREE.InstancedBufferAttribute(new Float32Array(segs.flatMap((s) => s.slice(0, 4))), 4));
          g.setAttribute('aArc', new THREE.InstancedBufferAttribute(new Float32Array(segs.flatMap((s) => s.slice(4))), 2));
          g.instanceCount = segs.length;
        }));
        Object.defineProperty(mesh, 'progress', { get: () => material.uniforms.progress.value, set: (p) => { material.uniforms.progress.value = num(p, 'writeOn progress', 0); } });
        scene.add(mesh);
        return mesh;
      }

      // Type by the letter: a group of extruded letters laid out by the font's advances, each
      // its own mesh (group.children[i] is letter i) to fly, turn and land on its own.
      function letters(string, t = {}) {
        const group = new THREE.Group();
        const material = t.material ?? new THREE.MeshStandardMaterial({ color: t.color ?? 0xb9b2a6, metalness: t.metalness ?? 0.35, roughness: t.roughness ?? 0.42 });
        const chars = [...String(string)];
        for (const ch of chars) { const m = new THREE.Mesh(new THREE.BufferGeometry(), material); m.userData.char = ch; group.add(m); }
        load(Promise.all([fontOf(t.font ?? 'Anton'), import('three/addons/geometries/TextGeometry.js')]).then(([font, { TextGeometry }]) => {
          const size = num(t.size, 'letters size', 160), scale = size / font.data.resolution;
          const spacing = num(t.tracking, 'letters tracking', 0) * size;
          const advance = (ch) => ((font.data.glyphs[ch] || font.data.glyphs['?'] || { ha: font.data.resolution * 0.5 }).ha * scale);
          const width = chars.reduce((s, ch) => s + advance(ch) + spacing, -spacing);
          let x = -width / 2;
          group.children.forEach((m, i) => {
            const ch = chars[i];
            if (ch.trim()) {
              const g = new TextGeometry(ch, { font, size, depth: num(t.depth, 'letters depth', size * 0.2), curveSegments: 8,
                bevelEnabled: true, bevelThickness: size * 0.02, bevelSize: size * 0.015, bevelSegments: 3 });
              g.computeBoundingBox();
              const cx = (g.boundingBox.max.x + g.boundingBox.min.x) / 2;
              g.translate(-cx, -size * 0.36, 0); // each letter turns about its own centre
              m.geometry.dispose(); m.geometry = g;
              m.position.x = x + cx;
              m.userData.home = m.position.clone();
            }
            x += advance(ch) + spacing;
          });
        }));
        scene.add(group);
        return group;
      }

      // What determines the picture, read off the scene graph: every visible object's world
      // matrix, its material's colours, opacity and uniforms, dynamic buffers, instances,
      // morphs, the camera and each video texture's source frame. Geometry and materials made
      // at load are covered by the edit's code hash; this covers what a scene changes per frame.
      function keyOf(extra) {
        const parts = [camera.matrixWorld.elements.join(','), camera.projectionMatrix.elements.join(',')];
        const value = (v) => (v == null ? '' : typeof v === 'number' || typeof v === 'boolean' ? String(v)
          : v.isColor ? v.getHexString() : Array.isArray(v) ? v.map(value).join(',')
            : v.isVector2 || v.isVector3 || v.isVector4 || v.isMatrix3 || v.isMatrix4 || v.isQuaternion ? v.toArray().join(',')
              : v.isTexture ? String(v.userData.kxFrame ?? v.id) : '');
        scene.traverseVisible((obj) => {
          parts.push(obj.id, obj.matrixWorld.elements.join(','));
          for (const m of [].concat(obj.material || [])) {
            parts.push(m.id, m.visible, m.opacity, value(m.color), value(m.emissive), m.emissiveIntensity ?? '', value(m.map), m.metalness ?? '', m.roughness ?? '');
            if (m.uniforms) for (const n in m.uniforms) parts.push(n, value(m.uniforms[n].value));
          }
          // A light animated over still geometry changes every pixel it touches and nothing
          // else in the graph: without it in the key the old frame was shown (2026-12-15).
          if (obj.isLight) parts.push(value(obj.color), obj.intensity, obj.distance ?? '', obj.decay ?? '', obj.angle ?? '', obj.penumbra ?? '', value(obj.groundColor));
          if (obj.isInstancedMesh) parts.push(obj.count, obj.instanceMatrix.array.join(','), obj.instanceColor ? obj.instanceColor.array.join(',') : '');
          if (obj.morphTargetInfluences) parts.push(obj.morphTargetInfluences.join(','));
          const g = obj.geometry;
          if (g && g.attributes) {
            for (const n in g.attributes) if (g.attributes[n].usage === THREE.DynamicDrawUsage) parts.push(n, g.attributes[n].array.join(','));
            parts.push(g.drawRange.start, g.drawRange.count);
          }
        });
        parts.push(scene.environmentIntensity ?? '', value(scene.background), extra === undefined ? '' : JSON.stringify(extra));
        return K.hash(parts.join('|')).toString(36);
      }

      // Seeing the scene through s's camera: the same lens, position, aim and roll as the
      // footage layers drawn after s.camera(...).
      function syncCamera(cam) {
        camera.fov = (2 * Math.atan(H / 2 / cam.zoom) * 180) / Math.PI;
        camera.aspect = W / H;
        camera.updateProjectionMatrix();
        camera.position.copy(at(...cam.pos));
        // Screen-up: the runtime's camera down vector, negated, in three's axes.
        const f = [cam.look[0] - cam.pos[0], cam.look[1] - cam.pos[1], cam.look[2] - cam.pos[2]];
        const n = Math.hypot(...f); f[0] /= n; f[1] /= n; f[2] /= n;
        const world = Math.abs(f[1]) > 0.999999 ? [0, 0, 1] : [0, 1, 0];
        const dot = world[0] * f[0] + world[1] * f[1] + world[2] * f[2];
        let d = [world[0] - f[0] * dot, world[1] - f[1] * dot, world[2] - f[2] * dot];
        const dn = Math.hypot(...d); d = d.map((v) => v / dn);
        const r = [d[1] * f[2] - d[2] * f[1], d[2] * f[0] - d[0] * f[2], d[0] * f[1] - d[1] * f[0]];
        const a = rad(cam.roll), c = Math.cos(a), s = Math.sin(a);
        const down = [0, 1, 2].map((i) => d[i] * c + r[i] * s);
        camera.up.set(-down[0], down[1], down[2]); // y and z flip between the two spaces
        camera.lookAt(at(...cam.look));
        camera.updateMatrixWorld(true);
      }

      // Draw the world as a layer of scene s, after setting the scene graph up for this frame.
      // It renders the graph as it stands when the frame is painted: draw a world once a frame
      // (a second view of it is a second k.world). opts: any s.draw option (blend, opacity, shader, ...), key: values the
      // picture depends on that the scene graph does not show (rarely needed).
      function draw(s, opts = {}) {
        const { key, ...rest } = opts;
        syncCamera(s.view);
        // Only the clips something visible samples are decoded this frame: decoding every
        // w.video every frame cost an 8-clip edit 173 s for 12 s (measured, 2026-12-13).
        const seen = new Set();
        scene.traverseVisible((obj) => {
          for (const m of [].concat(obj.material || [])) {
            if (m.map) seen.add(m.map);
            if (m.uniforms) for (const n in m.uniforms) { const val = m.uniforms[n].value; if (val && val.isTexture) seen.add(val); }
          }
        });
        for (const v of videos) {
          v.active = seen.has(v.target.texture);
          if (!v.active) continue;
          const frame = v.target.texture.userData.frame ?? v.clip.frameAt(s.frame, v.start);
          v.frame = Math.min(Math.max(Math.round(frame), 0), v.clip.frames - 1);
          v.target.texture.userData.kxFrame = `${v.clip.asset.key}@${v.frame}`;
        }
        for (const fit of covers) fit();
        scene.updateMatrixWorld(true);
        // camera: false: the picture is already seen through the camera; never project it twice.
        s.draw(layer, { ...rest, camera: false, key: keyOf(key) });
      }

      // ---- stage: light that sculpts 3D type and models (ADR-126) ---------------------------
      // The default studio room lights a flat front face evenly: 3D type came out as blown
      // white plastic under bloom, and a cold agent lost three passes to it (2026-12-15). Three
      // lights with falloff instead, over a dim room: a warm key from the upper left, a cool
      // rim from behind on the right, a glow from below. Colours 0xRRGGBB; `power` scales all
      // three, `room` the ambient. Returns { key, rim, glow }: animate .intensity (a hit, a
      // flicker: it is in the frame's key); `.base` is each one's resting intensity.
      function stage(o = {}) {
        const power = num(o.power, 'stage power', 1), room = num(o.room, 'stage room', 0.1);
        scene.environmentIntensity = dim = room; // now, and when the room finishes loading
        const key = new THREE.SpotLight(o.key ?? 0xfff0dc, 1.9 * power, 0, 0.42, 1, 0);
        key.position.set(-0.32 * W, 0.57 * H, 1000); key.target.position.set(-0.06 * W, 0, 0);
        const rim = new THREE.PointLight(o.rim ?? 0x4f7dff, 4.5 * power, 0, 0);
        rim.position.set(0.57 * W, -0.24 * H, -120);
        const glow = new THREE.PointLight(o.glow ?? 0xff5a14, 6e5 * power, 0, 2);
        glow.position.set(0.06 * W, -0.3 * H, 260);
        for (const light of [key, rim, glow]) light.userData.base = light.intensity;
        scene.add(key, key.target, rim, glow);
        return { key, rim, glow };
      }

      // ---- reel: a shot list made 3D in one call (ADR-126) ---------------------------------
      // shots: [{ at: editFrame, src, depth, move?, amount?, seed?, look?, in?, len?, from?, depthFrom?,
      // footage? }] (depthFrom: the clip frame its depth pass starts at, default 0):
      // every shot a w.footage of src (a still or a clip; `from` = the clip's first frame) on
      // its depth pass, moved by k.move(move, p) across its length. Transitions are k.cuts'
      // (`in`, centred on `at`): both sides drawn flat (a k.video of the same src, scaled to what
      // the camera frames), so any transition works; `depth` with no depth given gets the
      // outgoing shot's own pass. Grade in ONE s.post (a per-group look pops at transitions).
      // reel.draw(s, opts) draws the shot or transition plus every visible world object, and
      // returns k.cuts' info { i, shot, since, len, p, t } for your own per-frame touches.
      function reel(shots, o = {}) {
        if (!Array.isArray(shots) || !shots.length) throw new Error('w.reel: expected [{ at, src, depth, move }, ...]');
        const still = (src) => /\.(jpe?g|png|webp|avif|bmp)$/i.test(src);
        const groups = new Map(), flats = new Map(), depths = new Map();
        const keyOf = (sh) => `${sh.src}|${sh.depth}`;
        shots.forEach((sh, i) => {
          if (typeof sh.src !== 'string' || typeof sh.depth !== 'string') throw new Error(`w.reel: shot ${i} needs { src, depth } (run kinetix depth on it first)`);
          if (sh.move !== undefined && !k.move.names.includes(sh.move)) throw new Error(`w.reel: shot ${i} move ${JSON.stringify(sh.move)} (known: ${k.move.names.join(', ')})`);
          if (!groups.has(keyOf(sh))) {
            const g = footage(sh.src, { depth: sh.depth, ...(sh.footage || {}) });
            g.visible = false;
            groups.set(keyOf(sh), g);
            flats.set(sh.src, k.video(sh.src));
          }
          if (!depths.has(sh.depth)) depths.set(sh.depth, k.video(sh.depth));
        });
        const list = shots.map((sh, i) => {
          const [name, opts] = Array.isArray(sh.in) ? sh.in : [sh.in, {}];
          if (name !== 'depth' || (opts && opts.depth) || !i) return sh;
          const prev = shots[i - 1];
          return { ...sh, in: ['depth', { ...opts, depth: depths.get(prev.depth), depthStart: prev.depthFrom ?? 0 }] };
        });
        const cuts = k.cuts(list, { end: o.end });
        const sourceFrame = (sh, since) => (still(sh.src) ? 0 : (sh.from ?? 0) + since);
        const cameraOf = (sh, info) => k.move(sh.move ?? 'still', info.p, { amount: sh.amount ?? 1, seed: sh.seed ?? info.i, at: sh.look });
        function flatOf(sh, info) {
          const cam = cameraOf(sh, info);
          const d = Math.hypot(cam.pos[0] - cam.look[0], cam.pos[1] - cam.look[1], cam.pos[2] - cam.look[2]);
          const over = (sh.footage && sh.footage.overscan) ?? 1.12;
          return [flats.get(sh.src), { frame: sourceFrame(sh, info.since), fit: 'cover', scale: (over * (cam.zoom ?? ZOOM)) / d }];
        }
        function draw(s, opts = {}) {
          const x = cuts.at(s.frame);
          for (const g of groups.values()) g.visible = false;
          if (x.t) cuts.draw(s, (sh, since, info) => flatOf(sh, info));
          else {
            const g = groups.get(keyOf(x.shot));
            g.visible = true;
            const at = sourceFrame(x.shot, x.since);
            g.userData.color.userData.frame = at;
            g.userData.depth.userData.frame = still(x.shot.src) ? 0 : at - (x.shot.depthFrom ?? 0);
          }
          s.camera(cameraOf(x.shot, x));
          // A hard camera cut must not smear: no motion blur on a shot's first frame.
          world.draw(s, { motionBlur: !x.t && x.since !== 0, ...opts });
          return x;
        }
        return { at: cuts.at, draw, cuts, groups: [...groups.values()], camera: (f) => { const x = cuts.at(f); return cameraOf(x.shot, x); } };
      }

      // Rendered here, not in the scene callback: video frames are decoded by now.
      async function paint() {
        // Only clips whose frame changed: the target still holds the last one. Re-asking a
        // decoder for the frame it just gave restarts it from the keyframe; a hold or a clip
        // clamped at its end did that every frame (a depth shot exported at 117 fps, measured).
        // All of them decode at once, not one await after another.
        const active = videos.filter((v) => v.active && v.shown !== v.frame);
        const settled = await Promise.allSettled(active.map((v) => v.clip.decode(v.frame)));
        try {
          const failed = settled.find((r) => r.status === 'rejected');
          if (failed) throw failed.reason;
          active.forEach((v, i) => { toSrgbTarget(v, settled[i].value); v.shown = v.frame; });
          renderer.render(scene, camera);
        } finally {
          for (const r of settled) if (r.status === 'fulfilled') r.value.close();
        }
      }
      const layer = k.canvas(canvas, { paint });

      const world = { THREE, scene, camera, renderer, canvas, layer, at, video, text, model, pose, particles, footage, shatter, writeOn, letters, dust, draw, reel, stage };
      return world;
    }

    return Object.assign(k, { cube, flip, orbit, ring, world });
  };
})();
