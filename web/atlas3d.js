// The 3-D Anatomy Atlas (learner side). Everything shown comes from the published records of the admin's atlas:
// bodies, systems, models, each named structure with its tissue material and description. Publish in the admin, and it is here.
// Sources and licences are shown in the panel. Shapes and names are the sources' own; nothing is generated.
import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';
import { MeshoptDecoder } from 'three/addons/libs/meshopt_decoder.module.js';
import { EffectComposer } from 'three/addons/postprocessing/EffectComposer.js';
import { RenderPass } from 'three/addons/postprocessing/RenderPass.js';
import { GTAOPass } from 'three/addons/postprocessing/GTAOPass.js';
import { OutputPass } from 'three/addons/postprocessing/OutputPass.js';

// Living tissue is never one flat colour with a mirror-smooth skin: that is what makes a model read as moulded plastic.
// This adds, in the shader, what real surfaces have: uneven colour (mottling), uneven wetness, fine surface relief, and light that
// scatters through the edges of soft tissue. It changes how a surface is lit, never its shape: the anatomy stays the source's own.
const NOISE = `
float th(vec3 p){ p = fract(p * 0.3183099 + vec3(0.71, 0.113, 0.419)); p *= 17.0; return fract(p.x * p.y * p.z * (p.x + p.y + p.z)); }
float tn(vec3 x){ vec3 i = floor(x), f = fract(x); f = f * f * (3.0 - 2.0 * f);
  return mix(mix(mix(th(i), th(i + vec3(1,0,0)), f.x), mix(th(i + vec3(0,1,0)), th(i + vec3(1,1,0)), f.x), f.y),
             mix(mix(th(i + vec3(0,0,1)), th(i + vec3(1,0,1)), f.x), mix(th(i + vec3(0,1,1)), th(i + vec3(1,1,1)), f.x), f.y), f.z); }
float tfbm(vec3 p){ float a = 0.5, s = 0.0; for (int i = 0; i < 4; i++) { s += a * tn(p); p = p * 2.03 + 11.7; a *= 0.5; } return s / 0.9375; }
`;
const PATTERNS = `
vec2 tworley(vec3 p){ vec3 i = floor(p), f = fract(p); float d1 = 9.0, d2 = 9.0;
  for (int x = -1; x <= 1; x++) for (int y = -1; y <= 1; y++) for (int z = -1; z <= 1; z++) { vec3 g = vec3(float(x), float(y), float(z));
    vec3 o = vec3(th(i + g), th(i + g + 17.3), th(i + g + 41.7)); float d = length(g + o - f); if (d < d1) { d2 = d1; d1 = d; } else if (d < d2) d2 = d; }
  return vec2(d1, d2); }
float tvessels(vec3 p, float width){ float a = abs(tfbm(p) - 0.5), b = abs(tfbm(p * 2.3 + 9.1) - 0.5);       // thin branching lines where two noise fields cross their midline
  return max((1.0 - smoothstep(0.0, width, a)) * 0.9, (1.0 - smoothstep(0.0, width * 0.7, b)) * 0.55); }
`;
function tissue(mat, t) {
  const kind = t.kind | 0;
  mat.onBeforeCompile = (sh) => {
    Object.assign(sh.uniforms, { uMottle: { value: t.mottle }, uBump: { value: t.bump }, uFreq: { value: t.freq }, uSSS: { value: t.sss },
      uIrisC: { value: mat.userData.irisC || new THREE.Vector3() }, uIrisA: { value: mat.userData.irisA || new THREE.Vector3(0, 0, 1) }, uIrisR: { value: mat.userData.irisR || { v: 0.006 } } });
    sh.uniforms.uIrisR = { get value() { return mat.userData.irisR?.v ?? 0.006; } };
    sh.vertexShader = sh.vertexShader.replace('#include <common>', '#include <common>\nvarying vec3 vWPos;').replace('#include <begin_vertex>', '#include <begin_vertex>\nvWPos = (modelMatrix * vec4(transformed, 1.0)).xyz;');
    sh.fragmentShader = sh.fragmentShader
      .replace('#include <common>', `#include <common>\n#define TKIND ${kind}\nvarying vec3 vWPos; uniform float uMottle; uniform float uBump; uniform float uFreq; uniform float uSSS; uniform vec3 uIrisC; uniform vec3 uIrisA; uniform float uIrisR;` + NOISE + PATTERNS)
      .replace('#include <color_fragment>', `#include <color_fragment>
        float tN = tfbm(vWPos * uFreq);
        diffuseColor.rgb *= 1.0 + (tN - 0.5) * uMottle;                                             // lighter and darker patches
        diffuseColor.rgb = mix(diffuseColor.rgb, diffuseColor.rgb * vec3(0.84, 0.76, 0.74), smoothstep(0.52, 0.85, tfbm(vWPos * uFreq * 0.31 + 7.3)) * min(1.0, uMottle * 2.2));
        #if TKIND == 1
          { vec3 lp = vWPos * 105.0 + (vec3(tfbm(vWPos * 60.0), tfbm(vWPos * 60.0 + 5.0), tfbm(vWPos * 60.0 + 9.0)) - 0.5) * 0.9;   // warped, so the lobules are irregular like tissue, not tiles
            vec2 w = tworley(lp); float septa = 1.0 - smoothstep(0.0, 0.07, w.y - w.x);                 // the lung surface: faint polygonal lobules just under a centimetre across
            float soot = smoothstep(0.5, 0.82, tfbm(vWPos * 26.0 + 3.1));                               // carbon pigment: absent in places, heavier in others, gathered along the septa
            diffuseColor.rgb = mix(diffuseColor.rgb, vec3(0.2, 0.19, 0.22), septa * (0.05 + 0.5 * soot));
            diffuseColor.rgb = mix(diffuseColor.rgb, diffuseColor.rgb * vec3(0.8, 0.77, 0.83), soot * 0.3); }
        #elif TKIND == 2
          { float v = tvessels(vWPos * 46.0 + 1.7, 0.02);                                              // the pia: a fine net of surface vessels over moist grey-pink tissue
            diffuseColor.rgb = mix(diffuseColor.rgb, vec3(0.42, 0.07, 0.1), v * 0.5);
            diffuseColor.rgb = mix(diffuseColor.rgb, vec3(0.2, 0.16, 0.42), (1.0 - smoothstep(0.0, 0.012, abs(tfbm(vWPos * 31.0 + 20.0) - 0.5))) * 0.22); }
        #elif TKIND == 3
          { float v = tvessels(vWPos * 190.0 + 4.0, 0.014);                                            // the white of the eye: a few hair-fine conjunctival vessels
            diffuseColor.rgb = mix(diffuseColor.rgb, vec3(0.72, 0.16, 0.14), v * 0.34 * smoothstep(0.35, 0.7, tfbm(vWPos * 60.0))); }
        #elif TKIND == 4
          { vec3 q = vWPos - uIrisC; vec3 pl = q - uIrisA * dot(q, uIrisA); float r = length(pl) / max(uIrisR, 1e-5);   // the iris: radial fibres, lighter collarette, dark limbal ring
            vec3 ux = normalize(abs(uIrisA.y) < 0.9 ? cross(uIrisA, vec3(0.0, 1.0, 0.0)) : cross(uIrisA, vec3(1.0, 0.0, 0.0))), uy = cross(uIrisA, ux);
            float ang = atan(dot(pl, uy), dot(pl, ux));
            float fib = tn(vec3(ang * 13.0, r * 2.5, 1.0)) * 0.55 + tn(vec3(ang * 37.0, r * 6.0, 5.0)) * 0.45;
            vec3 inner = diffuseColor.rgb * 1.35 + vec3(0.14, 0.08, 0.0), outer = diffuseColor.rgb * 0.62;
            diffuseColor.rgb = mix(inner, outer, smoothstep(0.42, 0.95, r)) * (0.62 + 0.72 * fib);
            diffuseColor.rgb *= mix(1.0, 0.35, smoothstep(0.88, 1.0, r));
            diffuseColor.rgb *= mix(0.25, 1.0, smoothstep(0.3, 0.38, r)); }
        #endif`)
      .replace('#include <roughnessmap_fragment>', '#include <roughnessmap_fragment>\nroughnessFactor = clamp(roughnessFactor + (tN - 0.5) * 0.4, 0.02, 1.0);')
      .replace('#include <normal_fragment_maps>', `#include <normal_fragment_maps>
        { float h = tfbm(vWPos * uFreq * 5.0) * 0.65 + tn(vWPos * uFreq * 21.0) * 0.35;          // fine relief: the surface is not glass-smooth
          #if TKIND == 1
            { vec3 lp2 = vWPos * 105.0 + (vec3(tfbm(vWPos * 60.0), tfbm(vWPos * 60.0 + 5.0), tfbm(vWPos * 60.0 + 9.0)) - 0.5) * 0.9; vec2 w2 = tworley(lp2); h = h * 0.8 + smoothstep(0.0, 0.2, w2.y - w2.x) * 0.3; }   // each lobule bulges very slightly between its septa
          #endif
          vec3 dpx = dFdx(vViewPosition), dpy = dFdy(vViewPosition); float dhx = dFdx(h), dhy = dFdy(h);
          vec3 r1 = cross(dpy, normal), r2 = cross(normal, dpx); float det = dot(dpx, r1);
          float face = saturate(dot(normalize(vViewPosition), normal));                              // the relief fades towards the silhouette, where its slope would otherwise sparkle
          normal = normalize(abs(det) * normal - uBump * smoothstep(0.08, 0.45, face) * sign(det) * (dhx * r1 + dhy * r2)); }`)
      .replace('#include <lights_fragment_end>', `#include <lights_fragment_end>
        { float fr = min(0.8, pow(1.0 - saturate(dot(normalize(vViewPosition), normal)), 2.0));       // light scattering through the thin edges of soft tissue
          reflectedLight.indirectDiffuse += uSSS * fr * diffuseColor.rgb * vec3(1.0, 0.66, 0.56); }`);
  };
  mat.customProgramCacheKey = () => 'tissue-6-' + kind;
}

const esc = (s) => String(s ?? '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const mb = (b) => (b / 1e6 < 0.1 ? '<0.1' : (b / 1e6).toFixed(1)) + ' MB';
const clean = (n) => THREE.PropertyBinding.sanitizeNodeName(String(n));
const LITE = matchMedia('(pointer: coarse)').matches || Math.min(screen.width, screen.height) < 820 || (navigator.deviceMemory && navigator.deviceMemory <= 4);   // phones, tablets, small machines

export async function openAtlas({ focus = null, preview = null, onAsk = null, data = null } = {}) {
  if (!document.getElementById('a3d-css')) { const l = document.createElement('link'); l.id = 'a3d-css'; l.rel = 'stylesheet'; l.href = '/static/atlas3d.css'; document.head.appendChild(l); }
  let dlg = document.getElementById('a3d'); if (!dlg) { dlg = document.createElement('dialog'); dlg.id = 'a3d'; document.body.appendChild(dlg); }
  dlg.innerHTML = '<div class="a3"><div class="a3-stage"><p class="a3-msg">Opening the atlas…</p></div></div>'; dlg.showModal();
  let atlas = data;
  try { atlas ||= await (await fetch('/api/anatomy3d')).json(); } catch { dlg.querySelector('.a3-msg').textContent = 'The atlas could not be loaded.'; return; }
  if (preview) atlas = { materials: atlas.materials, collections: [{ key: 'preview', title: 'Preview: ' + preview.title, note: 'Not published. Only you see this.', credit: preview.credit || '', systems: [{ name: preview.system || 'Model', models: [preview] }] }] };
  if (!atlas.collections.length) { dlg.querySelector('.a3-msg').textContent = 'No 3-D models are published yet.'; return; }
  const MAT = atlas.materials || {};
  const all = atlas.collections.flatMap((c) => c.systems.flatMap((s) => s.models.map((m) => ({ ...m, _c: c.key }))));
  let body = atlas.collections.find((c) => c.key === (focus && all.find((m) => m.slug === focus.model)?._c)) || atlas.collections[0];

  dlg.innerHTML = `<div class="a3"><div class="a3-stage" id="a3-stage"><div class="a3-labels" id="a3-labels"></div><div class="a3-tip" id="a3-tip" hidden></div><div class="a3-quiz" id="a3-quiz" hidden></div>
      <div class="a3-tools"><button data-a="fit" title="Fit everything in view">Fit</button><button data-a="xray" title="Everything except the chosen structure turns to glass">X-ray</button><button data-a="labels" title="Name the structures in view">Labels</button><button data-a="section" title="Cut the body open">Section</button><button data-a="spin">Turn</button><button data-a="showall" title="Bring back hidden structures">Show all</button></div>
      <div class="a3-cut" id="a3-cut" hidden><span>Cut</span><select id="a3-axis"><option value="z">Front to back (coronal)</option><option value="x">Side to side (sagittal)</option><option value="y">Top to bottom (axial)</option></select><input type="range" id="a3-pos" min="0" max="1000" value="500"><button data-a="flip">Flip</button><button data-a="cutoff">Close</button></div>
      <p class="a3-msg" id="a3-msg" hidden></p></div>
    <aside class="a3-side"><div class="a3-head"><b>3-D anatomy atlas</b><button data-a="close">Close</button></div>
      ${atlas.collections.length > 1 ? `<select id="a3-body" aria-label="Which body">${atlas.collections.map((c) => `<option value="${c.key}">${esc(c.title)}</option>`).join('')}</select>` : ''}<small class="a3-note" id="a3-note"></small>
      ${(atlas.featured || []).length ? `<div class="a3-feat">${atlas.featured.map((f) => `<button data-feat="${esc(f.slug)}">${esc(f.label)}</button>`).join('')}</div>` : ''}
      <div class="a3-mode"><button data-mode="study" class="on">Explore</button><button data-mode="find">Test: find it</button><button data-mode="name">Test: name it</button></div>
      <div id="a3-info"></div>
      <details class="a3-acc" open><summary>Layers</summary><div id="a3-layers"></div></details>
      <details class="a3-acc" open><summary>Structures</summary><input type="search" id="a3-q" placeholder="Search any structure of this body…"><div class="a3-list" id="a3-list"></div></details>
      <p class="a3-credit" id="a3-credit"></p></aside></div>`;
  const $ = (s) => dlg.querySelector(s), stage = $('#a3-stage');

  // ---- renderer: physically based, studio light, soft shadow on the floor; lighter on phones and tablets
  const renderer = new THREE.WebGLRenderer({ antialias: !LITE, alpha: true, powerPreference: 'high-performance' });
  let pr = Math.min(LITE ? 1.5 : 2, devicePixelRatio || 1); renderer.setPixelRatio(pr);
  renderer.outputColorSpace = THREE.SRGBColorSpace; renderer.toneMapping = THREE.ACESFilmicToneMapping; renderer.toneMappingExposure = 0.95;      // the filmic curve gives tissue depth; its pull of reds towards orange is corrected in the tissue colours
  renderer.localClippingEnabled = true; renderer.shadowMap.enabled = !LITE; renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  stage.prepend(renderer.domElement);
  const scene = new THREE.Scene(), cam = new THREE.PerspectiveCamera(30, 1, 0.005, 60), world = new THREE.Group(); scene.add(world);
  const pmrem = new THREE.PMREMGenerator(renderer); scene.environment = pmrem.fromScene(new RoomEnvironment(), 0.04).texture; scene.environmentIntensity = 0.55;
  scene.add(new THREE.HemisphereLight(0xfdf6ee, 0x8f97a6, 0.75));
  renderer.setClearColor(0xe9edf3, 1);                                  // a plain backdrop: an image there would be drawn into the contact-shadow buffers and darken everything
  const key = new THREE.DirectionalLight(0xfff1e0, 2.1); key.position.set(1.2, 2.6, 2.2); key.castShadow = !LITE; key.shadow.mapSize.set(2048, 2048); key.shadow.bias = -0.0004; key.shadow.normalBias = 0.004; scene.add(key, key.target);
  const rim = new THREE.DirectionalLight(0xcfe0ff, 0.6); rim.position.set(-1.6, 1.0, -2.0); scene.add(rim);
  const floor = new THREE.Mesh(new THREE.PlaneGeometry(1, 1), new THREE.ShadowMaterial({ opacity: 0.16 })); floor.rotation.x = -Math.PI / 2; floor.receiveShadow = true; floor.visible = !LITE; scene.add(floor);
  const controls = new OrbitControls(cam, renderer.domElement); controls.enableDamping = true; controls.dampingFactor = 0.09; controls.autoRotateSpeed = 1.1; controls.zoomToCursor = true;
  const plane = new THREE.Plane(new THREE.Vector3(0, 0, -1), 0);
  let composer = null, gtao = null;
  if (!LITE) try {
    composer = new EffectComposer(renderer, new THREE.WebGLRenderTarget(4, 4, { samples: 4, type: THREE.HalfFloatType }));
    composer.addPass(new RenderPass(scene, cam));
    gtao = new GTAOPass(scene, cam, 4, 4); gtao.blendIntensity = 0.9; gtao.updateGtaoMaterial({ radius: 0.02, distanceExponent: 1.4, thickness: 1.2, scale: 1.25, samples: 12 }); gtao.updatePdMaterial({ lumaPhi: 10, depthPhi: 2, normalPhi: 3, radius: 6, rings: 2, samples: 12 });
    composer.addPass(gtao); composer.addPass(new OutputPass());
  } catch (e) { composer = null; }
  const loader = new GLTFLoader(); loader.setMeshoptDecoder(MeshoptDecoder);

  const S = { layers: new Map(), parts: new Map(), sel: null, hover: null, xray: false, labels: false, cut: null, mode: 'study', quiz: null, score: [0, 0], alive: true, loading: 0, dirty: true, slow: 0 };
  const need = () => { S.dirty = true; };
  dlg.addEventListener('a3d-report', () => {                           // a self-report for automated checks: lights, and a few structures' materials and normals
    const out = { lights: [], parts: [], env: !!scene.environment, pr };
    scene.traverse((o) => { if (o.isLight) out.lights.push([o.type, o.intensity, o.position.toArray().map((v) => +v.toFixed(2))]); });
    for (const p of [...S.parts.values()].slice(0, 3)) { const m = p.meshes[0], g = m.geometry, n = g.attributes.normal, ns = []; for (let i = 0; n && i < 4; i++) ns.push([n.getX(i), n.getY(i), n.getZ(i)].map((v) => +v.toFixed(3)));
      out.parts.push({ name: p.name, color: m.material.color.getHexString(), opacity: m.material.opacity, rough: m.material.roughness, normals: ns, nType: n?.array.constructor.name, nNorm: n?.normalized, pType: g.attributes.position.array.constructor.name, scale: m.getWorldScale(new THREE.Vector3()).toArray().map((v) => +v.toFixed(5)) }); }
    out.dark = [...S.parts.values()].filter((p) => { const c = p.meshes[0].material.color; return 0.2126 * c.r + 0.7152 * c.g + 0.0722 * c.b < 0.03; }).map((p) => p.id).slice(0, 30);
    out.count = S.parts.size; out.liver = [...S.parts.values()].filter((p) => p.slug.includes('liver')).map((p) => [p.name, p.meshes[0].material.color.getHexString(), p.meshes.length, p.meshes[0].geometry.index ? p.meshes[0].geometry.index.count / 3 : 0, p.meshes[0].material.opacity]);
    dlg.dataset.report = JSON.stringify(out); });
  const size = () => { const w = stage.clientWidth, h = stage.clientHeight; renderer.setSize(w, h); composer?.setPixelRatio(pr); composer?.setSize(w, h); cam.aspect = w / Math.max(1, h); cam.updateProjectionMatrix(); need(); };
  const ro = new ResizeObserver(size); ro.observe(stage); size(); controls.addEventListener('change', need);
  const models = () => body.systems.flatMap((s) => s.models);
  const msg = (t, ms = 2600) => { const el = $('#a3-msg'); el.textContent = t; el.hidden = false; clearTimeout(msg.t); if (ms) msg.t = setTimeout(() => { el.hidden = S.loading === 0; if (S.loading) el.textContent = 'Loading…'; }, ms); };

  function material(part, src, model) {
    const p = MAT[part.material] || MAT.organ || {}, sc = src?.color, lum = sc ? 0.2126 * sc.r + 0.7152 * sc.g + 0.0722 * sc.b : 0;
    // colour: a teacher's choice, else the tissue's (bone, artery...), else the organ's natural colour; the file's own colour only if it is not near black
    const color = new THREE.Color(part.color || p.color || model.tint || (lum > 0.06 ? '#' + sc.getHexString() : '#c98f7c'));
    if (!part.color && !p.color) { let h = 0; for (const ch of part.node) h = (h * 31 + ch.charCodeAt(0)) >>> 0; color.offsetHSL(((h % 7) - 3) * 0.006, 0, (((h >>> 3) % 9) - 4) * 0.012); }   // neighbouring segments get slightly different shades so they can be told apart
    const mat = new THREE.MeshPhysicalMaterial({ color, roughness: p.roughness ?? 0.55, metalness: 0, specularIntensity: p.specular ?? 0.5, clearcoat: LITE ? 0 : p.clearcoat ?? 0, clearcoatRoughness: 0.5,
      sheen: LITE ? 0 : p.sheen ?? 0, sheenRoughness: 0.8, sheenColor: color.clone().multiplyScalar(0.6), transparent: (part.opacity ?? 1) < 0.999, opacity: part.opacity ?? 1, side: THREE.DoubleSide, envMapIntensity: 0.38 });
    if (p.transmission) { mat.transmission = LITE ? 0 : p.transmission; mat.ior = p.ior ?? 1.4; mat.thickness = p.thickness ?? 0.002; mat.attenuationDistance = 0.5; mat.userData.tx = mat.transmission; if (LITE) mat.opacity = 0.35; mat.userData.glass = true; }
    mat.userData.kind = p.kind | 0;
    if (!LITE) tissue(mat, { mottle: p.mottle ?? 0.14, bump: p.bump ?? 0.00012, freq: p.freq ?? 70, sss: p.sss ?? 0.25, kind: p.kind | 0 });
    return mat;
  }

  // ---- layers: one published model each, fetched only when switched on
  async function addLayer(slug) {
    if (S.layers.has(slug)) return S.layers.get(slug);
    const m = models().find((x) => x.slug === slug); if (!m) return null;
    S.loading++; msg(`Loading ${m.title}…`, 0); S.layers.set(slug, { loading: true, opacity: 1 }); drawLayers();
    try {
      const root = (await loader.loadAsync(LITE && m.lite_url ? m.lite_url : m.url)).scene;
      if (!S.alive || !S.layers.has(slug)) return null;
      if (m.up === 'Z') root.rotation.x = -Math.PI / 2;                    // some sources have the head towards +Z
      if (m.units === 'millimetre') root.scale.setScalar(0.001);
      const byNode = new Map(m.parts.map((p) => [clean(p.node), p])), byZa = new Map(m.parts.map((p) => [p.node, p])), ids = [];
      root.traverse((o) => { if (!o.isMesh) return;
        let n = o, part = null; while (n && !(part = (n.userData?.za_name && byZa.get(n.userData.za_name)) || byNode.get(n.name))) n = n.parent;
        if (!part) { o.visible = false; return; }
        const id = slug + '|' + part.node;
        let P = S.parts.get(id); if (!P) { P = { id, slug, node: part.node, name: part.label, group: part.grp || '', desc: part.description || '', meshes: [], hidden: !!part.hidden, off: part.hidden === 1, base: null, a: part.opacity ?? 1 }; S.parts.set(id, P); ids.push(id); }
        o.geometry.deleteAttribute('normal'); o.geometry.computeVertexNormals();       // normals from the surface itself, in full precision: some source meshes store theirs facing inwards (the liver rendered black), and the compressed 8-bit ones cannot be recomputed in place
        o.material = material(part, o.material, m); o.material.clippingPlanes = S.cut ? [plane] : []; o.material.clipShadows = true;
        o.castShadow = !LITE; o.receiveShadow = !LITE; o.userData.part = id; P.meshes.push(o); P.base ||= o.material.color.clone(); });
      world.add(root); world.updateMatrixWorld(true);
      for (const id of ids) { const P = S.parts.get(id); for (const mesh of P.meshes) if (mesh.material.userData.kind === 4) { const bx = new THREE.Box3().setFromObject(mesh), sz = bx.getSize(new THREE.Vector3());
        const ax = sz.x <= sz.y && sz.x <= sz.z ? new THREE.Vector3(1, 0, 0) : sz.y <= sz.z ? new THREE.Vector3(0, 1, 0) : new THREE.Vector3(0, 0, 1);       // an iris is a thin disc: its axis is its thinnest direction
        mesh.material.userData.irisC = bx.getCenter(new THREE.Vector3()); mesh.material.userData.irisA = ax; mesh.material.userData.irisR = { v: Math.max(sz.x, sz.y, sz.z) / 2 }; mesh.material.needsUpdate = true; } }
      const L = { root, ids, opacity: 1, model: m }; S.layers.set(slug, L);
      if ([...S.layers.values()].filter((x) => x.root).length === 1) fit();
      ground(); S.loading--; $('#a3-msg').hidden = S.loading === 0; restyle(); drawLayers(); drawList(); return L;
    } catch (e) { S.layers.delete(slug); S.loading--; msg(`${m.title} could not be loaded.`); drawLayers(); return null; }
  }
  function removeLayer(slug) {
    const L = S.layers.get(slug); if (!L?.root) return; world.remove(L.root);
    for (const id of L.ids) { if (S.sel === id) S.sel = null; S.parts.delete(id); }
    L.root.traverse((o) => { o.geometry?.dispose?.(); o.material?.dispose?.(); }); S.layers.delete(slug); ground(); restyle(); drawLayers(); drawList(); drawInfo();
  }
  const shown = () => [...S.parts.values()].filter((p) => !p.hidden);
  function boxOf(ps) { const b = new THREE.Box3(); ps.forEach((p) => p.meshes.forEach((m) => b.expandByObject(m))); return b; }
  function fit(only) {
    const ps = only ? [only] : shown(); if (!ps.length) return; const box = boxOf(ps), c = box.getCenter(new THREE.Vector3()), r = Math.max(0.01, box.getSize(new THREE.Vector3()).length() / 2);
    const dir = cam.position.clone().sub(controls.target); if (dir.length() < 1e-4) dir.set(0.25, 0.12, 1); dir.normalize();
    controls.target.copy(c); cam.position.copy(c).add(dir.multiplyScalar((r / Math.sin((cam.fov * Math.PI) / 360)) * (only ? 1.7 : 1.08)));
    cam.near = r / 80; cam.far = r * 80; cam.updateProjectionMatrix(); controls.minDistance = r * 0.15; controls.maxDistance = r * 14; controls.update(); need();
  }
  function ground() {                                                       // the floor sits under whatever is loaded, and the key light's shadow frames it
    const ps = [...S.parts.values()]; if (!ps.length) return; const box = boxOf(ps), s = box.getSize(new THREE.Vector3()), c = box.getCenter(new THREE.Vector3()), r = Math.max(s.x, s.y, s.z) || 1;
    floor.position.set(c.x, box.min.y - r * 0.02, c.z); floor.scale.setScalar(r * 9);                 // well inside the camera's far limit: a floor cut off by that limit leaves a band across the backdrop
    key.target.position.copy(c); key.position.copy(c).add(new THREE.Vector3(0.9, 2.0, 1.6).multiplyScalar(r));
    key.shadow.normalBias = r * 0.006; key.shadow.bias = -0.0002; const cs = key.shadow.camera; cs.left = cs.bottom = -r * 1.1; cs.right = cs.top = r * 1.1; cs.near = r * 0.1; cs.far = r * 6; cs.updateProjectionMatrix(); S.span = { box, c, s }; setCut();
  }

  // ---- how every structure looks right now
  function restyle() {
    for (const p of S.parts.values()) { const L = S.layers.get(p.slug), q = S.quiz, sel = p.id === S.sel, hov = p.id === S.hover;
      for (const m of p.meshes) { const mat = m.material; m.visible = !p.hidden;
        let col = p.base, op = p.a * (L?.opacity ?? 1), em = 0x000000;
        if (S.mode === 'name' && q) { if (p.id === q.target) { col = new THREE.Color(0xf59e0b); em = 0x4a2c00; op = 1; } else op = 0.1; }
        else if (q?.flash?.[p.id]) { col = new THREE.Color(q.flash[p.id] === 'ok' ? 0x16a34a : 0xdc2626); em = q.flash[p.id] === 'ok' ? 0x0a3d1d : 0x4a0d0d; op = 1; }
        else if (sel) { col = new THREE.Color(0xf5a524); em = 0x4a2c00; op = 1; }
        else if (S.xray && S.sel) op = Math.min(op, 0.1);
        else if (hov && S.mode !== 'name') em = 0x1f2f5c;
        if (mat.userData.tx) mat.transmission = op < 0.9 ? 0 : mat.userData.tx;
        { const tr = (LITE && mat.userData.glass) || op < 0.999; if (mat.transparent !== tr) { mat.transparent = tr; mat.needsUpdate = true; } }   // solid tissue is drawn as solid: only then can the cornea and lens refract what lies behind them
        mat.color.copy(col); mat.emissive.setHex(em); mat.opacity = LITE && mat.userData.glass ? Math.min(op, 0.35) : op; mat.depthWrite = op > 0.55; m.renderOrder = op > 0.55 ? 0 : 1; m.castShadow = !LITE && op > 0.55; } }
    need();
  }

  // ---- panel
  function drawLayers() {
    $('#a3-note').textContent = body.note || ''; $('#a3-credit').textContent = body.credit + ' Names and shapes are the source’s own.';
    $('#a3-layers').innerHTML = body.systems.map((s) => `<div class="a3-sys"><small>${esc(s.name)}</small>${s.models.map((m) => { const L = S.layers.get(m.slug);
      return `<div class="a3-layer ${L ? 'on' : ''}"><button data-layer="${esc(m.slug)}" title="${esc(m.description || '')}">${L?.loading ? '…' : L ? '✓' : '+'} ${esc(m.title)}</button>${L?.root ? `<input type="range" min="5" max="100" value="${Math.round(L.opacity * 100)}" data-op="${esc(m.slug)}" title="See through this layer">` : `<span>${mb(LITE && m.lite_url ? m.bytes * 0.6 : m.bytes)}</span>`}</div>`; }).join('')}</div>`).join('');
  }
  function drawList() {
    const box = $('#a3-list'), want = ($('#a3-q').value || '').trim().toLowerCase(); if (S.mode !== 'study') { box.innerHTML = ''; return; }
    let rows;
    if (want.length >= 2) rows = models().flatMap((m) => m.parts.filter((p) => p.hidden !== 1 && (p.label.toLowerCase().includes(want) || (p.synonyms || '').toLowerCase().includes(want))).map((p) => ({ id: m.slug + '|' + p.node, name: p.label, sub: m.title, loaded: S.parts.has(m.slug + '|' + p.node) }))).slice(0, 80);
    else rows = [...S.parts.values()].filter((p) => !p.off).sort((a, b) => a.name.localeCompare(b.name)).slice(0, 400).map((p) => ({ id: p.id, name: p.name, sub: p.group, loaded: true, hidden: p.hidden }));
    box.innerHTML = rows.map((r) => `<div class="a3-row ${r.id === S.sel ? 'on' : ''} ${r.hidden ? 'off' : ''}" data-part="${esc(r.id)}"><span>${esc(r.name)}${r.sub ? ` <small>${esc(r.sub)}</small>` : ''}</span>${r.loaded ? `<button data-eye="${esc(r.id)}">${r.hidden ? 'Show' : 'Hide'}</button>` : '<small>tap to load</small>'}</div>`).join('') || `<p class="a3-empty">${want ? 'No structure with that name in this body.' : 'Switch on a layer above.'}</p>`;
  }
  async function drawInfo() {
    const box = $('#a3-info'), p = S.parts.get(S.sel);
    if (S.mode !== 'study' || !p) { box.innerHTML = S.mode === 'study' ? '<p class="a3-hint">Tap any structure. Drag to turn, pinch or scroll to zoom, two fingers or right-drag to move.</p>' : ''; return; }
    const m = S.layers.get(p.slug)?.model, head = `<div class="a3-card"><b>${esc(p.name)}</b><small>${esc([p.group, m?.title].filter(Boolean).join(' · '))}</small>${p.desc ? `<p class="a3-desc">${esc(p.desc)}</p>` : ''}
      <div class="a3-acts"><button data-a="zoom">Zoom to it</button><button data-a="isolate">Show only this</button><button data-a="hide">Hide it</button>${onAsk ? '<button data-a="ask" class="pri">Ask the tutor</button>' : ''}</div>`;
    box.innerHTML = head + '</div>';
    let r = null; try { r = await (await fetch('/api/atlas/about?name=' + encodeURIComponent(p.name.toLowerCase()))).json(); } catch {}
    if (S.sel !== p.id || S.mode !== 'study') return;
    const quotes = (r?.quotes || []).slice(0, 4), figs = (r?.figures || []).slice(0, 3);
    box.innerHTML = head + (quotes.length ? `<small class="a3-sub">In your books, word for word</small><ul class="a3-facts">${quotes.map((f) => `<li>“${esc(f.text)}” <em>${esc(f.subject)}, ${esc(f.loc)}</em></li>`).join('')}</ul>` : '')
      + (figs.length ? `<div class="a3-figs">${figs.map((f) => `<a href="${esc(f.image)}" target="_blank" rel="noopener" title="${esc(f.caption)}"><img src="${esc(f.image)}" alt=""></a>`).join('')}</div>` : '') + '</div>';
  }
  async function select(id, { zoom = false } = {}) {
    if (id && !S.parts.has(id)) { await addLayer(id.split('|')[0]); if (!S.parts.has(id)) return; }
    S.sel = id; const p = S.parts.get(id); if (p?.hidden) p.hidden = false; restyle(); drawList(); drawInfo(); if (p && zoom) fit(p);
  }

  // ---- cut-away section
  function setCut() {
    if (!S.cut || !S.span) return; const { box } = S.span, ax = S.cut.axis, t = +$('#a3-pos').value / 1000, v = box.min[ax] + (box.max[ax] - box.min[ax]) * t, s = S.cut.flip ? 1 : -1;
    plane.normal.set(ax === 'x' ? s : 0, ax === 'y' ? s : 0, ax === 'z' ? s : 0); plane.constant = -s * v; need();
  }
  function cutting(on) { S.cut = on ? { axis: $('#a3-axis').value, flip: false } : null; $('#a3-cut').hidden = !on; dlg.querySelector('[data-a="section"]').classList.toggle('on', on);
    for (const p of S.parts.values()) for (const m of p.meshes) { m.material.clippingPlanes = on ? [plane] : []; m.material.needsUpdate = true; } setCut(); need(); }

  // ---- tests
  function nextQuiz() {
    const pool = shown().filter((p) => !p.off); if (pool.length < 4) { $('#a3-quiz').hidden = false; $('#a3-quiz').innerHTML = 'Switch on a layer with at least four structures to be tested.'; return; }
    const t = pool[Math.floor(Math.random() * pool.length)]; S.quiz = { target: t.id, tries: 0, flash: {} };
    if (S.mode === 'name') { S.quiz.opts = [t, ...pool.filter((p) => p.id !== t.id && p.name !== t.name).sort(() => Math.random() - 0.5).slice(0, 3)].sort(() => Math.random() - 0.5).map((p) => p.id); fit(t); }
    drawQuiz(); restyle();
  }
  function drawQuiz(note = '') {
    const q = S.quiz, box = $('#a3-quiz'); box.hidden = S.mode === 'study'; if (!q) return; const nm = (id) => esc(S.parts.get(id)?.name || '');
    const score = `<span class="a3-score">${S.score[0]} right of ${S.score[1]}</span>`;
    box.innerHTML = S.mode === 'find' ? `<b>Find: ${nm(q.target)}</b>${score}<small>${note || 'Tap it on the model.'}</small><span><button data-a="skip">Show me</button></span>`
      : `<b>What is the highlighted structure?</b>${score}<div class="a3-opts">${q.opts.map((id) => `<button data-opt="${esc(id)}" class="${q.flash[id] || ''}">${nm(id)}</button>`).join('')}</div><small>${note}</small>`;
  }
  function answer(id) {
    const q = S.quiz; if (!q || q.done) return; const ok = id === q.target, nm = (x) => esc(S.parts.get(x)?.name || ''); q.tries++;
    if (ok) { q.done = true; S.score[1]++; if (q.tries === 1) S.score[0]++; q.flash = { [q.target]: 'ok' }; restyle(); drawQuiz(q.tries === 1 ? 'Correct.' : 'Correct this time.'); setTimeout(() => S.alive && S.mode !== 'study' && nextQuiz(), 1300); return; }
    q.flash[id] = 'no'; const over = q.tries >= 2; if (over) { q.done = true; S.score[1]++; q.flash[q.target] = 'ok'; if (S.mode === 'find') fit(S.parts.get(q.target)); }
    restyle(); drawQuiz(over ? `It is the ${nm(q.target)}.` : S.mode === 'name' ? `No, it is not the ${nm(id)}. Try once more.` : `That is the ${nm(id)}. Try once more.`); if (over) setTimeout(() => S.alive && S.mode !== 'study' && nextQuiz(), 2600);
  }
  function setMode(m) { S.mode = m; S.quiz = null; S.score = [0, 0]; S.sel = null; dlg.querySelectorAll('[data-mode]').forEach((b) => b.classList.toggle('on', b.dataset.mode === m));
    $('#a3-q').hidden = m !== 'study'; if (m === 'study') $('#a3-quiz').hidden = true; else nextQuiz(); restyle(); drawList(); drawInfo(); }

  // ---- pointing
  const ray = new THREE.Raycaster(), ptr = new THREE.Vector2(); let down = null;
  function pick(e) {
    const r = renderer.domElement.getBoundingClientRect(); ptr.set(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1); ray.setFromCamera(ptr, cam);
    const solid = [], glass = []; for (const p of S.parts.values()) if (!p.hidden) for (const m of p.meshes) (m.material.opacity > 0.55 ? solid : glass).push(m);
    const ok = (h) => !S.cut || plane.distanceToPoint(h.point) >= 0;      // what the section has cut away cannot be touched
    const hit = ray.intersectObjects(solid, false).find(ok) || ray.intersectObjects(glass, false).find(ok); return hit ? hit.object.userData.part : null;
  }
  const el = renderer.domElement;
  el.addEventListener('pointerdown', (e) => { down = [e.clientX, e.clientY]; });
  el.addEventListener('pointermove', (e) => { if (e.buttons || e.pointerType === 'touch') { $('#a3-tip').hidden = true; return; } const id = pick(e), tip = $('#a3-tip'); if (id !== S.hover) { S.hover = id; restyle(); }
    if (id && S.mode === 'study') { const r = stage.getBoundingClientRect(); tip.hidden = false; tip.textContent = S.parts.get(id).name; tip.style.left = e.clientX - r.left + 14 + 'px'; tip.style.top = e.clientY - r.top + 14 + 'px'; } else tip.hidden = true; el.style.cursor = id ? 'pointer' : 'grab'; });
  el.addEventListener('pointerup', (e) => { if (!down || Math.hypot(e.clientX - down[0], e.clientY - down[1]) > 6) return; const id = pick(e); if (S.mode === 'find') { if (id) answer(id); } else if (S.mode === 'study') select(id); });

  dlg.onclick = (e) => { const t = e.target, a = t.closest('[data-a]')?.dataset.a, p = S.parts.get(S.sel);
    if (t === dlg || a === 'close') return dlg.close();
    if (t.dataset.feat) return feature(t.dataset.feat);
    if (t.dataset.mode) return setMode(t.dataset.mode);
    if (t.dataset.layer) return S.layers.has(t.dataset.layer) ? removeLayer(t.dataset.layer) : addLayer(t.dataset.layer);
    if (t.dataset.eye) { const q = S.parts.get(t.dataset.eye); if (q) { q.hidden = !q.hidden; if (q.hidden && S.sel === q.id) S.sel = null; restyle(); drawList(); drawInfo(); } return; }
    if (t.dataset.opt) return answer(t.dataset.opt);
    const row = t.closest('[data-part]'); if (row) return select(row.dataset.part, { zoom: true });
    if (a === 'fit') fit(); if (a === 'spin') { controls.autoRotate = !controls.autoRotate; t.classList.toggle('on', controls.autoRotate); need(); }
    if (a === 'xray') { S.xray = !S.xray; t.classList.toggle('on', S.xray); restyle(); if (S.xray && !S.sel) msg('Tap a structure: everything else turns to glass.'); }
    if (a === 'labels') { S.labels = !S.labels; t.classList.toggle('on', S.labels); need(); }
    if (a === 'section') cutting(!S.cut); if (a === 'cutoff') cutting(false); if (a === 'flip' && S.cut) { S.cut.flip = !S.cut.flip; setCut(); }
    if (a === 'showall') { S.parts.forEach((q) => (q.hidden = q.off)); restyle(); drawList(); }
    if (a === 'zoom' && p) fit(p); if (a === 'hide' && p) { p.hidden = true; S.sel = null; restyle(); drawList(); drawInfo(); }
    if (a === 'isolate' && p) { S.parts.forEach((q) => (q.hidden = q.id !== p.id)); restyle(); drawList(); fit(p); }
    if (a === 'ask' && p && onAsk) { dlg.close(); onAsk(`Explain the ${p.name.toLowerCase()}: its position, relations, blood supply, nerve supply and clinical importance.`); }
    if (a === 'skip' && S.quiz && !S.quiz.done) { S.quiz.tries = 1; answer('__none__'); } };
  dlg.addEventListener('input', (e) => { const t = e.target;
    if (t.id === 'a3-q') drawList(); if (t.id === 'a3-pos') setCut(); if (t.id === 'a3-axis' && S.cut) { S.cut.axis = t.value; setCut(); }
    if (t.dataset.op) { const L = S.layers.get(t.dataset.op); if (L) { L.opacity = +t.value / 100; restyle(); } } });
  $('#a3-body')?.addEventListener('change', (e) => { dlg.querySelectorAll('[data-feat]').forEach((b) => b.classList.remove('on')); [...S.layers.keys()].forEach(removeLayer); body = atlas.collections.find((c) => c.key === e.target.value); S.sel = null; drawLayers(); drawList(); drawInfo(); start(); });

  // ---- drawing loop: only when something changed (saves battery), fewer pixels if the device struggles
  const v = new THREE.Vector3(), tags = $('#a3-labels'); let last = performance.now();
  function labels() {
    const ps = []; const p = S.mode === 'study' && S.parts.get(S.sel); if (p && !p.hidden) ps.push(p);
    if (S.labels && S.mode === 'study') { const d = cam.position.distanceTo(controls.target); for (const q of shown()) { if (q === p || q.off) continue; q.c ||= boxOf([q]).getCenter(new THREE.Vector3()); q.r ||= boxOf([q]).getSize(new THREE.Vector3()).length(); if (q.r / d > 0.05) ps.push(q); } ps.sort((a, b) => (a === p ? -1 : b === p ? 1 : b.r - a.r)); }
    const used = [], html = [];
    for (const q of ps.slice(0, 26)) { q.c ||= boxOf([q]).getCenter(new THREE.Vector3()); if (S.cut && plane.distanceToPoint(q.c) < 0) continue; v.copy(q.c).project(cam); if (v.z > 1 || Math.abs(v.x) > 1 || Math.abs(v.y) > 1) continue;
      const x = ((v.x + 1) / 2) * stage.clientWidth, y = ((1 - v.y) / 2) * stage.clientHeight; if (q !== p && used.some(([a, b]) => Math.abs(a - x) < 110 && Math.abs(b - y) < 20)) continue; used.push([x, y]);
      html.push(`<i class="${q === p ? 'sel' : ''}" style="left:${x}px;top:${y}px">${esc(q.name)}</i>`); }
    const s = html.join(''); if (tags._s !== s) { tags.innerHTML = s; tags._s = s; }
  }
  (function loop(now) { if (!S.alive) return; requestAnimationFrame(loop);
    const moved = controls.update(); if (!S.dirty && !moved && !controls.autoRotate) return; S.dirty = false;
    const dt = now - last; last = now; if (dt > 45 && dt < 400) S.slow++; else S.slow = Math.max(0, S.slow - 1);
    if (S.slow > 25 && pr > 1) { pr = Math.max(1, pr - 0.25); renderer.setPixelRatio(pr); size(); S.slow = 0; }       // adaptive: trade sharpness for smoothness
    const solid = composer && !S.cut && !(S.xray && S.sel) && S.mode !== 'name' && ![...S.layers.values()].some((L) => L.opacity < 1);
    if (solid) { try { if (S.span) gtao.updateGtaoMaterial({ radius: Math.max(0.004, Math.min(0.03, cam.position.distanceTo(controls.target) * 0.02)) }); composer.render(); } catch (e) { composer = null; renderer.render(scene, cam); } }
    else renderer.render(scene, cam);
    labels(); })(last);
  dlg.addEventListener('close', () => { S.alive = false; ro.disconnect(); controls.dispose(); world.traverse((o) => { o.geometry?.dispose?.(); o.material?.dispose?.(); }); pmrem.dispose(); composer?.dispose?.(); renderer.dispose(); dlg.innerHTML = ''; }, { once: true });

  let started = false;
  async function feature(slug) {                                          // one of the models put up front: its own body, that model alone, in full view
    const m = all.find((x) => x.slug === slug); if (!m) return;
    [...S.layers.keys()].forEach(removeLayer); body = atlas.collections.find((c) => c.key === m._c); const sel = $('#a3-body'); if (sel) sel.value = body.key;
    S.sel = null; if (S.mode !== 'study') setMode('study'); drawLayers(); drawList(); drawInfo();
    dlg.querySelectorAll('[data-feat]').forEach((b) => b.classList.toggle('on', b.dataset.feat === slug));
    await addLayer(slug); fit();
  }
  async function start() {
    drawLayers(); drawInfo(); drawList(); const ms = models();
    if (focus && ms.some((m) => m.slug === focus.model)) { await addLayer(focus.model); if (focus.node) await select(focus.model + '|' + focus.node, { zoom: true }); focus = null; started = true; return; }
    const f0 = !started && (atlas.featured || [])[0]; started = true;
    if (f0 && !preview) return feature(f0.slug);
    const first = ms[0]; if (first) await addLayer(first.slug);
  }
  await start();
}
