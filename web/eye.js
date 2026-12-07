// The tutor's presence and the thinking scene, as flat 2D medical illustration.
// Presence: a beating heart with a live ECG trace. Calm sinus rhythm at rest, the trace follows the voice while
// the tutor speaks and the microphone while it listens.
// Thinking: the impulse leaves the heart and travels as an action potential along neurons drawn the way a
// textbook draws them (dendrites, cell body, myelinated axon with nodes of Ranvier, synaptic terminals) for as long
// as the work really takes; when the answer is ready the last terminal fires and the answer is uncovered.
// The scene plays large over the lesson area when it is empty, or small inside the chat while content is open.
// (File keeps its old name; it exports the same Avatar interface as the other presenters.)
const clamp = (v, a = 0, b = 1) => Math.max(a, Math.min(b, v));
const lerp = (a, b, k) => a + (b - a) * k;
const ease = (x) => { x = clamp(x); return x * x * (3 - 2 * x); };
function rng(a) { return () => { a |= 0; a = (a + 0x6d2b79f5) | 0; let t = Math.imul(a ^ (a >>> 15), 1 | a); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; }; }
const RED = '#ef4444', BLUE = '#1e88ff', AXON = '#6f9cf2', SOMA = '#d6e4ff', MYELIN = '#ffe2a3', MYELIN_EDGE = '#eeb341', SPARK = '#ff7a1a';
const TRACE = { asleep: '#a8b3c7', idle: BLUE, listening: '#06b6d4', hearing: '#7c5cff', thinking: '#7c5cff', speaking: '#10b981' };
const INTAKE = 0.4, MIN_SCENE = 1.2, REVEAL = 0.6, CYCLE = 1.5;
const T = { nerve: [0, 0.26], a1: [0.3, 0.32], a2: [0.66, 0.32], out: [1.02, 0.3] };
const FIRE = [0.27, 0.63, 0.63, 0.99];

function glowSprite(rgb) {
  const c = document.createElement('canvas'); c.width = c.height = 64;
  const x = c.getContext('2d'), g = x.createRadialGradient(32, 32, 0, 32, 32, 32);
  g.addColorStop(0, 'rgba(255,255,255,1)'); g.addColorStop(0.2, `rgba(${rgb},.95)`); g.addColorStop(0.55, `rgba(${rgb},.25)`); g.addColorStop(1, `rgba(${rgb},0)`);
  x.fillStyle = g; x.fillRect(0, 0, 64, 64);
  return c;
}
const quad = (a, c, b, u) => { const q = 1 - u; return [q * q * a[0] + 2 * q * u * c[0] + u * u * b[0], q * q * a[1] + 2 * q * u * c[1] + u * u * b[1]]; };
// one heartbeat of a lead-II style trace, phase 0..1, value roughly -0.25..1
function ecg(p) {
  const bump = (c, w, h) => h * Math.exp(-((p - c) ** 2) / (2 * w * w));
  return bump(0.16, 0.035, 0.14) - bump(0.285, 0.012, 0.16) + bump(0.32, 0.014, 1) - bump(0.355, 0.014, 0.26) + bump(0.56, 0.06, 0.26);
}
function heart(ctx, cx, cy, s, fill) {
  ctx.beginPath(); ctx.moveTo(cx, cy + s * 0.62);
  ctx.bezierCurveTo(cx - s * 1.25, cy - s * 0.2, cx - s * 0.62, cy - s * 0.98, cx, cy - s * 0.34);
  ctx.bezierCurveTo(cx + s * 0.62, cy - s * 0.98, cx + s * 1.25, cy - s * 0.2, cx, cy + s * 0.62);
  ctx.closePath(); ctx.fillStyle = fill; ctx.fill();
  ctx.fillStyle = 'rgba(255,255,255,.45)'; ctx.beginPath(); ctx.ellipse(cx - s * 0.42, cy - s * 0.3, s * 0.16, s * 0.1, -0.7, 0, 7); ctx.fill();
}

export class Avatar {
  constructor(canvas, brainCanvas, opts = {}) {
    this.opts = opts;
    if (brainCanvas) brainCanvas.style.display = 'none';
    const el = document.createElement('div');
    el.id = canvas.id; el.className = 'presenter pulse'; el.setAttribute('role', 'button'); el.setAttribute('aria-label', 'Tutor. Click to interrupt.');
    el.innerHTML = '<canvas></canvas>';
    canvas.replaceWith(el);
    this.canvas = this.el = el; this.cv = el.querySelector('canvas'); this.ctx = this.cv.getContext('2d');
    this.host = document.getElementById('being') || el.parentElement;
    this.veil = Object.assign(document.createElement('div'), { className: 'neuro-veil' });
    this.sc = Object.assign(document.createElement('canvas'), { className: 'neuro' });
    this.label = Object.assign(document.createElement('div'), { className: 'neuro-stage' });
    this.host.append(this.veil, this.sc, this.label);
    this.state = 'asleep'; this.level = 0; this.joy = 0; this.beat = 0; this.hist = new Float32Array(240); this.hi = 0;
    this.buf = new Uint8Array(512); this.scene = null; this.nets = new Map(); this.stageText = ''; this.mini = null;
    this.calm = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches || false;
    this.spark = glowSprite('255,138,40');
    new ResizeObserver(() => this._resize()).observe(el);
    this._resize();
    this._t = performance.now();
    requestAnimationFrame((t) => this._frame(t));
  }

  // ---- interface used by the app
  setState(s) {
    const was = this.state; this.state = s; this.el.dataset.state = s;
    if (s === 'thinking' && was !== 'thinking') this._begin();
    if (s !== 'thinking' && this.scene && !this.scene.revealAt) this._reveal();
  }
  setVoiceAnalyser(a) { this.voice = a; }
  setMicAnalyser(a) { this.micAn = a; }
  setGender() {} setTeaching() {} concern() {} attend() {} lookAt() {}
  setStage(text) { this.stageText = text || ''; this.label.textContent = this.stageText; }
  // A small canvas (inside the chat) to play the scene in; null plays it large over the lesson area.
  useMini(canvas) { this.mini = canvas || null; this._showLabel(); }
  cheer() { this.joy = 1; } wave() { this.joy = 1; }
  settle() {
    if (!this.scene || this.calm) return Promise.resolve();
    const left = MIN_SCENE - (performance.now() - this.scene.t0) / 1000;
    return left > 0 ? new Promise((r) => setTimeout(r, left * 1000)) : Promise.resolve();
  }
  _showLabel() { this.label.classList.toggle('on', !!this.scene && !this.scene.revealAt && !this.mini); }
  _begin() {
    this.scene = { t0: performance.now(), revealAt: 0, calm: this.calm };
    this.label.textContent = this.stageText; this._showLabel();
  }
  _reveal() {
    this.scene.revealAt = performance.now(); this._showLabel();
    if (this.scene.calm) this._end();
    this.opts.onReveal?.();
  }
  _end() {
    this.scene = null; this.stageText = '';
    this.sc.getContext('2d').clearRect(0, 0, this.sc.width, this.sc.height);
    this.veil.style.opacity = 0;
  }
  _resize() {
    const dpr = Math.min(window.devicePixelRatio || 1, 2), r = this.el.getBoundingClientRect();
    this.w = r.width; this.h = r.height;
    this.cv.width = Math.max(1, Math.round(r.width * dpr)); this.cv.height = Math.max(1, Math.round(r.height * dpr));
    this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  }
  // fit a canvas to its box and return a 2D context in CSS pixels
  _fit(cv) {
    const dpr = Math.min(window.devicePixelRatio || 1, 2), r = cv.getBoundingClientRect();
    const W = Math.max(1, Math.round(r.width * dpr)), H = Math.max(1, Math.round(r.height * dpr));
    if (cv.width !== W || cv.height !== H) { cv.width = W; cv.height = H; }
    const x = cv.getContext('2d'); x.setTransform(dpr, 0, 0, dpr, 0, 0);
    return { x, w: r.width, h: r.height };
  }

  // Where everything sits for a canvas of this size: the heart on the left, four neurons, the output on the right.
  _layout(w, h) {
    const key = Math.round(w) + 'x' + Math.round(h);
    if (this.nets.has(key)) return this.nets.get(key);
    const R = rng(9), band = Math.min(h * 0.92, w * 0.42), cy = h * 0.5, r = clamp(band * 0.062, 5.5, 22);
    const src = { x: Math.max(r * 2.6, w * 0.07), y: cy, s: r * 1.5 };
    const soma = [[w * 0.3, cy], [w * 0.54, cy - band * 0.24], [w * 0.54, cy + band * 0.24], [w * 0.78, cy]], out = [w - r * 1.6, cy];
    const axon = (a, b, bend) => ({ a, b, c: [(a[0] + b[0]) / 2 - (b[1] - a[1]) * bend, (a[1] + b[1]) / 2 + (b[0] - a[0]) * bend] });
    const stop = (from, to, d) => { const m = Math.hypot(to[0] - from[0], to[1] - from[1]) || 1; return [to[0] - ((to[0] - from[0]) / m) * d, to[1] - ((to[1] - from[1]) / m) * d]; };
    const axons = [axon(soma[0], stop(soma[0], soma[1], r * 2.3), 0.16), axon(soma[0], stop(soma[0], soma[2], r * 2.3), -0.16),
      axon(soma[1], stop(soma[1], soma[3], r * 2.3), 0.16), axon(soma[2], stop(soma[2], soma[3], r * 2.3), -0.16), axon(soma[3], out, 0)];
    const neurons = soma.map((p, i) => {
      const den = [];
      for (let k = 0; k < 6; k++) {
        const ang = Math.PI + (k - 2.5) * 0.5 + (R() - 0.5) * 0.3, len = r * (1.8 + R() * 1.1), mid = ang + (R() - 0.5) * 0.7;
        const tip = [p[0] + Math.cos(ang) * len, p[1] + Math.sin(ang) * len], c = [p[0] + Math.cos(mid) * len * 0.55, p[1] + Math.sin(mid) * len * 0.55];
        const ta = ang + (R() > 0.5 ? 0.7 : -0.7), base = quad(p, c, tip, 0.62);
        den.push({ c, tip, twig: [base, [base[0] + Math.cos(ta) * len * 0.36, base[1] + Math.sin(ta) * len * 0.36]] });
      }
      return { p, den, i };
    });
    const net = { r, src, neurons, axons, out };
    this.nets.set(key, net);
    return net;
  }

  _lvl(an) {
    if (!an) return 0;
    an.getByteTimeDomainData(this.buf);
    let s = 0;
    for (let i = 0; i < this.buf.length; i++) { const v = (this.buf[i] - 128) / 128; s += v * v; }
    return Math.sqrt(s / this.buf.length);
  }
  _frame(t) {
    const dt = Math.min(0.05, (t - this._t) / 1000); this._t = t;
    if (!document.hidden) this._tick(t, dt);
    requestAnimationFrame((n) => this._frame(n));
  }

  _tick(t, dt) {
    const st = this.state;
    const v = st === 'speaking' ? clamp(this._lvl(this.voice) * 6) : st === 'listening' ? clamp(this._lvl(this.micAn) * 9) : 0;
    this.level = v > this.level ? lerp(this.level, v, clamp(dt * 25)) : lerp(this.level, v, clamp(dt * 8));
    this.joy = Math.max(0, this.joy - dt * 0.7);
    const bpm = st === 'asleep' ? 46 : st === 'thinking' ? 108 : 68 + 30 * this.joy;
    this.beat = (this.beat + dt * bpm / 60) % 1;
    // the trace: heartbeat at rest, the sound itself while speaking or listening
    const sound = st === 'speaking' || st === 'listening';
    this.hist[this.hi] = sound ? this.level * Math.sin(t / 28) * (0.6 + 0.4 * Math.sin(t / 91)) + 0.12 * ecg(this.beat) : ecg(this.beat) * (st === 'asleep' ? 0.45 : 1);
    this.hi = (this.hi + 1) % this.hist.length;
    if (this.w > 2) this._presence(t);
    if (this.scene && !this.scene.calm) this._scene(t);
  }

  // ---- the presence in the chat header: beating heart and running trace
  _presence() {
    const { ctx, w, h } = this, st = this.state, s = Math.min(h * 0.3, 15), hx = s * 1.6, cy = h / 2;
    ctx.clearRect(0, 0, w, h);
    const thump = Math.max(0, ecg(this.beat)) * 0.16 + 0.18 * this.joy;
    ctx.lineJoin = 'round'; ctx.lineCap = 'round'; ctx.strokeStyle = TRACE[st] || BLUE; ctx.lineWidth = 2.2;
    const x0 = hx + s * 1.5, n = this.hist.length, amp = h * 0.36;
    ctx.beginPath();
    for (let i = 0; i < n; i++) {
      const val = this.hist[(this.hi + i) % n], x = x0 + (i / (n - 1)) * (w - x0 - 4), y = cy - val * amp;
      i ? ctx.lineTo(x, y) : ctx.moveTo(x, y);
    }
    ctx.stroke();
    ctx.fillStyle = TRACE[st] || BLUE; ctx.beginPath(); ctx.arc(w - 4, cy - this.hist[(this.hi + n - 1) % n] * amp, 3, 0, 7); ctx.fill();
    heart(ctx, hx, cy, s * (1 + thump), st === 'asleep' ? '#f3a3a3' : RED);
  }

  // ---- the thinking scene
  _scene(t) {
    const sc = this.scene, mini = this.mini && this.mini.isConnected ? this.mini : null;
    const ts = (t - sc.t0) / 1000, tr = sc.revealAt ? (t - sc.revealAt) / 1000 : -1;
    if (tr >= REVEAL) return this._end();
    const { x, w, h } = this._fit(mini || this.sc);
    if (w < 40 || h < 24) return;
    const n = this._layout(w, h), r = n.r, fade = tr >= 0 ? 1 - ease((tr - 0.1) / (REVEAL * 0.8)) : ease(ts / 0.3);
    this.veil.style.opacity = mini ? 0 : fade;
    if (mini) this.sc.getContext('2d').clearRect(0, 0, this.sc.width, this.sc.height);
    x.clearRect(0, 0, w, h); x.globalAlpha = fade; x.lineCap = 'round'; x.lineJoin = 'round';
    const tp = ts - INTAKE, running = tp > 0, c = running ? tp % CYCLE : -1;
    const on = ([s, d]) => (c >= s && c <= s + d ? (c - s) / d : -1);
    const thin = (k) => Math.max(mini ? 1.1 : 2, r * k);

    // the nerve from the heart to the first neuron
    const first = n.neurons[0], inTip = [first.p[0] - r * 2.3, first.p[1]], h0 = [n.src.x + n.src.s * 1.1, n.src.y];
    x.strokeStyle = AXON; x.lineWidth = thin(0.26); x.beginPath(); x.moveTo(h0[0], h0[1]); x.lineTo(inTip[0], inTip[1]); x.stroke();

    const SEG = mini ? 3 : 5;
    n.axons.forEach((a, i) => {
      x.strokeStyle = AXON; x.lineWidth = thin(0.24);
      x.beginPath(); x.moveTo(a.a[0], a.a[1]); x.quadraticCurveTo(a.c[0], a.c[1], a.b[0], a.b[1]); x.stroke();
      const u = on(i < 2 ? T.a1 : i < 4 ? T.a2 : T.out), hop = u < 0 ? -1 : Math.min(SEG - 1, Math.floor(u * SEG));
      for (let s = 0; s < SEG; s++) {                                // myelin sheaths with nodes of Ranvier between them
        const u0 = 0.16 + (s / SEG) * 0.68 + 0.014, u1 = 0.16 + ((s + 1) / SEG) * 0.68 - 0.014, lit = s === hop;
        for (const [col, lw] of [[lit ? '#ff9d3d' : MYELIN_EDGE, r * 0.74], [lit ? '#ffd9a8' : MYELIN, r * 0.74 - (mini ? 1.4 : 2.4)]]) {
          x.strokeStyle = col; x.lineWidth = Math.max(2, lw);
          x.beginPath(); for (let q = 0; q <= 5; q++) { const [px, py] = quad(a.a, a.c, a.b, lerp(u0, u1, q / 5)); q ? x.lineTo(px, py) : x.moveTo(px, py); } x.stroke();
        }
      }
      const end = a.b, pre = quad(a.a, a.c, a.b, 0.9), ang = Math.atan2(end[1] - pre[1], end[0] - pre[0]);
      for (const off of i === 4 ? [-0.5, 0, 0.5] : [-0.6, 0.6]) {       // synaptic terminals
        const tx = end[0] + Math.cos(ang + off) * r * 0.95, ty = end[1] + Math.sin(ang + off) * r * 0.95;
        x.strokeStyle = AXON; x.lineWidth = thin(0.16); x.beginPath(); x.moveTo(end[0], end[1]); x.lineTo(tx, ty); x.stroke();
        x.fillStyle = '#7c5cff'; x.beginPath(); x.arc(tx, ty, Math.max(1.6, r * 0.2), 0, 7); x.fill();
      }
      if (u >= 0) {                                                  // saltatory conduction: the spark jumps node to node
        const [px, py] = quad(a.a, a.c, a.b, 0.16 + ((hop + (u * SEG - hop > 0.5 ? 1 : 0)) / SEG) * 0.68), s = r * 1.5;
        x.drawImage(this.spark, px - s, py - s, s * 2, s * 2);
      }
    });
    for (const nu of n.neurons) {                                    // dendrites, cell body, nucleus
      const since = running ? c - FIRE[nu.i] : -1, fire = since >= 0 ? Math.exp(-since * 7) : 0;
      for (const d of nu.den) {
        x.strokeStyle = AXON;
        x.lineWidth = thin(0.3); x.beginPath(); x.moveTo(nu.p[0], nu.p[1]); x.quadraticCurveTo(d.c[0], d.c[1], d.tip[0], d.tip[1]); x.stroke();
        x.lineWidth = thin(0.14); x.beginPath(); x.moveTo(d.twig[0][0], d.twig[0][1]); x.lineTo(d.twig[1][0], d.twig[1][1]); x.stroke();
      }
      if (fire > 0.05) { const s = r * (2.4 + 2.4 * fire); x.globalAlpha = fade * fire; x.drawImage(this.spark, nu.p[0] - s, nu.p[1] - s, s * 2, s * 2); x.globalAlpha = fade; }
      x.fillStyle = fire > 0.3 ? '#ffe3c2' : SOMA; x.strokeStyle = fire > 0.3 ? SPARK : '#3f73e6'; x.lineWidth = thin(0.16);
      x.beginPath(); x.arc(nu.p[0], nu.p[1], r * (1 + 0.14 * fire), 0, 7); x.fill(); x.stroke();
      x.fillStyle = fire > 0.3 ? SPARK : '#3f73e6'; x.beginPath(); x.arc(nu.p[0] + r * 0.12, nu.p[1] - r * 0.05, r * 0.38, 0, 7); x.fill();
    }
    const un = on(T.nerve);
    if (un >= 0) { const s = r * 1.3, px = lerp(h0[0], inTip[0], un); x.drawImage(this.spark, px - s, h0[1] - s, s * 2, s * 2); }
    // the heart that starts it: two strong beats as the question arrives, then it keeps time with each cycle
    const kick = running ? Math.exp(-c * 9) : Math.abs(Math.sin((ts / INTAKE) * Math.PI * 2)) * 0.9;
    if (kick > 0.05) { x.globalAlpha = fade * kick * 0.5; x.strokeStyle = RED; x.lineWidth = thin(0.2); x.beginPath(); x.arc(n.src.x, n.src.y, n.src.s * (1.3 + (1 - kick) * 0.9), 0, 7); x.stroke(); x.globalAlpha = fade; }
    heart(x, n.src.x, n.src.y, n.src.s * (1 + 0.16 * kick), RED);
    const so = running ? c - (T.out[0] + T.out[1]) : -1;
    if (so >= 0 && tr < 0) { const s = r * (1.6 + 3 * Math.exp(-so * 6)); x.globalAlpha = fade * Math.exp(-so * 5); x.drawImage(this.spark, n.out[0] + r - s, n.out[1] - s, s * 2, s * 2); x.globalAlpha = fade; }
    if (tr >= 0 && !mini) {                                          // the answer: a ring of light opening from the output
      const p = ease(tr / REVEAL), rad = lerp(r, Math.hypot(w, h), p);
      x.globalAlpha = 1; x.strokeStyle = `rgba(30,136,255,${0.45 * (1 - p)})`; x.lineWidth = 2 + 12 * (1 - p);
      x.beginPath(); x.arc(n.out[0], n.out[1], rad, 0, 7); x.stroke();
    }
    x.globalAlpha = 1;
    if (!mini) this.label.style.top = Math.round(Math.min(h - 34, h * 0.5 + Math.min(h * 0.92, w * 0.42) * 0.44)) + 'px';
  }
}
