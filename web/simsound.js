// Sound for the Solve case workstation. Everything is synthesised with WebAudio (no sound files, nothing downloaded).
// Heartbeat beep (pitch follows SpO2), alarms by priority, lab analyser, result chimes, ECG printer, scanner hum,
// oxygen hiss, IV pump, defibrillator charge and shock. One switch (on/off) turns all of it off.
let ac = null, master = null, enabled = true, lastAlarm = 0, lastFlat = 0;
const ctx = () => {
  if (!ac) {
    try { ac = new (window.AudioContext || window.webkitAudioContext)(); master = ac.createGain(); master.gain.value = 0.9; master.connect(ac.destination); } catch { return null; }
  }
  if (ac.state === 'suspended') ac.resume().catch(() => {});
  return ac;
};
const tone = (f, at, dur, { type = 'sine', gain = 0.05, to = 0, attack = 0.005 } = {}) => {
  const c = ctx(); if (!c || !enabled) return;
  const o = c.createOscillator(), g = c.createGain(), t = c.currentTime + at;
  o.type = type; o.frequency.setValueAtTime(f, t); if (to) o.frequency.exponentialRampToValueAtTime(to, t + dur);
  g.gain.setValueAtTime(0.0001, t); g.gain.exponentialRampToValueAtTime(gain, t + attack); g.gain.exponentialRampToValueAtTime(0.0001, t + dur);
  o.connect(g); g.connect(master); o.start(t); o.stop(t + dur + 0.02);
};
let nbuf = null;
const noise = (dur, at = 0, { f = 1200, q = 0.8, gain = 0.04, to = 0, type = 'bandpass' } = {}) => {
  const c = ctx(); if (!c || !enabled) return;
  if (!nbuf) { nbuf = c.createBuffer(1, c.sampleRate * 2, c.sampleRate); const d = nbuf.getChannelData(0); for (let i = 0; i < d.length; i++) d[i] = Math.random() * 2 - 1; }
  const s = c.createBufferSource(), fl = c.createBiquadFilter(), g = c.createGain(), t = c.currentTime + at;
  s.buffer = nbuf; s.loop = true; fl.type = type; fl.Q.value = q; fl.frequency.setValueAtTime(f, t); if (to) fl.frequency.linearRampToValueAtTime(to, t + dur);
  g.gain.setValueAtTime(0.0001, t); g.gain.linearRampToValueAtTime(gain, t + Math.min(0.08, dur / 3)); g.gain.linearRampToValueAtTime(0.0001, t + dur);
  s.connect(fl); fl.connect(g); g.connect(master); s.start(t); s.stop(t + dur + 0.05);
};
const tick = (at, gain = 0.05, f = 2400) => noise(0.025, at, { f, q: 3, gain });

export const snd = {
  get on() { return enabled; },
  set(v) { enabled = !!v; if (enabled) ctx(); },
  // call from a click so the browser lets audio start
  unlock() { ctx(); },

  // monitor: one beep per heartbeat, higher when oxygen is higher (as on a real pulse oximeter)
  beep(spo2 = 98) { tone(600 + (Math.max(70, Math.min(100, spo2)) - 70) * 8, 0, 0.07, { gain: 0.045 }); },

  // alarms: 0 none, 1 caution (two tones), 2 crisis (three-tone burst), 'vf' fast burst, 'flat' continuous flatline tone
  alarm(level) {
    if (!enabled || !level) return;
    const now = performance.now();
    if (level === 'flat') { if (now - lastFlat > 1100) { lastFlat = now; tone(1000, 0, 0.9, { gain: 0.035 }); } return; }
    const every = level === 'vf' ? 2200 : level === 2 ? 4500 : 9000;
    if (now - lastAlarm < every) return; lastAlarm = now;
    if (level === 1) { tone(660, 0, 0.12, { type: 'triangle', gain: 0.05 }); tone(660, 0.18, 0.12, { type: 'triangle', gain: 0.05 }); }
    else { const seq = level === 'vf' ? [880, 880, 880, 880, 880] : [880, 880, 880]; seq.forEach((f, i) => tone(f, i * 0.14, 0.1, { type: 'square', gain: 0.035 })); }
  },

  // ordering: a soft click, then the machine that will produce the result
  order(mod) {
    tick(0, 0.05); tick(0.09, 0.04);
    if (mod === 'lab') {                       // sample into the analyser: centrifuge whirr rising, then settling, with pipette ticks
      noise(1.6, 0.25, { f: 300, q: 4, gain: 0.05, to: 1500 }); noise(1.0, 1.85, { f: 1500, q: 4, gain: 0.04, to: 300 });
      [0.4, 0.55, 0.7].forEach((t) => tick(t, 0.04, 3200));
    } else if (mod === 'ecg') { for (let i = 0; i < 18; i++) tick(0.3 + i * 0.045, 0.03, 1800 + (i % 3) * 250); }        // printer chatter
    else if (mod === 'imaging') { noise(2.2, 0.3, { f: 120, q: 2, gain: 0.06, type: 'lowpass' }); tone(95, 0.3, 2.2, { gain: 0.03, type: 'sawtooth' }); }   // scanner hum
  },

  // a result arrives: a short rising chime (labs and ECG), a shutter click for imaging
  result(mod) {
    if (mod === 'imaging') { tick(0, 0.07, 1500); tick(0.12, 0.05, 1200); return; }
    [784, 988, 1319].forEach((f, i) => tone(f, i * 0.11, 0.35, { gain: 0.045 }));
  },

  // an action on the patient
  act(label = '') {
    const l = String(label).toLowerCase();
    if (/defib|shock|cardiover|pacing/.test(l)) return this.defib();
    if (/oxygen|\bo2\b|mask|nebul|ventilat|intubat|bag|cpap|bipap/.test(l)) { noise(1.6, 0, { f: 3500, q: 0.6, gain: 0.05, type: 'highpass' }); return; }
    if (/fluid|saline|infus|ringer|transfus|drip/.test(l)) { for (let i = 0; i < 4; i++) tick(i * 0.28, 0.04, 900); return; }   // IV pump
    tick(0, 0.06, 1600); tick(0.16, 0.05, 1300);                                                                                           // syringe push
  },

  // defibrillator: charge whine rising for two seconds, ready tone, then the discharge thud
  defib() {
    tone(300, 0, 2, { type: 'sawtooth', gain: 0.03, to: 1500 });
    tone(1500, 2.05, 0.35, { gain: 0.04 });
    tone(70, 2.55, 0.25, { gain: 0.16, to: 40 }); noise(0.18, 2.55, { f: 800, q: 0.5, gain: 0.12, type: 'lowpass' });
  },
};
