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
      if (o.light !== false) {
        load(import('three/addons/environments/RoomEnvironment.js').then(({ RoomEnvironment }) => {
          const pmrem = new THREE.PMREMGenerator(renderer);
          scene.environment = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;
          scene.environmentIntensity = o.light === undefined || o.light === true ? 1 : num(o.light, 'world light', 1);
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
        const target = new THREE.WebGLRenderTarget(2, 2, { colorSpace: THREE.SRGBColorSpace, depthBuffer: false });
        target.texture.generateMipmaps = true;
        target.texture.minFilter = THREE.LinearMipmapLinearFilter;
        target.texture.anisotropy = renderer.capabilities.getMaxAnisotropy();
        const entry = { raw, target, clip, start: num(v.start, 'video start', 0), frame: 0 };
        target.texture.userData.kxVideo = entry;
        videos.push(entry);
        return target.texture;
      }
      function toSrgbTarget(entry, frame) {
        if (!convert.scene) {
          convert.material = new THREE.ShaderMaterial({
            uniforms: { raw: { value: null } },
            vertexShader: 'varying vec2 vUv; void main() { vUv = uv; gl_Position = vec4(position.xy, 0.0, 1.0); }',
            // Rows arrive top first: flip. Decode sRGB here; the sRGB target encodes on write.
            fragmentShader: `uniform sampler2D raw; varying vec2 vUv;
              void main() {
                vec3 c = texture2D(raw, vec2(vUv.x, 1.0 - vUv.y)).rgb;
                gl_FragColor = vec4(mix(c / 12.92, pow((c + 0.055) / 1.055, vec3(2.4)), step(0.04045, c)), 1.0);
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
            parts.push(m.id, m.visible, m.opacity, value(m.color), value(m.emissive), m.emissiveIntensity ?? '', value(m.map));
            if (m.uniforms) for (const n in m.uniforms) parts.push(n, value(m.uniforms[n].value));
          }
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
        for (const v of videos) {
          const frame = v.target.texture.userData.frame ?? v.clip.frameAt(s.frame, v.start);
          v.frame = Math.min(Math.max(Math.round(frame), 0), v.clip.frames - 1);
          v.target.texture.userData.kxFrame = `${v.clip.asset.key}@${v.frame}`;
        }
        scene.updateMatrixWorld(true);
        // camera: false: the picture is already seen through the camera; never project it twice.
        s.draw(layer, { ...rest, camera: false, key: keyOf(key) });
      }

      // Rendered here, not in the scene callback: video frames are decoded by now.
      async function paint() {
        const frames = [];
        try {
          for (const v of videos) {
            const frame = await v.clip.decode(v.frame);
            frames.push(frame);
            toSrgbTarget(v, frame);
          }
          renderer.render(scene, camera);
        } finally {
          for (const frame of frames) frame.close();
        }
      }
      const layer = k.canvas(canvas, { paint });

      return { THREE, scene, camera, renderer, canvas, layer, at, video, text, model, pose, draw };
    }

    return Object.assign(k, { cube, flip, orbit, ring, world });
  };
})();
