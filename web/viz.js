// 3-D brain visualisation on a 2-D canvas. No libraries.
// Cortex = point cloud. Memories = neurons placed inside the region they live in
// (position within the region comes from a PCA of their embeddings, so related
// memories sit together). Synapses = lines. Activity from the server lights up
// regions and sends pulses along synapses.

export const REGIONS = {
  prefrontal:  { label: 'Prefrontal cortex', role: 'reasoning, decisions, insight', color: [245, 185, 66],  c: [0, 0.14, 0.66],   r: [0.30, 0.22, 0.16], memory: true },
  neocortex:   { label: 'Neocortex',         role: 'consolidated knowledge',        color: [106, 169, 255], c: [0, 0.36, -0.08],  r: [0.36, 0.14, 0.36], memory: true },
  hippocampus: { label: 'Hippocampus',       role: 'episodic memory, recall',       color: [61, 220, 151],  c: [0.25, -0.12, -0.06], r: [0.12, 0.10, 0.26], memory: true, bilateral: true },
  visual:      { label: 'Visual cortex',     role: 'sight',                         color: [179, 136, 255], c: [0, 0.06, -0.78],  r: [0.28, 0.20, 0.10], memory: true },
  auditory:    { label: 'Auditory cortex',   role: 'hearing',                       color: [56, 214, 238],  c: [0.47, -0.08, 0.04], r: [0.06, 0.10, 0.20], memory: true, bilateral: true },
  amygdala:    { label: 'Amygdala',          role: 'salience and emotion',          color: [255, 93, 115],  c: [0.24, -0.20, 0.22], r: [0.07, 0.07, 0.07], bilateral: true },
  thalamus:    { label: 'Thalamus',          role: 'sensory relay',                 color: [232, 236, 245], c: [0, 0.0, -0.02],   r: [0.09, 0.07, 0.09] },
  acc:         { label: 'Anterior cingulate', role: 'conflict and anomaly detection', color: [255, 230, 109], c: [0, 0.26, 0.34],   r: [0.07, 0.07, 0.12] },
  basal:       { label: 'Basal ganglia',     role: 'reward learning',               color: [255, 122, 217], c: [0.14, 0.05, 0.16], r: [0.07, 0.07, 0.08], bilateral: true },
  wernicke:    { label: "Wernicke's area",   role: 'language comprehension',        color: [155, 229, 100], c: [-0.46, 0.12, -0.34], r: [0.08, 0.09, 0.10] },
  broca:       { label: "Broca's area",      role: 'speech production',             color: [255, 158, 88],  c: [-0.42, 0.10, 0.42], r: [0.08, 0.09, 0.10] },
  cerebellum:  { label: 'Cerebellum',        role: 'trained recall network (error-driven learning)', color: [120, 225, 200], c: [0, -0.44, -0.60], r: [0.30, 0.14, 0.18] },
  dmn:         { label: 'Default mode network', role: 'sleep, dreaming, reflection', color: [140, 158, 255], c: [0, 0.34, -0.46],  r: [0.10, 0.10, 0.12] },
};

const rgba = (c, a) => `rgba(${c[0]},${c[1]},${c[2]},${a})`;
const hash = (n) => { let x = Math.imul(n ^ 0x9e3779b9, 0x85ebca6b); x ^= x >>> 13; x = Math.imul(x, 0xc2b2ae35); return ((x ^ (x >>> 16)) >>> 0) / 4294967296; };

function buildCortex() {
  // Deterministic pseudo-random so the brain looks the same every load.
  let seed = 1234567;
  const rnd = () => { seed = (seed * 1664525 + 1013904223) >>> 0; return seed / 4294967296; };
  const pts = [];
  const cortical = ['prefrontal', 'neocortex', 'visual', 'auditory'];
  const nearest = (x, y, z) => {
    let best = 'neocortex', bd = 1e9;
    for (const k of cortical) {
      const R = REGIONS[k];
      const cx = R.bilateral ? Math.sign(x || 1) * Math.abs(R.c[0]) : R.c[0];
      const w = k === 'neocortex' ? 0.55 : 1;   // neocortex covers the most surface
      const d = (((x - cx) ** 2) + ((y - R.c[1]) ** 2) + ((z - R.c[2]) ** 2)) * w;
      if (d < bd) { bd = d; best = k; }
    }
    return best;
  };
  for (let i = 0; i < 3000; i++) {
    const u = rnd() * 2 - 1, th = rnd() * Math.PI * 2, s = Math.sqrt(1 - u * u);
    const dx = s * Math.cos(th), dy = u, dz = s * Math.sin(th);
    const side = dx >= 0 ? 1 : -1;
    let x = side * (0.05 + 0.50 * Math.abs(dx)), y = 0.60 * dy, z = 0.94 * dz;
    x *= 1 - 0.20 * Math.max(0, z);                    // narrower at the front
    if (y < -0.28) y = -0.28 + (y + 0.28) * 0.5;       // flatter underside
    if (y < 0 && z > -0.35 && z < 0.45) x *= 1.08;     // temporal lobes
    y += 0.05 * Math.max(0, -z);                        // occipital sits a little higher
    const fold = 0.5 + 0.5 * Math.sin(15 * y + 5 * Math.sin(8 * z + 3 * x) + 6 * x);
    const g = 1 + 0.03 * (fold - 0.5);
    pts.push({ x: x * g, y: y * g, z: z * g, region: nearest(x, y, z), b: 0.35 + 0.65 * fold });
  }
  for (let i = 0; i < 520; i++) {                       // cerebellum
    const u = rnd() * 2 - 1, th = rnd() * Math.PI * 2, s = Math.sqrt(1 - u * u);
    const x = 0.40 * s * Math.cos(th), y = -0.44 + 0.19 * u, z = -0.60 + 0.25 * s * Math.sin(th);
    pts.push({ x, y, z, region: 'cerebellum', b: 0.3 + 0.7 * (0.5 + 0.5 * Math.sin(60 * y)) });
  }
  for (let i = 0; i < 140; i++) {                       // brain stem
    const t = rnd(), th = rnd() * Math.PI * 2, r = 0.085 - 0.02 * t;
    pts.push({ x: r * Math.cos(th), y: -0.36 - 0.5 * t, z: -0.30 - 0.10 * t + r * Math.sin(th), region: 'cerebellum', b: 0.6 });
  }
  return pts;
}

export class BrainViz {
  constructor(canvas, { onHover, onClick } = {}) {
    this.canvas = canvas;
    this.ctx = canvas.getContext('2d');
    this.onHover = onHover || (() => {});
    this.onClick = onClick || (() => {});
    this.cortex = buildCortex();
    this.groups = {};
    for (const p of this.cortex) (this.groups[p.region] ||= []).push(p);
    this.neurons = new Map();
    this.edges = [];
    this.adj = new Map();
    this.pulses = [];
    this.energy = Object.fromEntries(Object.keys(REGIONS).map((k) => [k, 0]));
    this.yaw = -0.9; this.pitch = 0.18; this.zoom = 1;
    this.auto = !matchMedia('(prefers-reduced-motion: reduce)').matches;
    this.lastInteract = 0;
    this.hover = null;
    this.selected = new Set();
    this.filter = null;
    this._bind();
    new ResizeObserver(() => this._resize()).observe(canvas);
    this._resize();
    this._t = performance.now();
    requestAnimationFrame((t) => this._frame(t));
  }

  setGraph(graph) {
    const old = this.neurons;
    const first = !this._loaded; this._loaded = true;
    this.neurons = new Map();
    for (const n of graph.nodes) {
      const R = REGIONS[n.region] || REGIONS.hippocampus;
      const side = R.bilateral ? (hash(n.id) < 0.5 ? -1 : 1) : 1;
      const j = (k) => (hash(n.id * 7 + k) - 0.5) * 0.35;
      const prev = old.get(n.id);
      this.neurons.set(n.id, {
        ...n,
        x: side * R.c[0] + (n.p[0] * 0.8 + j(1)) * R.r[0],
        y: R.c[1] + (n.p[1] * 0.8 + j(2)) * R.r[1],
        z: R.c[2] + (n.p[2] * 0.8 + j(3)) * R.r[2],
        fire: prev ? prev.fire : (first ? 0 : 1),   // new memories flash once as they appear
        born: prev ? prev.born : performance.now(),
        sx: 0, sy: 0, sz: 0, ss: 1,
      });
    }
    this.edges = graph.edges.filter((e) => this.neurons.has(e[0]) && this.neurons.has(e[1]));
    this.adj = new Map();
    for (const [a, b, w] of this.edges) {
      (this.adj.get(a) || this.adj.set(a, []).get(a)).push([b, w]);
      (this.adj.get(b) || this.adj.set(b, []).get(b)).push([a, w]);
    }
  }

  // Brain activity from the server: light the region, fire the neurons, send pulses.
  fire(ev) {
    const key = REGIONS[ev.region] ? ev.region : null;
    if (key) this.energy[key] = 1;
    const ids = (ev.ids || []).filter((i) => this.neurons.has(i)).slice(0, 24);
    const R = key && REGIONS[key];
    ids.forEach((id, n) => {
      const nu = this.neurons.get(id);
      nu.fire = 1;
      this.energy[nu.region] = Math.max(this.energy[nu.region] || 0, 0.7);
      if (R && n < 14) this.pulses.push({ a: { x: R.c[0], y: R.c[1], z: R.c[2] }, b: nu, t: -n * 0.05, color: R.color });
      if (n > 0 && n < 14) this.pulses.push({ a: this.neurons.get(ids[n - 1]), b: nu, t: -0.3 - n * 0.05, color: REGIONS[nu.region].color });
    });
  }

  select(ids) { this.selected = new Set(ids); for (const i of ids) { const n = this.neurons.get(i); if (n) n.fire = 1; } }
  setFilter(region) { this.filter = region; }

  _bind() {
    const c = this.canvas;
    let drag = null;
    c.addEventListener('pointerdown', (e) => { drag = { x: e.clientX, y: e.clientY, moved: 0 }; c.setPointerCapture(e.pointerId); });
    c.addEventListener('pointermove', (e) => {
      this.lastInteract = performance.now();
      if (drag) {
        const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
        drag.moved += Math.abs(dx) + Math.abs(dy);
        this.yaw += dx * 0.008; this.pitch = Math.max(-1.2, Math.min(1.2, this.pitch + dy * 0.006));
        drag.x = e.clientX; drag.y = e.clientY;
        return;
      }
      const r = c.getBoundingClientRect();
      const h = this._pick(e.clientX - r.left, e.clientY - r.top);
      if (h !== this.hover) { this.hover = h; c.style.cursor = h ? 'pointer' : 'grab'; this.onHover(h, e); }
      else if (h) this.onHover(h, e);
    });
    c.addEventListener('pointerup', (e) => {
      if (drag && drag.moved < 5) {
        const r = c.getBoundingClientRect();
        const h = this._pick(e.clientX - r.left, e.clientY - r.top);
        if (h) this.onClick(h);
      }
      drag = null;
    });
    c.addEventListener('pointerleave', () => { this.hover = null; this.onHover(null); });
    c.addEventListener('wheel', (e) => { e.preventDefault(); this.zoom = Math.max(0.6, Math.min(2.4, this.zoom * (e.deltaY < 0 ? 1.08 : 0.93))); this.lastInteract = performance.now(); }, { passive: false });
  }

  _pick(mx, my) {
    let best = null, bd = 14 * 14;
    for (const n of this.neurons.values()) {
      const d = (n.sx - mx) ** 2 + (n.sy - my) ** 2;
      if (d < bd) { bd = d; best = n; }
    }
    return best;
  }

  _resize() {
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const r = this.canvas.getBoundingClientRect();
    this.w = r.width; this.h = r.height;
    this.canvas.width = Math.max(1, Math.round(r.width * dpr));
    this.canvas.height = Math.max(1, Math.round(r.height * dpr));
    this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  }

  _project(p, out) {
    const x1 = p.x * this._cy + p.z * this._sy, z1 = -p.x * this._sy + p.z * this._cy;
    const y1 = p.y * this._cp - z1 * this._sp, z2 = p.y * this._sp + z1 * this._cp;
    const s = 3.2 / (3.2 - z2);
    out.sx = this.w / 2 + x1 * this._scale * s;
    out.sy = this.h / 2 - y1 * this._scale * s + this._scale * 0.06;
    out.sz = z2; out.ss = s;
  }

  _frame(t) {
    const dt = Math.min(0.05, (t - this._t) / 1000); this._t = t;
    if (this.w > 2 && this.h > 2 && !document.hidden) this._draw(t, dt);
    requestAnimationFrame((n) => this._frame(n));
  }

  _draw(t, dt) {
    const ctx = this.ctx;
    if (this.auto && t - this.lastInteract > 2500) this.yaw += dt * 0.12;
    this._cy = Math.cos(this.yaw); this._sy = Math.sin(this.yaw);
    this._cp = Math.cos(this.pitch); this._sp = Math.sin(this.pitch);
    this._scale = Math.min(this.w, this.h) * 0.47 * this.zoom;
    for (const k in this.energy) this.energy[k] = Math.max(0, this.energy[k] - dt * 0.45);

    ctx.clearRect(0, 0, this.w, this.h);
    ctx.globalCompositeOperation = 'lighter';
    const tmp = { sx: 0, sy: 0, sz: 0, ss: 1 };

    // Cortex point cloud, tinted by region and brightened by activity.
    for (const key in this.groups) {
      const R = REGIONS[key];
      const e = R ? this.energy[key] : 0;
      const dim = this.filter && this.filter !== key;
      const col = R ? R.color.map((v) => Math.round(v * 0.55 + 120 * 0.45)) : [120, 132, 160];
      for (const pass of [0, 1]) {
        ctx.fillStyle = rgba(e > 0.02 && R ? R.color : col, 1);
        for (const p of this.groups[key]) {
          this._project(p, tmp);
          if ((tmp.sz > 0) !== (pass === 1)) continue;
          const depth = 0.5 + 0.5 * Math.max(-1, Math.min(1, tmp.sz));
          ctx.globalAlpha = Math.min(1, (dim ? 0.08 : 0.22 + 0.55 * depth) * p.b * (1 + 1.4 * e));
          const sz = (1.3 + 1.1 * depth) * tmp.ss * (1 + 0.5 * e);
          ctx.fillRect(tmp.sx - sz / 2, tmp.sy - sz / 2, sz, sz);
        }
      }
    }
    ctx.globalAlpha = 1;

    for (const n of this.neurons.values()) { this._project(n, n); n.fire = Math.max(0, n.fire - dt * 0.5); }

    // Deep structures and active regions glow.
    for (const key in REGIONS) {
      const R = REGIONS[key], e = this.energy[key];
      const base = R.memory || key === 'cerebellum' ? 0 : 0.10;
      if (e < 0.02 && !base) continue;
      for (const side of R.bilateral ? [-1, 1] : [1]) {
        this._project({ x: side * R.c[0], y: R.c[1], z: R.c[2] }, tmp);
        const rad = this._scale * (Math.max(...R.r) * (R.memory ? 1.1 : 1.6)) * tmp.ss * (1 + 0.3 * e);
        const g = ctx.createRadialGradient(tmp.sx, tmp.sy, 0, tmp.sx, tmp.sy, rad);
        g.addColorStop(0, rgba(R.color, (base + 0.5 * e) * (R.memory ? 0.5 : 1)));
        g.addColorStop(1, rgba(R.color, 0));
        ctx.fillStyle = g;
        ctx.beginPath(); ctx.arc(tmp.sx, tmp.sy, rad, 0, 7); ctx.fill();
      }
    }

    // Synapses.
    ctx.lineWidth = 1;
    for (const [a, b, w, kind] of this.edges) {
      const na = this.neurons.get(a), nb = this.neurons.get(b);
      const f = Math.max(na.fire, nb.fire);
      const sel = this.selected.has(a) || this.selected.has(b) || (this.hover && (this.hover.id === a || this.hover.id === b));
      const alpha = (0.05 + 0.16 * w) * (0.5 + 0.5 * Math.max(0, (na.sz + nb.sz) / 2 + 0.6)) + 0.5 * f + (sel ? 0.35 : 0);
      ctx.strokeStyle = kind === 'conflict' ? rgba([255, 93, 115], Math.min(0.9, alpha + 0.3)) : rgba(REGIONS[na.region].color, Math.min(0.85, alpha));
      ctx.beginPath(); ctx.moveTo(na.sx, na.sy); ctx.lineTo(nb.sx, nb.sy); ctx.stroke();
    }

    // Spontaneous background activity keeps the network visibly alive.
    if (this.auto && this.edges.length && Math.random() < dt * 1.5) {
      const e = this.edges[(Math.random() * this.edges.length) | 0];
      const a = this.neurons.get(e[0]), b = this.neurons.get(e[1]);
      this.pulses.push({ a, b, t: 0, color: REGIONS[a.region].color, faint: true });
    }

    // Neurons (memories).
    const now = performance.now();
    for (const n of this.neurons.values()) {
      const R = REGIONS[n.region];
      const depth = 0.5 + 0.5 * Math.max(-1, Math.min(1, n.sz));
      const dim = this.filter && this.filter !== n.region;
      const sel = this.selected.has(n.id) || this.hover === n;
      const age = Math.min(1, (now - n.born) / 600);
      const rad = (1.6 + 2.6 * n.importance + 0.5 * Math.min(3, n.strength)) * n.ss * (0.7 + 0.5 * depth) * age * (1 + 0.9 * n.fire);
      ctx.fillStyle = rgba(R.color, dim ? 0.12 : 0.45 + 0.45 * depth);
      ctx.beginPath(); ctx.arc(n.sx, n.sy, rad, 0, 7); ctx.fill();
      if (n.fire > 0.03 || sel) {
        const gr = rad * (3 + 5 * n.fire);
        const g = ctx.createRadialGradient(n.sx, n.sy, 0, n.sx, n.sy, gr);
        g.addColorStop(0, rgba([255, 255, 255], 0.55 * Math.max(n.fire, sel ? 0.5 : 0)));
        g.addColorStop(0.3, rgba(R.color, 0.4 * Math.max(n.fire, sel ? 0.6 : 0)));
        g.addColorStop(1, rgba(R.color, 0));
        ctx.fillStyle = g;
        ctx.beginPath(); ctx.arc(n.sx, n.sy, gr, 0, 7); ctx.fill();
      }
    }

    // Signals travelling along synapses.
    const A = { sx: 0, sy: 0, sz: 0, ss: 1 }, B = { sx: 0, sy: 0, sz: 0, ss: 1 };
    this.pulses = this.pulses.filter((p) => p.t < 1 && p.a && p.b);
    for (const p of this.pulses) {
      p.t += dt * (p.faint ? 0.9 : 1.4);
      if (p.t < 0) continue;
      this._project(p.a, A); this._project(p.b, B);
      const k = Math.min(1, p.t), x = A.sx + (B.sx - A.sx) * k, y = A.sy + (B.sy - A.sy) * k;
      const r = (p.faint ? 2.2 : 4.5) * (0.6 + 0.4 * A.ss);
      const g = ctx.createRadialGradient(x, y, 0, x, y, r * 2.2);
      g.addColorStop(0, rgba([255, 255, 255], p.faint ? 0.5 : 0.95));
      g.addColorStop(0.4, rgba(p.color, p.faint ? 0.3 : 0.7));
      g.addColorStop(1, rgba(p.color, 0));
      ctx.fillStyle = g;
      ctx.beginPath(); ctx.arc(x, y, r * 2.2, 0, 7); ctx.fill();
      if (!p.faint) {
        ctx.strokeStyle = rgba(p.color, 0.35 * (1 - k));
        ctx.beginPath(); ctx.moveTo(A.sx, A.sy); ctx.lineTo(x, y); ctx.stroke();
      }
    }

    // Labels for regions that are active right now.
    ctx.globalCompositeOperation = 'source-over';
    ctx.font = '600 11px ui-sans-serif, system-ui, -apple-system, "Segoe UI", sans-serif';
    ctx.textAlign = 'center';
    for (const key in REGIONS) {
      const e = this.energy[key];
      if (e < 0.12 || this.w < 300) continue;      // no room for labels when the brain is small
      const R = REGIONS[key];
      this._project({ x: R.c[0], y: R.c[1] + Math.max(...R.r) + 0.06, z: R.c[2] }, tmp);
      const a = Math.min(1, e * 1.6);
      const wd = ctx.measureText(R.label).width + 14;
      ctx.fillStyle = `rgba(8,11,20,${0.78 * a})`;
      ctx.beginPath(); ctx.roundRect(tmp.sx - wd / 2, tmp.sy - 17, wd, 19, 9); ctx.fill();
      ctx.fillStyle = rgba(R.color, a);
      ctx.fillText(R.label, tmp.sx, tmp.sy - 4);
    }
  }
}
