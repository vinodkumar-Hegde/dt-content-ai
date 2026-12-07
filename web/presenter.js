// The presenter: a calm animated voice orb, or a real portrait if one is placed in /static/faculty/.
// It shows what the tutor is doing through colour and motion (ready, listening, thinking, speaking) and
// moves with the actual voice. Deliberately not a drawn or 3D face.
const TONE = { asleep: [148, 163, 184], idle: [30, 136, 255], listening: [6, 182, 212], hearing: [245, 158, 11], thinking: [245, 158, 11], speaking: [16, 185, 129] };
const clamp = (v, a = 0, b = 1) => Math.max(a, Math.min(b, v));
const lerp = (a, b, k) => a + (b - a) * k;

export class Avatar {
  constructor(canvas, brainCanvas, opts = {}) {
    this.opts = opts;
    if (brainCanvas) brainCanvas.style.display = 'none';
    const el = document.createElement('div');
    el.id = canvas.id; el.className = 'presenter'; el.setAttribute('role', 'button'); el.setAttribute('aria-label', 'Tutor. Click to wake, or to interrupt.');
    el.innerHTML = '<canvas></canvas><img alt="" hidden>';
    canvas.replaceWith(el);
    this.canvas = this.el = el; this.cv = el.querySelector('canvas'); this.ctx = this.cv.getContext('2d'); this.img = el.querySelector('img');
    this.state = 'asleep'; this.gender = 'female'; this.level = 0; this.mic = 0; this.joy = 0; this.color = [...TONE.asleep];
    this.buf = new Uint8Array(512);
    new ResizeObserver(() => this._resize()).observe(el);
    this._resize(); this._photo();
    this._t = performance.now();
    requestAnimationFrame((t) => this._frame(t));
  }
  setState(s) { this.state = s; this.el.dataset.state = s; }
  setVoiceAnalyser(a) { this.voice = a; }
  setMicAnalyser(a) { this.micAn = a; }
  setGender(g) { this.gender = g === 'male' ? 'male' : 'female'; this._photo(); }
  setTeaching() {} lookAt() {} attend() {} concern() {}
  cheer() { this.joy = 1; }
  wave() { this.joy = 1; }
  _photo() {
    const probe = new Image();
    probe.onload = () => { this.img.src = probe.src; this.img.hidden = false; this.el.classList.add('has-photo'); };
    probe.onerror = () => { this.img.hidden = true; this.el.classList.remove('has-photo'); };
    probe.src = `/static/faculty/${this.gender}.jpg`;
  }
  _resize() {
    const dpr = Math.min(window.devicePixelRatio || 1, 2), r = this.el.getBoundingClientRect();
    this.w = r.width; this.h = r.height;
    this.cv.width = Math.max(1, Math.round(r.width * dpr)); this.cv.height = Math.max(1, Math.round(r.height * dpr));
    this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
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
    if (this.w > 2 && !document.hidden) this._draw(t, dt);
    requestAnimationFrame((n) => this._frame(n));
  }
  _draw(t, dt) {
    const { ctx } = this, st = this.state;
    const tone = TONE[st] || TONE.idle;
    for (let i = 0; i < 3; i++) this.color[i] = lerp(this.color[i], tone[i], clamp(dt * 5));
    const v = st === 'speaking' ? clamp(this._lvl(this.voice) * 6) : st === 'listening' ? clamp(this._lvl(this.micAn) * 9) : 0;
    this.level = v > this.level ? lerp(this.level, v, clamp(dt * 25)) : lerp(this.level, v, clamp(dt * 8));
    this.joy = Math.max(0, this.joy - dt * 0.6);
    const c = this.color, col = (a) => `rgba(${c[0] | 0},${c[1] | 0},${c[2] | 0},${a})`;
    const cx = this.w / 2, cy = this.h / 2, R = Math.min(this.w, this.h) / 2;
    const busy = st === 'thinking' || st === 'hearing', photo = !this.img.hidden;
    const pulse = busy ? 0.35 + 0.25 * Math.sin(t / 240) : st === 'asleep' ? 0.08 : 0.2 + 0.08 * Math.sin(t / 1400) + 0.7 * this.level + 0.4 * this.joy;
    ctx.clearRect(0, 0, this.w, this.h);
    // halo
    const g = ctx.createRadialGradient(cx, cy, R * 0.35, cx, cy, R);
    g.addColorStop(0, col(0.30 + 0.25 * pulse)); g.addColorStop(1, col(0));
    ctx.fillStyle = g; ctx.beginPath(); ctx.arc(cx, cy, R, 0, 7); ctx.fill();
    const core = R * (photo ? 0.66 : 0.50 + 0.05 * pulse);
    if (!photo) {
      // the orb: soft layered blobs that swell with the voice
      for (let i = 0; i < 4; i++) {
        const a = t / (1700 + i * 420) + i * 1.7, wob = R * (0.05 + 0.12 * this.level + (busy ? 0.05 : 0));
        const x = cx + Math.cos(a) * wob, y = cy + Math.sin(a * 1.3) * wob, r = core * (1 - i * 0.14);
        const b = ctx.createRadialGradient(x - r * 0.3, y - r * 0.35, r * 0.05, x, y, r);
        b.addColorStop(0, `rgba(255,255,255,${0.85 - i * 0.12})`); b.addColorStop(0.45, col(0.75 - i * 0.1)); b.addColorStop(1, col(0.10));
        ctx.fillStyle = b; ctx.beginPath(); ctx.arc(x, y, r, 0, 7); ctx.fill();
      }
      if (st === 'asleep') { ctx.fillStyle = 'rgba(255,255,255,.75)'; ctx.font = `700 ${R * 0.22}px system-ui, sans-serif`; ctx.textAlign = 'center'; ctx.fillText('z z', cx, cy + R * 0.07); }
    }
    // voice ring: bars around the core that follow the sound
    const n = 56, base = core + R * 0.07;
    ctx.lineCap = 'round'; ctx.lineWidth = Math.max(2, R * 0.022);
    for (let i = 0; i < n; i++) {
      const a = (i / n) * Math.PI * 2 - Math.PI / 2;
      const wave = busy ? 0.5 + 0.5 * Math.sin(t / 130 - i * 0.45) : 0.5 + 0.5 * Math.sin(t / 300 + i * 0.9) * Math.sin(t / 170 + i * 1.7);
      const len = R * (0.012 + (busy ? 0.07 * wave : 0.20 * this.level * wave + 0.02 * this.joy));
      ctx.strokeStyle = col(st === 'asleep' ? 0.15 : 0.35 + 0.5 * wave);
      ctx.beginPath(); ctx.moveTo(cx + Math.cos(a) * base, cy + Math.sin(a) * base); ctx.lineTo(cx + Math.cos(a) * (base + len), cy + Math.sin(a) * (base + len)); ctx.stroke();
    }
    if (photo) { const s = core * 2; Object.assign(this.img.style, { width: s + 'px', height: s + 'px', left: cx - core + 'px', top: cy - core + 'px', boxShadow: `0 0 0 3px ${col(0.9)}` }); }
  }
}
