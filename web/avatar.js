// The doctor: a shaded, anatomically drawn tutor sitting at a desk.
// Left alone, the doctor gets on with ordinary work (writing notes, reading a tablet,
// sipping coffee, looking around). Move near and the doctor looks up; click for a wave.
// Asked something, the doctor stops, listens, thinks, and explains with gestures, lips
// following the real audio. Everything is drawn each frame from a small set of pose and
// expression values that ease toward their targets, so every change is a smooth motion.

const TONE = {
  asleep: [148, 163, 184], idle: [13, 148, 136], listening: [2, 132, 199],
  hearing: [217, 119, 6], thinking: [217, 119, 6], speaking: [5, 150, 105],
};
const SKIN = { light: '#f6d3b4', mid: '#eebd97', shade: '#d79f78', line: '#b98058', lip: '#c0606a' };
const HAIR = { dark: '#231712', mid: '#3d2a20', light: '#6b4a37' };
const rgba = (c, a) => `rgba(${c[0] | 0},${c[1] | 0},${c[2] | 0},${a})`;
const lerp = (a, b, k) => a + (b - a) * k;
const clamp = (v, a = 0, b = 1) => Math.max(a, Math.min(b, v));
const ease = (t) => t * t * (3 - 2 * t);
const WORK = [['write', 9], ['look', 4], ['read', 8], ['write', 7], ['sip', 5.5], ['look', 4]];

export class Avatar {
  constructor(canvas, brainCanvas, { onPoke } = {}) {
    this.canvas = canvas; this.ctx = canvas.getContext('2d'); this.brain = brainCanvas; this.onPoke = onPoke || (() => {});
    this.state = 'asleep'; this.gender = 'female'; this.teaching = false;
    this.color = [...TONE.asleep];
    // Pose and expression: `cur` eases toward `want` every frame.
    this.cur = { pitch: 0.8, yaw: 0, roll: 0.1, lid: 1, smile: 0.1, browIn: 0, browOut: 0, pucker: 0, lean: 0,
                 lx: -0.16, ly: 2.32, rx: 0.16, ry: 2.34, gx: 0, gy: 0.4 };
    this.want = { ...this.cur };
    this.mouth = 0; this.wide = 0.5; this.mic = 0; this.joy = 0; this.blink = 0; this.nextBlink = 2000;
    this.pointer = { x: 0, y: 0, inside: 0 }; this.look = null; this.lookT = 0;
    this.act = 'look'; this.actAt = 0; this.actDur = 4; this.actIndex = 0; this.attendUntil = 0; this.waveAt = -1e9;
    this.wander = { x: 0, y: 0, next: 0 }; this.forced = null; this.hold = null;
    this.voice = null; this.micAn = null; this.buf = new Uint8Array(512); this.fbuf = new Uint8Array(256);
    this.reduced = matchMedia('(prefers-reduced-motion: reduce)').matches;
    window.addEventListener('pointermove', (e) => {
      const r = this.canvas.getBoundingClientRect();
      const inside = e.clientX >= r.left && e.clientX <= r.right && e.clientY >= r.top && e.clientY <= r.bottom;
      this.pointer = { ...this._toLocal(e.clientX, e.clientY), inside: inside ? performance.now() : this.pointer.inside };
    });
    canvas.addEventListener('click', () => { if (this.state === 'idle' || this.state === 'listening') { this.wave(); this.onPoke(); } });
    new ResizeObserver(() => this._resize()).observe(canvas);
    this._resize();
    this._t = performance.now();
    requestAnimationFrame((t) => this._frame(t));
  }

  setState(s) { if (s !== this.state) { this.state = s; this.canvas.dataset.state = s; if (s !== 'idle') this.attend(4000); } }
  setVoiceAnalyser(a) { this.voice = a; }
  setMicAnalyser(a) { this.micAn = a; }
  setGender(g) { this.gender = g === 'male' ? 'male' : 'female'; }
  cheer() { this.joy = 1; }
  // At the whiteboard the doctor stands with a marker instead of sitting at the desk.
  setTeaching(on) { this.teaching = !!on; this.canvas.dataset.teaching = on ? '1' : ''; }
  attend(ms = 3000) { this.attendUntil = Math.max(this.attendUntil, performance.now() + ms); }
  wave() { this.waveAt = performance.now(); this.joy = 1; this.attend(4000); }
  lookAt(x, y) { if (x == null) return; this.look = this._toLocal(x, y); this.lookT = performance.now(); }
  debugAct(name) { this.forced = name; }      // for tests: hold one activity

  _toLocal(px, py) {
    const r = this.canvas.getBoundingClientRect();
    const cx = r.left + r.width / 2, cy = r.top + r.height * 0.3;
    return { x: clamp((px - cx) / Math.max(r.width * 0.6, 260), -1, 1), y: clamp((py - cy) / Math.max(r.height * 0.5, 240), -1, 1) };
  }
  _level(an) {
    if (!an) return 0;
    an.getByteTimeDomainData(this.buf);
    let s = 0;
    for (let i = 0; i < this.buf.length; i++) { const v = (this.buf[i] - 128) / 128; s += v * v; }
    return Math.sqrt(s / this.buf.length);
  }
  _brightness(an) {
    if (!an) return 0.5;
    an.getByteFrequencyData(this.fbuf);
    let num = 0, den = 0;
    for (let i = 2; i < this.fbuf.length; i++) { num += i * this.fbuf[i]; den += this.fbuf[i]; }
    return den ? clamp((num / den - 12) / 46) : 0.5;
  }
  _resize() {
    const dpr = Math.min(window.devicePixelRatio || 1, 2), r = this.canvas.getBoundingClientRect();
    this.w = r.width; this.h = r.height;
    this.canvas.width = Math.max(1, Math.round(r.width * dpr)); this.canvas.height = Math.max(1, Math.round(r.height * dpr));
    this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    this.u = Math.min(this.w * 0.27, this.h / 3.75);
    this.cx = this.w / 2; this.cy = this.h * 0.02 + this.u * 0.98;
    const side = clamp(Math.min(this.w, this.h) * 0.24, 64, 120);       // the living brain is a small badge beside the doctor
    Object.assign(this.brain.style, { width: side + 'px', height: side + 'px', left: '10px', top: '6px', transform: 'none', opacity: 1 });
  }

  // ---- what the doctor is doing right now → pose and expression targets
  _plan(t, dt) {
    const w = this.want, st = this.state, now = performance.now();
    const pointerNear = now - this.pointer.inside < 1500;
    const watching = this.look && now - this.lookT < 500;
    const waving = now - this.waveAt < 1700;
    Object.assign(w, { pitch: 0, yaw: 0, roll: 0, lid: 0, smile: 0.35, browIn: 0, browOut: 0, pucker: 0, lean: 0,
                       lx: -0.16, ly: 2.32, rx: 0.16, ry: 2.34, gx: this.pointer.x, gy: this.pointer.y });
    this.hold = null;
    let act = 'attend';
    if (st === 'asleep') act = 'asleep';
    else if (st === 'thinking' || st === 'hearing') act = 'think';
    else if (st === 'speaking') act = 'speak';
    else if (st === 'listening') act = 'listen';
    else if (!(pointerNear || now < this.attendUntil)) {                // left alone: get on with some work
      if (t - this.actAt > this.actDur * 1000 || this.act === 'attend') {
        this.actIndex = (this.actIndex + 1) % WORK.length;
        [this.act, this.actDur] = WORK[this.actIndex]; this.actAt = t;
      }
      act = this.act;
    } else this.act = 'attend';
    if (this.teaching && ['write', 'read', 'sip', 'look', 'attend'].includes(act)) act = 'stand';
    const forced = this.forced || this.canvas.dataset.act;      // test hook: hold one activity
    if (forced) { if (forced !== this._lastForced) { this._lastForced = forced; this.actAt = t; this.actDur = forced === 'sip' ? 5.5 : 8; } act = forced; }
    if (this.canvas.dataset.wave) { delete this.canvas.dataset.wave; this.wave(); }
    const p = clamp((t - this.actAt) / (this.actDur * 1000));

    if (this.teaching) { Object.assign(w, { lx: -0.82, ly: 2.2, rx: 0.74, ry: 1.82 }); this.hold = 'marker'; }      // standing: one arm relaxed, marker in the other
    if (act === 'asleep') Object.assign(w, { pitch: 0.85, roll: 0.12, lid: 1, smile: 0.1, gy: 0.5 });
    else if (act === 'stand') {
      const glance = Math.sin(t / 2600) > 0.55;      // now and then the doctor looks over at the board
      Object.assign(w, { smile: 0.5, yaw: glance ? 0.4 : 0, gx: glance ? 0.9 : this.pointer.x, gy: glance ? -0.1 : this.pointer.y });
    }
    else if (act === 'write') {
      const line = (t / 2600) % 1;
      Object.assign(w, { pitch: 0.72, yaw: -0.18, lid: 0.42, smile: 0.12, browIn: -0.25,
                         lx: -0.66 + 0.78 * line, ly: 2.44 + 0.012 * Math.sin(t / 45), rx: 0.52, ry: 2.38, gx: -0.5 + line * 0.6, gy: 1 });
      this.hold = 'pen';
    } else if (act === 'read') {
      Object.assign(w, { pitch: 0.3, yaw: 0.38, lid: 0.2, smile: 0.18, browIn: -0.1, rx: 0.62, ry: 1.62,
                         gx: 0.55 + 0.25 * Math.sin(t / 700), gy: 0.55 + 0.2 * Math.floor((t / 2200) % 3) / 3 });
      this.hold = 'tablet';
    } else if (act === 'sip') {
      const reach = ease(clamp(p / 0.2)), lift = ease(clamp((p - 0.2) / 0.22)), down = ease(clamp((p - 0.68) / 0.22));
      const k = lift - down;
      Object.assign(w, { rx: lerp(lerp(0.16, 1.02, reach), 0.2, k), ry: lerp(lerp(2.34, 2.0, reach), 0.5, k),
                         pitch: -0.3 * k, lid: 0.35 * k, smile: 0.2, gx: 0.3 * (1 - k), gy: 0.2 });
      if (p > 0.19 && p < 0.9) this.hold = 'mug';
    } else if (act === 'look') {
      if (t > this.wander.next) { this.wander = { x: Math.random() * 1.6 - 0.8, y: Math.random() * 0.6 - 0.3, next: t + 900 + Math.random() * 1400 }; }
      const atYou = p > 0.7;
      Object.assign(w, { yaw: atYou ? 0 : this.wander.x * 0.4, gx: atYou ? 0 : this.wander.x, gy: atYou ? 0 : this.wander.y, smile: atYou ? 0.6 : 0.25 });
    } else if (act === 'think') {
      Object.assign(w, { pitch: -0.12, yaw: 0.16, roll: 0.05, lid: 0.12, smile: 0.05, browIn: 0.5, browOut: 0.35, pucker: 0.8,
                         lx: -0.16, ly: 0.82, gx: 0.6 + 0.2 * Math.sin(t / 900), gy: -0.8 });
    } else if (act === 'listen') {
      Object.assign(w, { lean: 1, smile: 0.4, browIn: 0.35, browOut: 0.3, pitch: 0.08 + 0.05 * Math.sin(t / 700) * this.mic, gx: 0, gy: 0 });
    } else if (act === 'speak') {
      const beat = this.mouth;
      Object.assign(w, { smile: 0.3, browIn: 0.15 + 0.3 * beat, browOut: 0.2 * beat, roll: 0.02 * Math.sin(t / 430), gx: 0, gy: 0 });
      if (watching) {       // teaching at the board: turn toward it and point
        const s = this.look.x >= 0 ? 1 : -1;
        Object.assign(w, { yaw: 0.5 * s, gx: this.look.x * 1.6, gy: this.look.y * 1.2 });
        if (s > 0) Object.assign(w, { rx: this.teaching ? 1.62 : 1.25, ry: 0.9 + 0.5 * this.look.y }); else Object.assign(w, { lx: -1.25, ly: 0.95 + 0.25 * this.look.y });
      } else Object.assign(w, { rx: 0.72 + 0.06 * Math.sin(t / 380), ry: 1.62 - 0.16 * beat });   // talking with one hand
    } else Object.assign(w, { smile: 0.55, browIn: 0.12 });                                          // attend: looking at you
    if (waving) Object.assign(w, { rx: 0.98 + 0.16 * Math.sin(t / 95), ry: 0.42, smile: 1, yaw: 0, pitch: 0, lid: 0, gx: 0, gy: 0 });
    w.smile = clamp(w.smile + 0.5 * this.joy);

    const c = this.cur, k = clamp(dt * 5.5), kf = clamp(dt * 9);
    for (const key of ['pitch', 'yaw', 'roll', 'smile', 'browIn', 'browOut', 'pucker', 'lean']) c[key] = lerp(c[key], w[key], k);
    for (const key of ['lx', 'ly', 'rx', 'ry']) c[key] = lerp(c[key], w[key], act === 'write' ? clamp(dt * 12) : k);
    c.lid = lerp(c.lid, w.lid, kf); c.gx = lerp(c.gx, clamp(w.gx, -1, 1), kf); c.gy = lerp(c.gy, clamp(w.gy, -1, 1), kf);
    this.actNow = act;
  }

  _frame(t) {
    const dt = Math.min(0.05, (t - this._t) / 1000); this._t = t;
    if (this.w > 2 && !document.hidden) this._draw(t, dt);
    requestAnimationFrame((n) => this._frame(n));
  }

  _draw(t, dt) {
    const { ctx, u } = this, st = this.state, fem = this.gender === 'female';
    const tone = TONE[st] || TONE.idle;
    for (let i = 0; i < 3; i++) this.color[i] = lerp(this.color[i], tone[i], clamp(dt * 5));
    const col = this.color;
    const speaking = st === 'speaking';
    const v = speaking ? clamp(this._level(this.voice) * 5.5) : 0;
    this.mouth = v > this.mouth ? lerp(this.mouth, v, clamp(dt * 30)) : lerp(this.mouth, v, clamp(dt * 14));
    this.wide = lerp(this.wide, speaking && v > 0.04 ? this._brightness(this.voice) : 0.5, clamp(dt * 12));
    this.mic = lerp(this.mic, st === 'listening' ? clamp(this._level(this.micAn) * 9) : 0, clamp(dt * 12));
    this.joy = Math.max(0, this.joy - dt * 0.4);
    this.nextBlink -= dt * 1000;
    if (this.nextBlink < 0) { this.blink = 1; this.nextBlink = 2200 + Math.random() * 3800; }
    this.blink = Math.max(0, this.blink - dt * 7);
    this._plan(t, dt);
    const c = this.cur, breathe = this.reduced ? 0 : Math.sin(t / 1700);
    const deskY = 2.1 * u, lean = 1 + 0.025 * c.lean;

    ctx.clearRect(0, 0, this.w, this.h);
    ctx.save();
    ctx.translate(this.cx, this.cy);
    ctx.scale(lean, lean);

    // A soft halo in the state colour, and listening rings.
    const halo = ctx.createRadialGradient(0, 0.2 * u, u * 0.5, 0, 0.2 * u, u * 2.1);
    const pulse = st === 'listening' ? 0.35 + this.mic * 0.8 : speaking ? 0.3 + this.mouth * 0.4 : st === 'thinking' || st === 'hearing' ? 0.4 + 0.2 * Math.sin(t / 260) : 0.22;
    halo.addColorStop(0, rgba(col, 0.16 * pulse + 0.04)); halo.addColorStop(1, rgba(col, 0));
    ctx.fillStyle = halo; ctx.beginPath(); ctx.arc(0, 0.2 * u, u * 2.1, 0, 7); ctx.fill();
    if (st === 'listening') for (let i = 0; i < 3; i++) {
      const ph = ((t / 1600) + i / 3) % 1;
      ctx.strokeStyle = rgba(col, (1 - ph) * (0.12 + 0.45 * this.mic)); ctx.lineWidth = 2;
      ctx.beginPath(); ctx.ellipse(0, 0, u * (0.85 + ph * 0.5), u * (0.95 + ph * 0.5), 0, 0, 7); ctx.stroke();
    }

    // ---- chair
    if (!this.teaching) {
    ctx.fillStyle = '#475569';
    ctx.beginPath(); ctx.roundRect(-0.98 * u, 0.62 * u, 1.96 * u, 1.9 * u, 0.3 * u); ctx.fill();
    ctx.fillStyle = 'rgba(255,255,255,0.07)'; ctx.beginPath(); ctx.roundRect(-0.9 * u, 0.7 * u, 1.8 * u, 0.5 * u, 0.25 * u); ctx.fill();
    }

    // ---- torso: white coat over scrubs (her) or shirt and tie (him)
    const by = breathe * u * 0.008;
    ctx.save(); ctx.translate(c.yaw * u * 0.02, by);
    ctx.beginPath();
    ctx.moveTo(-1.3 * u, (this.teaching ? 4.4 : 2.6) * u);
    ctx.bezierCurveTo(-1.32 * u, 1.5 * u, -1.1 * u, 1.08 * u, -0.36 * u, 0.94 * u);
    ctx.lineTo(0.36 * u, 0.94 * u);
    ctx.bezierCurveTo(1.1 * u, 1.08 * u, 1.32 * u, 1.5 * u, 1.3 * u, (this.teaching ? 4.4 : 2.6) * u);
    ctx.closePath();
    const coat = ctx.createLinearGradient(-1.2 * u, 0, 1.2 * u, 0);
    coat.addColorStop(0, '#e9eef6'); coat.addColorStop(0.3, '#ffffff'); coat.addColorStop(0.75, '#fbfcfe'); coat.addColorStop(1, '#e3e9f2');
    ctx.fillStyle = coat; ctx.fill(); ctx.strokeStyle = '#bcc8da'; ctx.lineWidth = 1.4; ctx.stroke();
    ctx.beginPath(); ctx.moveTo(-0.3 * u, 0.94 * u); ctx.lineTo(0, 1.52 * u); ctx.lineTo(0.3 * u, 0.94 * u); ctx.closePath();
    ctx.fillStyle = fem ? '#12998f' : '#d5e3f6'; ctx.fill();
    if (!fem) {
      ctx.fillStyle = '#1f3a61'; ctx.beginPath(); ctx.moveTo(-0.055 * u, 0.97 * u); ctx.lineTo(0.055 * u, 0.97 * u); ctx.lineTo(0.085 * u, 1.34 * u); ctx.lineTo(0, 1.47 * u); ctx.lineTo(-0.085 * u, 1.34 * u); ctx.closePath(); ctx.fill();
      ctx.strokeStyle = '#b9c9e0'; ctx.lineWidth = 1.2; ctx.beginPath(); ctx.moveTo(-0.3 * u, 0.94 * u); ctx.lineTo(-0.12 * u, 1.12 * u); ctx.lineTo(0, 0.98 * u); ctx.lineTo(0.12 * u, 1.12 * u); ctx.lineTo(0.3 * u, 0.94 * u); ctx.stroke();
    }
    ctx.strokeStyle = '#bcc8da'; ctx.lineWidth = 1.4;                                  // lapels and a soft fold
    ctx.beginPath(); ctx.moveTo(-0.36 * u, 0.94 * u); ctx.lineTo(-0.54 * u, 1.36 * u); ctx.lineTo(-0.1 * u, 1.9 * u);
    ctx.moveTo(0.36 * u, 0.94 * u); ctx.lineTo(0.54 * u, 1.36 * u); ctx.lineTo(0.1 * u, 1.9 * u); ctx.stroke();
    ctx.fillStyle = '#ffffff'; ctx.strokeStyle = '#bcc8da';                             // name badge
    ctx.beginPath(); ctx.roundRect(0.56 * u, 1.48 * u, 0.3 * u, 0.2 * u, 0.02 * u); ctx.fill(); ctx.stroke();
    ctx.fillStyle = rgba(col, 0.9); ctx.fillRect(0.58 * u, 1.5 * u, 0.26 * u, 0.05 * u);
    ctx.fillStyle = '#94a3b8'; ctx.fillRect(0.6 * u, 1.59 * u, 0.2 * u, 0.018 * u); ctx.fillRect(0.6 * u, 1.63 * u, 0.14 * u, 0.018 * u);
    ctx.strokeStyle = '#2f3b4d'; ctx.lineWidth = Math.max(2, 0.036 * u); ctx.lineCap = 'round';   // stethoscope
    ctx.beginPath(); ctx.moveTo(-0.39 * u, 0.98 * u); ctx.bezierCurveTo(-0.38 * u, 1.56 * u, 0.38 * u, 1.56 * u, 0.39 * u, 0.98 * u); ctx.stroke();
    ctx.beginPath(); ctx.moveTo(0, 1.42 * u); ctx.lineTo(0, 1.66 * u); ctx.stroke();
    const disc = ctx.createRadialGradient(-0.02 * u, 1.72 * u, 0, 0, 1.74 * u, 0.09 * u);
    disc.addColorStop(0, '#f1f5f9'); disc.addColorStop(1, '#94a3b8');
    ctx.fillStyle = disc; ctx.strokeStyle = '#2f3b4d'; ctx.lineWidth = 1.6; ctx.beginPath(); ctx.arc(0, 1.74 * u, 0.085 * u, 0, 7); ctx.fill(); ctx.stroke();
    ctx.restore();

    // ---- neck (with the shadow the jaw casts on it)
    const hx = c.yaw * 0.07 * u, hy = c.pitch * 0.06 * u + by;
    const neck = ctx.createLinearGradient(0, 0.5 * u, 0, 1.02 * u);
    neck.addColorStop(0, '#c48c66'); neck.addColorStop(0.5, SKIN.shade); neck.addColorStop(1, SKIN.mid);
    ctx.fillStyle = neck; ctx.beginPath(); ctx.moveTo(-0.2 * u + hx * 0.5, 0.5 * u); ctx.lineTo(0.2 * u + hx * 0.5, 0.5 * u); ctx.lineTo(0.24 * u, 1.0 * u); ctx.quadraticCurveTo(0, 1.1 * u, -0.24 * u, 1.0 * u); ctx.closePath(); ctx.fill();

    // ---- head
    ctx.save();
    ctx.translate(hx, hy); ctx.rotate(c.roll + c.yaw * 0.03);
    this._head(ctx, u, c, fem, t);
    ctx.restore();

    // ---- desk and the things on it
    if (!this.teaching) {
    const desk = ctx.createLinearGradient(0, deskY, 0, deskY + 0.9 * u);
    desk.addColorStop(0, '#f6f1e9'); desk.addColorStop(0.12, '#e7ded0'); desk.addColorStop(1, '#d8cdbb');
    ctx.fillStyle = desk; ctx.fillRect(-this.w, deskY, this.w * 2, this.h);
    ctx.fillStyle = 'rgba(60,40,20,0.10)'; ctx.fillRect(-this.w, deskY, this.w * 2, 0.03 * u);
    ctx.save(); ctx.translate(-0.12 * u, deskY + 0.2 * u); ctx.rotate(-0.06);                       // clipboard with notes
    ctx.fillStyle = '#8b6b4a'; ctx.beginPath(); ctx.roundRect(-0.52 * u, -0.1 * u, 1.04 * u, 0.42 * u, 0.03 * u); ctx.fill();
    ctx.fillStyle = '#ffffff'; ctx.fillRect(-0.47 * u, -0.07 * u, 0.94 * u, 0.36 * u);
    ctx.strokeStyle = '#9aa7ba'; ctx.lineWidth = 1;
    const written = this.actNow === 'write' ? (t / 2600) % 1 : 1;
    for (let i = 0; i < 4; i++) { ctx.beginPath(); ctx.moveTo(-0.42 * u, (-0.02 + i * 0.075) * u); ctx.lineTo((-0.42 + 0.84 * (i === 3 ? written : 1)) * u, (-0.02 + i * 0.075) * u); ctx.stroke(); }
    ctx.fillStyle = '#64748b'; ctx.beginPath(); ctx.roundRect(-0.12 * u, -0.13 * u, 0.24 * u, 0.06 * u, 0.02 * u); ctx.fill();
    ctx.restore();
    if (this.hold !== 'mug') this._mug(ctx, 1.02 * u, deskY - 0.02 * u, u);
    if (this.hold !== 'tablet') {                                                                   // tablet lying on the desk
      ctx.save(); ctx.translate(-1.0 * u, deskY + 0.16 * u); ctx.rotate(0.1);
      ctx.fillStyle = '#1e293b'; ctx.beginPath(); ctx.roundRect(-0.3 * u, -0.08 * u, 0.6 * u, 0.2 * u, 0.03 * u); ctx.fill();
      ctx.fillStyle = '#334155'; ctx.fillRect(-0.27 * u, -0.06 * u, 0.54 * u, 0.15 * u);
      ctx.restore();
    }

    }

    // ---- arms and hands (in front of everything)
    this._arm(ctx, u, -1, c.lx * u, c.ly * u, t);
    this._arm(ctx, u, 1, c.rx * u, c.ry * u, t);

    if (st === 'asleep') {
      ctx.font = `700 ${0.13 * u}px ui-sans-serif, system-ui, sans-serif`;
      for (let i = 0; i < 3; i++) { const ph = ((t / 3200) + i / 3) % 1; ctx.fillStyle = rgba(col, (1 - ph) * 0.8); ctx.fillText('z', 0.62 * u + ph * 0.3 * u, -0.3 * u - ph * 0.5 * u); }
    }
    ctx.restore();
  }

  _mug(ctx, x, y, u) {
    ctx.save(); ctx.translate(x, y);
    ctx.strokeStyle = '#0f766e'; ctx.lineWidth = 0.045 * u; ctx.beginPath(); ctx.arc(0.15 * u, -0.1 * u, 0.075 * u, -1.3, 1.3); ctx.stroke();
    const g = ctx.createLinearGradient(-0.14 * u, 0, 0.14 * u, 0);
    g.addColorStop(0, '#0f766e'); g.addColorStop(0.4, '#14b8a6'); g.addColorStop(1, '#0d6a63');
    ctx.fillStyle = g; ctx.beginPath(); ctx.roundRect(-0.14 * u, -0.24 * u, 0.28 * u, 0.28 * u, 0.03 * u); ctx.fill();
    ctx.fillStyle = '#3b2415'; ctx.beginPath(); ctx.ellipse(0, -0.235 * u, 0.125 * u, 0.028 * u, 0, 0, 7); ctx.fill();
    ctx.restore();
  }

  // Two-bone arm: shoulder → elbow → hand, with a coat sleeve, cuff, hand and whatever it holds.
  _arm(ctx, u, side, tx, ty, t) {
    const sx = side * 0.98 * u, sy = 1.2 * u;
    let dx = tx - sx, dy = ty - sy, d = Math.hypot(dx, dy);
    // A hand close to the body means the arm points toward the viewer, so it looks shorter (foreshortening).
    const f = clamp(d / (1.78 * u) * 1.3, 0.6, 1), a = 0.92 * u * f, b = 0.86 * u * f;
    const reach = clamp(d, Math.abs(a - b) + 1, a + b - 1);
    if (d > 0) { dx *= reach / d; dy *= reach / d; }
    const base = Math.atan2(dy, dx), off = Math.acos(clamp((a * a + reach * reach - b * b) / (2 * a * reach), -1, 1));
    // Of the two possible elbow positions, take the one away from the body.
    const e1 = [sx + a * Math.cos(base - off), sy + a * Math.sin(base - off)], e2 = [sx + a * Math.cos(base + off), sy + a * Math.sin(base + off)];
    const [ex, ey] = side * e1[0] + 0.3 * e1[1] > side * e2[0] + 0.3 * e2[1] ? e1 : e2, hx = sx + dx, hy = sy + dy;
    ctx.lineCap = 'round'; ctx.lineJoin = 'round';
    for (const [w, colr] of [[0.31 * u, '#b4c1d4'], [0.31 * u - 2.6, '#fbfcfe']]) {
      ctx.strokeStyle = colr; ctx.lineWidth = w;
      ctx.beginPath(); ctx.moveTo(sx, sy); ctx.lineTo(ex, ey); ctx.stroke();
      ctx.lineWidth = w * 0.84; ctx.beginPath(); ctx.moveTo(ex, ey); ctx.lineTo(hx - (hx - ex) * 0.16, hy - (hy - ey) * 0.16); ctx.stroke();
    }
    const fa = Math.atan2(hy - ey, hx - ex);
    ctx.save(); ctx.translate(hx, hy); ctx.rotate(fa);
    ctx.fillStyle = '#eef2f8'; ctx.strokeStyle = '#bcc8da'; ctx.lineWidth = 1.2;             // cuff
    ctx.beginPath(); ctx.roundRect(-0.27 * u, -0.155 * u, 0.12 * u, 0.31 * u, 0.03 * u); ctx.fill(); ctx.stroke();
    if (this.hold === 'tablet' && side === 1) {                                              // tablet held up to read
      ctx.save(); ctx.rotate(-fa + 0.1);
      ctx.fillStyle = '#1e293b'; ctx.beginPath(); ctx.roundRect(-0.28 * u, -0.62 * u, 0.62 * u, 0.8 * u, 0.04 * u); ctx.fill();
      const scr = ctx.createLinearGradient(0, -0.6 * u, 0, 0.15 * u); scr.addColorStop(0, '#e0f2fe'); scr.addColorStop(1, '#bae6fd');
      ctx.fillStyle = scr; ctx.fillRect(-0.24 * u, -0.57 * u, 0.54 * u, 0.7 * u);
      ctx.fillStyle = '#64748b'; for (let i = 0; i < 6; i++) ctx.fillRect(-0.2 * u, (-0.5 + i * 0.1) * u, (0.3 + 0.16 * ((i * 7) % 3) / 2) * u, 0.022 * u);
      ctx.restore();
    }
    if (this.hold === 'mug' && side === 1) { ctx.save(); ctx.rotate(-fa); this._mug(ctx, -0.02 * u, 0.1 * u, u); ctx.restore(); }
    const palm = ctx.createRadialGradient(-0.02 * u, -0.03 * u, 0, 0, 0, 0.19 * u);           // hand
    palm.addColorStop(0, SKIN.light); palm.addColorStop(1, SKIN.shade);
    ctx.fillStyle = palm; ctx.strokeStyle = SKIN.line; ctx.lineWidth = 1;
    ctx.beginPath(); ctx.ellipse(-0.01 * u, 0, 0.19 * u, 0.145 * u, 0, 0, 7); ctx.fill(); ctx.stroke();
    ctx.beginPath(); ctx.ellipse(-0.06 * u, -side * 0.12 * u, 0.085 * u, 0.05 * u, -side * 0.5, 0, 7); ctx.fill(); ctx.stroke();     // thumb
    ctx.strokeStyle = 'rgba(150,95,60,0.45)'; ctx.lineWidth = 1;                              // knuckle lines
    for (const k of [-0.05, 0.01, 0.07]) { ctx.beginPath(); ctx.moveTo(0.06 * u, k * u); ctx.lineTo(0.14 * u, k * u * 0.9); ctx.stroke(); }
    if (this.hold === 'marker' && side === 1) {                                              // whiteboard marker
      ctx.strokeStyle = '#0f172a'; ctx.lineWidth = Math.max(4, 0.07 * u); ctx.beginPath(); ctx.moveTo(-0.06 * u, 0.02 * u); ctx.lineTo(0.3 * u, -0.03 * u); ctx.stroke();
      ctx.strokeStyle = '#0d9488'; ctx.beginPath(); ctx.moveTo(0.3 * u, -0.03 * u); ctx.lineTo(0.38 * u, -0.04 * u); ctx.stroke();
    }
    if (this.hold === 'pen' && side === -1) {
      ctx.strokeStyle = '#1d4ed8'; ctx.lineWidth = Math.max(2, 0.035 * u); ctx.beginPath(); ctx.moveTo(0.02 * u, -0.2 * u); ctx.lineTo(0.2 * u, 0.12 * u); ctx.stroke();
      ctx.fillStyle = '#0f172a'; ctx.beginPath(); ctx.arc(0.2 * u, 0.12 * u, 0.014 * u, 0, 7); ctx.fill();
    }
    ctx.restore();
  }

  _head(ctx, u, c, fem, t) {
    const fx = c.yaw * 0.11 * u, fy = c.pitch * 0.1 * u, sq = 1 - 0.07 * Math.abs(c.pitch);   // features slide over the skull as it turns
    const jaw = fem ? 0.2 : 0.26, cheek = fem ? 0.5 : 0.53;
    const face = () => {
      ctx.beginPath();
      ctx.moveTo(0, -0.7 * u);
      ctx.bezierCurveTo(0.42 * u, -0.72 * u, 0.6 * u, -0.4 * u, 0.58 * u, -0.06 * u);
      ctx.bezierCurveTo(0.57 * u, 0.26 * u, cheek * u, 0.5 * u, jaw * u + fx * 0.3, 0.68 * u);
      ctx.bezierCurveTo(0.1 * u + fx * 0.4, 0.76 * u, -0.1 * u + fx * 0.4, 0.76 * u, -jaw * u + fx * 0.3, 0.68 * u);
      ctx.bezierCurveTo(-cheek * u, 0.5 * u, -0.57 * u, 0.26 * u, -0.58 * u, -0.06 * u);
      ctx.bezierCurveTo(-0.6 * u, -0.4 * u, -0.42 * u, -0.72 * u, 0, -0.7 * u);
      ctx.closePath();
    };
    const hairGrad = (x0, y0, x1, y1) => { const g = ctx.createLinearGradient(x0, y0, x1, y1); g.addColorStop(0, HAIR.mid); g.addColorStop(0.5, HAIR.dark); g.addColorStop(1, HAIR.mid); return g; };

    if (fem) {                                                     // long hair behind the head and shoulders
      ctx.fillStyle = hairGrad(-0.8 * u, 0, 0.8 * u, 0);
      ctx.beginPath(); ctx.moveTo(0, -0.84 * u);
      ctx.bezierCurveTo(0.7 * u, -0.86 * u, 0.86 * u, -0.1 * u, 0.82 * u, 0.6 * u);
      ctx.bezierCurveTo(0.8 * u, 1.0 * u, 0.6 * u, 1.18 * u, 0.4 * u, 1.1 * u);
      ctx.lineTo(-0.4 * u, 1.1 * u);
      ctx.bezierCurveTo(-0.6 * u, 1.18 * u, -0.8 * u, 1.0 * u, -0.82 * u, 0.6 * u);
      ctx.bezierCurveTo(-0.86 * u, -0.1 * u, -0.7 * u, -0.86 * u, 0, -0.84 * u); ctx.fill();
    }
    for (const s of [-1, 1]) {                                     // ears
      const ex = s * (0.585 * u) - fx * 0.5;
      ctx.fillStyle = SKIN.shade; ctx.strokeStyle = SKIN.line; ctx.lineWidth = 1;
      ctx.beginPath(); ctx.ellipse(ex, 0.12 * u + fy * 0.3, 0.07 * u * (1 - s * c.yaw * 0.5), 0.13 * u, 0, 0, 7); ctx.fill(); ctx.stroke();
      ctx.strokeStyle = 'rgba(150,95,60,0.5)'; ctx.beginPath(); ctx.ellipse(ex, 0.12 * u + fy * 0.3, 0.03 * u, 0.07 * u, 0, -1.2, 1.6); ctx.stroke();
      if (fem) { ctx.fillStyle = '#e2e8f0'; ctx.beginPath(); ctx.arc(ex, 0.27 * u + fy * 0.3, 0.02 * u, 0, 7); ctx.fill(); }
    }
    face();
    const skin = ctx.createRadialGradient(-0.12 * u + fx, -0.1 * u, 0.05 * u, fx * 0.5, 0.05 * u, 0.85 * u);
    skin.addColorStop(0, SKIN.light); skin.addColorStop(0.6, SKIN.mid); skin.addColorStop(1, SKIN.shade);
    ctx.fillStyle = skin; ctx.fill(); ctx.strokeStyle = SKIN.line; ctx.lineWidth = 1.2; ctx.stroke();

    ctx.save(); face(); ctx.clip();
    const side = ctx.createLinearGradient(-0.6 * u, 0, 0.6 * u, 0);                            // light from the upper left
    side.addColorStop(0, 'rgba(255,240,225,0.10)'); side.addColorStop(0.55, 'rgba(0,0,0,0)'); side.addColorStop(1, 'rgba(120,70,40,0.20)');
    ctx.fillStyle = side; ctx.fillRect(-u, -u, 2 * u, 2 * u);
    const chin = ctx.createLinearGradient(0, 0.5 * u, 0, 0.78 * u); chin.addColorStop(0, 'rgba(120,70,40,0)'); chin.addColorStop(1, 'rgba(120,70,40,0.16)');
    ctx.fillStyle = chin; ctx.fillRect(-u, 0.5 * u, 2 * u, 0.3 * u);
    if (!fem) {                                                                                   // beard shadow
      const st = ctx.createLinearGradient(0, 0.3 * u, 0, 0.76 * u); st.addColorStop(0, 'rgba(60,45,40,0)'); st.addColorStop(1, 'rgba(60,45,40,0.22)');
      ctx.fillStyle = st; ctx.fillRect(-u, 0.3 * u, 2 * u, 0.5 * u);
    }
    for (const s of [-1, 1]) {                                                                    // cheeks
      const bx = s * 0.33 * u + fx, byy = (0.36 + 0.02 * c.smile) * u * sq + fy;
      const b = ctx.createRadialGradient(bx, byy, 0, bx, byy, 0.17 * u);
      b.addColorStop(0, `rgba(232,120,110,${(fem ? 0.20 : 0.09) + 0.10 * c.smile})`); b.addColorStop(1, 'rgba(232,120,110,0)');
      ctx.fillStyle = b; ctx.beginPath(); ctx.arc(bx, byy, 0.17 * u, 0, 7); ctx.fill();
    }
    ctx.restore();

    // hair on top, with a hairline that shows more crown when the head tips down
    const hl = (-0.36 + 0.16 * c.pitch) * u;
    ctx.fillStyle = hairGrad(-0.6 * u, -0.8 * u, 0.6 * u, -0.2 * u);
    ctx.beginPath();
    if (fem) {
      ctx.moveTo(-0.62 * u, 0.3 * u);
      ctx.bezierCurveTo(-0.7 * u, -0.5 * u, -0.4 * u, -0.9 * u, 0.04 * u, -0.86 * u);
      ctx.bezierCurveTo(0.46 * u, -0.9 * u, 0.72 * u, -0.5 * u, 0.62 * u, 0.3 * u);
      ctx.bezierCurveTo(0.6 * u, -0.1 * u, 0.5 * u, hl - 0.02 * u, 0.2 * u, hl - 0.1 * u);
      ctx.bezierCurveTo(-0.05 * u, hl - 0.2 * u, -0.2 * u, hl - 0.16 * u, -0.26 * u, hl - 0.22 * u);        // side parting
      ctx.bezierCurveTo(-0.3 * u, hl + 0.05 * u, -0.52 * u, hl + 0.12 * u, -0.62 * u, 0.3 * u);
    } else {
      ctx.moveTo(-0.6 * u, 0.02 * u);
      ctx.bezierCurveTo(-0.68 * u, -0.5 * u, -0.4 * u, -0.88 * u, 0, -0.85 * u);
      ctx.bezierCurveTo(0.4 * u, -0.88 * u, 0.68 * u, -0.5 * u, 0.6 * u, 0.02 * u);
      ctx.bezierCurveTo(0.57 * u, -0.2 * u, 0.5 * u, hl, 0.3 * u, hl - 0.04 * u);
      ctx.bezierCurveTo(0.1 * u, hl - 0.12 * u, -0.2 * u, hl - 0.1 * u, -0.36 * u, hl);
      ctx.bezierCurveTo(-0.5 * u, hl + 0.02 * u, -0.56 * u, -0.2 * u, -0.6 * u, 0.02 * u);
    }
    ctx.closePath(); ctx.fill();
    ctx.strokeStyle = 'rgba(140,100,75,0.55)'; ctx.lineWidth = 1.1;                             // strands catching the light
    for (let i = 0; i < 7; i++) {
      const a0 = -0.42 + i * 0.13;
      ctx.beginPath(); ctx.moveTo(a0 * u, -0.8 * u + Math.abs(a0) * 0.25 * u);
      ctx.quadraticCurveTo((a0 + (fem ? 0.2 : 0.06)) * u, -0.62 * u, (a0 * 1.25 + (fem ? 0.18 : 0)) * u, hl - 0.06 * u); ctx.stroke();
    }

    // ---- features
    ctx.save(); ctx.translate(fx, fy); ctx.scale(1, sq);
    const open = clamp(1 - c.lid) * (1 - this.blink), smile = c.smile, happy = this.joy > 0.6;
    const squint = clamp(smile - 0.55) * 0.5;
    for (const s of [-1, 1]) {
      const ex = s * 0.24 * u, ey = 0.05 * u, ew = 0.128 * u, eh = 0.072 * u;
      ctx.save(); ctx.translate(ex, ey);
      const eyeShape = () => { ctx.beginPath(); ctx.moveTo(-ew, 0.008 * u); ctx.quadraticCurveTo(-s * 0.02 * u, -eh * 1.5, ew, 0.004 * u); ctx.quadraticCurveTo(0, eh * 1.15, -ew, 0.008 * u); ctx.closePath(); };
      const sock = ctx.createRadialGradient(0, -0.02 * u, 0, 0, 0, 0.2 * u);                 // the socket is slightly in shadow
      sock.addColorStop(0, 'rgba(120,70,45,0.16)'); sock.addColorStop(1, 'rgba(120,70,45,0)');
      ctx.fillStyle = sock; ctx.beginPath(); ctx.arc(0, -0.01 * u, 0.2 * u, 0, 7); ctx.fill();
      if (open < 0.12 || happy) {
        ctx.strokeStyle = HAIR.dark; ctx.lineWidth = Math.max(1.8, 0.022 * u); ctx.lineCap = 'round';
        ctx.beginPath(); ctx.moveTo(-ew, 0); ctx.quadraticCurveTo(0, (happy ? -1 : 1) * 0.045 * u, ew, 0); ctx.stroke();
      } else {
        eyeShape();
        const white = ctx.createLinearGradient(0, -eh, 0, eh); white.addColorStop(0, '#d9dde5'); white.addColorStop(0.45, '#ffffff'); white.addColorStop(1, '#eef0f4');
        ctx.fillStyle = white; ctx.fill();
        ctx.save(); eyeShape(); ctx.clip();
        const px = c.gx * ew * 0.48, py = c.gy * eh * 0.5 - 0.004 * u, ir = 0.058 * u;
        const iris = ctx.createRadialGradient(px, py, ir * 0.15, px, py, ir);
        iris.addColorStop(0, '#8a5a35'); iris.addColorStop(0.55, '#5b3a22'); iris.addColorStop(0.92, '#2c1a10'); iris.addColorStop(1, '#1a0f09');
        ctx.fillStyle = iris; ctx.beginPath(); ctx.arc(px, py, ir, 0, 7); ctx.fill();
        ctx.fillStyle = '#07090d'; ctx.beginPath(); ctx.arc(px, py, ir * (this.state === 'listening' ? 0.48 : 0.42), 0, 7); ctx.fill();
        ctx.fillStyle = 'rgba(255,255,255,0.95)'; ctx.beginPath(); ctx.arc(px - ir * 0.35, py - ir * 0.4, ir * 0.2, 0, 7); ctx.fill();
        ctx.fillStyle = 'rgba(255,255,255,0.5)'; ctx.beginPath(); ctx.arc(px + ir * 0.3, py + ir * 0.35, ir * 0.1, 0, 7); ctx.fill();
        const lidY = -eh * 1.5 + (1 - open) * eh * 2.3 + squint * eh;                            // upper lid comes down over the eye
        ctx.fillStyle = SKIN.mid; ctx.fillRect(-ew * 1.2, -eh * 2.2, ew * 2.4, lidY + eh * 2.2 - eh * 0.75);
        ctx.fillStyle = 'rgba(60,35,20,0.20)'; ctx.fillRect(-ew * 1.2, lidY - eh * 0.75, ew * 2.4, eh * 0.4);
        if (squint > 0.01) { ctx.fillStyle = SKIN.mid; ctx.fillRect(-ew * 1.2, eh * (1.1 - squint * 1.4), ew * 2.4, eh); }
        ctx.restore();
        ctx.strokeStyle = HAIR.dark; ctx.lineWidth = Math.max(1.6, (fem ? 0.026 : 0.019) * u); ctx.lineCap = 'round';     // lash line
        const top = -eh * 1.5 * open + (1 - open) * eh * 0.5;
        ctx.beginPath(); ctx.moveTo(-ew, 0.008 * u); ctx.quadraticCurveTo(-s * 0.02 * u, top * 1.02 + squint * eh * 0.6, ew, 0.004 * u); ctx.stroke();
        if (fem) { ctx.lineWidth = Math.max(1.2, 0.015 * u); ctx.beginPath(); ctx.moveTo(s * ew, 0.004 * u); ctx.lineTo(s * (ew + 0.03 * u), -0.03 * u); ctx.moveTo(s * ew * 0.8, top * 0.45); ctx.lineTo(s * (ew * 0.92 + 0.02 * u), top * 0.45 - 0.035 * u); ctx.stroke(); }
        ctx.strokeStyle = 'rgba(150,95,60,0.45)'; ctx.lineWidth = 1;                                                       // lower lid and crease
        ctx.beginPath(); ctx.moveTo(-ew * 0.9, 0.012 * u); ctx.quadraticCurveTo(0, eh * 1.2, ew * 0.9, 0.01 * u); ctx.stroke();
        ctx.beginPath(); ctx.moveTo(-ew * 0.85, -eh * 0.9); ctx.quadraticCurveTo(-s * 0.02 * u, -eh * 2.15, ew * 0.9, -eh * 0.7); ctx.stroke();
      }
      ctx.restore();
      // eyebrow: a tapered shape whose inner and outer ends move with the expression
      const inner = -c.browIn * 0.05 * u, outer = -c.browOut * 0.04 * u + (s > 0 && this.actNow === 'think' ? -0.03 * u : 0);
      const bx0 = ex - s * 0.13 * u, bx1 = ex + s * 0.15 * u, byy = ey - 0.155 * u, th = (fem ? 0.022 : 0.036) * u;
      ctx.fillStyle = HAIR.dark;
      ctx.beginPath(); ctx.moveTo(bx0, byy + inner + th); ctx.quadraticCurveTo(ex, byy - 0.05 * u + (inner + outer) / 2, bx1, byy + 0.02 * u + outer);
      ctx.quadraticCurveTo(ex, byy - 0.05 * u + (inner + outer) / 2 + th * 1.5, bx0, byy + inner + th * 2.1); ctx.closePath(); ctx.fill();
    }

    // nose: a shaded bridge, the tip, and nostrils
    const ny = 0.3 * u, nx = c.yaw * 0.035 * u;
    const bridge = ctx.createLinearGradient(-0.07 * u, 0, 0.09 * u, 0); bridge.addColorStop(0, 'rgba(255,235,215,0.30)'); bridge.addColorStop(0.5, 'rgba(0,0,0,0)'); bridge.addColorStop(1, 'rgba(130,80,50,0.22)');
    ctx.fillStyle = bridge; ctx.beginPath(); ctx.moveTo(-0.035 * u, 0.02 * u); ctx.quadraticCurveTo(-0.06 * u + nx, ny - 0.06 * u, -0.1 * u + nx, ny); ctx.lineTo(0.1 * u + nx, ny); ctx.quadraticCurveTo(0.06 * u + nx, ny - 0.06 * u, 0.035 * u, 0.02 * u); ctx.closePath(); ctx.fill();
    ctx.strokeStyle = SKIN.line; ctx.lineWidth = Math.max(1.3, 0.014 * u); ctx.lineCap = 'round';
    ctx.beginPath(); ctx.moveTo(-0.1 * u + nx, ny - 0.035 * u); ctx.quadraticCurveTo(-0.115 * u + nx, ny + 0.02 * u, -0.06 * u + nx, ny + 0.022 * u);
    ctx.quadraticCurveTo(nx, ny + 0.055 * u, 0.06 * u + nx, ny + 0.022 * u); ctx.quadraticCurveTo(0.115 * u + nx, ny + 0.02 * u, 0.1 * u + nx, ny - 0.035 * u); ctx.stroke();
    ctx.fillStyle = 'rgba(90,50,30,0.55)';
    for (const s of [-1, 1]) { ctx.beginPath(); ctx.ellipse(s * 0.045 * u + nx, ny + 0.022 * u, 0.02 * u, 0.01 * u, s * 0.3, 0, 7); ctx.fill(); }
    ctx.fillStyle = 'rgba(255,245,235,0.35)'; ctx.beginPath(); ctx.ellipse(nx - 0.01 * u, ny - 0.03 * u, 0.03 * u, 0.02 * u, 0, 0, 7); ctx.fill();

    // mouth: lips with a cupid's bow; opens with loudness, widens or rounds with the sound; purses when thinking
    const o = this.mouth, my = 0.485 * u;
    const mw = u * (0.15 + 0.035 * smile) * (o > 0.05 ? 0.78 + 0.42 * this.wide : 1) * (1 - 0.3 * c.pucker);
    const depth = o * (0.15 - 0.04 * this.wide) * u, lift = (smile - 0.25) * 0.05 * u, mx = c.pucker * 0.03 * u;
    const lipTop = fem ? '#c2495f' : '#b06a68', lipLow = fem ? '#d4627a' : '#bf7c78', th = (fem ? 0.04 : 0.03) * u * (1 + 0.5 * c.pucker);
    ctx.save(); ctx.translate(mx, my);
    if (smile > (fem ? 0.85 : 0.6)) {                                                          // smile lines
      ctx.strokeStyle = 'rgba(150,95,60,0.35)'; ctx.lineWidth = 1;
      for (const s of [-1, 1]) { ctx.beginPath(); ctx.moveTo(s * (mw + 0.05 * u), -0.1 * u); ctx.quadraticCurveTo(s * (mw + 0.09 * u), -0.01 * u, s * (mw + 0.04 * u), 0.06 * u); ctx.stroke(); }
    }
    if (depth > 0.012 * u) {                                                                   // open: teeth and tongue inside
      ctx.beginPath(); ctx.moveTo(-mw, -lift); ctx.quadraticCurveTo(0, -0.02 * u - depth * 0.1, mw, -lift); ctx.bezierCurveTo(mw * 0.7, depth * 1.25, -mw * 0.7, depth * 1.25, -mw, -lift); ctx.closePath();
      ctx.fillStyle = '#5c1620'; ctx.fill();
      ctx.save(); ctx.clip();
      ctx.fillStyle = '#fbfbf7'; ctx.beginPath(); ctx.roundRect(-mw * 0.66, -0.03 * u - depth * 0.1, mw * 1.32, Math.min(depth * 0.42, 0.035 * u) + 0.02 * u, 0.012 * u); ctx.fill();
      if (o > 0.5) { ctx.fillStyle = '#d9707c'; ctx.beginPath(); ctx.ellipse(0, depth * 1.1, mw * 0.55, depth * 0.34, 0, 0, 7); ctx.fill(); }
      ctx.restore();
    } else if (smile > 0.72 && !c.pucker) {                                                    // a broad smile shows the teeth
      ctx.beginPath(); ctx.moveTo(-mw, -lift); ctx.quadraticCurveTo(0, lift * 0.4, mw, -lift); ctx.quadraticCurveTo(0, lift * 2.6 + 0.03 * u, -mw, -lift); ctx.closePath();
      ctx.fillStyle = '#fbfbf7'; ctx.fill();
    }
    ctx.fillStyle = lipTop;                                                                    // upper lip
    ctx.beginPath(); ctx.moveTo(-mw, -lift);
    ctx.quadraticCurveTo(-mw * 0.45, -th - depth * 0.1 - lift * 0.2, -mw * 0.14, -th * 1.05 - depth * 0.1);
    ctx.quadraticCurveTo(0, -th * 0.6 - depth * 0.1, mw * 0.14, -th * 1.05 - depth * 0.1);
    ctx.quadraticCurveTo(mw * 0.45, -th - depth * 0.1 - lift * 0.2, mw, -lift);
    ctx.quadraticCurveTo(0, lift * 0.5 - depth * 0.08 + 0.004 * u, -mw, -lift); ctx.closePath(); ctx.fill();
    const lowY = depth * 1.05 + lift * 0.5;                                                    // lower lip, fuller, with a highlight
    ctx.fillStyle = lipLow;
    ctx.beginPath(); ctx.moveTo(-mw * 0.92, -lift * 0.8 + depth * 0.25); ctx.quadraticCurveTo(0, lowY + 0.012 * u, mw * 0.92, -lift * 0.8 + depth * 0.25);
    ctx.quadraticCurveTo(0, lowY + th * 1.9, -mw * 0.92, -lift * 0.8 + depth * 0.25); ctx.closePath(); ctx.fill();
    ctx.fillStyle = 'rgba(255,255,255,0.22)'; ctx.beginPath(); ctx.ellipse(0, lowY + th * 0.75, mw * 0.3, th * 0.22, 0, 0, 7); ctx.fill();
    ctx.strokeStyle = 'rgba(110,40,45,0.7)'; ctx.lineWidth = 1.1;                              // the line between the lips
    if (depth <= 0.012 * u) { ctx.beginPath(); ctx.moveTo(-mw, -lift); ctx.quadraticCurveTo(0, lift * 0.5 + 0.004 * u, mw, -lift); ctx.stroke(); }
    ctx.restore();
    ctx.restore();
  }
}
