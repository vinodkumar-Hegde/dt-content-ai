// The 3D doctor. A rigged, textured human model (Microsoft Rocketbox, MIT licence) rendered
// with three.js and driven live: skeleton poses for posture and gestures, blend shapes for
// expressions, blinking and lip-sync from the audio actually being played.
// Same interface as the 2D avatar, which remains the fallback if WebGL or the model fails.
import * as THREE from 'three';
import { FBXLoader } from 'three/addons/loaders/FBXLoader.js';
import { Avatar as Avatar2D } from '/static/avatar.js';

const MODELS = { female: '/static/models/doctor_f/', male: '/static/models/doctor_m/' };
const TONE = { asleep: 0x94a3b8, idle: 0x0d9488, listening: 0x0284c7, hearing: 0xd97706, thinking: 0xd97706, speaking: 0x059669 };
const D = Math.PI / 180;
const lerp = (a, b, k) => a + (b - a) * k;
const clamp = (v, a = 0, b = 1) => Math.max(a, Math.min(b, v));

// Poses: bone → [x, y, z] rotation in degrees, added to the model's rest pose (arms out).
// Found by posing the model and looking at it. Upper arm: y lowers/raises, z swings forward, x twists.
// Forearm: z bends the elbow. Head: x turns, y tilts, z nods.
const RELAX = { L_UpperArm: [0, 36, -6], L_Forearm: [0, 0, -14], R_UpperArm: [0, -36, -6], R_Forearm: [0, 0, -14] };
const POSES = {
  relax: RELAX,
  front: { L_UpperArm: [25, 36, -14], L_Forearm: [0, 0, -75], R_UpperArm: [-25, -36, -14], R_Forearm: [0, 0, -75] },       // hands together
  explain: { ...RELAX, R_UpperArm: [0, -34, -18], R_Forearm: [0, 0, -85] },                                                // one hand talking
  explainL: { ...RELAX, L_UpperArm: [0, 34, -18], L_Forearm: [0, 0, -85] },
  open: { L_UpperArm: [10, 30, -16], L_Forearm: [0, 0, -62], R_UpperArm: [-10, -30, -16], R_Forearm: [0, 0, -62] },        // both palms out
  think: { ...RELAX, R_UpperArm: [-35, -36, -30], R_Forearm: [0, 0, -130] },                                               // hand to chin
  steth: { ...RELAX, R_UpperArm: [-22, -36, -20], R_Forearm: [0, 0, -108] },                                               // adjusting the stethoscope
  point: { ...RELAX, L_UpperArm: [0, -8, -10], L_Forearm: [0, 0, -12] },                                                   // toward the board
  wave: { ...RELAX, L_UpperArm: [-70, -25, 0], L_Forearm: [0, 0, -100] },
};
const ARM_BONES = ['L_UpperArm', 'L_Forearm', 'R_UpperArm', 'R_Forearm'];
const IDLE = [['relax', 5], ['front', 6], ['relax', 4], ['steth', 3.2], ['relax', 5], ['open', 2.4], ['front', 5]];
const TALK = ['explain', 'open', 'explainL', 'front', 'explain', 'relax'];

export class Avatar {
  constructor(canvas, brainCanvas, opts = {}) {
    this.canvas = canvas; this.brain = brainCanvas; this.opts = opts;
    this.state = 'asleep'; this.gender = 'female'; this.teaching = false;
    this.mouth = 0; this.wide = 0.5; this.mic = 0; this.joy = 0; this.blink = 0; this.nextBlink = 2000;
    this.pointer = { x: 0, y: 0, inside: 0 }; this.look = null; this.lookT = 0;
    this.attendUntil = 0; this.waveAt = -1e9; this.act = 'idle'; this.actAt = 0; this.actDur = 5;
    this.cur = {}; this.models = {}; this.fallback = null;
    this.buf = new Uint8Array(512); this.fbuf = new Uint8Array(256);
    try { this._init(); } catch (e) { console.warn('3D avatar unavailable, using the drawn one:', e); this._useFallback(); }
  }

  _useFallback() {
    if (this.fallback) return;
    this.renderer?.dispose();
    const c = this.canvas.cloneNode(false);             // a WebGL canvas cannot be reused for 2D
    this.canvas.replaceWith(c); this.canvas = c;
    this.fallback = new Avatar2D(c, this.brain, this.opts);
    this.fallback.setGender(this.gender); this.fallback.setState(this.state); this.fallback.setTeaching(this.teaching);
    if (this.voice) this.fallback.setVoiceAnalyser(this.voice);
    if (this.micAn) this.fallback.setMicAnalyser(this.micAn);
    this.onReplaced?.(c);
  }

  _init() {
    const r = this.renderer = new THREE.WebGLRenderer({ canvas: this.canvas, antialias: true, alpha: true, preserveDrawingBuffer: true });
    r.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    r.outputColorSpace = THREE.SRGBColorSpace;
    this.scene = new THREE.Scene();
    this.camera = new THREE.PerspectiveCamera(22, 1, 10, 3000);
    // Soft studio lighting: a warm key from the front-left, a cool fill, and a rim light in the state colour.
    this.scene.add(new THREE.HemisphereLight(0xffffff, 0xcbd5e1, 1.7));
    const key = new THREE.DirectionalLight(0xfff1e0, 2.3); key.position.set(-160, 240, 340); this.scene.add(key);
    const fill = new THREE.DirectionalLight(0xdbeafe, 0.9); fill.position.set(260, 120, 220); this.scene.add(fill);
    const rim = new THREE.DirectionalLight(0xcfe3ff, 1.1); rim.position.set(120, 220, -260); this.scene.add(rim);
    r.toneMapping = THREE.ACESFilmicToneMapping; r.toneMappingExposure = 1.05;
    this.rimLight = rim;
    this.clock = new THREE.Clock();
    window.addEventListener('pointermove', (e) => {
      const b = this.canvas.getBoundingClientRect();
      const inside = e.clientX >= b.left && e.clientX <= b.right && e.clientY >= b.top && e.clientY <= b.bottom;
      this.pointer = { ...this._toLocal(e.clientX, e.clientY), inside: inside ? performance.now() : this.pointer.inside };
    });
    this.canvas.addEventListener('click', () => { if (this.state === 'idle' || this.state === 'listening') { this.wave(); this.opts.onPoke?.(); } });
    new ResizeObserver(() => this._resize()).observe(this.canvas);
    this._resize();
    this._load(this.gender);
    const loop = () => { if (this.fallback) return; this._frame(); requestAnimationFrame(loop); };
    requestAnimationFrame(loop);
  }

  _load(gender) {
    if (this.models[gender]) return;
    const m = this.models[gender] = { ready: false, bones: {}, rest: {}, morph: {}, mesh: null, root: null };
    const base = MODELS[gender], tex = new THREE.TextureLoader();
    const map = (file, srgb) => { const t = tex.load(base + file); if (srgb) t.colorSpace = THREE.SRGBColorSpace; return t; };
    const manager = new THREE.LoadingManager();
    manager.setURLModifier((url) => (/\.(tga|png|jpg|jpeg)$/i.test(url) && !url.includes('/static/models/') ? 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII=' : url));
    new FBXLoader(manager).load(base + 'model.fbx', (obj) => {
      obj.traverse((o) => {
        if (o.isBone) { const k = o.name.replace(/^Bip01_?/, '') || 'Root'; m.bones[k] = o; m.rest[k] = o.quaternion.clone(); }
        if (!o.isMesh) return;
        o.frustumCulled = false;
        const mats = (Array.isArray(o.material) ? o.material : [o.material]).map((old) => {
          const n = old.name.toLowerCase();
          if (n.includes('opacity')) return new THREE.MeshStandardMaterial({ map: map('opacity_color.png', true), transparent: true, alphaTest: 0.3, side: THREE.DoubleSide, roughness: 0.7 });
          if (n.includes('head')) return new THREE.MeshStandardMaterial({ map: map('head_color.jpg', true), normalMap: map('head_normal.jpg'), roughness: 0.62 });
          if (n.includes('stetoskop')) return new THREE.MeshStandardMaterial({ map: map('stetoskop_color.jpg', true), roughness: 0.4, metalness: 0.3 });
          return new THREE.MeshStandardMaterial({ map: map('body_color.jpg', true), normalMap: map('body_normal.jpg'), roughness: 0.8 });
        });
        o.material = Array.isArray(o.material) ? mats : mats[0];
        if (o.morphTargetDictionary) { m.mesh = o; for (const [k, i] of Object.entries(o.morphTargetDictionary)) m.morph[k.replace(/^blendShape\d*\./, '')] = i; }
      });
      m.root = obj; obj.visible = gender === this.gender;
      this.scene.add(obj);
      if (gender === 'female' && m.bones.LEye && m.bones.REye && m.bones.Head) {       // a bindi between the brows
        obj.updateWorldMatrix(true, true);
        const l = new THREE.Vector3().setFromMatrixPosition(m.bones.LEye.matrixWorld), r2 = new THREE.Vector3().setFromMatrixPosition(m.bones.REye.matrixWorld);
        const at = l.add(r2).multiplyScalar(0.5).add(new THREE.Vector3(0, 2.3, 3.4));
        const dot = new THREE.Mesh(new THREE.SphereGeometry(0.42, 16, 12), new THREE.MeshStandardMaterial({ color: 0xb3121d, roughness: 0.5 }));
        dot.scale.set(1, 1, 0.35);
        m.bones.Head.worldToLocal(at); dot.position.copy(at);
        dot.quaternion.copy(m.bones.Head.getWorldQuaternion(new THREE.Quaternion()).invert());
        m.bones.Head.add(dot);
      }
      m.ready = true;
      this.canvas.dataset.ready = '1';
      this.canvas.dataset.morphs = Object.keys(m.morph).length;
    }, undefined, (e) => { console.warn('doctor model failed to load', e); this._useFallback(); });
  }

  // ---- same interface as the 2D avatar
  setState(s) { if (this.fallback) return this.fallback.setState(s); if (s !== this.state) { this.state = s; this.canvas.dataset.state = s; if (s !== 'idle') this.attend(4000); } }
  setVoiceAnalyser(a) { this.voice = a; this.fallback?.setVoiceAnalyser(a); }
  setMicAnalyser(a) { this.micAn = a; this.fallback?.setMicAnalyser(a); }
  setGender(g) {
    this.gender = g === 'male' ? 'male' : 'female';
    if (this.fallback) return this.fallback.setGender(g);
    this._load(this.gender);
    for (const [k, m] of Object.entries(this.models)) if (m.root) m.root.visible = k === this.gender;
  }
  setTeaching(on) { this.teaching = !!on; this.fallback?.setTeaching(on); }
  cheer() { this.joy = 1; this.fallback?.cheer(); }
  attend(ms = 3000) { this.attendUntil = Math.max(this.attendUntil, performance.now() + ms); this.fallback?.attend(ms); }
  wave() { this.waveAt = performance.now(); this.joy = 1; this.attend(4000); this.fallback?.wave(); }
  lookAt(x, y) { if (this.fallback) return this.fallback.lookAt(x, y); if (x == null) return; this.look = this._toLocal(x, y); this.lookT = performance.now(); }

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
    const r = this.canvas.getBoundingClientRect();
    if (r.width < 2 || r.height < 2) return;
    this.renderer.setSize(r.width, r.height, false);
    this.camera.aspect = r.width / r.height;
    // Frame the doctor from the waist up; a narrow column pulls back a little so the shoulders fit.
    // Portrait framing: head and shoulders down to the folded hands, like a studio photograph.
    const span = 56, dist = (span / 2) / Math.tan(11 * D) / Math.min(1, this.camera.aspect * 1.05);
    const head = this.camY || 160;
    this.camera.position.set(4, head - 2, dist);
    this.camera.lookAt(0, head - 8, 0);
    this.camera.updateProjectionMatrix();
    const side = clamp(Math.min(r.width, r.height) * 0.22, 60, 110);
    Object.assign(this.brain.style, { width: side + 'px', height: side + 'px', left: '10px', top: '6px', transform: 'none', opacity: 1 });
  }

  _frame() {
    const dt = Math.min(0.05, this.clock.getDelta()), t = performance.now();
    const m = this.models[this.gender];
    if (m?.ready) this._animate(m, t, dt);
    this.renderer.render(this.scene, this.camera);
  }

  _animate(m, t, dt) {
    const B = m.bones, st = this.state, now = t, c = this.cur;
    // ---- signals
    const speaking = st === 'speaking';
    const v = speaking ? clamp(this._level(this.voice) * 5.5) : 0;
    this.mouth = v > this.mouth ? lerp(this.mouth, v, clamp(dt * 30)) : lerp(this.mouth, v, clamp(dt * 14));
    this.wide = lerp(this.wide, speaking && v > 0.04 ? this._brightness(this.voice) : 0.5, clamp(dt * 12));
    this.mic = lerp(this.mic, st === 'listening' ? clamp(this._level(this.micAn) * 9) : 0, clamp(dt * 12));
    this.joy = Math.max(0, this.joy - dt * 0.35);
    this.nextBlink -= dt * 1000;
    if (this.nextBlink < 0) { this.blink = 1; this.nextBlink = 2000 + Math.random() * 3800; }
    this.blink = Math.max(0, this.blink - dt * 7);

    // ---- what the doctor is doing: an arm pose plus head, gaze and expression targets
    const pointerNear = now - this.pointer.inside < 1500, attending = pointerNear || now < this.attendUntil;
    const watching = this.look && now - this.lookT < 500, waving = now - this.waveAt < 1800;
    let pose = 'relax', gx = this.pointer.x, gy = this.pointer.y, turn = 0, nod = 0, tilt = 0;
    const face = { smile: 0.4, browUp: 0, browDown: 0, wide: 0, squint: 0, pucker: 0, lid: 0 };
    let act = this.canvas.dataset.act || '';
    if (!act) {
      if (st === 'asleep') act = 'asleep';
      else if (st === 'thinking' || st === 'hearing') act = 'think';
      else if (st === 'speaking') act = 'speak';
      else if (st === 'listening') act = 'listen';
      else act = attending ? 'attend' : 'idle';
    }
    if (act === 'asleep') { nod = 26; tilt = 6; face.lid = 1; face.smile = 0.05; gx = 0; gy = 0.3; }
    else if (act === 'idle') {
      // Left alone, the doctor shifts, fidgets, checks the stethoscope and looks around.
      if (now - this.actAt > this.actDur * 1000) { this.actIndex = ((this.actIndex ?? -1) + 1) % IDLE.length; this.actAt = now; this.actDur = IDLE[this.actIndex][1] * (0.8 + Math.random() * 0.5); this.wander = { x: Math.random() * 1.6 - 0.8, y: Math.random() * 0.5 - 0.15 }; }
      pose = IDLE[this.actIndex ?? 0][0];
      const w = this.wander || { x: 0, y: 0 };
      gx = w.x; gy = w.y; turn = w.x * 22; nod = pose === 'steth' ? 16 : w.y * 10; face.smile = 0.3;
      if (pose === 'steth') { gx = 0.2; gy = 0.9; }
    } else if (act === 'attend') { pose = 'front'; face.smile = 0.75; face.browUp = 0.15; turn = gx * 16; nod = gy * 8; }
    else if (act === 'listen') { pose = 'front'; face.smile = 0.35; face.browUp = 0.4; face.wide = 0.35; tilt = 5; nod = 3 + 6 * this.mic * Math.sin(now / 240); gx = 0; gy = 0; }
    else if (act === 'think') { pose = 'think'; face.pucker = 0.5; face.browDown = 0.35; face.squint = 0.3; face.smile = 0; turn = -10; nod = -6; tilt = 4; gx = -0.5 + 0.2 * Math.sin(now / 900); gy = -0.7; }
    else if (act === 'speak') {
      if (now - (this.talkAt || 0) > (this.talkDur || 0)) { this.talkAt = now; this.talkDur = 1800 + Math.random() * 1800; this.talkIndex = ((this.talkIndex ?? -1) + 1) % TALK.length; }
      pose = TALK[this.talkIndex ?? 0];
      face.smile = 0.3; face.browUp = 0.15 + 0.45 * this.mouth; gx = 0; gy = 0; nod = 2 * Math.sin(now / 520) + 3 * this.mouth; tilt = 2 * Math.sin(now / 1400);
      if (watching) { pose = 'point'; gx = this.look.x * 1.6; gy = this.look.y; turn = this.look.x >= 0 ? 30 : -30; }
      else if (this.teaching && Math.sin(now / 3100) > 0.75) { turn = 26; gx = 0.9; }      // a glance at the board
    }
    if (waving) { pose = 'wave'; face.smile = 1; turn = 0; nod = 0; gx = 0; gy = 0; }
    face.smile = clamp(face.smile + 0.5 * this.joy);

    // ---- skeleton: ease every posed bone toward its target, then add the small live motions
    const target = POSES[pose] || POSES.relax, k = clamp(dt * 4.5);
    for (const name of ARM_BONES) {
      const tg = target[name] || [0, 0, 0], cu = c[name] || (c[name] = [...(RELAX[name] || [0, 0, 0])]);
      for (let i = 0; i < 3; i++) cu[i] = lerp(cu[i], tg[i], k);
    }
    const beat = speaking ? this.mouth : 0, breathe = Math.sin(now / 1700), sway = Math.sin(now / 4300);
    const armL = [...c.L_UpperArm], armR = [...c.R_UpperArm], foreL = [...c.L_Forearm], foreR = [...c.R_Forearm];
    if (pose.startsWith('explain') || pose === 'open') { foreR[2] -= 9 * beat; foreL[2] -= 9 * beat; armR[2] -= 4 * beat; armL[2] -= 4 * beat; }
    if (waving) foreL[2] += 22 * Math.sin(now / 95);
    armL[1] += 0.8 * breathe; armR[1] -= 0.8 * breathe;
    c.turn = lerp(c.turn ?? 0, turn, k); c.nod = lerp(c.nod ?? 0, nod, k); c.tilt = lerp(c.tilt ?? 0, tilt, k);
    const q = new THREE.Quaternion(), e = new THREE.Euler();
    const apply = (name, x, y, z) => { const b = B[name]; if (b) b.quaternion.copy(m.rest[name]).multiply(q.setFromEuler(e.set(x * D, y * D, z * D))); };
    apply('L_UpperArm', ...armL); apply('R_UpperArm', ...armR); apply('L_Forearm', ...foreL); apply('R_Forearm', ...foreR);
    apply('Head', -c.turn * 0.65, c.tilt + 1.5 * sway, c.nod * 0.7);
    apply('Neck', -c.turn * 0.35, 0, c.nod * 0.3);
    apply('Spine1', 0, 1.6 * sway, 0.7 * breathe);              // weight shifting and breathing
    apply('Spine2', -c.turn * 0.12, -0.8 * sway, 0.5 * breathe);

    // ---- face: gaze, blink, expression, and lips from the audio
    c.gx = lerp(c.gx ?? 0, clamp(gx, -1, 1), clamp(dt * 9)); c.gy = lerp(c.gy ?? 0, clamp(gy, -1, 1), clamp(dt * 9));
    for (const key of Object.keys(face)) c[key] = lerp(c[key] ?? 0, face[key], clamp(dt * 6));
    const inf = m.mesh.morphTargetInfluences, M = m.morph;
    inf.fill(0);
    const put = (name, val) => { const i = M[name]; if (i != null) inf[i] = clamp(val); };
    const right = clamp(c.gx - c.turn / 60), down = clamp(c.gy, -1, 1);       // eyes make up what the head has not turned
    put('AK_15_EyeLookOutLeft', right * 0.8); put('AK_14_EyeLookInRight', right * 0.8);
    put('AK_13_EyeLookInLeft', -right * 0.8); put('AK_16_EyeLookOutRight', -right * 0.8);
    put('AK_11_EyeLookDownLeft', down * 0.7); put('AK_12_EyeLookDownRight', down * 0.7);
    put('AK_17_EyeLookUpLeft', -down * 0.7); put('AK_18_EyeLookUpRight', -down * 0.7);
    const lid = clamp(Math.max(this.blink, c.lid) + Math.max(0, down) * 0.25);
    put('AK_09_EyeBlinkLeft', lid); put('AK_10_EyeBlinkRight', lid);
    put('AK_44_MouthSmileLeft', c.smile * 0.85); put('AK_45_MouthSmileRight', c.smile * 0.85);
    put('AK_07_CheekSquintLeft', c.smile * 0.45); put('AK_08_CheekSquintRight', c.smile * 0.45);
    put('AK_03_BrowInnerUp', c.browUp); put('AK_04_BrowOuterUpLeft', c.browUp * 0.6); put('AK_05_BrowOuterUpRight', c.browUp * 0.6);
    put('AK_01_BrowDownLeft', c.browDown); put('AK_02_BrowDownRight', c.browDown * 0.5);
    put('AK_21_EyeWideLeft', c.wide); put('AK_22_EyeWideRight', c.wide);
    put('AK_19_EyeSquintLeft', c.squint); put('AK_20_EyeSquintRight', c.squint);
    put('AK_38_MouthPucker', c.pucker); put('AK_33_MouthLeft', c.pucker * 0.4);
    const a = this.mouth, b = this.wide;                                        // loudness opens, brightness shapes
    // Kept moderate: natural speech opens the mouth far less than a held vowel.
    put('AA_VI_10_aa', a * (1 - Math.abs(2 * b - 1)) * 0.5);
    put('AA_VI_13_O', a * clamp(1 - 2 * b) * 0.5); put('AA_VI_14_U', a * clamp(0.8 - 2 * b) * 0.3);
    put('AA_VI_11_E', a * clamp(2 * b - 1) * 0.45); put('AA_VI_12_I', a * clamp(2 * b - 1.2) * 0.4);
    put('AK_25_JawOpen', a * 0.1);
    try { for (const [key, val] of Object.entries(JSON.parse(this.canvas.dataset.morph || '{}'))) put(key, val); } catch {}

    // ---- framing follows the head, so the taller model is not cropped
    if (!m.headY) { B.Head.updateWorldMatrix(true, false); m.headY = new THREE.Vector3().setFromMatrixPosition(B.Head.matrixWorld).y; }
    if (this.camY !== m.headY) { this.camY = m.headY; this._resize(); }
    this.rimLight.color.setHex(TONE[st] || TONE.idle);
  }
}
