// The natural doctor: real video of a person, played as seamless loops.
// Four short clips per tutor (idle, listen, think, speak) live in /static/models/doctor_video/<female|male>/.
// The player cross-fades between them as the tutor's state changes, and while speaking it follows the
// actual audio: the "speak" clip shows while there is voice, the "idle" clip (mouth closed) in the pauses.
// If a tutor has no clips, the illustrated 2D doctor is used instead, so nothing breaks.
import { Avatar as Illustrated } from '/static/presenter.js';      // voice orb or portrait; '/static/doctor2d.js' is the illustrated doctor

const STATES = ['idle', 'listen', 'think', 'speak'];
const FOR_STATE = { asleep: 'idle', idle: 'idle', listening: 'listen', hearing: 'think', thinking: 'think', speaking: 'speak' };

export class Avatar {
  constructor(canvas, brainCanvas, opts = {}) {
    this.inner = new Illustrated(canvas, brainCanvas, opts);          // fallback, and it owns the click target
    this.wrap = this.inner.el.parentElement;
    this.gender = 'female'; this.state = 'asleep'; this.sets = {}; this.active = null; this.showing = '';
    this.buf = new Uint8Array(512); this.voiceAt = 0;
    this.layer = document.createElement('div');
    this.layer.className = 'doctor-video'; this.layer.hidden = true;
    this.wrap.append(this.layer);
    fetch('/static/models/doctor_video/manifest.json').then((r) => (r.ok ? r.json() : null)).then((m) => { this.manifest = m || {}; this._use(this.gender); }).catch(() => { this.manifest = {}; });
    const tick = () => { this._tick(); requestAnimationFrame(tick); };
    requestAnimationFrame(tick);
  }

  // The manifest lists the clips each tutor has: {"female": {"idle": "idle.mp4", "listen": "...", "think": "...", "speak": "..."}}
  _use(gender) {
    const clips = this.manifest?.[gender];
    const ok = clips && clips.idle && clips.speak;
    this.layer.hidden = !ok;
    this.inner.el.style.visibility = ok ? 'hidden' : '';
    this.layer.dataset.gender = gender;
    if (!ok) { this.active = null; return; }
    if (!this.sets[gender]) {
      const set = this.sets[gender] = {};
      for (const s of STATES) {
        const v = document.createElement('video');
        v.src = `/static/models/doctor_video/${gender}/${clips[s] || clips.idle}`;
        v.muted = true; v.loop = true; v.playsInline = true; v.preload = 'auto'; v.dataset.clip = s;
        set[s] = v;
      }
    }
    this.layer.replaceChildren(...Object.values(this.sets[gender]));
    this.active = this.sets[gender]; this.showing = '';
    for (const v of Object.values(this.active)) v.play().catch(() => {});
  }

  _level() {
    if (!this.voice) return 0;
    this.voice.getByteTimeDomainData(this.buf);
    let s = 0;
    for (let i = 0; i < this.buf.length; i++) { const v = (this.buf[i] - 128) / 128; s += v * v; }
    return Math.sqrt(s / this.buf.length);
  }

  _tick() {
    if (!this.active) return;
    let want = FOR_STATE[this.state] || 'idle';
    if (this.state === 'speaking') {                      // mouth moves only while there is actually voice
      const now = performance.now();
      if (this._level() > 0.012) this.voiceAt = now;
      want = now - this.voiceAt < 260 ? 'speak' : 'idle';
    }
    if (want === this.showing) return;
    this.showing = want; this.layer.dataset.showing = want;
    for (const [s, v] of Object.entries(this.active)) v.classList.toggle('on', s === want);
  }

  // ---- same interface as the other avatars
  get canvas() { return this.inner.el; }
  setState(s) { this.state = s; this.inner.setState(s); this.layer.dataset.state = s; }
  setVoiceAnalyser(a) { this.voice = a; this.inner.setVoiceAnalyser(a); }
  setMicAnalyser(a) { this.inner.setMicAnalyser(a); }
  setGender(g) { this.gender = g === 'male' ? 'male' : 'female'; this.inner.setGender(g); if (this.manifest) this._use(this.gender); }
  setTeaching(on) { this.inner.setTeaching(on); }
  cheer() { this.inner.cheer(); }
  concern(ms) { this.inner.concern?.(ms); }
  attend(ms) { this.inner.attend(ms); }
  wave() { this.inner.wave(); }
  lookAt(x, y) { this.inner.lookAt(x, y); }
}
