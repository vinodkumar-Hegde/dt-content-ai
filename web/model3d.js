// A real 3D anatomical model on the whiteboard (meshes from BodyParts3D, CC BY 4.0).
// The tutor explains one structure at a time: that structure lights up, the rest fade to
// glass so internal parts (valves, bronchi) can be seen, and a label is pinned to it.
// A structure flagged as diseased is shown in pulsing red. Drag to rotate, wheel to zoom.
import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';

export class ModelView {
  constructor(container) {
    this.el = container;
    this.canvas = document.createElement('canvas');
    this.labels = document.createElement('div'); this.labels.className = 'm3labels';
    this.lines = document.createElementNS('http://www.w3.org/2000/svg', 'svg'); this.lines.setAttribute('class', 'm3lines');
    this.title = document.createElement('div'); this.title.className = 'm3title';
    container.append(this.canvas, this.lines, this.labels, this.title);
    this.renderer = new THREE.WebGLRenderer({ canvas: this.canvas, antialias: true, alpha: true, preserveDrawingBuffer: true });
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    this.renderer.outputColorSpace = THREE.SRGBColorSpace;
    this.scene = new THREE.Scene();
    this.camera = new THREE.PerspectiveCamera(32, 1, 1, 20000);
    this.scene.add(new THREE.HemisphereLight(0xffffff, 0xaab4c4, 2.1));
    const key = new THREE.DirectionalLight(0xffffff, 2.2); key.position.set(300, 500, 800); this.scene.add(key);
    const back = new THREE.DirectionalLight(0xdbe8ff, 1.0); back.position.set(-400, 200, -600); this.scene.add(back);
    this.controls = new OrbitControls(this.camera, this.canvas);
    this.controls.enableDamping = true; this.controls.enablePan = false; this.controls.autoRotate = true; this.controls.autoRotateSpeed = 1.1;
    this.parts = new Map(); this.shown = []; this.cache = {}; this.current = null; this.name = '';
    new ResizeObserver(() => this._resize()).observe(container);
    const loop = (t) => { this._frame(t); requestAnimationFrame(loop); };
    requestAnimationFrame(loop);
  }

  async load(name, title) {
    this.reset();
    this.name = name; this.title.textContent = title || '';
    if (this.group) this.scene.remove(this.group);
    if (!this.cache[name]) this.cache[name] = await new GLTFLoader().loadAsync(`/static/models/anatomy/${name}.glb`).then((g) => g.scene);
    const root = this.cache[name];
    this.group = new THREE.Group();
    this.group.add(root);
    root.rotation.set(-Math.PI / 2, 0, 0);                 // the source data is Z-up
    this.parts.clear();
    root.traverse((o) => {
      if (!o.isMesh) return;
      o.geometry.computeVertexNormals();
      const base = o.material.color.clone();
      o.material = new THREE.MeshStandardMaterial({ color: base, roughness: 0.5, metalness: 0.05, transparent: true, opacity: 0.92, side: THREE.DoubleSide });
      o.userData.base = base;
      this.parts.set((o.parent?.name || o.name).replace(/_/g, ' ').toLowerCase(), o);
    });
    this.scene.add(this.group);
    this.group.rotation.y = 0;                              // the atlas already faces the viewer
    this.group.position.set(0, 0, 0);
    this.group.updateMatrixWorld(true);
    const box = new THREE.Box3().setFromObject(this.group), size = box.getSize(new THREE.Vector3()), c = box.getCenter(new THREE.Vector3());
    this.group.position.sub(c);
    this.radius = size.length() / 2;
    this.size = size;
    this._fit();
    this.controls.target.set(0, 0, 0); this.controls.minDistance = this.radius * 0.5; this.controls.maxDistance = this.radius * 6;
    this.controls.update();
    this._resize();
    this._restyle();
    return [...this.parts.keys()];
  }

  find(name) {
    const n = String(name).toLowerCase().replace(/[^a-z' ]/g, ' ').replace(/\s+/g, ' ').trim();
    if (this.parts.has(n)) return n;
    let best = null, score = 0;
    for (const k of this.parts.keys()) {
      const words = k.split(' ').filter((w) => w.length > 2 && n.includes(w)).length;
      const s = k.includes(n) || n.includes(k) ? 10 + k.length : words;
      if (s > score) { score = s; best = k; }
    }
    return score >= 2 ? best : null;
  }

  // Explain one structure. Resolves when it has been brought forward.
  focus(name, label, { instant = false } = {}) {
    const key = this.find(name);
    const sick = /^\s*!/.test(label || '');
    const text = String(label || name).replace(/^\s*!\s*/, '') || name;
    if (!key) return Promise.resolve(false);
    let entry = this.shown.find((s) => s.key === key);
    if (!entry) {
      const tag = document.createElement('div');
      tag.className = 'm3label' + (sick ? ' sick' : '');
      tag.textContent = text;
      this.labels.append(tag);
      entry = { key, tag, sick, text };
      this.shown.push(entry);
    }
    this.current = instant ? null : key;
    this._restyle();
    if (!instant) this._turnTo(this.parts.get(key));
    return new Promise((r) => setTimeout(() => r(true), instant ? 0 : 1300));
  }

  done() { this.current = null; this._restyle(); }
  reset() { this.shown = []; this.current = null; this.labels.innerHTML = ''; }

  // Swing the camera round so the structure being explained faces the viewer.
  _turnTo(mesh) {
    const c = new THREE.Box3().setFromObject(mesh).getCenter(new THREE.Vector3());
    const dir = c.clone().setY(c.y * 0.3);
    if (dir.length() < this.radius * 0.08) return;
    dir.normalize();
    if (dir.z > -0.45) dir.multiplyScalar(0.55).add(new THREE.Vector3(0, 0, 1));     // stay near the front view unless the part is at the back
    const dist = this.camera.position.length();
    this.turn = { from: this.camera.position.clone(), to: dir.normalize().multiplyScalar(dist).setY(this.radius * 0.2), t: 0 };
  }

  _restyle() {
    const explained = new Map(this.shown.map((s) => [s.key, s]));
    const any = this.shown.length > 0;
    for (const [key, mesh] of this.parts) {
      const m = mesh.material, s = explained.get(key), cur = key === this.current;
      m.color.copy(s?.sick ? new THREE.Color(0xdc2626) : mesh.userData.base);
      m.opacity = !any ? 0.92 : cur ? 1 : s ? 0.9 : 0.16;      // unexplained parts turn to glass
      m.depthWrite = m.opacity > 0.5;
      m.emissive.set(cur ? (s.sick ? 0x7f1d1d : 0x333333) : 0x000000);
      mesh.renderOrder = m.opacity > 0.5 ? 0 : 1;
      mesh.userData.sick = !!s?.sick; mesh.userData.cur = cur;
    }
  }

  // Fill the board with the model, whatever its proportions (a limb is tall and thin, a brain is not).
  _fit() {
    if (!this.size) return;
    const v = Math.tan((this.camera.fov / 2) * Math.PI / 180), asp = this.camera.aspect || 1.5;
    const wide = Math.max(this.size.x, this.size.z);
    const dist = Math.max(this.size.y / 2 / v, wide / 2 / (v * asp) / 0.62) * 1.03 + wide / 2;     // 0.62: keep room at the sides for labels
    this.camera.position.set(0, this.size.y * 0.04, dist);
  }

  _resize() {
    const r = this.el.getBoundingClientRect();
    if (r.width < 2 || r.height < 2) return;
    this.renderer.setSize(r.width, r.height, false);
    this.camera.aspect = r.width / r.height; this.camera.updateProjectionMatrix();
    if (!this.current && !this.shown.length) this._fit();
  }

  _frame(t) {
    if (this.el.hidden || !this.group) return;
    if (this.turn) {
      this.turn.t = Math.min(1, this.turn.t + 0.02);
      const k = this.turn.t * this.turn.t * (3 - 2 * this.turn.t);
      this.camera.position.copy(this.turn.from).lerp(this.turn.to, k).setLength(this.turn.from.length());
      if (this.turn.t >= 1) this.turn = null;
    }
    this.controls.autoRotate = !this.current && !this.turn;
    this.controls.update();
    for (const mesh of this.parts.values()) if (mesh.userData.sick) mesh.material.emissiveIntensity = 0.6 + 0.6 * Math.sin(t / 260);      // disease pulses
    this.renderer.render(this.scene, this.camera);
    const w = this.el.clientWidth, h = this.el.clientHeight, v = new THREE.Vector3();
    // Labels sit out to the side of the model, joined to their structure by a line, and are kept from overlapping.
    for (const s of this.shown) {
      const mesh = this.parts.get(s.key);
      new THREE.Box3().setFromObject(mesh).getCenter(v).project(this.camera);
      s.ax = (v.x * 0.5 + 0.5) * w; s.ay = (-v.y * 0.5 + 0.5) * h;
      s.side = s.side || (s.ax >= w / 2 ? 1 : -1);          // chosen once, so labels do not jump as the model turns
    }
    for (const side of [-1, 1]) {
      const col = this.shown.filter((s) => s.side === side).sort((a, b) => a.ay - b.ay);
      let last = -1e9;
      for (const s of col) {
        s.x = w / 2 + side * Math.min(w * 0.36, 300);
        s.y = Math.max(last + 30, Math.min(h - 30, Math.max(54, s.ay)));
        last = s.y;
        s.tag.style.transform = `translate(${s.x}px, ${s.y}px) translate(-50%, -50%)`;
        s.tag.classList.toggle('on', s.key === this.current);
      }
    }
    this.lines.innerHTML = this.shown.map((s) => `<line x1="${s.ax.toFixed(1)}" y1="${s.ay.toFixed(1)}" x2="${(s.x - s.side * 40).toFixed(1)}" y2="${s.y.toFixed(1)}" stroke="${s.sick ? '#dc2626' : '#64748b'}" stroke-width="${s.key === this.current ? 2 : 1.2}"/><circle cx="${s.ax.toFixed(1)}" cy="${s.ay.toFixed(1)}" r="3.5" fill="${s.sick ? '#dc2626' : '#0d9488'}"/>`).join('');
  }

  // A picture of the model with its labels, for the transcript.
  snapshot() {
    this.renderer.render(this.scene, this.camera);
    const c = document.createElement('canvas'), k = this.canvas.width / Math.max(1, this.el.clientWidth);
    c.width = this.canvas.width; c.height = this.canvas.height;
    const x = c.getContext('2d');
    x.fillStyle = '#fff'; x.fillRect(0, 0, c.width, c.height); x.drawImage(this.canvas, 0, 0);
    x.font = `600 ${13 * k}px system-ui, sans-serif`; x.textAlign = 'center'; x.textBaseline = 'middle';
    x.lineWidth = 1.2 * k;
    for (const s of this.shown) { x.strokeStyle = s.sick ? '#dc2626' : '#64748b'; x.beginPath(); x.moveTo(s.ax * k, s.ay * k); x.lineTo((s.x - s.side * 40) * k, s.y * k); x.stroke(); }
    for (const s of this.shown) {
      const wd = x.measureText(s.text).width + 14 * k;
      x.fillStyle = s.sick ? '#fee2e2' : 'rgba(255,255,255,.92)'; x.strokeStyle = s.sick ? '#dc2626' : '#94a3b8'; x.lineWidth = k;
      x.beginPath(); x.roundRect(s.x * k - wd / 2, s.y * k - 11 * k, wd, 22 * k, 11 * k); x.fill(); x.stroke();
      x.fillStyle = s.sick ? '#b91c1c' : '#15233f'; x.fillText(s.text, s.x * k, s.y * k);
    }
    x.font = `700 ${18 * k}px system-ui, sans-serif`; x.fillStyle = '#15233f'; x.textAlign = 'left'; x.fillText(this.title.textContent, 16 * k, 24 * k);
    return c.toDataURL('image/png');
  }
}
