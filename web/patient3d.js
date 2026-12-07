// The 3D bedside for "Solve case": a rigged human patient (Microsoft Rocketbox, MIT) lying in a 3D hospital bed with real equipment around it.
// Drag to turn the view, wheel to zoom. The patient breathes at the case's respiratory rate, goes pale and distressed as the case worsens,
// and kit appears on the patient as it is used (oxygen mask, IV line, ECG leads, defibrillator pads). Click a part or a machine to act on it.
// Everything but the patient is built here from simple shapes, so no extra downloads. If WebGL or the model fails, the caller keeps its flat picture.
import * as THREE from 'three';
import { FBXLoader } from 'three/addons/loaders/FBXLoader.js';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';

const D = Math.PI / 180, MODELS = { female: '/static/models/doctor_f/', male: '/static/models/doctor_m/' };
const clamp = (v, a = 0, b = 1) => Math.max(a, Math.min(b, v));
const lerp = (a, b, k) => a + (b - a) * k;
// arms rest beside the body (degrees added to the model's rest pose)
const POSE = { L_UpperArm: [0, 36, -6], L_Forearm: [0, 0, -14], R_UpperArm: [0, -36, -6], R_Forearm: [0, 0, -14] };   // arms resting along the body

const mat = (color, o = {}) => new THREE.MeshStandardMaterial({ color, roughness: 0.55, metalness: 0.05, ...o });
const METAL = () => mat(0xaeb8c4, { roughness: 0.35, metalness: 0.75 }), WHITE = () => mat(0xf4f6f8, { roughness: 0.5 }), TEAL = () => mat(0x1f7a74, { roughness: 0.5 });
function rbox(w, h, d, r = 3, m = WHITE()) {   // a box with rounded edges
  const s = new THREE.Shape(), x = -w / 2, y = -d / 2; r = Math.min(r, w / 2 - 0.1, d / 2 - 0.1);
  s.moveTo(x + r, y); s.lineTo(x + w - r, y); s.quadraticCurveTo(x + w, y, x + w, y + r); s.lineTo(x + w, y + d - r); s.quadraticCurveTo(x + w, y + d, x + w - r, y + d);
  s.lineTo(x + r, y + d); s.quadraticCurveTo(x, y + d, x, y + d - r); s.lineTo(x, y + r); s.quadraticCurveTo(x, y, x + r, y);
  const g = new THREE.ExtrudeGeometry(s, { depth: Math.max(0.1, h - r), bevelEnabled: r > 0.6, bevelSize: r * 0.5, bevelThickness: r * 0.5, bevelSegments: 3, curveSegments: 6 });
  g.rotateX(-Math.PI / 2); g.translate(0, -h / 2 + r * 0.25, 0);
  const mesh = new THREE.Mesh(g, m); mesh.castShadow = mesh.receiveShadow = true; return mesh;
}
const cyl = (rt, rb, h, m, seg = 20) => { const o = new THREE.Mesh(new THREE.CylinderGeometry(rt, rb, h, seg), m); o.castShadow = o.receiveShadow = true; return o; };
const tube = (pts, r, m, seg = 40) => new THREE.Mesh(new THREE.TubeGeometry(new THREE.CatmullRomCurve3(pts.map((p) => new THREE.Vector3(...p))), seg, r, 8, false), m);

export class PatientScene {
  constructor(canvas, opts = {}) {
    this.canvas = canvas; this.opts = opts; this.st = { lvl: 0, rr: 16, hr: 80, arrest: 0 }; this.props = {}; this.t0 = performance.now(); this.alive = true;
    this.hover = ''; this.pulse = {}; this.anch = {}; this.flashT = {};
    const r = this.renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true, preserveDrawingBuffer: true });
    r.setPixelRatio(Math.min(devicePixelRatio || 1, 2)); r.shadowMap.enabled = true; r.shadowMap.type = THREE.PCFSoftShadowMap; r.outputColorSpace = THREE.SRGBColorSpace;
    this.scene = new THREE.Scene();
    this.camera = new THREE.PerspectiveCamera(32, 1, 5, 4000);
    this.camera.position.set(30, 240, 400);
    const c = this.controls = new OrbitControls(this.camera, canvas);
    c.target.set(70, 45, 20); c.enableDamping = true; c.dampingFactor = 0.08; c.enablePan = false; c.minDistance = 160; c.maxDistance = 520;
    c.minPolarAngle = 0.25; c.maxPolarAngle = Math.PI / 2 - 0.06; c.minAzimuthAngle = -1.15; c.maxAzimuthAngle = 1.15;
    this._lights(); this._room(); this._bed(); this._kit(); this._machines(); this._proxies();
    this._load(opts.gender === 'female' ? 'female' : 'male');
    this.ro = new ResizeObserver(() => this._resize()); this.ro.observe(canvas.parentElement || canvas); this._resize();
    canvas.addEventListener('pointermove', (e) => this._move(e)); canvas.addEventListener('pointerdown', (e) => { this.down = [e.clientX, e.clientY]; });
    canvas.addEventListener('pointerup', (e) => { if (this.down && Math.hypot(e.clientX - this.down[0], e.clientY - this.down[1]) < 5) this._click(e); this.down = null; });
    canvas.addEventListener('pointerleave', () => { this.hover = ''; canvas.style.cursor = ''; });
    this._loop = this._loop.bind(this); requestAnimationFrame(this._loop);
  }
  dispose() { this.alive = false; this.ro?.disconnect(); this.controls?.dispose(); this.renderer?.dispose(); }
  set(s) { Object.assign(this.st, s); this._props(); }
  flash(t) { this.flashT[t] = performance.now(); }
  anchors() { return this.anch; }

  _lights() {
    const s = this.scene;
    s.add(new THREE.HemisphereLight(0xffffff, 0xdde5ea, 1.15));
    const key = new THREE.DirectionalLight(0xfff4e8, 2.1); key.position.set(-120, 300, 220); key.castShadow = true; key.shadow.mapSize.set(2048, 2048);
    Object.assign(key.shadow.camera, { left: -260, right: 260, top: 200, bottom: -200, near: 50, far: 900 }); key.shadow.bias = -0.0004; key.shadow.radius = 4; s.add(key);
    const fill = new THREE.DirectionalLight(0xdbeafe, 0.8); fill.position.set(260, 140, 200); s.add(fill);
  }
  _room() {
    const floor = new THREE.Mesh(new THREE.PlaneGeometry(1400, 800), new THREE.ShadowMaterial({ opacity: 0.16 })); floor.rotation.x = -Math.PI / 2; floor.receiveShadow = true; this.scene.add(floor);
    const rug = new THREE.Mesh(new THREE.CircleGeometry(300, 64), new THREE.MeshBasicMaterial({ color: 0xeef3f4 })); rug.rotation.x = -Math.PI / 2; rug.position.y = 0.2; this.scene.add(rug);
  }
  _bed() {
    const g = this.bed = new THREE.Group(), steel = METAL();
    const base = rbox(214, 10, 96, 4, mat(0xd7dee5)); base.position.y = 46; g.add(base);
    for (const [x, z] of [[-96, -40], [96, -40], [-96, 40], [96, 40]]) { const l = cyl(2.6, 2.6, 44, steel); l.position.set(x, 22, z); g.add(l); const w = cyl(5, 5, 4, mat(0x4a5160)); w.rotation.x = Math.PI / 2; w.position.set(x, 4, z); g.add(w); }
    const mat0 = rbox(206, 16, 90, 8, mat(0xe6f2f1, { roughness: 0.8 })); mat0.position.y = 59; g.add(mat0); this.mattressTop = 67;
    const hb = rbox(5, 62, 96, 3, mat(0xc9d6dc)); hb.position.set(-109, 74, 0); g.add(hb); const fb = rbox(5, 40, 96, 3, mat(0xc9d6dc)); fb.position.set(109, 64, 0); g.add(fb);
    for (const z of [-47, 47]) { const rail = rbox(120, 3.2, 3.2, 1.4, steel); rail.position.set(-20, 96, z); g.add(rail); for (const x of [-72, -20, 32]) { const p = cyl(1.2, 1.2, 28, steel); p.position.set(x, 82, z); g.add(p); } }
    const pillow = rbox(46, 12, 62, 6, WHITE()); pillow.position.set(-84, 74, 0); g.add(pillow); this.pillow = pillow;
    this.scene.add(g);
  }
  _kit() {   // the things around the bed
    const steel = METAL(), g = this.kit = new THREE.Group();
    // IV stand
    const stand = this.stand = new THREE.Group(); stand.position.set(-30, 0, -66);
    const pole = cyl(1.3, 1.3, 190, steel); pole.position.y = 95; stand.add(pole);
    for (let i = 0; i < 5; i++) { const leg = cyl(1.1, 1.1, 30, steel); leg.rotation.z = Math.PI / 2; leg.position.set(Math.cos(i * 1.2566) * 14, 3, Math.sin(i * 1.2566) * 14); leg.rotation.y = -i * 1.2566; stand.add(leg); }
    const hook = rbox(26, 2, 2, 1, steel); hook.position.y = 188; stand.add(hook);
    this.bag = new THREE.Group(); const bagm = new THREE.Mesh(new THREE.CapsuleGeometry(7, 16, 6, 14), new THREE.MeshStandardMaterial({ color: 0xbfe9ee, transparent: true, opacity: 0.8, roughness: 0.2 })); bagm.position.y = 168; bagm.castShadow = true;
    this.bag.add(bagm); const lvl = this.bagLevel = new THREE.Mesh(new THREE.CapsuleGeometry(6, 8, 4, 12), new THREE.MeshStandardMaterial({ color: 0x4cc9c0, transparent: true, opacity: 0.55 })); lvl.position.y = 163; this.bag.add(lvl);
    const drip = cyl(2.2, 2.2, 10, new THREE.MeshStandardMaterial({ color: 0xffffff, transparent: true, opacity: 0.6 })); drip.position.y = 148; this.bag.add(drip);
    this.bag.position.x = 0; stand.add(this.bag); g.add(stand);
    // line from the bag to the arm (built when the arm position is known)
    this.ivLine = new THREE.Group(); g.add(this.ivLine);
    // oxygen cylinder
    const o2 = this.o2 = new THREE.Group(); o2.position.set(-135, 0, 52);
    const tank = cyl(8, 8, 90, mat(0x2f6fb5, { roughness: 0.4, metalness: 0.3 })); tank.position.y = 47; o2.add(tank); const cap = new THREE.Mesh(new THREE.SphereGeometry(8, 20, 12, 0, Math.PI * 2, 0, Math.PI / 2), mat(0x2f6fb5)); cap.position.y = 92; o2.add(cap);
    const reg = cyl(3, 3, 10, steel); reg.position.y = 102; o2.add(reg); const gauge = cyl(5, 5, 2, mat(0xffffff)); gauge.rotation.x = Math.PI / 2; gauge.position.set(0, 106, 4); o2.add(gauge); g.add(o2);
    // side table with the tools
    const tbl = this.table = new THREE.Group(); tbl.position.set(70, 0, 88);
    const top = rbox(70, 3, 40, 2, mat(0xf2f5f7)); top.position.y = 78; tbl.add(top); for (const [x, z] of [[-30, -16], [30, -16], [-30, 16], [30, 16]]) { const l = cyl(1.2, 1.2, 76, steel); l.position.set(x, 38, z); tbl.add(l); }
    const shelf = rbox(66, 2, 36, 1.5, mat(0xe3e9ed)); shelf.position.y = 22; tbl.add(shelf);
    const steth = new THREE.Group(); const ring = new THREE.Mesh(new THREE.TorusGeometry(4, 1, 8, 20), steel); ring.rotation.x = Math.PI / 2; steth.add(ring); steth.add(tube([[0, 0, 0], [8, 1, 6], [18, 1, 2], [26, 1, 8], [30, 1, 0]], 0.7, mat(0x26262b))); steth.position.set(-18, 80, -4); tbl.add(steth);
    const syr = cyl(1.4, 1.4, 14, new THREE.MeshStandardMaterial({ color: 0xffffff, transparent: true, opacity: 0.7 })); syr.rotation.z = Math.PI / 2; syr.position.set(2, 80, 8); tbl.add(syr); const nd = cyl(0.3, 0.3, 6, steel); nd.rotation.z = Math.PI / 2; nd.position.set(11, 80, 8); tbl.add(nd);
    for (let i = 0; i < 3; i++) { const v = cyl(2, 2, 7, new THREE.MeshStandardMaterial({ color: [0xe7b84a, 0x7cc4e8, 0xe5877a][i], transparent: true, opacity: 0.85 })); v.position.set(14 + i * 6, 82, -8); tbl.add(v); const lid = cyl(2.1, 2.1, 1.6, mat(0xb4bcc6)); lid.position.set(14 + i * 6, 86, -8); tbl.add(lid); }
    const ox = rbox(9, 5, 5, 2, mat(0x26262b)); ox.position.set(-2, 81, -10); tbl.add(ox); g.add(tbl);
    this.scene.add(g);
  }
  _machines() {
    const steel = METAL();
    // crash cart + defibrillator
    const cart = this.cart = new THREE.Group(); cart.position.set(150, 0, 40);
    const body = rbox(54, 66, 44, 4, mat(0xd24d43)); body.position.y = 40; cart.add(body); const top = rbox(60, 3, 50, 2, mat(0xeef1f4)); top.position.y = 75; cart.add(top);
    for (const [x, z] of [[-22, -18], [22, -18], [-22, 18], [22, 18]]) { const w = cyl(4, 4, 3, mat(0x26262b)); w.rotation.x = Math.PI / 2; w.position.set(x, 4, z); cart.add(w); }
    const df = rbox(34, 20, 26, 3, mat(0x2b3440)); df.position.set(0, 88, 0); cart.add(df); const scr = rbox(20, 1.4, 14, 1, mat(0x0b1215, { emissive: 0x0a3a2e })); scr.position.set(-3, 98.4, 0); cart.add(scr);
    this.defLed = new THREE.Mesh(new THREE.SphereGeometry(1.6, 10, 8), new THREE.MeshBasicMaterial({ color: 0xc9d0dc })); this.defLed.position.set(10, 98.6, 8); cart.add(this.defLed);
    this.scene.add(cart);
    // lab analyser on a bench
    const lab = this.lab = new THREE.Group(); lab.position.set(250, 0, -30);
    const bench = rbox(90, 4, 50, 2, mat(0xeef1f4)); bench.position.y = 76; lab.add(bench); for (const [x, z] of [[-40, -20], [40, -20], [-40, 20], [40, 20]]) { const l = cyl(1.5, 1.5, 74, steel); l.position.set(x, 37, z); lab.add(l); }
    const an = rbox(62, 34, 38, 5, mat(0xf4f6f8)); an.position.y = 96; lab.add(an); const front = rbox(38, 1.6, 20, 1, mat(0x14333a, { emissive: 0x0c3a40 })); front.rotation.x = Math.PI / 2; front.position.set(-6, 98, 19.6); lab.add(front);
    this.labLeds = [0, 1].map((i) => { const l = new THREE.Mesh(new THREE.SphereGeometry(1.6, 10, 8), new THREE.MeshBasicMaterial({ color: 0xc9d0dc })); l.position.set(20, 104 - i * 7, 19.8); lab.add(l); return l; });
    this.rack = new THREE.Group(); for (let i = 0; i < 5; i++) { const t = cyl(1.4, 1.4, 9, new THREE.MeshStandardMaterial({ color: [0xe5877a, 0xe7b84a, 0x7cc4e8, 0xa98ad6, 0xe5877a][i], transparent: true, opacity: 0.9 })); t.position.set(-18 + i * 4.4, 118, 0); this.rack.add(t); } lab.add(this.rack);
    this.scene.add(lab);
    // scanner (CT gantry)
    const sc = this.scan = new THREE.Group(); sc.position.set(240, 0, 130);
    const ring = new THREE.Mesh(new THREE.TorusGeometry(34, 12, 18, 48), mat(0xf1f4f6)); ring.position.y = 62; ring.castShadow = true; sc.add(ring); const hole = new THREE.Mesh(new THREE.TorusGeometry(24, 1.5, 8, 48), mat(0x8fa3ad)); hole.position.y = 62; hole.position.z = 8; sc.add(hole);
    for (const x of [-34, 34]) { const f = rbox(14, 30, 30, 3, mat(0xe3e8ec)); f.position.set(x, 15, 0); sc.add(f); }
    const couch = rbox(26, 6, 110, 3, mat(0xdfe6ea)); couch.position.set(0, 48, 70); sc.add(couch);
    this.scanLed = new THREE.Mesh(new THREE.SphereGeometry(1.8, 10, 8), new THREE.MeshBasicMaterial({ color: 0xc9d0dc })); this.scanLed.position.set(30, 96, 14); sc.add(this.scanLed);
    this.scene.add(sc);
  }
  _proxies() {   // invisible shapes the pointer can hit, and the points the interface anchors to
    this.hit = []; const add = (t, geo, pos) => { const m = new THREE.Mesh(geo, new THREE.MeshBasicMaterial({ visible: false })); m.position.set(...pos); m.userData.t = t; this.scene.add(m); this.hit.push(m); return m; };
    this.pts = {};
    const mk = (t, pos) => { this.pts[t] = new THREE.Vector3(...pos); };
    mk('lab', [250, 100, -30]); add('lab', new THREE.BoxGeometry(80, 70, 60), [250, 95, -30]);
    mk('scan', [240, 62, 130]); add('scan', new THREE.BoxGeometry(90, 90, 70), [240, 62, 130]);
    mk('cart', [150, 90, 40]); add('cart', new THREE.BoxGeometry(62, 100, 52), [150, 60, 40]);
    mk('kit', [70, 82, 88]); add('kit', new THREE.BoxGeometry(76, 20, 46), [70, 82, 88]);
    mk('o2', [-135, 70, 52]); add('o2', new THREE.CylinderGeometry(12, 12, 100, 12), [-135, 52, 52]);
  }
  _load(gender) {
    const base = MODELS[gender], tex = new THREE.TextureLoader(), map = (f, srgb) => { const t = tex.load(base + f); if (srgb) t.colorSpace = THREE.SRGBColorSpace; return t; };
    const manager = new THREE.LoadingManager();
    manager.setURLModifier((url) => (/\.(tga|png|jpg|jpeg)$/i.test(url) && !url.includes('/static/models/') ? 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII=' : url));
    const m = this.m = { bones: {}, rest: {}, morph: {}, mesh: null, mats: [] };
    new FBXLoader(manager).load(base + 'model.fbx', (obj) => {
      obj.traverse((o) => {
        if (o.isBone) { const k = o.name.replace(/^Bip01_?/, '') || 'Root'; m.bones[k] = o; m.rest[k] = o.quaternion.clone(); }
        if (!o.isMesh) return;
        o.frustumCulled = false; o.castShadow = true;
        const mats = (Array.isArray(o.material) ? o.material : [o.material]).map((old) => {
          const n = old.name.toLowerCase();
          if (n.includes('stetoskop')) { return new THREE.MeshBasicMaterial({ visible: false }); }
          let nm;
          if (n.includes('opacity')) nm = new THREE.MeshStandardMaterial({ map: map('opacity_color.png', true), transparent: true, alphaTest: 0.3, side: THREE.DoubleSide, roughness: 0.7 });
          else if (n.includes('head')) { nm = new THREE.MeshStandardMaterial({ map: map('head_color.jpg', true), normalMap: map('head_normal.jpg'), roughness: 0.62 }); m.mats.push(nm); }
          else { nm = new THREE.MeshStandardMaterial({ map: map('body_color.jpg', true), normalMap: map('body_normal.jpg'), roughness: 0.8 }); m.mats.push(nm); }
          return nm;
        });
        o.material = Array.isArray(o.material) ? mats : mats[0];
        if (o.morphTargetDictionary) { m.mesh = o; for (const [k, i] of Object.entries(o.morphTargetDictionary)) m.morph[k.replace(/^blendShape\d*\./, '')] = i; }
      });
      // lie the patient on their back, head to the left, on the mattress
      const holder = this.holder = new THREE.Group(); obj.rotation.set(-Math.PI / 2, 0, 0); holder.rotation.y = Math.PI / 2; holder.add(obj); this.scene.add(holder);
      this.root = obj; this._pose(1); holder.updateWorldMatrix(true, true);
      const pel0 = this._wp('Pelvis'), head0 = this._wp('Head');      // place by the skeleton: pelvis on the mattress, head on the pillow
      if (pel0 && head0) holder.position.add(new THREE.Vector3(-66 - head0.x, this.mattressTop + 10 - pel0.y, -pel0.z));
      holder.updateWorldMatrix(true, true);
      this._blanket(); this._points(); this._props(); this.ready = true; this.opts.onReady?.();
    }, undefined, (e) => { console.warn('patient model failed', e); this.opts.onFail?.(e); });
  }
  _pose(k) {
    const q = new THREE.Quaternion(), e = new THREE.Euler(), B = this.m.bones;
    for (const [name, [x, y, z]] of Object.entries(POSE)) { const b = B[name]; if (b) b.quaternion.copy(this.m.rest[name]).multiply(q.setFromEuler(e.set(x * D * k, y * D * k, z * D * k))); }
  }
  _wp(name, off = [0, 0, 0]) { const b = this.m.bones[name]; if (!b) return null; b.updateWorldMatrix(true, false); return new THREE.Vector3().setFromMatrixPosition(b.matrixWorld).add(new THREE.Vector3(...off)); }
  _blanket() {
    const pelvis = this._wp('Pelvis') || new THREE.Vector3(-20, 80, 0), x0 = pelvis.x + 12, x1 = 104, len = x1 - x0;
    const b = rbox(len, 26, 82, 9, mat(0x9fd3cf, { roughness: 0.9 })); b.position.set(x0 + len / 2, this.mattressTop + 12, 0); this.scene.add(b); this.blanket = b;
    const fold = rbox(8, 27.5, 84, 4, mat(0xc7e6e3, { roughness: 0.9 })); fold.position.set(x0 + 4, this.mattressTop + 12.2, 0); this.scene.add(fold);
    this.chestY = pelvis.y;
  }
  _points() {   // where the interface anchors for each body part
    const head = this._wp('Head', [0, 0, 0]), chest = this._wp('Spine2') || this._wp('Spine1'), pel = this._wp('Pelvis'), rh = this._wp('R_Forearm') || this._wp('R_UpperArm');
    this.pts.head = head ? head.clone().add(new THREE.Vector3(0, 8, 0)) : new THREE.Vector3(-70, 90, 0);
    this.pts.chest = chest ? chest.clone().add(new THREE.Vector3(0, 12, 0)) : new THREE.Vector3(-40, 90, 0);
    this.pts.abd = pel ? pel.clone().add(new THREE.Vector3(-14, 14, 0)) : new THREE.Vector3(0, 90, 0);
    this.pts.arm = rh ? rh.clone().add(new THREE.Vector3(0, 6, 0)) : new THREE.Vector3(-20, 90, 30);
    this.pts.all = this.pts.chest.clone();
    const add = (t, geo, p) => { const m = new THREE.Mesh(geo, new THREE.MeshBasicMaterial({ visible: false })); m.position.copy(p); m.userData.t = t; this.scene.add(m); this.hit.push(m); };
    add('head', new THREE.SphereGeometry(15, 12, 10), this.pts.head.clone().add(new THREE.Vector3(0, 0, 0)));
    add('chest', new THREE.BoxGeometry(30, 22, 44), this.pts.chest); add('abd', new THREE.BoxGeometry(26, 22, 40), this.pts.abd); add('arm', new THREE.BoxGeometry(34, 16, 14), this.pts.arm.clone().add(new THREE.Vector3(0, 0, 0)));
    // IV: line from the bag to the arm, and the cannula
    const bagP = new THREE.Vector3(-30, 150, -66), armP = this.pts.arm.clone(), line = tube([[-30, 148, -66], [-30, 120, -70], [-40, 100, -60], [armP.x - 6, armP.y + 14, armP.z - 10], [armP.x, armP.y + 2, armP.z]], 0.5, new THREE.MeshStandardMaterial({ color: 0xbfeff0, transparent: true, opacity: 0.85 }));
    this.ivLine.add(line); const can = cyl(0.9, 0.9, 6, mat(0x4cc9c0)); can.position.copy(armP).add(new THREE.Vector3(0, 1, 0)); can.rotation.z = 1.2; this.ivLine.add(can);
    // mask on the face, leads and pads on the chest
    const hp = this.pts.head;
    this.maskG = new THREE.Group(); const shell = new THREE.Mesh(new THREE.SphereGeometry(8.5, 20, 12, 0, Math.PI * 2, 0, Math.PI * 0.62), new THREE.MeshStandardMaterial({ color: 0xbfeaf0, transparent: true, opacity: 0.6, roughness: 0.15, side: THREE.DoubleSide }));
    shell.rotation.x = -Math.PI / 2; shell.position.copy(hp).add(new THREE.Vector3(0, 6.5, 0)); shell.rotation.set(0, 0, 0); this.maskG.add(shell);
    const strap = new THREE.Mesh(new THREE.TorusGeometry(10, 0.4, 6, 24), mat(0x4a5160)); strap.rotation.x = Math.PI / 2; strap.position.copy(hp).add(new THREE.Vector3(0, 0, 0)); this.maskG.add(strap);
    this.maskG.add(tube([[hp.x, hp.y + 8, hp.z + 4], [hp.x - 14, hp.y + 4, hp.z + 18], [-120, 70, 52], [-135, 60, 52]], 0.8, new THREE.MeshStandardMaterial({ color: 0x7cc4e8, transparent: true, opacity: 0.8 })));
    this.scene.add(this.maskG);
    const cp = this.pts.chest; this.leads = new THREE.Group();
    for (const [dx, dz, c] of [[-4, -10, 0xe5877a], [-4, 10, 0xffffff], [8, 0, 0xe7b84a]]) { const el = cyl(1.6, 1.6, 0.8, mat(c)); el.position.set(cp.x + dx, cp.y + 1, cp.z + dz); this.leads.add(el); this.leads.add(tube([[cp.x + dx, cp.y + 1.4, cp.z + dz], [cp.x + dx + 6, cp.y + 12, cp.z + dz * 2.2], [cp.x + dx + 30, 78, dz * 3.4 + 40], [70, 80, 88]], 0.35, mat(c === 0xffffff ? 0xd0d6dd : c))); }
    this.scene.add(this.leads);
    this.pads = new THREE.Group(); for (const [dx, dz] of [[-6, -12], [8, 14]]) { const pad = rbox(9, 1.2, 12, 2, mat(0xf0f0f0)); pad.position.set(cp.x + dx, cp.y + 1.4, cp.z + dz); this.pads.add(pad); this.pads.add(tube([[cp.x + dx, cp.y + 2, cp.z + dz], [cp.x + dx + 20, 80, dz * 2.5 + 20], [150, 80, 40]], 0.6, mat(0xd24d43))); }
    this.scene.add(this.pads);
  }
  _props() {
    const p = this.props = { mask: this.st.mask, iv: this.st.iv, leads: this.st.leads || this.st.ecg, pads: this.st.pads };
    if (this.maskG) this.maskG.visible = !!p.mask; if (this.ivLine) this.ivLine.visible = !!p.iv; if (this.bag) this.bag.visible = !!p.iv; if (this.leads) this.leads.visible = !!p.leads; if (this.pads) this.pads.visible = !!p.pads;
    const on = (m, c) => m.material.color.setHex(c);
    this.labLeds?.forEach((l, i) => on(l, this.st.labBusy ? 0x4cc9c0 : 0xc9d0dc)); if (this.scanLed) on(this.scanLed, this.st.scanBusy ? 0x4cc9c0 : 0xc9d0dc);
  }
  _resize() {
    const host = this.canvas.parentElement || this.canvas, w = Math.max(200, host.clientWidth), h = Math.max(160, host.clientHeight);
    this.renderer.setSize(w, h, false); this.camera.aspect = w / h; this.camera.updateProjectionMatrix();
    const fit = clamp(2.3 / Math.min(2.3, this.camera.aspect), 1, 1.9); if (!this.fitted || Math.abs((this.fitA || 0) - this.camera.aspect) > 0.4) { this.camera.position.set(70 - 40 * fit, 45 + 190 * fit, 20 + 330 * fit); this.fitted = true; this.fitA = this.camera.aspect; }
  }
  _ray(e) { const r = this.canvas.getBoundingClientRect(), v = new THREE.Vector2(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1); const rc = new THREE.Raycaster(); rc.setFromCamera(v, this.camera); const h = rc.intersectObjects(this.hit, false)[0]; return h ? h.object.userData.t : ''; }
  _move(e) { if (e.buttons) return; const t = this._ray(e); this.hover = t; this.canvas.style.cursor = t ? 'pointer' : 'grab'; }
  _click(e) { const t = this._ray(e); if (t) this.opts.onPick?.(t); }
  _face(now) {
    const m = this.m, inf = m.mesh?.morphTargetInfluences; if (!inf) return; inf.fill(0);
    const find = (re) => { for (const k in m.morph) if (re.test(k)) return m.morph[k]; return null; };
    this._mi ||= { inner: find(/BrowInnerUp/), dnL: find(/BrowDownLeft/), dnR: find(/BrowDownRight/), blinkL: find(/EyeBlinkLeft/), blinkR: find(/EyeBlinkRight/), sqL: find(/EyeSquintLeft/), sqR: find(/EyeSquintRight/), frL: find(/MouthFrownLeft/), frR: find(/MouthFrownRight/), jaw: find(/JawOpen/), smL: find(/MouthSmileLeft/), smR: find(/MouthSmileRight/) };
    const I = this._mi, put = (i, v) => { if (i != null) inf[i] = clamp(v); }, l = this.st.lvl, arrest = this.st.arrest;
    const w = [0, 0.25, 0.6, 0.85][l] || 0;
    put(I.inner, w); put(I.frL, w * 0.8); put(I.frR, w * 0.8); put(I.sqL, w * 0.35); put(I.sqR, w * 0.35); put(I.jaw, l >= 2 ? 0.12 + 0.06 * Math.sin(now / 420) : 0.02);
    const slow = l === 3 ? 0.55 : 0, blink = (now % 4200) < 140 ? 1 : 0;
    put(I.blinkL, Math.max(slow, blink, arrest ? 0.9 : 0)); put(I.blinkR, Math.max(slow, blink, arrest ? 0.9 : 0));
    if (l === 0) { put(I.smL, 0.08); put(I.smR, 0.08); }
  }
  _loop(now) {
    if (!this.alive) return; if (!this.canvas.isConnected) return this.dispose(); requestAnimationFrame(this._loop);
    const t = (now - this.t0) / 1000, s = this.st;
    if (this.m?.bones.Spine2) {      // breathing and a slight settle
      const per = 60 / clamp(s.rr || 16, 6, 60), b = s.arrest ? 0 : 0.5 - 0.5 * Math.cos((t / per) * Math.PI * 2), q = new THREE.Quaternion(), e = new THREE.Euler();
      this._pose(1); const sp = this.m.bones.Spine2, k = 0.028 + 0.012 * (s.rr > 24 ? 1 : 0);
      sp.quaternion.copy(this.m.rest.Spine2).multiply(q.setFromEuler(e.set(0, 0, -b * 0.03)));
      sp.scale.set(1 + b * k, 1 + b * k, 1 + b * k * 1.6);
      this.m.bones.Spine1 && this.m.bones.Spine1.quaternion.copy(this.m.rest.Spine1).multiply(q.setFromEuler(e.set(0, 0, -b * 0.015)));
      this._face(now);
      const pal = [1, 0.96, 0.86, 0.74][s.lvl] || 1, tint = new THREE.Color(pal, pal * 1.0 + (s.lvl >= 2 ? 0.02 : 0), pal * 1.02);
      this.m.mats.forEach((mm) => mm.color.lerp(tint, 0.03));
    }
    if (this.bagLevel) this.bagLevel.scale.y = 1 - 0.003 * Math.min(60, t) * (this.props.iv ? 1 : 0);
    if (this.st.labBusy) this.rack.rotation.y += 0.04; this.labLeds?.forEach((l, i) => { if (this.st.labBusy && (Math.floor(t * 3) % 2 === i)) l.material.color.setHex(0xc9f4ef); });
    if (this.st.scanBusy) this.scan.children[0].rotation.z += 0.05;
    this.controls.update(); this.renderer.render(this.scene, this.camera);
    // anchors in screen space, so the interface can fly things to the part of the patient (or machine) they are used on
    const r = this.canvas.getBoundingClientRect(), v = new THREE.Vector3();
    for (const k in this.pts) { v.copy(this.pts[k]).project(this.camera); this.anch[k] = { x: (v.x * 0.5 + 0.5) * r.width, y: (-v.y * 0.5 + 0.5) * r.height }; }
    this.opts.onFrame?.(this.anch, this.hover, this.flashT);
  }
}
