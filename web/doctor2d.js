// The 2D doctor: a flat-illustration tutor (Avataaars design by Pablo Stanley) dressed as an Indian
// doctor and animated live. Expression is real, not decorative: eyes, brows and mouth are swapped
// between drawn states as the doctor listens, thinks, speaks and reacts, the head nods and tilts,
// the eyes follow you, the lips follow the audio being played, and a hand waves, explains and points.
const LOOKS = {
  female: { top: 'straight01', skin: '#d6975f', hair: '#1f1410', facialHair: null, bindi: true, shirt: '#2f6fed' },
  male: { top: 'shortFlat', skin: '#cf8f58', hair: '#1f1410', facialHair: 'moustacheFancy', bindi: false, shirt: '#2f6fed' },
};
const TONE = { asleep: '#94a3b8', idle: '#1e88ff', listening: '#06b6d4', hearing: '#f59e0b', thinking: '#f59e0b', speaking: '#10b981' };
// What the face does in each situation: [eyes, brows, resting mouth]
const FACE = {
  asleep: ['closed', 'defaultNatural', 'serious'],
  idle: ['default', 'defaultNatural', 'twinkle'],
  attend: ['happy', 'raisedExcitedNatural', 'smile'],
  listen: ['default', 'raisedExcitedNatural', 'twinkle'],
  think: ['eyeRoll', 'upDownNatural', 'serious'],
  speak: ['default', 'defaultNatural', 'twinkle'],
  point: ['side', 'raisedExcitedNatural', 'twinkle'],
  wave: ['happy', 'raisedExcitedNatural', 'smile'],
  wink: ['wink', 'raisedExcitedNatural', 'smile'],
  concern: ['default', 'sadConcernedNatural', 'sad'],
};
const clamp = (v, a = 0, b = 1) => Math.max(a, Math.min(b, v));
const lerp = (a, b, k) => a + (b - a) * k;
let PARTS = null;

export class Avatar {
  constructor(canvas, brainCanvas, opts = {}) {
    this.opts = opts; this.brain = brainCanvas;
    if (brainCanvas) brainCanvas.style.display = 'none';
    const el = document.createElement('div');           // the canvas is replaced by an inline SVG stage
    el.id = canvas.id; el.className = 'doctor2d'; el.setAttribute('aria-label', canvas.getAttribute('aria-label') || 'Doctor');
    canvas.replaceWith(el);
    this.canvas = this.el = el;
    this.state = 'asleep'; this.gender = 'female'; this.teaching = false;
    this.mouth = 0; this.wide = 0.5; this.mic = 0; this.joy = 0; this.blinkUntil = 0; this.nextBlink = performance.now() + 2500;
    this.pointer = { x: 0, y: 0, inside: 0 }; this.look = null; this.lookT = 0;
    this.attendUntil = 0; this.waveAt = -1e9; this.winkUntil = 0; this.concernUntil = 0;
    this.cur = { hx: 0, hy: 0, rot: 0, ex: 0, ey: 0, arm: 0, armRot: 0, armX: 0 }; this.shown = {};
    this.idle = { at: 0, dur: 3000, kind: 'rest', dir: 1 }; this.mouthAt = 0; this.mouthNow = '';
    this.buf = new Uint8Array(512); this.fbuf = new Uint8Array(256);
    window.addEventListener('pointermove', (e) => {
      const r = this.el.getBoundingClientRect();
      const inside = e.clientX >= r.left && e.clientX <= r.right && e.clientY >= r.top && e.clientY <= r.bottom;
      this.pointer = { ...this._toLocal(e.clientX, e.clientY), inside: inside ? performance.now() : this.pointer.inside };
    });
    el.addEventListener('click', () => { if (this.state === 'idle' || this.state === 'listening') { this.wave(); this.winkUntil = performance.now() + 900; this.opts.onPoke?.(); } });
    this._t = performance.now();
    (PARTS ? Promise.resolve(PARTS) : fetch('/static/models/doctor2d.json').then((r) => r.json())).then((p) => { PARTS = p; this._build(); requestAnimationFrame((t) => this._frame(t)); })
      .catch((e) => { el.textContent = 'The doctor illustration could not be loaded.'; console.warn(e); });
  }

  // ---- interface used by the app
  setState(s) { if (s !== this.state) { this.state = s; this.el.dataset.state = s; if (s !== 'idle') this.attend(4000); } }
  setVoiceAnalyser(a) { this.voice = a; }
  setMicAnalyser(a) { this.micAn = a; }
  setGender(g) { const n = g === 'male' ? 'male' : 'female'; if (n !== this.gender) { this.gender = n; if (PARTS) this._build(); } }
  setTeaching(on) { this.teaching = !!on; }
  cheer() { this.joy = 1; }
  concern(ms = 2500) { this.concernUntil = performance.now() + ms; }
  attend(ms = 3000) { this.attendUntil = Math.max(this.attendUntil, performance.now() + ms); }
  wave() { this.waveAt = performance.now(); this.joy = 1; this.attend(4000); }
  lookAt(x, y) { if (x == null) return; this.look = this._toLocal(x, y); this.lookT = performance.now(); }

  _toLocal(px, py) {
    const r = this.el.getBoundingClientRect();
    const cx = r.left + r.width / 2, cy = r.top + r.height * 0.4;
    return { x: clamp((px - cx) / Math.max(r.width * 0.7, 260), -1, 1), y: clamp((py - cy) / Math.max(r.height * 0.6, 240), -1, 1) };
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

  _build() {
    const L = LOOKS[this.gender], P = PARTS;
    const fill = (s) => s.replaceAll('{{skin}}', L.skin).replaceAll('{{hair}}', L.hair).replaceAll('{{clothes}}', '#ffffff').replaceAll('{{facialHair}}', L.hair).replaceAll('{{accessories}}', '#334155').replaceAll('{{hat}}', '#b91c1c');
    const variants = (kind, x, y) => `<g class="d2-${kind}" transform="translate(${x} ${y})">` + Object.entries(P[kind]).map(([k, v]) => `<g data-v="${k}" style="display:none">${v}</g>`).join('') + '</g>';
    const hand = `<g class="d2-arm" style="display:none"><g class="d2-arm-in">
        <rect x="-19" y="-66" width="38" height="150" rx="17" fill="#ffffff" stroke="#d7dde7" stroke-width="2"/>
        <rect x="-19" y="-66" width="38" height="12" rx="6" fill="#eef1f6"/>
        <g fill="${L.skin}"><rect x="-16" y="-100" width="32" height="38" rx="13"/>
          <rect x="-15.5" y="-124" width="7" height="30" rx="3.5"/><rect x="-7.7" y="-129" width="7" height="34" rx="3.5"/><rect x="0.2" y="-127" width="7" height="32" rx="3.5"/><rect x="8" y="-120" width="7" height="26" rx="3.5"/>
          <rect x="-26" y="-96" width="9" height="24" rx="4.5" transform="rotate(-24 -21 -84)"/></g>
        <path d="M-9 -78 q9 6 18 0" stroke="rgba(0,0,0,.12)" stroke-width="2" fill="none" stroke-linecap="round"/></g></g>`;
    this.el.innerHTML = `<svg viewBox="-40 -6 344 296" xmlns="http://www.w3.org/2000/svg" role="img">
      <defs><clipPath id="d2-head-clip"><rect x="-40" y="-40" width="344" height="236"/></clipPath><clipPath id="d2-body-clip"><rect x="-40" y="188" width="344" height="140"/></clipPath>
        <radialGradient id="d2-halo"><stop offset="0" stop-color="var(--tone)" stop-opacity=".30"/><stop offset="1" stop-color="var(--tone)" stop-opacity="0"/></radialGradient></defs>
      <circle class="d2-halo" cx="132" cy="150" r="150" fill="url(#d2-halo)"/>
      <g class="d2-body"><g clip-path="url(#d2-body-clip)">${fill(P.base)}</g>
        <g transform="translate(0 170)">${fill(P.clothing.blazerAndShirt)}</g>
        <path d="M107 203 L132 246 L157 203 L150 199 L132 222 L114 199Z" fill="${L.shirt}"/>
        <path d="M104 206 C96 262 168 262 160 206" fill="none" stroke="#263243" stroke-width="5.5" stroke-linecap="round"/>
        <path d="M132 249 L132 262" stroke="#263243" stroke-width="5.5" stroke-linecap="round"/>
        <circle cx="132" cy="272" r="10" fill="#dfe5ee" stroke="#263243" stroke-width="3"/><circle cx="132" cy="272" r="3.6" fill="var(--tone)"/>
        <rect x="170" y="246" width="30" height="20" rx="3" fill="#fff" stroke="#cdd5e1"/><rect x="170" y="246" width="30" height="6" rx="3" fill="#1e88ff"/><rect x="174" y="256" width="20" height="2.4" fill="#94a3b8"/><rect x="174" y="260" width="13" height="2.4" fill="#94a3b8"/></g>
      <g class="d2-head"><g clip-path="url(#d2-head-clip)">${fill(P.base)}</g>
        ${variants('mouth', 78, 134)}<g transform="translate(104 122)">${P.nose.default}</g>
        ${variants('eyes', 76, 90)}${variants('eyebrows', 76, 82)}
        <g transform="translate(-1)">${fill(P.top[L.top])}</g>
        ${L.facialHair ? `<g transform="translate(49 72)">${fill(P.facialHair[L.facialHair])}</g>` : ''}
        ${L.bindi ? '<circle cx="132" cy="88.5" r="3.1" fill="#b3121d"/>' : ''}
        <g class="d2-zzz" style="display:none" font-family="system-ui,sans-serif" font-weight="700" fill="#94a3b8"><text x="196" y="52" font-size="18">z</text><text x="212" y="34" font-size="14">z</text><text x="224" y="20" font-size="11">z</text></g></g>
      ${hand}</svg>`;
    const q = (s) => this.el.querySelector(s);
    this.g = { head: q('.d2-head'), body: q('.d2-body'), eyes: q('.d2-eyes'), arm: q('.d2-arm'), armIn: q('.d2-arm-in'), zzz: q('.d2-zzz'), halo: q('.d2-halo') };
    this.shown = {};
  }

  _show(kind, name) {
    if (this.shown[kind] === name) return;
    const group = this.el.querySelector('.d2-' + kind);
    if (!group) return;
    for (const g of group.children) g.style.display = g.dataset.v === name ? '' : 'none';
    this.shown[kind] = name;
  }

  _frame(t) {
    const dt = Math.min(0.05, (t - this._t) / 1000); this._t = t;
    if (this.g && !document.hidden) this._animate(t, dt);
    requestAnimationFrame((n) => this._frame(n));
  }

  _animate(t, dt) {
    const st = this.state, c = this.cur, speaking = st === 'speaking';
    const v = speaking ? clamp(this._level(this.voice) * 5.5) : 0;
    this.mouth = v > this.mouth ? lerp(this.mouth, v, clamp(dt * 30)) : lerp(this.mouth, v, clamp(dt * 16));
    this.wide = lerp(this.wide, speaking && v > 0.04 ? this._brightness(this.voice) : 0.5, clamp(dt * 12));
    this.mic = lerp(this.mic, st === 'listening' ? clamp(this._level(this.micAn) * 9) : 0, clamp(dt * 12));
    this.joy = Math.max(0, this.joy - dt * 0.4);

    // ---- which situation the doctor is in
    const pointerNear = t - this.pointer.inside < 1500, attending = pointerNear || t < this.attendUntil;
    const watching = this.look && t - this.lookT < 500, waving = t - this.waveAt < 1900;
    let act = this.el.dataset.act || '';
    if (!act) act = st === 'asleep' ? 'asleep' : st === 'thinking' || st === 'hearing' ? 'think' : speaking ? (watching ? 'point' : 'speak') : st === 'listening' ? 'listen' : attending ? 'attend' : 'idle';
    if (t < this.concernUntil) act = 'concern';
    if (waving) act = t < this.winkUntil ? 'wink' : 'wave';
    let [eyes, brows, rest] = FACE[act] || FACE.idle;
    let hx = 0, hy = 0, rot = 0, gx = this.pointer.x, gy = this.pointer.y, arm = 0, armRot = 0, armX = 0, flip = 1;

    if (act === 'asleep') { rot = 7; hy = 5; gx = gy = 0; }
    else if (act === 'idle') {
      // Small unprompted behaviours, so the doctor is never frozen: a glance aside, raised brows, a little smile, a nod.
      const I = this.idle;
      if (t - I.at > I.dur) { const kinds = ['rest', 'glance', 'rest', 'brows', 'smile', 'rest', 'nod', 'glance']; I.kind = kinds[Math.floor(Math.random() * kinds.length)]; I.at = t; I.dur = 1600 + Math.random() * 2600; I.dir = Math.random() < 0.5 ? -1 : 1; }
      const p = (t - I.at) / I.dur;
      gx = 0.15 * Math.sin(t / 1900); gy = 0.1;
      if (I.kind === 'glance') { eyes = 'side'; flip = I.dir; rot = -2.5 * I.dir; hx = -3 * I.dir; }
      else if (I.kind === 'brows') { brows = 'raisedExcitedNatural'; rest = 'default'; }
      else if (I.kind === 'smile') { eyes = p > 0.25 && p < 0.8 ? 'happy' : 'default'; rest = 'smile'; }
      else if (I.kind === 'nod') { hy = 3 * Math.abs(Math.sin(p * Math.PI * 3)); }
    } else if (act === 'attend') { rot = gx * 4; hx = gx * 5; hy = gy * 3; if (this.joy < 0.3 && t % 4000 > 1400) eyes = 'default'; }
    else if (act === 'listen') { rot = -4; hy = 2 + 4 * this.mic * Math.abs(Math.sin(t / 240)); gx = 0; gy = 0; if (this.mic > 0.35) eyes = 'surprised'; }
    else if (act === 'think') { rot = 6; hx = 3; hy = -1 + Math.sin(t / 700); if (Math.sin(t / 1500) > 0.3) { eyes = 'squint'; brows = 'angryNatural'; } }
    else if (act === 'speak') {
      gx = 0; gy = 0; rot = 2.2 * Math.sin(t / 900) + 3 * (this.wide - 0.5) * this.mouth; hy = 3.5 * this.mouth; hx = 1.5 * Math.sin(t / 1300);
      if (this.mouth > 0.5) brows = 'raisedExcitedNatural';
      if (!this.teaching && Math.sin(t / 2300) > 0.2) { arm = 1; armRot = -10 + 9 * Math.sin(t / 300) * (0.4 + this.mouth); armX = 0; }      // explaining with one hand
    } else if (act === 'point') { flip = (this.look ? this.look.x : 1) >= 0 ? -1 : 1; rot = 3 * -flip; hx = 4 * -flip; hy = 2.5 * this.mouth; arm = 1; armRot = 62 + 4 * Math.sin(t / 400); armX = 10; }
    else if (act === 'wave' || act === 'wink') { arm = 1; armRot = -8 + 16 * Math.sin(t / 110); rot = -3; }
    else if (act === 'concern') { rot = -3; hy = 2; }
    if (this.joy > 0.5 && (act === 'attend' || act === 'speak')) eyes = 'happy';

    // blinking (only for open eyes)
    if (t > this.nextBlink) { this.blinkUntil = t + 130; this.nextBlink = t + 2200 + Math.random() * 3800; }
    if (t < this.blinkUntil && (eyes === 'default' || eyes === 'side' || eyes === 'squint')) eyes = 'closed';

    // lips: the audio picks the drawn mouth shape, a few times a second so it reads as speech, not flicker
    let mouth = rest;
    if (speaking) {
      if (t - this.mouthAt > 85) {
        const a = this.mouth, b = this.wide;
        this.mouthNow = a < 0.08 ? rest : a < 0.3 ? 'default' : a < 0.72 ? (b > 0.52 ? 'smile' : 'disbelief') : 'concerned';
        this.mouthAt = t;
      }
      mouth = this.mouthNow || rest;
    }
    this._show('eyes', eyes); this._show('eyebrows', brows); this._show('mouth', mouth);

    // motion
    const k = clamp(dt * 7), breathe = Math.sin(t / 1600);
    c.hx = lerp(c.hx, hx, k); c.hy = lerp(c.hy, hy + breathe * 0.8, k); c.rot = lerp(c.rot, rot, k);
    c.ex = lerp(c.ex, clamp(gx, -1, 1) * 2.4, clamp(dt * 10)); c.ey = lerp(c.ey, clamp(gy, -1, 1) * 1.6, clamp(dt * 10));
    c.arm = lerp(c.arm, arm, clamp(dt * 6)); c.armRot = lerp(c.armRot, armRot, clamp(dt * 9)); c.armX = lerp(c.armX, armX, k);
    this.g.head.setAttribute('transform', `translate(${c.hx.toFixed(2)} ${c.hy.toFixed(2)}) rotate(${c.rot.toFixed(2)} 132 192)`);
    this.g.body.setAttribute('transform', `translate(0 ${(breathe * 0.9).toFixed(2)})`);
    const still = eyes === 'default' || eyes === 'surprised' || eyes === 'squint';
    this.g.eyes.setAttribute('transform', `translate(${(76 + (still ? c.ex : 0)).toFixed(2)} ${(90 + (still ? c.ey : 0)).toFixed(2)})` + (flip < 0 ? ' translate(112 0) scale(-1 1)' : ''));
    this.g.arm.style.display = c.arm > 0.02 ? '' : 'none';
    this.g.arm.setAttribute('transform', `translate(${262 + c.armX} ${296 + (1 - c.arm) * 150})`);
    this.g.armIn.setAttribute('transform', `rotate(${c.armRot.toFixed(1)} 0 60)`);
    this.g.zzz.style.display = act === 'asleep' ? '' : 'none';
    if (act === 'asleep') this.g.zzz.setAttribute('opacity', (0.55 + 0.45 * Math.sin(t / 700)).toFixed(2));
    this.el.style.setProperty('--tone', TONE[st] || TONE.idle);
    this.g.halo.setAttribute('r', (140 + 14 * (st === 'listening' ? this.mic : speaking ? this.mouth : 0.3 + 0.2 * breathe)).toFixed(1));
  }
}
