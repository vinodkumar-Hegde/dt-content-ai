// Scenario simulator for the "Solve case" page: subject > disease > case, then a situation-driven bedside scenario and a full debrief.
import { art, pick, kindOf, isScan } from './simart.js';
import { STAGES, stageOf, createPatient, journey, mechanism, playsMechanism, responseFor } from './simviz.js';
import { snd } from '/static/simsound.js';
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const reduced = () => matchMedia('(prefers-reduced-motion: reduce)').matches;
const course = () => { try { return localStorage.getItem('course') || ''; } catch { return ''; } };
const PAL = ['#1f7a74', '#3f7d3a', '#8c7021', '#a4532e', '#7b4a8c', '#2f6f80'];
const tone = (s) => PAL[[...String(s)].reduce((n, c) => n + c.charCodeAt(0), 0) % PAL.length];
const ORGAN_KEYS = { cardi: 'heart', infarct: 'heart', heart: 'heart', pulmo: 'lungs', lung: 'lungs', pneumo: 'lungs', asthma: 'lungs', embol: 'lungs', neuro: 'brain', stroke: 'brain', mening: 'brain', epilep: 'brain', guillain: 'brain',
  endocr: 'endocrine', thyro: 'endocrine', adrenal: 'endocrine', diabet: 'pancreas', pancrea: 'pancreas', gastro: 'gut', bleed: 'gut', append: 'gut', hepat: 'liver', liver: 'liver', nephro: 'kidney', kidney: 'kidney', hyperkal: 'kidney',
  infect: 'blood', sepsis: 'blood', septic: 'blood', malaria: 'blood', dengue: 'blood', haemat: 'blood', obstet: 'uterus', eclamp: 'uterus', postpartum: 'uterus', gynae: 'uterus' };
const organFor = (txt) => { const l = String(txt).toLowerCase(); for (const k in ORGAN_KEYS) if (l.includes(k)) return ORGAN_KEYS[k]; return 'systemic'; };
const ICON_OF = { stomach: 'gut', intestine: 'gut', thyroid: 'endocrine', bone: 'systemic', eye: 'systemic', ear: 'systemic', skin: 'systemic', whole: 'systemic' };

// ---- flat organ icons (24px grid)
const ICON = {
  heart: '<path d="M12 20s-7-4.4-7-10a4 4 0 0 1 7-2.5A4 4 0 0 1 19 10c0 5.600-7 10-7 10z"/>',
  lungs: '<path d="M12 4v9M12 8c-2-1-5 1-6 5s-1 6 2 6 4-3 4-6M12 8c2-1 5 1 6 5s1 6-2 6-4-3-4-6"/>',
  brain: '<path d="M9 5a3 3 0 0 0-3 3 3 3 0 0 0-2 3 3 3 0 0 0 2 3 3 3 0 0 0 3 4 3 3 0 0 0 3-1V6a2 2 0 0 0-3-1zM15 5a3 3 0 0 1 3 3 3 3 0 0 1 2 3 3 3 0 0 1-2 3 3 3 0 0 1-3 4 3 3 0 0 1-3-1"/>',
  liver: '<path d="M3 10c0-3 4-4 9-4s9 2 9 5c0 4-5 7-9 7-2 0-3-1-4-3-3 0-5-2-5-5z"/>',
  pancreas: '<path d="M3 12c3-4 7-4 10-2s5 1 8-1v4c-3 3-7 3-10 1s-5-1-8 1z"/>',
  kidney: '<path d="M14 4c-4 0-7 3-7 8s3 8 7 8c2 0 3-1 3-3 0-1-2-1-2-3s2-2 2-3c0-2-1-7-3-7z"/>',
  gut: '<path d="M6 6h12v4H8v4h10v4H6v-4h10v-0M6 6v4"/>',
  blood: '<path d="M12 3s6 6.500 6 11a6 6 0 0 1-12 0c0-4.500 6-11 6-11z"/>',
  endocrine: '<path d="M7 9c2 0 3 1 5 1s3-1 5-1v4c-2 0-3 1-5 1s-3-1-5-1zM12 14v6"/>',
  uterus: '<path d="M8 5h8M8 5c0 5 4 5 4 9v5M16 5c0 5-4 5-4 9"/>',
  systemic: '<circle cx="12" cy="6" r="3"/><path d="M6 21v-6a6 6 0 0 1 12 0v6"/>',
};
const icon = (k, c = 'currentColor', s = 26) => `<svg viewBox="0 0 24 24" width="${s}" height="${s}" fill="none" stroke="${c}" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICON[ICON_OF[k] || k] || ICON.systemic}</svg>`;
const tick = '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 12.5l4.5 4.5L19 7"/></svg>';

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const api = async (url, opt, tries = 1) => {
  for (let i = 0; ; i++) {
    try {
      const r = await fetch(url, opt);
      const d = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(d.detail || 'Something went wrong. Please try again.');
      return d;
    } catch (e) { if (e instanceof TypeError && i < tries - 1) { await sleep(2500); continue; } throw e; }
  }
};

let ROOT, HOOKS, RAF = 0, PREP = 0;
const stopLoop = () => { cancelAnimationFrame(RAF); RAF = 0; clearInterval(PREP); PREP = 0; };
const $v = (s) => ROOT.querySelector(s);
const $$v = (s) => [...ROOT.querySelectorAll(s)];

// ============================================================ landing: subject > disease > case
export async function mountSim(root, hooks = {}) {
  ROOT = root; HOOKS = hooks; stopLoop(); wsOff();
  root.innerHTML = '<div class="sim"><div class="sim-prep"><div class="sim-spin"></div><p>Loading cases...</p></div></div>';
  let cat;
  try { cat = await api('/api/sim/catalog'); } catch (e) { root.innerHTML = `<div class="sim"><p class="sim-err">${esc(e.message)}</p></div>`; return; }
  const subjects = cat.subjects || [];
  const total = subjects.reduce((n, s) => n + s.diseases.length, 0);
  let pick = 'All';
  root.innerHTML = `<div class="sim"><header class="sim-top"><div><h2>Solve case</h2><p>Real situations, not questions. Take charge of the patient, act, and see how it turns out.</p></div>
      <label class="sim-search">${icon('systemic', '#5f6a6d', 18)}<input id="sim-q" placeholder="Search ${total} diseases" aria-label="Search diseases"></label></header>
    <nav class="sim-chipsrow" id="sim-subj" aria-label="Subjects"></nav><div id="sim-groups"></div></div>`;
  const draw = () => {
    const q = $v('#sim-q').value.trim().toLowerCase();
    $v('#sim-subj').innerHTML = ['All', ...subjects.map((s) => s.subject)].map((n) => `<button class="sim-sc ${n === pick ? 'on' : ''}" data-s="${esc(n)}">${esc(n)}<small>${n === 'All' ? total : subjects.find((s) => s.subject === n).diseases.length}</small></button>`).join('');
    let html = '';
    for (const s of subjects) {
      if (pick !== 'All' && s.subject !== pick) continue;
      const rows = q ? s.diseases.filter((d) => (d.disease + ' ' + d.speciality + ' ' + s.subject + ' ' + d.authored.map((a) => a.title).join(' ')).toLowerCase().includes(q)) : s.diseases;
      if (!rows.length) continue;
      const t = tone(s.subject);
      html += `<section class="sim-grp" style="--t:${t}">${pick === 'All' ? `<h3>${esc(s.subject)}<small>${rows.length}</small></h3>` : ''}<div class="sim-grid">${rows.map((d) => {
        const org = organFor(d.speciality + ' ' + d.disease), tt = tone(d.speciality || s.subject);
        const head = `<span class="sim-ci" style="--t:${tt}">${icon(org, tt, 26)}</span><span class="sim-ct"><b>${esc(d.disease)}</b><small>${esc(d.speciality || s.subject)}</small></span>`;
        if (!d.authored.length) return `<button class="sim-card" style="--t:${tt}" data-d="${esc(d.disease)}" data-sp="${esc(d.speciality)}" data-sub="${esc(s.subject)}">${head}<span class="sim-tag">Practice case</span></button>`;
        return `<div class="sim-card multi" style="--t:${tt}"><div class="sim-chead">${head}</div>${d.authored.map((a) => `<button class="sim-case" data-d="${esc(d.disease)}" data-case="${esc(a.id)}" data-sp="${esc(d.speciality)}" data-sub="${esc(s.subject)}"><span><em class="sim-badge">Faculty case</em>${esc(a.title)}</span>${a.verified ? `<i class="sim-ver" title="Reviewed by faculty">${tick} verified</i>` : ''}</button>`).join('')}
          ${d.generated ? `<button class="sim-case alt" data-d="${esc(d.disease)}" data-sp="${esc(d.speciality)}" data-sub="${esc(s.subject)}"><span><em class="sim-badge prac">Practice case</em>Another scenario</span></button>` : ''}</div>`;
      }).join('')}</div></section>`;
    }
    $v('#sim-groups').innerHTML = html || '<p class="sim-err">Nothing matches that search.</p>';
  };
  draw();
  $v('#sim-q').addEventListener('input', draw);
  $v('#sim-subj').addEventListener('click', (e) => { const b = e.target.closest('[data-s]'); if (b) { pick = b.dataset.s; draw(); } });
  $v('#sim-groups').addEventListener('click', (e) => {
    const b = e.target.closest('[data-d]'); if (b) openSim({ disease: b.dataset.d, speciality: b.dataset.sp, subject: b.dataset.sub, caseId: b.dataset.case || '' });
  });
}

const STEPS = ['Reading the history', 'Setting up the bedside monitor', 'Writing the investigations and their results', 'Planning drugs, doses and procedures', 'Preparing complications and the outcome', 'Checking the timings'];
async function openSim(ref) {
  stopLoop();
  ROOT.innerHTML = `<div class="sim"><button class="sim-back" data-back>&larr; All cases</button>
    <div class="sim-prep"><div class="sim-spin"></div><p>Preparing the patient...</p><ul class="sim-steplist">${STEPS.map((s, i) => `<li data-i="${i}"><i></i>${s}</li>`).join('')}</ul>
    <small>The first time a new scenario is opened it can take a few minutes while it is written in depth. <span id="sim-el">0:00</span> elapsed. After that it opens instantly.</small></div></div>`;
  ROOT.querySelector('[data-back]').onclick = () => { stopLoop(); mountSim(ROOT, HOOKS); };
  const t0 = Date.now(); let n = 0;
  const tickPrep = () => { const s = Math.floor((Date.now() - t0) / 1000); const el = $v('#sim-el'); if (el) el.textContent = `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`; $$v('.sim-steplist li').forEach((li, i) => { li.className = i < n ? 'done' : i === n ? 'now' : ''; }); if (s && s % 25 === 0 && n < STEPS.length - 1) n++; };
  tickPrep(); PREP = setInterval(tickPrep, 1000);
  let sc;
  try { sc = await api(`/api/sim?disease=${encodeURIComponent(ref.disease)}&case_id=${encodeURIComponent(ref.caseId)}&course=${encodeURIComponent(course())}${ref.caseId ? '' : '&practice=1'}`, null, 4); }
  catch (e) {
    clearInterval(PREP);
    ROOT.innerHTML = `<div class="sim"><button class="sim-back" data-back>&larr; All cases</button><div class="sim-prep"><p class="sim-err">${esc(e.message)}</p><button class="sim-btn" data-retry>Try again</button></div></div>`;
    ROOT.querySelector('[data-back]').onclick = () => mountSim(ROOT, HOOKS);
    ROOT.querySelector('[data-retry]').onclick = () => openSim(ref);
    return;
  }
  clearInterval(PREP);
  play(prepare(sc), ref);
}


// ============================================================ workstation mode: the whole case is played with the menu and chat out of the way
let SAVED = null, VIEWOBS = null, APPOBS = null, KEYFN = null, RESIZEFN = null;
const measure = () => { if (!ROOT || !ROOT.classList.contains('ws')) return; const top = ROOT.getBoundingClientRect().top; ROOT.style.height = `${Math.max(420, innerHeight - Math.max(0, top))}px`; };
function wsOn() {
  const app = document.getElementById('app');
  if (app && !SAVED) SAVED = { rail: app.classList.contains('rail-off'), chat: app.classList.contains('chat-off') };
  app?.classList.add('rail-off', 'chat-off');
  ROOT.classList.add('ws'); ROOT.parentElement?.classList.add('sim-ws');
  measure();
  if (!RESIZEFN) { RESIZEFN = () => measure(); addEventListener('resize', RESIZEFN); }
  const view = ROOT.closest('.view');
  if (app && !APPOBS) { APPOBS = new MutationObserver(() => { if (ROOT.classList.contains('ws') && !app.classList.contains('open')) { stopLoop(); wsOff(); } }); APPOBS.observe(app, { attributes: true, attributeFilter: ['class'] }); }
  if (view && !VIEWOBS) { VIEWOBS = new MutationObserver(() => { if (!view.classList.contains('on')) { stopLoop(); wsOff(); } }); VIEWOBS.observe(view, { attributes: true, attributeFilter: ['class'] }); }
}
function wsOff() {
  const app = document.getElementById('app');
  if (SAVED && app) { app.classList.toggle('rail-off', SAVED.rail); app.classList.toggle('chat-off', SAVED.chat); }
  SAVED = null;
  document.getElementById('rail-toggle')?.setAttribute('aria-pressed', String(!app?.classList.contains('rail-off')));
  document.getElementById('chat-toggle')?.setAttribute('aria-pressed', String(!app?.classList.contains('chat-off')));
  if (ROOT) { ROOT.classList.remove('ws'); ROOT.style.height = ''; ROOT.parentElement?.classList.remove('sim-ws'); }
  if (VIEWOBS) { VIEWOBS.disconnect(); VIEWOBS = null; }
  if (APPOBS) { APPOBS.disconnect(); APPOBS = null; }
  if (RESIZEFN) { removeEventListener('resize', RESIZEFN); RESIZEFN = null; }
  if (KEYFN) { document.removeEventListener('keydown', KEYFN, true); KEYFN = null; }
}

// ============================================================ engine helpers
const VR = { hr: [20, 220], sbp: [40, 240], dbp: [20, 140], spo2: [50, 100], rr: [4, 60], temp: [33, 42], gcs: [3, 15] };
const NORMAL = { hr: [60, 100], sbp: [100, 140], dbp: [60, 90], spo2: [94, 101], rr: [12, 20], temp: [36.1, 37.6], gcs: [15, 16] };
const status = (k, v) => { const [lo, hi] = NORMAL[k]; if (v >= lo && v <= hi) return 0; const span = hi - lo; return (v < lo - span * 0.5 || v > hi + span * 0.5) ? 2 : 1; };
const CATS = [['assess', 'Assess'], ['investigate', 'Investigate'], ['treat', 'Treat'], ['procedure', 'Procedure'], ['consult', 'Consult'], ['support', 'Support'], ['dispose', 'Dispose']];
const CAT_NAME = Object.fromEntries(CATS);
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
const hash = (s) => [...String(s)].reduce((n, c) => ((n * 31 + c.charCodeAt(0)) >>> 0), 7);
const DEF_DELAY = { ecg: 5, lab: 25, imaging: 30, other: 20 };
const LEADS12 = ['I', 'II', 'III', 'aVR', 'aVL', 'aVF', 'V1', 'V2', 'V3', 'V4', 'V5', 'V6'];
const LAB_RE = /troponin|cbc|blood|glucose|sugar|\babg\b|\bgas\b|electrolyte|creatinine|urea|\blft\b|\brft\b|culture|serolog|lactate|d-?dimer|ck-?mb|bnp|\bhb\b|haemoglobin|hemoglobin|platelet|urine|coagulation|\binr\b|\bpt\b|lipid|smear|panel|profile|level|calcium|sodium|potassium|ketone|amylase|lipase|bilirubin|\bcrp\b|procalcitonin|\btsh\b|\bt3\b|\bt4\b|\bhba1c\b|rapid test|antigen|\bnsl\b|\bns1\b/i;

function modalityOf(a) {
  const ok = ['lab', 'imaging', 'ecg', 'other'];
  const hasRes = a.ecg && typeof a.ecg === 'object' || (Array.isArray(a.labs) && a.labs.length) || a.report || a.image;
  if (a.category !== 'investigate' && !hasRes) return '';
  if (ok.includes(a.modality)) return a.modality;
  if (a.ecg && typeof a.ecg === 'object') return 'ecg';
  if (Array.isArray(a.labs) && a.labs.length) return 'lab';
  const l = `${a.label} ${a.detail || ''}`.toLowerCase();
  if (/\becg\b|\bekg\b|electrocardiogra/.test(l)) return 'ecg';
  if (/x-?ray|\bcxr\b|\bxr\b|\bct\b|\bmri\b|\bmra\b|echo|ultrasound|\busg\b|sonogra|angiogra|doppler|\bscan\b|fluoroscop|\bpet\b|mammogra|\bfast\b|radiograph/.test(l)) return 'imaging';
  if (LAB_RE.test(l)) return 'lab';
  return a.report || a.image ? 'imaging' : 'other';
}

const FLAGS = { n: 'N', h: 'H', l: 'L', c: 'C', high: 'H', low: 'L', critical: 'C', normal: 'N', raised: 'H', elevated: 'H', rising: 'H' };
const normFlag = (f) => FLAGS[String(f || '').trim().toLowerCase().split(/\s/)[0]] || 'N';
function flagFrom(val, ref) {
  const v = parseFloat(val); if (isNaN(v) || !ref) return 'N';
  let m = String(ref).match(/^\s*(?:<|<=|below|up to)\s*([\d.]+)/i); if (m) return v > +m[1] ? 'H' : 'N';
  m = String(ref).match(/^\s*(?:>|>=|above)\s*([\d.]+)/i); if (m) return v < +m[1] ? 'L' : 'N';
  m = String(ref).match(/([\d.]+)\s*(?:-|to)\s*([\d.]+)/i); if (m) return v < +m[1] ? 'L' : v > +m[2] ? 'H' : 'N';
  return 'N';
}
// loose parse of "Hb 13.5 g/dL, platelets 240,000, Troponin I 2.4 ng/mL (H)" into table rows
function parseLabs(txt) {
  const rows = [];
  for (let seg of String(txt || '').split(/;|,(?=\s*[A-Za-z])|\.\s+(?=[A-Z])/)) {
    seg = seg.trim().replace(/\.$/, '');
    const m = seg.match(/^(?:and\s+)?([A-Za-z][A-Za-z0-9 \-\/+()']{0,38}?)\s*(?:[:=]|\bis\b|\bof\b|\bwas\b|\bat\b)?\s*([<>]?)\s*(\d+(?:[.,]\d+)*)\s*([A-Za-z%µ\/][^\s(,;]*)?\s*(?:\(([^)]*)\))?/);
    if (!m || m[1].trim().length < 2) continue;
    let ref = '', flag = '';
    const par = (m[5] || '').trim();
    if (par) { const nm = par.match(/normal\s*(?:range\s*)?(below|above|<|>|up to)?\s*([\d.]+(?:\s*(?:-|to)\s*[\d.]+)?)/i); if (nm) ref = `${nm[1] ? (/below|<|up to/i.test(nm[1]) ? '< ' : '> ') : ''}${nm[2]}`; else flag = normFlag(par); }
    const val = (m[2] || '') + m[3].replace(/,(?=\d{3}\b)/g, '');
    rows.push({ test: m[1].trim().replace(/^(random|serum)\s+/i, (x) => x[0].toUpperCase() + x.slice(1)), value: val, unit: m[4] || '', ref, flag: flag || flagFrom(m[3], ref) });
  }
  return rows;
}
const labRows = (r) => (Array.isArray(r.a.labs) && r.a.labs.length ? r.a.labs.slice(0, 60).map((l) => ({ test: String(l.test || ''), value: String(l.value ?? ''), unit: String(l.unit || ''), ref: String(l.ref || ''), flag: normFlag(l.flag) })) : parseLabs(r.a.result));

const FLAG_TXT = { H: 'High', L: 'Low', C: 'Critical', N: '' };
function ecgFromText(txt, hr) {
  const t = String(txt || ''), leadsIn = (re) => { const m = t.match(re); return m ? [...new Set((m[1].split(/\bwith\b|\bbut\b|\band reciprocal\b/i)[0].match(/\b(aVR|aVL|aVF|V[1-6]|III|II|I)\b/g) || []))] : []; };
  const rate = +(t.match(/\b(\d{2,3})\s*(?:\/min|bpm|per minute)/i) || [])[1] || hr || 80;
  return { rate, rhythm: /fibrillation|\baf\b/i.test(t) ? 'af' : 'sinus', st_elevation: leadsIn(/st[- ]?(?:segment )?elevation[^.;]*?\b(?:in|leads?)\s+([^.;]*)/i), st_depression: leadsIn(/st[- ]?(?:segment )?depression[^.;]*?\b(?:in|leads?)\s+([^.;]*)/i),
    t_inversion: leadsIn(/t[- ]?wave inversion[^.;]*?\b(?:in|leads?)\s+([^.;]*)/i), q_waves: leadsIn(/q[- ]?waves?[^.;]*?\b(?:in|leads?)\s+([^.;]*)/i), note: '' };
}
const cleanEcg = (e, hr, txt) => {
  if (!e || typeof e !== 'object') return ecgFromText(txt, hr);
  const L = (v) => (Array.isArray(v) ? v.filter((x) => LEADS12.includes(x)) : []);
  return { rate: clamp(+e.rate || hr || 80, 20, 220), rhythm: String(e.rhythm || 'sinus').toLowerCase(), st_elevation: L(e.st_elevation), st_depression: L(e.st_depression), t_inversion: L(e.t_inversion), q_waves: L(e.q_waves), note: String(e.note || '') };
};

function prepare(sc) {
  const c = JSON.parse(JSON.stringify(sc));
  c.baseline = { hr: 90, sbp: 120, dbp: 80, spo2: 97, rr: 18, temp: 37, gcs: 15, rhythm: 'sinus', ...(c.baseline || {}) };
  c.patient = c.patient || {}; c.sections = c.sections || {}; c.images = c.images || []; c.events = c.events || [];
  c.actions = (c.actions || []).filter((a) => a && a.id && a.label);
  c.ideal_path = (c.ideal_path || []).filter((s) => c.actions.some((a) => a.id === s.action));
  c.endings = (c.endings && c.endings.length ? c.endings : [{ id: 'end', title: 'Case closed', max_severity: 10, narrative: '' }]).slice().sort((a, b) => a.max_severity - b.max_severity);
  c.time_limit = c.time_limit || 120;
  if (c.start_severity == null) { const lv = ['hr', 'sbp', 'spo2', 'rr', 'temp', 'gcs'].reduce((n, k) => n + status(k, c.baseline[k]), 0); c.start_severity = clamp(Math.round(lv * 0.8 + 1), 1, 7); }
  for (const a of c.actions) a.mod = modalityOf(a);
  return c;
}
const levelOf = (sev) => (sev <= 2.5 ? 0 : sev <= 4.5 ? 1 : sev <= 7 ? 2 : 3);
const LEVEL_NAME = ['Stable', 'Guarded', 'Unstable', 'Critical'];
const clock = (t) => { const s = Math.max(0, Math.round(t * 60)); return `${String(Math.floor(s / 3600) * 60 + Math.floor((s % 3600) / 60)).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}`; };
const HEALTHY = { hr: 80, sbp: 120, dbp: 78, spo2: 98, rr: 16, temp: 37, gcs: 15 };

// the simulation core (no DOM): the student's run and the ideal run use the same one
function engine(sc, hooks = {}) {
  const A = new Map(sc.actions.map((a) => [a.id, a]));
  const st = { t: 0, sev: sc.start_severity, vit: { ...sc.baseline }, target: { ...sc.baseline }, done: new Map(), order: [], fired: new Map(), pend: [], results: [], traj: [{ t: 0, sev: sc.start_severity }], marks: [], events: [], over: false, why: '' };
  const clampSev = (v) => clamp(v, 0, 10);
  const applyEffect = (e) => {
    if (!e) return;
    for (const k of Object.keys(VR)) if (typeof e[k] === 'number' && e[k]) st.target[k] = clamp(+(st.target[k] + e[k]).toFixed(1), VR[k][0], VR[k][1]);
    if (st.target.dbp >= st.target.sbp) st.target.dbp = Math.max(20, st.target.sbp - 15);
    if (e.rhythm) st.target.rhythm = e.rhythm;
  };
  const recover = (f) => {
    f = Math.min(1, f);
    for (const k of Object.keys(HEALTHY)) { const d = HEALTHY[k] - st.target[k]; if (k === 'gcs' && d <= 0) continue; st.target[k] = +(st.target[k] + d * f).toFixed(1); }
    if (['st_elev', 'sinus_tach', 'brady'].includes(st.target.rhythm) && f >= 0.4) st.target.rhythm = 'sinus';
  };
  const point = () => { const l = st.traj[st.traj.length - 1]; if (!l || l.t !== st.t || l.sev !== st.sev) st.traj.push({ t: st.t, sev: st.sev }); };
  const unlessDone = (e) => (e.unless || []).some((id) => st.done.has(id));
  const delayOf = (a) => { const m = a.mod || 'other'; if (a.delay != null) return clamp(+a.delay || 0, 0, 240); return (a.minutes || 1) > 3 && a.category === 'investigate' ? a.minutes : (DEF_DELAY[m] ?? 20); };
  const costOf = (a) => { if (a.category !== 'investigate') return Math.max(0, a.minutes ?? 1); if (a.delay == null && (a.minutes || 1) > 3) return 2; return Math.max(0, a.minutes ?? 1); };

  // walk the clock to t1, firing events, releasing results and judging rescues at the moment each of them falls due
  const advance = (t1) => {
    for (let guard = 0; guard < 200; guard++) {
      let next = null;
      const consider = (when, kind, ref) => { if (when <= t1 + 1e-9 && (!next || when < next.when - 1e-9)) next = { when: Math.max(when, st.t), kind, ref }; };
      for (const e of sc.events) if (!st.fired.has(e.id) && !unlessDone(e)) consider(Math.max(e.at_minute, st.t), 'event', e);
      for (const r of st.results) if (!r.released) consider(Math.max(r.due, st.t), 'result', r);
      for (const r of st.pend) if (r.deadline < t1 - 1e-9) consider(r.deadline, 'rescue', r);
      if (!next) break;
      st.t = next.when;
      if (next.kind === 'event') {
        const e = next.ref; st.fired.set(e.id, st.t);
        applyEffect(e.effect); st.sev = clampSev(st.sev + (e.severity || 0));
        st.marks.push({ t: st.t, kind: 'event', label: e.narrative });
        st.events.push({ t: st.t, text: e.narrative });
        hooks.log?.({ type: 'event', time: st.t, text: e.narrative });
        if ((e.needs_action || []).length) st.pend.push({ ev: e, from: st.t, deadline: st.t + (e.needs_within || 5) });
      } else if (next.kind === 'result') { next.ref.released = true; hooks.result?.(next.ref); }
      else {
        const r = next.ref; st.pend.splice(st.pend.indexOf(r), 1);
        const ok = r.ev.needs_action.some((id) => st.done.has(id) && st.done.get(id).at >= r.from - 0.001 && st.done.get(id).at <= r.deadline + 0.001);
        if (!ok) { st.sev = clampSev(st.sev + 3); st.marks.push({ t: st.t, kind: 'event', label: 'Rescue missed' }); st.events.push({ t: st.t, text: 'No one acted in time. The crisis deepens.' }); hooks.log?.({ type: 'event', time: st.t, text: 'No one acted in time. The crisis deepens.' }); }
      }
      point();
      if (st.sev >= 10) return;
    }
    st.t = Math.max(st.t, t1); point();
  };
  const settle = () => {
    if (st.over) return;
    if (st.sev >= 10) { close('The patient has died.'); }
    else if (st.t >= sc.time_limit) close('Time is up. The situation has been closed.');
    hooks.changed?.();
  };
  const close = (why) => { if (st.over) return; st.over = true; st.why = why; point(); hooks.closed?.(); };
  const why = (a) => {
    const miss = (a.requires || []).find((id) => !st.done.has(id));
    if (miss) return `Do first: ${A.get(miss)?.label || miss}`;
    const wt = (a.requires || []).find((id) => st.results.some((r) => r.id === id && !r.released));
    if (wt) return `Waiting for the result: ${A.get(wt)?.label || wt}`;
    const blk = (a.blocked_if || []).find((id) => st.done.has(id));
    if (blk) return `Not appropriate after: ${A.get(blk)?.label || blk}`;
    return '';
  };
  const imgOf = (id) => sc.images.find((i) => i.id === id);
  const act = (a, force = false) => {
    if (st.over || st.done.has(a.id) || (!force && why(a))) return false;
    const t0 = st.t, cost = costOf(a), inv = a.category === 'investigate';
    st.done.set(a.id, { at: t0, end: t0 + cost }); st.order.push(a.id);
    const before = st.sev;
    applyEffect(a.effect); st.sev = clampSev(st.sev + (a.severity || 0));
    if (st.sev < before) recover((before - st.sev) * 0.22);
    st.marks.push({ t: t0, kind: 'action', id: a.id });
    const hasRes = a.mod && (inv || a.report || (Array.isArray(a.labs) && a.labs.length) || (a.ecg && typeof a.ecg === 'object') || a.image);
    let res = null;
    if (hasRes) { res = { id: a.id, a, mod: a.mod, ordered: t0, due: inv ? t0 + delayOf(a) : t0 + cost, released: false, seen: false, image: a.image && imgOf(a.image) }; st.results.push(res); }
    hooks.log?.({ type: inv ? 'order' : 'act', time: t0, a, cost, res, immediate: !!(res && res.due <= t0 + cost) });
    point();
    advance(t0 + cost);
    settle();
    return true;
  };
  const wait = (m) => { if (st.over) return; const t0 = st.t; hooks.log?.({ type: 'note', time: t0, text: `You wait and observe for ${m} minutes.` }); advance(t0 + m); settle(); };
  return { st, A, why, act, wait, close, advance, settle, delayOf, costOf };
}

// ============================================================ ECG drawing
const g = (x, c, w, a) => a * Math.exp(-(((x - c) / w) ** 2));
const sstep = (a, b, x) => { const t = clamp((x - a) / (b - a), 0, 1); return t * t * (3 - 2 * t); };
// monitor (single lead) beat, value about -1..1 for phase 0..1
function beat(r, ph, showST) {
  if (r === 'asystole') return 0.015 * Math.sin(ph * 30);
  if (r === 'vf') return 0.55 * Math.sin(ph * 41) * Math.sin(ph * 13 + 1) + 0.25 * Math.sin(ph * 67);
  if (r === 'vt') return 0.75 * Math.sin(ph * Math.PI * 2) + 0.12 * Math.sin(ph * Math.PI * 6);
  if (r === 'af') { const x = (ph * 7.3) % 1; return g(x, 0.5, 0.025, 0.9) - g(x, 0.46, 0.012, 0.15) - g(x, 0.55, 0.015, 0.2) + 0.05 * Math.sin(ph * 90) + 0.04 * Math.sin(ph * 37); }
  const st = r === 'st_elev' && showST, pw = r === 'brady' ? 0.06 : 0.05;
  const lift = st ? 0.34 * sstep(0.31, 0.35, ph) * (1 - sstep(0.55, 0.68, ph)) : 0;
  return g(ph, 0.18, pw, 0.12) - g(ph, 0.3, 0.012, 0.13) + g(ph, 0.33, 0.014, 1) - g(ph, 0.36, 0.014, 0.22) + g(ph, 0.62, 0.06, st ? 0.14 : 0.22) + lift;
}
// 12-lead: [R, S, T, P, Q] amplitudes in mV for a normal tracing
const LP = { I: [0.7, 0.1, 0.25, 0.1, 0.05], II: [1.0, 0.1, 0.3, 0.12, 0.05], III: [0.5, 0.1, 0.15, 0.08, 0.04], aVR: [0.1, 0.7, -0.25, -0.1, 0.02], aVL: [0.4, 0.12, 0.12, 0.05, 0.05], aVF: [0.8, 0.1, 0.25, 0.1, 0.04],
  V1: [0.2, 0.85, 0.05, 0.05, 0], V2: [0.45, 0.95, 0.4, 0.07, 0], V3: [0.75, 0.6, 0.38, 0.08, 0.02], V4: [1.15, 0.35, 0.38, 0.1, 0.04], V5: [1.0, 0.15, 0.32, 0.1, 0.06], V6: [0.85, 0.1, 0.26, 0.1, 0.06] };
function leadParams(lead, spec) {
  let [r, s, t, p, q] = LP[lead];
  let st = 0;
  if (spec.st_elevation.includes(lead)) { st = 0.4; t = Math.max(Math.abs(t), 0.35) * 1.3; }
  if (spec.st_depression.includes(lead)) { st = -0.18; t = t * 0.4; }
  if (spec.t_inversion.includes(lead)) t = -(Math.abs(t) + 0.18);
  if (spec.q_waves.includes(lead)) { q = 0.32; r *= 0.35; }
  if (spec.rhythm === 'af') p = 0;
  return { r, s, t, p, q, st };
}
function ecgBeats(spec, seconds) {
  const rr = 60 / clamp(spec.rate, 25, 200), out = []; let t = 0.12, seed = 7;
  const rnd = () => { seed = (seed * 16807) % 2147483647; return seed / 2147483647; };
  while (t < seconds + 2) { out.push(t); t += spec.rhythm === 'af' ? rr * (0.6 + rnd() * 0.8) : rr; }
  return out;
}
function ecgY(T, beats, p, spec) {
  let b = 0; while (b + 1 < beats.length && beats[b + 1] <= T) b++;
  const start = beats[b], rr = (beats[b + 1] || start + 0.8) - start, ph = clamp((T - start) / rr, 0, 1.2);
  const fast = clamp(0.8 / rr, 0.7, 1.4), w = (x) => x * (1 / fast + 0.2);
  const P = g(ph, 0.14, w(0.03), p.p), Q = -g(ph, 0.235, 0.008, p.q), R = g(ph, 0.265, 0.011, p.r), S = -g(ph, 0.295, 0.011, p.s);
  const ST = p.st * sstep(0.29, 0.34, ph) * (1 - sstep(0.52, 0.64, ph)), Tw = g(ph, 0.56, w(0.065), p.t);
  const f = spec.rhythm === 'af' ? 0.025 * Math.sin(T * 61) + 0.02 * Math.sin(T * 37) : 0;
  return P + Q + R + S + ST + Tw + f + 0.008 * Math.sin(T * 5);
}
const ECG_ROWS = [['I', 'aVR', 'V1', 'V4'], ['II', 'aVL', 'V2', 'V5'], ['III', 'aVF', 'V3', 'V6']];
function drawEcg(cv, spec, title) {
  const r = cv.getBoundingClientRect(), d = devicePixelRatio || 1, W = Math.max(200, r.width), H = Math.max(120, r.height);
  cv.width = W * d; cv.height = H * d; const x = cv.getContext('2d'); x.setTransform(d, 0, 0, d, 0, 0);
  x.fillStyle = '#fffafa'; x.fillRect(0, 0, W, H);
  const pm = W / 250;                                                 // px per mm: 10 s at 25 mm/s across the width
  x.lineWidth = 1;
  if (pm >= 1.7) { x.strokeStyle = '#f6e2e2'; x.beginPath(); for (let i = 0; i * pm <= W; i++) { x.moveTo(i * pm, 0); x.lineTo(i * pm, H); } for (let j = 0; j * pm <= H; j++) { x.moveTo(0, j * pm); x.lineTo(W, j * pm); } x.stroke(); }
  x.strokeStyle = '#ecc3c3'; x.beginPath(); for (let i = 0; i * 5 * pm <= W; i++) { x.moveTo(i * 5 * pm, 0); x.lineTo(i * 5 * pm, H); } for (let j = 0; j * 5 * pm <= H; j++) { x.moveTo(0, j * 5 * pm); x.lineTo(W, j * 5 * pm); } x.stroke();
  const rowH = H / 4, mv = rowH * 0.3, beats = ecgBeats(spec, 10.5);
  x.strokeStyle = '#26262b'; x.lineWidth = 1.6; x.lineJoin = 'round'; x.fillStyle = '#26262b'; x.font = '600 12px ui-sans-serif, system-ui, sans-serif';
  const trace = (lead, x0, T0, secs, base) => {
    const p = leadParams(lead, spec); x.beginPath();
    const n = Math.max(40, Math.round(secs * 25 * pm / 1.2));
    for (let i = 0; i <= n; i++) { const T = T0 + (secs * i) / n, px = x0 + (secs * 25 * pm * i) / n, py = base - ecgY(T, beats, p, spec) * mv; i ? x.lineTo(px, py) : x.moveTo(px, py); }
    x.stroke();
  };
  ECG_ROWS.forEach((row, ri) => row.forEach((lead, ci) => {
    const x0 = ci * W / 4, base = rowH * (ri + 0.55);
    trace(lead, x0 + 2, ci * 2.5, 2.5 - 0.02, base); x.fillText(lead, x0 + 8, base - rowH * 0.36);
    if (ci) { x.beginPath(); x.moveTo(x0, base - 8); x.lineTo(x0, base + 8); x.stroke(); }
  }));
  trace('II', 2, 0, 10 - 0.05, rowH * 3.55); x.fillText('II', 8, rowH * 3.55 - rowH * 0.36);
  x.fillStyle = '#6b6b70'; x.font = '11px ui-sans-serif, system-ui, sans-serif'; x.fillText(`25 mm/s${title ? '   ' + title : ''}`, 8, H - 6);
}

// ============================================================ the scenario screen
const ico = {
  back: '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M15 6l-6 6 6 6"/></svg>',
  search: '<svg viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><circle cx="11" cy="11" r="6.5"/><path d="M16 16l4.5 4.5"/></svg>',
  sound: '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 9.5v5h3.5L12 18.5v-13L7.5 9.5z"/><path class="w" d="M15.5 9a4 4 0 0 1 0 6M18 6.5a7.5 7.5 0 0 1 0 11"/></svg>',
  plus: '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" aria-hidden="true"><path d="M12 5v14M5 12h14"/></svg>',
  minus: '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" aria-hidden="true"><path d="M5 12h14"/></svg>',
  fit: '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/></svg>',
};
const RHYTHM_NAME = { sinus: 'Sinus rhythm', sinus_tach: 'Sinus tachycardia', st_elev: 'Sinus rhythm', af: 'Atrial fibrillation', vt: 'Ventricular tachycardia', vf: 'Ventricular fibrillation', brady: 'Sinus bradycardia', asystole: 'Asystole' };
const mon = (id, lbl, unit, c, big) => `<div class="mon-n ${big ? 'big' : ''}" style="--c:${c}" data-alarm="0"><span class="mon-k">${lbl}</span><span class="mon-u">${unit}</span><span class="mon-v"><b id="mon-${id}">--</b></span><svg class="spk" viewBox="0 0 100 18" preserveAspectRatio="none" aria-hidden="true"><polyline id="spk-${id}" fill="none" stroke="currentColor" stroke-width="1.4" vector-effect="non-scaling-stroke" points=""/></svg></div>`;

const svgi = (d, c = 'currentColor') => `<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="${c}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${d}</svg>`;
const TI = { order: svgi('<path d="M9 3h6M10 3v6l-5 9a2 2 0 0 0 2 3h10a2 2 0 0 0 2-3l-5-9V3"/>'), act: svgi('<path d="M5 12.5l4.5 4.5L19 7"/>'), event: svgi('<path d="M12 4l9 16H3z"/><path d="M12 10v4M12 17.5v.1"/>'), note: svgi('<circle cx="12" cy="12" r="8"/><path d="M12 8v4l3 2"/>'), result: svgi('<path d="M6 3h9l4 4v14H6z"/><path d="M9 12h7M9 16h7"/>') };
const CATCOL = { assess: '#2f6f80', investigate: '#7b4a8c', treat: '#1f7a74', procedure: '#a4532e', consult: '#8c7021', support: '#3f7d3a', dispose: '#26262b' };
// one short line (about 12 words) that opens to the full text on a click
const sn = (t, n = 12) => { t = String(t || '').trim(); const w = t.split(/\s+/); if (!t) return ''; if (w.length <= n + 2) return `<p class="sn1">${esc(t)}</p>`; return `<p class="sn" tabindex="0" role="button" aria-expanded="false"><span class="s">${esc(w.slice(0, n).join(' '))}<em>&hellip; more</em></span><span class="f">${esc(t)}</span></p>`; };
const sentences = (t) => String(t || '').split(/(?<=[.!?])["']?\s+(?=[A-Z'"])/).map((x) => x.trim()).filter(Boolean);
// where a value sits against its reference range
function refRange(ref) {
  const r = String(ref || ''); let m = r.match(/^\s*(?:<|<=|below)\s*([\d.]+)/i); if (m) return { lo: 0, hi: +m[1], open: 'hi' };
  m = r.match(/^\s*(?:>|>=|above)\s*([\d.]+)/i); if (m) return { lo: +m[1], hi: +m[1] * 1.6, open: 'lo' };
  m = r.match(/([\d.]+)\s*(?:-|to)\s*([\d.]+)/i); if (m && +m[2] > +m[1]) return { lo: +m[1], hi: +m[2] }; return null;
}
function gauge(l) {
  const rg = refRange(l.ref), v = parseFloat(String(l.value).replace(/[<>]/, '')); if (!rg || isNaN(v)) return '';
  const span = rg.hi - rg.lo, min = Math.min(rg.open === 'hi' ? 0 : rg.lo - span * 0.7, v - span * 0.1), max = Math.max(rg.hi + span * 0.7, v + span * 0.1), P = (x) => clamp(((x - min) / (max - min)) * 100, 1.5, 98.5);
  return `<span class="gz f${l.flag}"><i class="gb" style="left:${P(rg.lo)}%;width:${Math.max(2, P(rg.hi) - P(rg.lo))}%"></i><i class="gm" style="left:${P(v)}%"></i></span>`;
}

function play(sc, ref) {
  stopLoop(); wsOn();
  const p = sc.patient, tn = tone(sc.speciality || sc.subject || sc.disease || 'x');
  const ui = { mid: 'timeline', drawer: false, ord: false, dockL: false, tray: '', lastMech: null, mx: null, cat: sc.actions.some((a) => a.category === 'assess') ? 'assess' : CATS.find(([c]) => sc.actions.some((a) => a.category === c))?.[0] || 'assess', q: '', sel: 0, chart: 'triage', log: [], seq: 0, study: '', ecgView: {}, ecgSel: '', ecgCmp: '', formal: {}, beep: true, toast: null, toastT: 0, zoom: {}, shown: 0, ecgSeen: false, unseen: { labs: 0, imaging: 0, ecg: 0 }, chartNew: { history: 0, exam: 0 } };
  const eng = engine(sc, {
    log: (e) => { e.seq = ui.seq++; e.fresh = true; ui.log.push(e); if (ui.beep && e.a) { if (e.type === 'order') snd.order(e.a.mod || modalityOf(e.a)); else if (e.type === 'act') snd.act(`${e.a.label} ${e.a.detail || ''}`); } renderTimeline(); },
    result: (r) => { if (ui.beep) snd.result(r.mod); r.arrived = true; ui.log.push({ type: 'result', time: r.due, a: r.a, res: r, seq: ui.seq++, fresh: true }); if (r.mod === 'ecg') ui.ecgSeen = true; if (!(ui.drawer && ui.mid === tabOf(r))) ui.unseen[tabOf(r)]++; else r.seen = true; if (r.mod === 'ecg' && ui.mid === 'ecg') ui.ecgSel = ui.ecgSel || r.id; renderAll(); toast(r); },
    changed: () => refresh(),
    closed: () => {},
  });
  const st = eng.st, A = eng.A;
  const patient = createPatient(sc, eng, A);
  let jny = null;
  const tabOf = (r) => (r.mod === 'lab' ? 'labs' : r.mod === 'ecg' ? 'ecg' : 'imaging');
  const mrn = `MRN ${String(1000000 + (hash(sc.id || sc.disease || sc.title) % 8999999))}`;
  const bed = `${/ward/i.test(p.setting || '') ? 'W' : /icu|critical/i.test(p.setting || '') ? 'ICU' : 'ED'}-${(hash(sc.title || '') % 14) + 1}`;
  const allergy = p.allergy || p.allergies || '';

  ROOT.innerHTML = `<div class="sim sim-play wk" style="--t:${tn}">
    <header class="wk-top"><button class="wk-back" data-back>${ico.back}<span>All cases</span></button>
      <div class="wk-pt"><b>${esc(p.name || 'The patient')}</b><span>${esc([p.age ? p.age + ' y' : '', p.sex === 'F' ? 'Female' : p.sex === 'M' ? 'Male' : p.sex].filter(Boolean).join(' / '))}</span><span class="wk-sep"></span><span>${esc(mrn)}</span><span class="wk-sep"></span><span>Bed ${esc(bed)}</span>${p.setting ? `<span class="wk-sep"></span><span>${esc(p.setting)}</span>` : ''}${allergy ? `<span class="wk-alg">Allergy: ${esc(allergy)}</span>` : ''}</div>
      <div class="wk-clock" aria-label="Case time"><i class="dot"></i><b id="wk-clock">00:00</b></div>
      <button class="wk-btn" data-wait title="Let 10 minutes pass">Wait 10 min</button><button class="wk-btn solid" data-close>Close the case</button></header>
    <div class="wk-main" id="wk-main">
      <div class="wk-map" id="wk-map"></div>
      <aside class="wk-left">
        <section class="wk-mon" aria-label="Patient monitor"><div class="mon-head"><span>Bedside monitor</span><button class="mon-snd" data-snd aria-pressed="true" title="Ward sounds: monitor, alarms and lab (on)">${ico.sound}</button></div>
          <div class="mon-ecg"><canvas id="sim-ecg"></canvas><span class="mon-lbl" id="mon-rh">II</span></div><div class="mon-pl"><canvas id="sim-pl"></canvas><span class="mon-lbl pl">Pleth</span></div>
          <div class="mon-nums">${mon('hr', 'HR', 'bpm', '#42e08a', 1)}${mon('bp', 'NIBP', 'mmHg', '#f2f4f5', 1)}${mon('spo2', 'SpO2', '%', '#4cc9f0', 1)}${mon('rr', 'RR', '/min', '#f6d45a')}${mon('temp', 'TEMP', '&deg;C', '#f59e5b')}${mon('gcs', 'GCS', '/15', '#c9b6f2')}</div></section>
        <section class="wk-pstrip" id="wk-ps" aria-label="Patient condition"></section>
        <section class="wk-chart" aria-label="Chart"><nav class="wk-tabs" id="wk-ctabs"></nav><div class="wk-pane nos" id="wk-cpane"></div></section>
      </aside>
      <button class="dk-t" data-dock aria-label="Show or hide the patient panel">${ico.back}</button>
      <button class="ord-btn" data-ord>${ico.search}<span>Order</span><kbd>&#8984;K</kbd></button>
      <section class="wk-mid" id="wk-mid" aria-label="Results"><nav class="wk-tabs lg" id="wk-mtabs"></nav><div class="wk-pane" id="wk-mpane"></div></section>
      <div class="wk-toast" id="wk-toast" hidden></div>
      <aside class="wk-right" aria-label="Order entry"><div class="oe-h">Order entry<button data-ord-x aria-label="Close">${ico.minus}</button></div>
        <label class="oe-find">${ico.search}<input id="sp-q" autocomplete="off" spellcheck="false" placeholder="Type to order: aspirin, troponin, CT..." aria-label="Search orders"><kbd>&#8984;K</kbd></label>
        <nav class="oe-tabs" id="sp-tabs"></nav><div class="oe-list nos" id="sp-list" role="listbox"></div>
        <div class="oe-sofar"><div class="oe-sh">Orders so far <span id="oe-n"></span></div><ol class="nos" id="oe-so"></ol></div></aside>
    </div>
    ${sc.caution || sc.images.length ? `<footer class="wk-foot">${esc(sc.caution || '')}${sc.images.length ? ` <button class="cr-btn" data-credits>Image credits</button>` : ''}</footer>` : ''}
    <div class="wk-over" id="wk-over" hidden></div></div>`;
  ROOT.querySelector('[data-back]').onclick = () => { stopLoop(); mountSim(ROOT, HOOKS); };
  measure();
  // ---- the opening scene: the handover before the clock starts
  const b0 = sc.baseline, crit = levelOf(sc.start_severity) >= 2 || b0.hr > 130 || b0.sbp < 90 || b0.spo2 < 90;
  const tri = sentences(sc.triage || sc.intro || `${p.name || 'A patient'} is brought in. ${p.complaint || ''}`).slice(0, 6);
  const ECP = 'M0 60' + ' h70 l8-10 8 10 h20 l5 8 7-56 7 66 5-18 h30 q14-24 28 0 h40'.repeat(4) + ' h200';
  const scene = document.createElement('div'); scene.className = `scene ${crit ? 'crit' : ''}`;
  scene.innerHTML = `<div class="sc-glow"></div><svg class="sc-ecg" viewBox="0 0 1040 120" preserveAspectRatio="none" aria-hidden="true"><path d="${ECP}" fill="none" stroke="#42e08a" stroke-width="2.4" stroke-linejoin="round" pathLength="1"/></svg>
    <div class="sc-art" aria-hidden="true">${art(/icu|critical/i.test(p.setting || '') ? 'icu' : /ward/i.test(p.setting || '') ? 'ward' : 'ambulance', { tone: 'teal' })}</div>
    <div class="sc-in"><small class="sc-k">Case scenario</small>
      <div class="sc-card"><b>${esc(p.name || 'The patient')}</b><span>${esc([p.age ? p.age + ' years' : '', p.sex === 'F' ? 'Female' : p.sex === 'M' ? 'Male' : p.sex].filter(Boolean).join(', '))}</span><span class="cpx">${esc(p.setting || 'Emergency department')}</span><span class="cpx">Bed ${esc(bed)}</span></div>
      <div class="sc-tri"><small>Triage handover</small>${tri.map((t, i) => `<p style="animation-delay:${1.1 + i * 0.55}s">${esc(t)}</p>`).join('')}</div>
      <div class="sc-go" style="animation-delay:${1.5 + tri.length * 0.55}s"><span class="sc-clk"><i></i>00:00</span><button class="wk-btn solid big" data-start>Start the case</button><button class="sc-skip" data-start>Skip</button><small>Press Enter</small></div></div>`;
  ROOT.querySelector('.sim-play').append(scene);
  const startCase = () => { const sn0 = ROOT.querySelector('.scene'); if (!sn0) return; sn0.classList.add('out'); setTimeout(() => sn0.remove(), reduced() ? 0 : 450); ROOT.querySelector('.wk-clock')?.classList.add('run'); };
  scene.addEventListener('click', (e) => { if (e.target.closest('[data-start]')) startCase(); });
  scene.querySelector('.wk-btn')?.focus();

  // ---- monitor
  const cv = $v('#sim-ecg'), cx = cv.getContext('2d'), cv2 = $v('#sim-pl'), cx2 = cv2.getContext('2d');
  let W = 0, H = 0, H2 = 0, x = 0, last = performance.now(), phase = 0, lastY = 0, lastY2 = 0, ac = null, lastBeep = 0, lastSpk = 0, hrDur = 0;
  const hist = { hr: [], bp: [], spo2: [], rr: [], temp: [], gcs: [] };
  const spark = () => { for (const k in hist) { const h = hist[k]; if (h.length < 2) continue; const lo = Math.min(...h), hi = Math.max(...h), sp = Math.max(hi - lo, k === 'temp' ? 0.6 : k === 'gcs' ? 2 : 8); const mid = (hi + lo) / 2; const pts = h.map((v, i) => `${((i / 59) * 100).toFixed(1)},${(9 - ((v - mid) / sp) * 14).toFixed(1)}`).join(' '); const el = $v(`#spk-${k}`); if (el) el.setAttribute('points', pts); } };
  const sample = () => { const v = st.vit, push = (k, val) => { hist[k].push(val); if (hist[k].length > 60) hist[k].shift(); }; push('hr', v.hr); push('bp', v.sbp); push('spo2', v.spo2); push('rr', v.rr); push('temp', v.temp); push('gcs', v.gcs); spark(); };
  const size = () => { const r = cv.getBoundingClientRect(), d = devicePixelRatio || 1; W = Math.max(50, r.width); H = r.height; cv.width = W * d; cv.height = H * d; cx.setTransform(d, 0, 0, d, 0, 0); cx.fillStyle = '#0b1215'; cx.fillRect(0, 0, W, H);
    const r2 = cv2.getBoundingClientRect(); H2 = r2.height; cv2.width = W * d; cv2.height = H2 * d; cx2.setTransform(d, 0, 0, d, 0, 0); cx2.fillStyle = '#0b1215'; cx2.fillRect(0, 0, W, H2); x = 0; };
  size(); const ro = new ResizeObserver(() => { size(); measure(); }); ro.observe(cv);
  const setN = (k, txt, lvl) => { const el = $v(`#mon-${k}`); if (el) { if (el.textContent !== String(txt)) el.textContent = txt; el.parentElement.parentElement.dataset.alarm = lvl; } };
  const beep = (spo2) => snd.beep(spo2);
  const nums = () => {
    const v = st.vit, arrest = v.rhythm === 'vf' || v.rhythm === 'asystole';
    setN('hr', arrest ? '--' : Math.round(v.hr), arrest ? 2 : status('hr', v.hr)); setN('spo2', Math.round(v.spo2), status('spo2', v.spo2)); setN('rr', Math.round(v.rr), status('rr', v.rr));
    setN('temp', v.temp.toFixed(1), status('temp', v.temp)); setN('gcs', Math.round(v.gcs), status('gcs', v.gcs));
    setN('bp', `${Math.round(v.sbp)}/${Math.round(v.dbp)}`, Math.max(status('sbp', v.sbp), status('dbp', v.dbp)));
    let nm = RHYTHM_NAME[v.rhythm] || 'Sinus rhythm'; if (v.rhythm === 'sinus' || v.rhythm === 'st_elev') nm = v.hr > 100 ? 'Sinus tachycardia' : v.hr < 50 ? 'Sinus bradycardia' : 'Sinus rhythm';
    if (!arrest) { const hrEl = $v('#mon-hr'), dur = +(60 / clamp(v.hr, 30, 200)).toFixed(2); if (hrEl && dur !== hrDur) { hrDur = dur; hrEl.style.animationDuration = `${dur}s`; hrEl.classList.add('pulse'); } } else $v('#mon-hr')?.classList.remove('pulse');
    const rh = $v('#mon-rh'); if (rh && rh.textContent !== 'II  ' + nm) rh.textContent = 'II  ' + nm;
  };
  const loop = (now) => {
    if (!cv.isConnected) return stopLoop();
    const dt = Math.min(0.05, (now - last) / 1000); last = now;
    for (const k of Object.keys(VR)) { const d = st.target[k] - st.vit[k]; st.vit[k] += reduced() || Math.abs(d) < 0.02 ? d : d * Math.min(1, dt * 1.6); }
    st.vit.rhythm = st.target.rhythm;
    nums(); patient.tick(dt);
    if (ui.beep) { const v = st.vit; snd.alarm(v.rhythm === 'asystole' ? 'flat' : v.rhythm === 'vf' ? 'vf' : Math.max(status('hr', v.hr), status('spo2', v.spo2), status('sbp', v.sbp), status('rr', v.rr))); }
    if (now - lastSpk > 900) { lastSpk = now; sample(); }
    if (ui.shown !== st.t) { const d = st.t - ui.shown; ui.shown = reduced() || Math.abs(d) < 0.03 ? st.t : ui.shown + Math.sign(d) * Math.max(0.03, Math.abs(d) * Math.min(1, dt * 3)); const c = $v('#wk-clock'); if (c) c.textContent = clock(ui.shown); }
    const speed = 150, px = speed * dt, hz = clamp(st.vit.hr || 70, 30, 200) / 60;
    const steps = Math.max(1, Math.round(px)), mid = H * 0.6, amp = H * 0.36;
    for (let i = 0; i < steps; i++) {
      const np = phase + (px / steps) * hz / speed;
      if (np >= 1 && ui.beep && !['vf', 'asystole'].includes(st.vit.rhythm) && now - lastBeep > 250) { lastBeep = now; beep(st.vit.spo2); }
      phase = np % 1;
      const y = mid - beat(st.vit.rhythm, phase, ui.ecgSeen) * amp, nx = x + px / steps;
      cx.fillStyle = '#0b1215'; cx.fillRect(nx, 0, 14, H);
      cx.strokeStyle = st.vit.rhythm === 'vf' || st.vit.rhythm === 'asystole' ? '#ff6b5e' : '#42e08a'; cx.lineWidth = 1.8; cx.lineJoin = 'round'; cx.beginPath(); cx.moveTo(x, x ? lastY : y); cx.lineTo(nx, y); cx.stroke();
      const arrest = ['vf', 'asystole'].includes(st.vit.rhythm), amp2 = arrest ? 0.03 : clamp((st.vit.spo2 - 60) / 40, 0.15, 1) * clamp(st.vit.sbp / 110, 0.35, 1.1);
      const y2 = H2 * 0.86 - (g(phase, 0.4, 0.13, 1) + g(phase, 0.66, 0.1, 0.28)) * amp2 * H2 * 0.7;
      cx2.fillStyle = '#0b1215'; cx2.fillRect(nx, 0, 14, H2); cx2.strokeStyle = '#4cc9f0'; cx2.lineWidth = 1.5; cx2.lineJoin = 'round'; cx2.beginPath(); cx2.moveTo(x, x ? lastY2 : y2); cx2.lineTo(nx, y2); cx2.stroke(); lastY2 = y2;
      x = nx; lastY = y; if (x >= W) x = 0;
    }
    RAF = requestAnimationFrame(loop);
  };
  RAF = requestAnimationFrame(loop);
  if (reduced()) st.vit = { ...st.target };

  // ---- illustrations
  const plateOf = (a) => { const b = { ...a, illustration: '' }; return isScan(kindOf(b).kind) ? pick(b, { fresh: true }) : ''; };
  const thumb = (a) => {
    const im = a.image && sc.images.find((i) => i.id === a.image); if (im) return `<img src="${esc(im.file)}" alt="" style="width:100%;height:100%;object-fit:cover;border-radius:6px">`;
    const r = st.results.find((q) => q.id === a.id), open = st.done.has(a.id) && !(r && !r.released) || st.over;     // no findings in the picture before the result is out
    return pick(open ? a : { ...a, report: '', result: '' }, { small: true });
  };
  // ---- panels
  const researchFor = (id) => st.results.find((r) => r.id === id);
  const minsLeft = (r) => Math.max(1, Math.ceil(r.due - st.t - 1e-9));
  const tabsHtml = (id, items, cur) => items.map(([k, l, n]) => `<button class="${cur === k ? 'on' : ''}" data-${id}="${k}" role="tab" aria-selected="${cur === k}">${l}${n ? `<i>${n}</i>` : ''}</button>`).join('');
  const isHist = (a) => /^hx|history/i.test(a.id) || /^(ask|history|enquire|inquire|screen|take a history|explore|review|elicit|clarify)/i.test(a.label);

  function renderChart() {
    const done = st.order.map((id) => A.get(id)).filter((a) => a.category === 'assess' && a.result);
    const hist = done.filter(isHist), exam = done.filter((a) => !isHist(a));
    $v('#wk-ctabs').innerHTML = tabsHtml('ct', [['triage', 'Triage'], ['history', 'History', ui.chart !== 'history' ? ui.chartNew.history : 0], ['exam', 'Examination', ui.chart !== 'exam' ? ui.chartNew.exam : 0]], ui.chart);
    const note = (a) => `<article class="cn"><time>${clock(st.done.get(a.id).at)}</time><div><b>${esc(a.label)}</b>${sn(a.result, 12)}</div></article>`;
    const pane = $v('#wk-cpane');
    if (ui.chart === 'triage') pane.innerHTML = `<div class="tri">${p.complaint ? `<span class="cpx cc">${esc(p.complaint)}</span>` : ''}<ul>${sentences(sc.triage || sc.intro || `${p.name || 'A patient'} is brought in. ${p.complaint || ''}`).map((t) => `<li>${esc(t)}</li>`).join('')}</ul></div>`;
    else { const l = ui.chart === 'history' ? hist : exam; pane.innerHTML = l.length ? l.map(note).join('') : `<p class="emp">${ui.chart === 'history' ? 'No history taken yet. What you ask appears here.' : 'Nothing examined yet. Findings appear here as you examine.'}</p>`; }
  }

  function renderMidTabs() {
    const pend = (m) => st.results.some((r) => !r.released && tabOf(r) === m);
    const tab = (k, l) => `<button class="${ui.drawer && ui.mid === k ? 'on' : ''}" data-mt="${k}" role="tab" aria-selected="${ui.drawer && ui.mid === k}">${l}${ui.unseen[k] ? `<i class="new">${ui.unseen[k]}</i>` : pend(k) ? '<i class="pnd" title="Result pending"></i>' : ''}</button>`;
    $v('#wk-mtabs').innerHTML = tab('timeline', 'Timeline') + tab('labs', 'Labs') + tab('imaging', 'Imaging') + tab('ecg', 'ECG') + tab('patient', 'Patient') + `<button class="wk-x" data-mt-x aria-label="Close the panel">${ico.minus}</button>`;
  }

  function renderTimeline() {
    if (ui.mid !== 'timeline') return;
    const pane = $v('#wk-mpane');
    const items = ui.log.slice().sort((a, b) => b.time - a.time || b.seq - a.seq);
    const card = (e) => {
      const f = e.fresh ? ' nw' : ''; e.fresh = false;
      if (e.type === 'event') return `<article class="tl alert${f}"><time>${clock(e.time)}</time><i class="ti">${TI.event}</i><div>${sn(e.text, 12).replace('class="sn1"', 'class="sn1 b"').replace('class="sn"', 'class="sn b"')}</div></article>`;
      if (e.type === 'note') return `<article class="tl note${f}"><time>${clock(e.time)}</time><i class="ti">${TI.note}</i><div>${esc(e.text)}</div></article>`;
      if (e.type === 'result') return `<article class="tl res${f}"><time>${clock(e.time)}</time><i class="ti">${TI.result}</i><div><b>Result ready</b> <span class="cpx">${esc(e.a.label)}</span><span class="tl-m">${e.res.mod === 'lab' ? 'Labs' : e.res.mod === 'ecg' ? 'ECG' : 'Imaging'}</span></div></article>`;
      const a = e.a, inv = e.type === 'order', det = a.dose || a.detail, col = CATCOL[a.category] || '#2f6f80';
      const body = inv ? `<p class="sn1 mute">Result in about ${Math.max(1, Math.round(e.res.due - e.res.ordered))} min</p>` : sn(a.result, 12);
      return `<article class="tl ${inv ? 'ord' : 'act'}${f}" style="--k:${col}"><time>${clock(e.time)}</time><i class="ti" style="color:${col}">${inv ? TI.order : TI.act}</i><div><b>${esc(a.label)}</b> <span class="cpx" style="--k:${col}">${esc(CAT_NAME[a.category] || a.category)}</span>${det ? ` <span class="cpx dose">${esc(det)}</span>` : ''}<span class="tl-m">${e.cost || 0} min</span>${body}</div><span class="tl-th">${thumb(a)}</span></article>`;
    };
    pane.innerHTML = `<div class="tl-list nos">${items.length ? items.map(card).join('') : '<p class="emp big">The clock is running. Read the triage note, then decide what to do first. Your orders and everything that happens to the patient appear here.</p>'}</div>`;
  }

  function renderLabs() {
    if (ui.mid !== 'labs') return;
    const rs = st.results.filter((r) => r.mod === 'lab').slice().reverse();
    const pane = $v('#wk-mpane');
    if (!rs.length) { pane.innerHTML = '<p class="emp big">No laboratory tests ordered yet.</p>'; return; }
    pane.innerHTML = `<div class="lb-wrap nos">${rs.map((r) => {
      if (!r.released) return `<section class="lb"><header><span class="lb-art">${thumb(r.a)}</span><b>${esc(r.a.label)}</b><span>Ordered ${clock(r.ordered)}</span></header><table><tbody><tr class="pend"><td colspan="5"><i class="spin"></i>Pending &mdash; result in ${minsLeft(r)} min</td></tr></tbody></table></section>`;
      const rows = labRows(r);
      const arr = r.arrived; r.arrived = false; return `<section class="lb${arr ? ' arr' : ''}"><header><span class="lb-art">${thumb(r.a)}</span><b>${esc(r.a.label)}</b><span>Ordered ${clock(r.ordered)} &middot; Reported ${clock(r.due)}</span></header>${rows.length ? `<table><thead><tr><th>Test</th><th>Result</th><th class="gh">Against the reference range</th><th></th></tr></thead><tbody>${rows.map((l) => `<tr class="f${l.flag}"><td>${esc(l.test)}</td><td class="v"><b>${esc(l.value)}</b> <small>${esc(l.unit)}</small></td><td class="gc">${gauge(l)}<small class="rf">${esc(l.ref)}</small></td><td class="fl">${l.flag !== 'N' ? `<span title="${FLAG_TXT[l.flag]}">${l.flag}</span>` : ''}</td></tr>`).join('')}</tbody></table>` : `<div class="rep">${sn(r.a.result, 14)}</div>`}</section>`;
    }).join('')}</div>`;
    st.results.forEach((r) => { if (r.mod === 'lab' && r.released) r.seen = true; });
  }

  const reportHtml = (r) => {
    const text = String(r.a.report || r.a.result || '').trim();
    const parts = text.split(/\b(Technique|Indication|Findings|Impression|Conclusion|Comment|Recommendation)\s*:/i);
    let imp = '', rest = '';
    if (parts.length > 1) { for (let i = 1; i < parts.length; i += 2) { const body = (parts[i + 1] || '').trim(); if (/impression|conclusion/i.test(parts[i])) imp = body; else rest += `<h4>${esc(parts[i])}</h4><p>${esc(body)}</p>`; } if (parts[0].trim()) rest = `<p>${esc(parts[0].trim())}</p>` + rest; }
    else rest = `<p>${esc(text)}</p>`;
    return `<article class="rpt"><header><small>${r.mod === 'imaging' ? 'Imaging report' : 'Investigation report'}</small><h3>${esc(r.a.label)}</h3><div class="rpt-m"><span class="cpx">Performed ${clock(r.ordered)}</span><span class="cpx">Reported ${clock(r.due)}</span><span class="cpx">${esc(mrn)}</span></div></header>
      ${imp ? `<div class="imp-big"><small>Impression</small>${esc(imp)}</div>` : ''}<details class="rpt-d" ${imp ? '' : 'open'}><summary>Technique and findings</summary>${rest}</details></article>`;
  };
  function renderImaging() {
    if (ui.mid !== 'imaging') return;
    const rs = st.results.filter((r) => r.mod === 'imaging' || r.mod === 'other'), pane = $v('#wk-mpane');
    if (!rs.length) { pane.innerHTML = '<p class="emp big">No imaging or other investigations ordered yet.</p>'; return; }
    const rel = rs.filter((r) => r.released);
    if (!ui.study || !rs.some((r) => r.id === ui.study)) ui.study = (rel[rel.length - 1] || rs[rs.length - 1]).id;
    const cur = rs.find((r) => r.id === ui.study);
    const z = ui.zoom[cur.id] || (ui.zoom[cur.id] = { s: 1, x: 0, y: 0 });
    const chips = `<nav class="img-chips nos">${rs.slice().reverse().map((r) => `<button class="${r.id === cur.id ? 'on' : ''} ${r.released ? '' : 'pn'}" data-study="${esc(r.id)}">${esc(r.a.label)}<small>${r.released ? clock(r.due) : 'pending'}</small></button>`).join('')}</nav>`;
    let body;
    if (!cur.released) body = `<div class="rpt-pend"><i class="spin"></i><b>Pending &mdash; result in ${minsLeft(cur)} min</b><small>${esc(cur.a.label)}, ordered ${clock(cur.ordered)}</small></div>`;
    else if (cur.image) body = `<div class="img-split"><div class="viewer" data-viewer><div class="vw-tools"><button data-z="in" title="Zoom in">${ico.plus}</button><button data-z="out" title="Zoom out">${ico.minus}</button><button data-z="fit" title="Fit">${ico.fit}</button></div>
        <img class="${cur.arrived ? 'fadein' : ''}" src="${esc(cur.image.file)}" alt="${esc(cur.image.caption || cur.a.label)}" draggable="false" style="transform:translate(${z.x}px,${z.y}px) scale(${z.s})"><span class="vw-cap">${esc(cur.image.caption || '')}</span></div><div class="rpt-col nos">${reportHtml(cur)}</div></div>`;
    else if (plateOf(cur.a)) body = `<div class="img-split pl"><div class="plate-v" data-viewer><div class="vw-tools"><button data-z="in" title="Zoom in">${ico.plus}</button><button data-z="out" title="Zoom out">${ico.minus}</button><button data-z="fit" title="Fit">${ico.fit}</button></div><div class="plate ${cur.arrived ? 'fadein' : ''}" style="transform:translate(${z.x}px,${z.y}px) scale(${z.s})">${plateOf(cur.a)}</div></div><div class="rpt-col nos">${reportHtml(cur)}</div></div>`;
    else body = `<div class="rpt-solo nos">${reportHtml(cur)}</div>`;
    pane.innerHTML = `<div class="img-wrap">${chips}${body}</div>`;
    if (cur.released) cur.seen = true;
    cur.arrived = false;
  }

  function renderEcg() {
    if (ui.mid !== 'ecg') return;
    const rs = st.results.filter((r) => r.mod === 'ecg'), pane = $v('#wk-mpane');
    if (!rs.length) { pane.innerHTML = '<p class="emp big">No ECG recorded yet.</p>'; return; }
    const rel = rs.filter((r) => r.released);
    if (!ui.ecgSel || !rs.some((r) => r.id === ui.ecgSel)) ui.ecgSel = (rel[rel.length - 1] || rs[rs.length - 1]).id;
    const cur = rs.find((r) => r.id === ui.ecgSel), cmp = ui.ecgCmp && ui.ecgCmp !== cur.id ? rs.find((r) => r.id === ui.ecgCmp && r.released) : null;
    const spec = (r) => cleanEcg(r.a.ecg, Math.round(st.vit.hr), r.a.result);
    const list = `<nav class="ecg-list nos"><small>Recordings</small>${rs.slice().reverse().map((r) => `<button class="${r.id === cur.id ? 'on' : ''} ${cmp && r.id === cmp.id ? 'cmp' : ''} ${r.released ? '' : 'pn'}" data-ecg="${esc(r.id)}"><b>${esc(r.a.label)}</b><small>${r.released ? `${clock(r.due)} &middot; ${spec(r).rate}/min` : 'pending'}</small></button>`).join('')}</nav>`;
    let main;
    if (!cur.released) main = `<div class="rpt-pend"><i class="spin"></i><b>Pending &mdash; result in ${minsLeft(cur)} min</b><small>${esc(cur.a.label)}</small></div>`;
    else {
      const others = rel.filter((r) => r.id !== cur.id), s = spec(cur), realEcg = cur.image && ui.ecgView[cur.id] !== 'drawn';
      const ecgPic = (r) => { const z = ui.zoom['ecg:' + r.id] || (ui.zoom['ecg:' + r.id] = { s: 1, x: 0, y: 0 }); return `<div class="viewer ecg-img" data-viewer data-zk="ecg:${esc(r.id)}"><div class="vw-tools"><button data-z="in" title="Zoom in">${ico.plus}</button><button data-z="out" title="Zoom out">${ico.minus}</button><button data-z="fit" title="Fit">${ico.fit}</button></div><img src="${esc(r.image.file)}" alt="${esc(r.image.caption || r.a.label)}" draggable="false" style="transform:translate(${z.x}px,${z.y}px) scale(${z.s})"></div>`; };
      main = `<div class="ecg-main"><div class="ecg-bar"><span><b>${esc(cur.a.label)}</b> ${clock(cur.due)} &middot; Rate ${s.rate}/min &middot; ${s.rhythm === 'af' ? 'Irregularly irregular' : 'Regular'}</span>
        ${others.length ? `<label>Compare with <select id="ecg-cmp"><option value="">none</option>${others.map((o) => `<option value="${esc(o.id)}" ${cmp && cmp.id === o.id ? 'selected' : ''}>${esc(o.a.label)} (${clock(o.due)})</option>`).join('')}</select></label>` : ''}${cur.image ? `<button class="wk-btn sm" data-ecgview="${esc(cur.id)}">${realEcg ? 'Show the drawn trace' : 'Show the recorded ECG'}</button>` : ''}<button class="wk-btn sm" data-formal="${esc(cur.id)}">${ui.formal[cur.id] ? 'Hide the formal read' : 'Show the formal read'}</button></div>
        <div class="ecg-cvs ${cmp ? 'two' : ''}">${realEcg ? ecgPic(cur) : `<canvas data-ecgcv="${esc(cur.id)}"></canvas>`}${cmp ? (cmp.image && ui.ecgView[cmp.id] !== 'drawn' ? ecgPic(cmp) : `<canvas data-ecgcv="${esc(cmp.id)}"></canvas>`) : ''}</div>
        ${ui.formal[cur.id] ? `<div class="ecg-read"><small>Formal read</small>${esc(cur.a.result || '')}${s.note ? ` ${esc(s.note)}` : ''}</div>` : s.note ? '' : ''}</div>`;
    }
    pane.innerHTML = `<div class="ecg-wrap">${list}${main}</div>`;
    pane.querySelectorAll('canvas[data-ecgcv]').forEach((c) => { const r = rs.find((q) => q.id === c.dataset.ecgcv); if (!r) return; drawEcg(c, spec(r), `${r.a.label} ${clock(r.due)}`); });
    if (cur.released) cur.seen = true;
  }

  // ---- the case journey map
  const NOTE_STAGE = (id) => { const a = A.get(id); return a ? stageOf(a) : 'assess'; };
  function jModel() {
    const nodes = [{ id: 'start', kind: 'start', stage: 'arrival', t: 0, label: p.complaint || 'Arrival', art: art(/icu|critical/i.test(p.setting || '') ? 'icu' : /ward/i.test(p.setting || '') ? 'ward' : 'ambulance', { small: true }), color: '#6b7478' }];
    const feed = [...st.order.map((id) => ({ t: st.done.get(id).at, a: A.get(id) })), ...st.events.map((e, i) => ({ t: e.t, ev: e.text, i }))].sort((x, y) => x.t - y.t || (x.ev ? 1 : 0) - (y.ev ? 1 : 0));
    let last = 'arrival';
    for (const f of feed) {
      if (f.ev) { nodes.push({ id: `ev${f.i}`, kind: 'event', stage: last, t: f.t, label: f.ev.split(/\s+/).slice(0, 9).join(' ') + (f.ev.split(/\s+/).length > 9 ? '...' : ''), text: f.ev, color: '#a4532e' }); continue; }
      const a = f.a, res = st.results.find((r) => r.id === a.id), pend = !!(res && !res.released);
      last = stageOf(a);
      nodes.push({ id: a.id, kind: 'action', stage: last, t: f.t, label: a.label, a, cat: a.category, art: thumb(a), pending: pend, done: !!(res && res.released), color: CATCOL[a.category] || '#2f6f80', res });
    }
    if (!st.over) nodes.push({ id: 'now', kind: 'now', stage: last, t: st.t });
    else nodes.push({ id: 'closed', kind: 'end', stage: 'dispo', t: st.t, label: 'Case closed', sub: st.why, color: '#26262b' });
    return { nodes };
  }
  const resultLine = (n) => {
    const a = n.a, r = n.res;
    if (r && !r.released) return 'Result pending.';
    if (r && r.mod === 'lab') { const rows = labRows(r), ab = rows.filter((l) => l.flag !== 'N'); return ab.length ? ab.slice(0, 4).map((l) => `${l.test} ${l.value} ${l.unit}`.trim() + (l.flag !== 'N' ? ` (${l.flag})` : '')).join('; ') : rows.length ? 'All values are within the reference range.' : a.result || ''; }
    if (r && (r.mod === 'imaging' || r.mod === 'other') && a.report) { const m = String(a.report).match(/Impression\s*:\s*([\s\S]*)$/i); return (m ? m[1] : a.report).trim(); }
    return a.result || '';
  };
  function jCard(n) {
    if (n.kind === 'event') return `<div class="jc event"><span class="jc-art">${art('monitor', { tone: 'clay' })}</span><div><small>Event</small><h4>Something changed</h4></div><p>${esc(n.text)}</p></div>`;
    if (n.kind === 'start') return `<div class="jc"><span class="jc-art">${n.art.replace(/<svg /, '<svg ')}</span><div><small>Arrival</small><h4>${esc(p.name || 'The patient')}</h4></div><p>${esc((sc.triage || sc.intro || '').split(/(?<=[.!?])\s+/).slice(0, 2).join(' '))}</p></div>`;
    if (n.kind !== 'action') return '';
    const a = n.a, open = n.res && n.res.released ? tabOf(n.res) : '', det = a.dose || a.detail;
    return `<div class="jc"><span class="jc-art">${thumb(a)}</span><div><small>${esc(CAT_NAME[a.category] || a.category)}</small><h4>${esc(a.label)}</h4>${det ? `<small style="text-transform:none;letter-spacing:0">${esc(det)}</small>` : ''}</div><p>${esc(resultLine(n))}</p>${open ? `<div class="jc-act"><button data-open="${open}">Open in ${open === 'labs' ? 'Labs' : open === 'ecg' ? 'ECG' : 'Imaging'}</button></div>` : ''}</div>`;
  }
  const nextStep = () => {   // the next textbook step that can be done now; if it is blocked, the thing it needs first
    for (const step of sc.ideal_path) {
      let a = A.get(step.action); if (!a || st.done.has(a.id)) continue;
      for (let i = 0; i < 6 && a; i++) { const miss = (a.requires || []).map((id) => A.get(id)).find((x) => x && !st.done.has(x.id)); if (!miss) break; a = miss; }
      if (a && !st.done.has(a.id) && !eng.why(a)) return { a, step };
    }
    return null;
  };
  // ---- bedside scene: the centre of the screen. An illustrated patient who reacts, a tray of tools you drag or tap onto them,
  // equipment that appears on the patient as you use it, a lab that takes samples, and result tiles. Names only; details on hover.
  const TRAYS = [
    ['ask', 'Ask', 'M4 5h16v10H9l-5 4Z'],
    ['exam', 'Examine', 'M6 3v6a4 4 0 0 0 8 0V3M5 3h2M13 3h2M10 13v2a5 5 0 0 0 10 0v-2.5M20 8.500a2 2 0 1 0 0 4 2 2 0 0 0 0-4Z'],
    ['tests', 'Tests', 'M9 3h6M10 3v6L4.500 19a1.500 1.500 0 0 0 1.300 2h12.400a1.500 1.500 0 0 0 1.300-2L14 9V3M7.500 15h9'],
    ['treat', 'Treat', 'M10.500 20.500a4.950 4.950 0 0 1-7-7l10-10a4.950 4.950 0 0 1 7 7zM8.500 8.500l7 7'],
    ['proc', 'Procedures', 'M3 21l3.500-7M20.500 3.500c-7 .5-12 4-14 10.500l3.500 3.500c6.500-2 10-7 10.500-14zM12 12l-4 4'],
    ['decide', 'Decide', 'M5 12.500l4.500 4.500L19 7'],
  ];
  const trayOf = (a) => (a.category === 'assess' ? (isHist(a) ? 'ask' : 'exam') : a.category === 'investigate' ? 'tests' : a.category === 'treat' || a.category === 'support' ? 'treat' : a.category === 'procedure' || a.category === 'consult' ? 'proc' : 'decide');
  const targetOf = (a) => {
    const l = `${a.id} ${a.label}`.toLowerCase();
    if (a.category === 'investigate') { const m = modalityOf(a); return m === 'lab' ? 'lab' : m === 'ecg' ? 'chest' : 'scan'; }
    if (a.category === 'assess') return isHist(a) ? 'head' : /abdom|bowel|liver|renal/.test(l) ? 'abd' : /eye|pupil|neuro|gcs|head|throat/.test(l) ? 'head' : 'chest';
    if (/oxygen|mask|airway|intubat|ventilat|cpap|nebul/.test(l)) return 'head';
    if (a.category === 'procedure' || /defib|shock|pacing|cardiover|pad|chest drain|monitor/.test(l)) return 'chest';
    return 'arm';
  };
  const hasDone = (re) => sc.actions.some((a) => st.done.has(a.id) && re.test(`${a.id} ${a.label}`));
  const short = (t, n = 26) => { t = String(t || '').trim(); return t.length > n ? t.slice(0, n - 1).trimEnd() + '…' : t; };
  const female = /^f/i.test(String(p.sex || ''));
  function bedHTML() {
    const hair = female ? '<path class="hr" d="M126 180c-4-34 20-52 48-50 30 2 46 22 40 52-8-14-20-22-38-22-22 0-36 8-50 20Zm0 4c-6 24-8 52 4 66 8-10 6-34 8-52Z"/>' : '<path class="hr" d="M128 176c-2-32 22-48 46-46 28 2 42 20 38 46-10-16-22-24-40-24s-34 8-44 24Z"/>';
    return `<svg class="bed-svg" viewBox="0 0 900 400" role="img" aria-label="The patient in bed">
      <line x1="0" y1="338" x2="900" y2="338" class="floor"/>
      <g class="bedframe"><rect x="64" y="262" width="690" height="22" rx="8"/><rect x="48" y="170" width="16" height="114" rx="6"/><rect x="740" y="206" width="14" height="78" rx="6"/><path d="M96 284v54M720 284v54"/><rect x="70" y="222" width="676" height="42" rx="16" class="mat"/></g>
      <g class="stand"><path d="M470 60v278M440 338h60"/><rect x="448" y="64" width="44" height="64" rx="10" class="bag"/><path class="ivline" d="M470 128v36q0 20-30 24l-60 14"/></g>
      <g data-t="head" class="hot"><ellipse cx="148" cy="206" rx="64" ry="20" class="pillow"/>
        <g class="head"><circle cx="172" cy="182" r="44" class="skin"/>${hair}
          <g class="face"><circle cx="156" cy="180" r="3.600" class="eye"/><circle cx="188" cy="180" r="3.600" class="eye"/><path class="brow" d="M146 166q10-5 20 0M178 166q10-5 20 0"/><path class="mouth" d="M160 202q12 6 24 0"/></g>
          <path class="sweat" d="M200 150q-4 8 0 11q4-3 0-11ZM146 144q-4 8 0 11q4-3 0-11Z"/>
          <g class="mask"><path d="M146 190q26-22 52 0q-4 26-26 26t-26-26Z"/><path d="M198 196q40 30 90 18"/></g></g></g>
      <g class="body"><path class="blanket" d="M222 176q24-14 60-12h440q18 0 18 18v52H214V190q0-8 8-14Z"/><path class="fold" d="M240 178q60 18 120 6"/></g>
      <g data-t="chest" class="hot"><g class="chest"><ellipse cx="330" cy="188" rx="76" ry="30" class="chestspot"/><circle cx="318" cy="186" r="9" class="heart"/></g>
        <g class="leads"><circle cx="296" cy="176" r="4"/><circle cx="352" cy="176" r="4"/><circle cx="326" cy="204" r="4"/><path d="M296 176q-30-60 20-120M352 176q30-50 40-100M326 204q10 40 70 20"/></g>
        <g class="pads"><rect x="278" y="166" width="30" height="22" rx="5"/><rect x="352" y="196" width="30" height="22" rx="5"/></g></g>
      <g data-t="abd" class="hot"><ellipse cx="470" cy="204" rx="62" ry="26" class="spot"/></g>
      <g data-t="arm" class="hot"><path class="arm" d="M246 190q70 8 150-18" /><circle cx="396" cy="172" r="6" class="cannula"/></g>
      <g data-t="lab" class="machine lab"><rect x="780" y="252" width="104" height="86" rx="12"/><rect x="794" y="266" width="48" height="26" rx="5"/><circle cx="866" cy="274" r="5" class="led"/><circle cx="866" cy="292" r="5" class="led b"/><path d="M800 312h72M800 324h48"/><text x="832" y="246">Lab</text></g>
      <g data-t="scan" class="machine scan"><rect x="780" y="120" width="104" height="100" rx="12"/><circle cx="832" cy="170" r="30"/><circle cx="832" cy="170" r="12"/><circle cx="868" cy="136" r="5" class="led"/><text x="832" y="114">Scanner</text></g>
    </svg>`;
  }
  const ANCH = [['head', 'Ask'], ['chest', 'Examine'], ['abd', 'Abdomen'], ['arm', 'IV and drugs'], ['all', ''], ['lab', 'Lab'], ['scan', 'Scanner'], ['kit', 'Kit table'], ['cart', 'Defibrillator'], ['o2', 'Oxygen']];
  const PICK = { head: 'ask', chest: 'exam', abd: 'exam', arm: 'treat', lab: 'tests', scan: 'tests', kit: 'treat', cart: 'proc', o2: 'treat' };
  const mkTray = () => `<nav class="bz-tray" aria-label="What would you like to do">${TRAYS.map(([k, l, d]) => `<button data-tray="${k}" class="${ui.tray === k ? 'on' : ''}"><svg viewBox="0 0 24 24" width="26" height="26" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="${d}"/></svg><span>${l}</span><i data-n="${k}"></i></button>`).join('')}</nav>`;
  function renderBed() {
    const host = $v('#wk-map'); if (!host) return;
    if (!host.querySelector('.bz')) {
      host.classList.add('bed');
      host.innerHTML = `<div class="bz" data-lvl="0"><div class="bz-top"><div class="oe-mode" role="group" aria-label="Mode"><button data-guide="1">Guided</button><button data-guide="0">Exam mode</button></div><div class="bz-say" hidden></div><div class="bz-alert" hidden></div></div>
        <div class="bz-stage"><div class="bz-scene"><div class="bz-flat">${bedHTML()}</div><canvas class="bz-3d" hidden aria-label="The patient in 3D. Drag to turn."></canvas><div class="bz-anch">${ANCH.map(([t, n]) => `<i class="hot" data-t="${t}" data-name="${n}"></i>`).join('')}</div></div><div class="bz-side"><div class="bz-mon"></div><div class="bz-results"></div></div></div>
        <div class="bz-pick" hidden></div>${mkTray()}</div>`;
      const mon = $v('.wk-mon'), slot = host.querySelector('.bz-mon'); if (mon && slot) slot.append(mon);
      bindBed(host); start3D(host);
    }
    updateBed(host.querySelector('.bz'));
  }
  function start3D(host) {
    const canvas = host.querySelector('.bz-3d'), flat = host.querySelector('.bz-flat'), anch = host.querySelector('.bz-anch');
    if (!canvas || /[?&]flat\b/.test(location.search)) return;
    import('/static/patient3d.js').then(({ PatientScene }) => {
      const sc3 = new PatientScene(canvas, {
        gender: female ? 'female' : 'male',
        onReady: () => { flat.hidden = true; canvas.hidden = false; ui.s3dReady = true; sc3._resize(); updateBed(host.querySelector('.bz')); },
        onFail: () => { canvas.hidden = true; flat.hidden = false; ui.s3dReady = false; },
        onPick: (t) => { const m = PICK[t]; if (m) { ui.tray = m; ui.pq = ''; updateBed(host.querySelector('.bz')); } },
        onFrame: (pts, hover, flashT) => {
          for (const el of anch.children) { const q = pts[el.dataset.t]; if (!q) continue; el.style.transform = `translate(${q.x.toFixed(1)}px,${q.y.toFixed(1)}px)`; el.classList.toggle('hov', hover === el.dataset.t); }
        },
      });
      ui.s3d = sc3; canvas.hidden = true; sc3.canvas.hidden = true;
      canvas.hidden = true;
      // the canvas must be visible to size itself; show it under the flat picture until the model is ready
      canvas.hidden = false; canvas.style.opacity = '0'; sc3.canvas.addEventListener('transitionend', () => {});
      setTimeout(() => { canvas.style.opacity = ''; }, 0);
    }).catch((e) => { console.warn('3D unavailable', e); });
  }
  function updateBed(bz) {
    const v = st.vit, lvl = levelOf(st.sev);
    bz.dataset.lvl = lvl; bz.style.setProperty('--rr', `${(60 / clamp(v.rr || 16, 6, 60)).toFixed(2)}s`); bz.style.setProperty('--hr', `${(60 / clamp(v.hr || 70, 30, 200)).toFixed(2)}s`);
    bz.dataset.arrest = ['vf', 'asystole'].includes(v.rhythm) ? 1 : 0;
    const flag = { mask: /oxygen|mask|cpap|nebul|ventilat/i, iv: /iv lines|iv access|cannula|two iv/i, leads: /monitor|pulse oximeter/i, ecg: /12-lead|\becg\b|ecg/i, pads: /defib|pacing|pad/i };
    for (const k in flag) bz.dataset[k] = hasDone(flag[k]) ? 1 : 0;
    ui.s3d?.set({ lvl, rr: v.rr, hr: v.hr, arrest: bz.dataset.arrest === '1' ? 1 : 0, mask: bz.dataset.mask === '1', iv: bz.dataset.iv === '1', leads: bz.dataset.leads === '1', ecg: bz.dataset.ecg === '1', pads: bz.dataset.pads === '1', labBusy: st.results.some((r) => !r.released && r.mod === 'lab'), scanBusy: st.results.some((r) => !r.released && (r.mod === 'imaging' || r.mod === 'other')) });
    bz.querySelectorAll('[data-guide]').forEach((b) => b.classList.toggle('on', (b.dataset.guide === '1') === (ui.guide !== false)));
    const pendLab = st.results.some((r) => !r.released && r.mod === 'lab'), pendScan = st.results.some((r) => !r.released && (r.mod === 'imaging' || r.mod === 'other'));
    bz.querySelector('.machine.lab')?.classList.toggle('busy', pendLab); bz.querySelector('.machine.scan')?.classList.toggle('busy', pendScan);
    // counts on the tray buttons: what is ready to do
    for (const [k] of TRAYS) { const n = sc.actions.filter((a) => trayOf(a) === k && !st.done.has(a.id) && !eng.why(a)).length; const el = bz.querySelector(`[data-n="${k}"]`); if (el) el.textContent = n || ''; }
    // result tiles
    const tiles = st.results.slice().sort((a, b) => a.due - b.due).map((r) => {
      const a = r.a, ready = r.released, abn = ready && r.mod === 'lab' ? labRows(r).filter((l) => l.flag !== 'N').length : 0;
      return `<button class="rt ${ready ? 'ready' : 'wait'} ${abn ? 'abn' : ''}" ${ready ? `data-go="${tabOf(r)}"` : 'disabled'} title="${esc(a.label)}"><span class="rt-i">${ready ? tick : `<em>${minsLeft(r)}</em>`}</span><span class="rt-t">${esc(short(a.label, 22))}</span>${ready && r.mod === 'lab' ? `<small>${abn ? abn + ' abnormal' : 'normal'}</small>` : ready ? '<small>open</small>' : '<small>pending</small>'}</button>`;
    }).join('');
    bz.querySelector('.bz-results').innerHTML = tiles;
    if (ui.tray) drawPick(bz);
  }
  function drawPick(bz) {
    const box = bz.querySelector('.bz-pick'), k = ui.tray; if (!k) { box.hidden = true; return; }
    const list = sequence(sc.actions.filter((a) => trayOf(a) === k)), nx = ui.guide === false ? null : nextStep(), q = (ui.pq || '').toLowerCase();
    box.hidden = false;
    box.innerHTML = `<div class="bp-h"><b>${TRAYS.find((t) => t[0] === k)[1]}</b><span>Drag onto the patient, or tap</span><input class="bp-q" placeholder="Find…" value="${esc(ui.pq || '')}" aria-label="Find"><button data-tray-x aria-label="Close">${ico.minus}</button></div>
      <div class="bp-row">${list.filter((a) => !q || `${a.label} ${a.detail || ''}`.toLowerCase().includes(q)).map((a) => {
        const done = st.done.has(a.id), r = done ? '' : eng.why(a), st2 = done ? 'done' : /^Not appropriate/.test(r) ? 'no' : r ? 'lock' : 'ready';
        return `<button class="bp-c ${st2} ${nx && nx.a.id === a.id ? 'next' : ''}" data-a="${esc(a.id)}" draggable="${st2 === 'ready'}" title="${esc([a.label, a.dose || a.detail, r].filter(Boolean).join(' · '))}"><span class="bp-th">${thumb(a)}</span><b>${esc(short(a.label, 30))}</b><small>${done ? '✓ done' : r ? esc(short(r.replace(/^Do first: /, 'First: '), 28)) : `${eng.costOf(a)} min`}</small></button>`;
      }).join('') || '<p class="emp">Nothing matches.</p>'}</div>`;
  }
  function say(text, who = 'patient') {
    const b = $v('.bz-say'); if (!b || !text) return;
    b.hidden = false; b.dataset.who = who; b.textContent = short(String(text).replace(/<[^>]+>/g, ''), 150); b.classList.remove('in'); void b.offsetWidth; b.classList.add('in');
    clearTimeout(ui.sayT); ui.sayT = setTimeout(() => { b.hidden = true; }, 7000);
  }
  function alertBar(text) {
    const b = $v('.bz-alert'); if (!b) return;
    b.hidden = false; b.textContent = short(text, 110); b.classList.remove('in'); void b.offsetWidth; b.classList.add('in');
    clearTimeout(ui.alT); ui.alT = setTimeout(() => { b.hidden = true; }, 6500);
  }
  // an item travels from the tray to the part of the patient (or the machine) it is used on, then the order is placed
  function useItem(a, fromEl) {
    if (!a || st.over) return;
    const why = st.done.has(a.id) ? '' : eng.why(a);
    if (st.done.has(a.id)) return;
    const bz = $v('.bz'); if (!bz) return;
    if (why) { const el = fromEl || bz.querySelector(`[data-a="${CSS.escape(a.id)}"]`); el?.classList.remove('shake'); void el?.offsetWidth; el?.classList.add('shake'); alertBar(why.replace(/^Do first:/, 'First:')); return; }
    const t = targetOf(a), dst = bz.querySelector(`${ui.s3dReady ? '.bz-anch' : '.bz-flat'} [data-t="${t}"]`), src = fromEl || bz.querySelector(`[data-tray="${trayOf(a)}"]`);
    const go = () => { doOrder(a); const l = a.result && isHist(a) ? a.result : ''; if (l) say(l); };
    if (a.category === 'dispose' || !dst || !src || reduced() || !fromEl?.animate) return go();
    const s = src.getBoundingClientRect(), d = dst.getBoundingClientRect(), fly = document.createElement('div');
    fly.className = 'bz-fly'; fly.innerHTML = thumb(a); document.body.append(fly);
    const x0 = s.left + s.width / 2 - 28, y0 = s.top + s.height / 2 - 28, x1 = d.left + d.width / 2 - 28, y1 = d.top + d.height / 2 - 28;
    fly.animate([{ transform: `translate(${x0}px,${y0}px) scale(1)`, opacity: 1 }, { transform: `translate(${(x0 + x1) / 2}px,${Math.min(y0, y1) - 60}px) scale(1.15)`, opacity: 1, offset: 0.5 }, { transform: `translate(${x1}px,${y1}px) scale(.7)`, opacity: 0.95 }], { duration: 520, easing: 'cubic-bezier(.3,.7,.3,1)' }).onfinish = () => { fly.remove(); dst.classList.add('hit'); setTimeout(() => dst.classList.remove('hit'), 700); go(); };
  }
  function bindBed(host) {
    host.addEventListener('click', (e) => {
      const tr = e.target.closest('[data-tray]'); if (tr) { ui.tray = ui.tray === tr.dataset.tray ? '' : tr.dataset.tray; ui.pq = ''; updateBed(host.querySelector('.bz')); if (!ui.tray) host.querySelector('.bz-pick').hidden = true; return; }
      if (e.target.closest('[data-tray-x]')) { ui.tray = ''; host.querySelector('.bz-pick').hidden = true; updateBed(host.querySelector('.bz')); return; }
      const hot = e.target.closest('.hot'); if (hot && !e.target.closest('.bz-pick')) { const m = { head: 'ask', chest: 'exam', abd: 'exam', arm: 'treat' }[hot.dataset.t]; if (m) { ui.tray = m; ui.pq = ''; updateBed(host.querySelector('.bz')); } return; }
      const mach = e.target.closest('.machine'); if (mach) { ui.tray = 'tests'; ui.pq = ''; updateBed(host.querySelector('.bz')); return; }
      const c = e.target.closest('.bp-c'); if (c) { useItem(A.get(c.dataset.a), c); }
    });
    host.addEventListener('input', (e) => { if (e.target.classList.contains('bp-q')) { ui.pq = e.target.value; const pos = e.target.selectionStart; drawPick(host.querySelector('.bz')); const q = host.querySelector('.bp-q'); q.focus(); q.setSelectionRange(pos, pos); } });
    host.addEventListener('dragstart', (e) => { const c = e.target.closest('.bp-c'); if (!c) return; e.dataTransfer.setData('text/plain', c.dataset.a); e.dataTransfer.effectAllowed = 'move'; host.querySelector('.bz').classList.add('dragging'); ui.drag = c.dataset.a; });
    host.addEventListener('dragend', () => { host.querySelector('.bz')?.classList.remove('dragging', 'over'); ui.drag = ''; });
    const stage = host.querySelector('.bz-stage');
    stage.addEventListener('dragover', (e) => { if (ui.drag) { e.preventDefault(); host.querySelector('.bz').classList.add('over'); } });
    stage.addEventListener('dragleave', (e) => { if (!stage.contains(e.relatedTarget)) host.querySelector('.bz').classList.remove('over'); });
    stage.addEventListener('drop', (e) => { e.preventDefault(); const id = e.dataTransfer.getData('text/plain') || ui.drag; host.querySelector('.bz').classList.remove('dragging', 'over'); const a = A.get(id); if (a) { const dst = e.target.closest('[data-t]'); useItem(a, dst ? null : null); } });
  }
  const renderJourney = renderBed;
  // docks: the map is the page; the monitor, the order entry and the results dock around it
  function applyLayout() {
    const m = $v('#wk-main'); if (!m) return;
    m.classList.toggle('lc', !ui.dockL); m.classList.toggle('oo', ui.ord);
    const lw = ui.dockL ? ($v('.wk-left')?.offsetWidth || 0) : 0; m.style.setProperty('--ldw', `${lw}px`);
    m.style.setProperty('--cardl', `${lw + 22}px`);
    $v('#wk-mid')?.classList.toggle('open', ui.drawer);
    const mr = m.getBoundingClientRect(), dh = ui.drawer ? Math.min(mr.height * 0.6, 520) : 52;
    jny?.setInsets({ l: lw ? lw + 22 : 14, r: 14, t: 62, b: dh + 22 });
  }
  // ---- patient response
  function fillLast() {
    const box = patient.lastBox(); if (!box) return;
    const m = ui.lastMech; if (!m) { box.innerHTML = ''; return; }
    box.className = `pt-last ${m.resp.harm ? 'bad' : ''}`;
    box.innerHTML = `<small>Last treatment</small><b>${esc(m.a.label)}</b><ol>${m.resp.mechanism.map((t) => `<li>${esc(t)}</li>`).join('')}</ol><button class="replay" data-replay>Replay the animation</button>`;
  }
  function renderPatient() {
    if (!ui.drawer || ui.mid !== 'patient') return;
    const pane = $v('#wk-mpane');
    if (!pane.querySelector('.pt')) { patient.mountTab(pane); fillLast(); }
  }
  function showMech(a) {
    const r = patient.respOf(a), host = $v('#wk-main'); if (!host) return;
    ui.lastMech = { a, resp: r }; ui.mx?.stop?.();
    ui.mx = mechanism(host, { title: a.label, dose: a.dose || a.detail || '', art: pick(a), steps: r.mechanism, harm: r.harm, marker: r.marker, systems: r.systems },
      { arrive: () => { const keys = Object.keys(r.systems); if (keys.length) patient.lit(keys, r.harm); }, onClose: () => {} });
    fillLast();
  }

  function openTab(k) { ui.mid = k; ui.drawer = true; ui.ord = false; $v('#wk-toast').hidden = true; renderMid(); applyLayout(); }
  function renderMid() {
    if (ui.drawer) { for (const r of st.results) if (r.released && tabOf(r) === ui.mid) r.seen = true; ui.unseen[ui.mid] = 0; }
    for (const m of ['labs', 'imaging', 'ecg']) ui.unseen[m] = st.results.filter((r) => r.released && !r.seen && tabOf(r) === m).length;
    renderMidTabs(); if (ui.drawer) { renderTimeline(); renderLabs(); renderImaging(); renderEcg(); renderPatient(); } renderJourney();
  }
  const renderAll = () => { patient.sync(); renderMid(); renderChart(); drawPal(); const ps = $v('#wk-ps'); if (ps && !ps.firstElementChild) patient.mountStrip(ps); };

  // ---- order entry
  const visible = () => {
    const q = ui.q.trim().toLowerCase();
    if (!q) return sequence(sc.actions.filter((a) => a.category === ui.cat));
    const words = q.split(/\s+/);
    const sc2 = (a) => { const hay = `${a.label} ${a.detail || ''} ${a.dose || ''} ${CAT_NAME[a.category] || ''}`.toLowerCase(); if (!words.every((w) => hay.includes(w))) return -1; const lab = a.label.toLowerCase(); return lab.startsWith(q) ? 3 : lab.split(/[\s(,\/-]+/).some((w) => w.startsWith(words[0])) ? 2 : 1; };
    return sc.actions.map((a) => [a, sc2(a)]).filter(([, s]) => s > 0).sort((a, b) => b[1] - a[1]).map(([a]) => a).slice(0, 40);
  };
  // Orders in the order a clinician would do them: what can be done now first, then what needs an earlier step, then what no longer suits.
  // Guided: sorted by dependency, then by the textbook sequence. Exam: by dependency, then alphabetically, so the order gives nothing away.
  const depthOf = (a, seen = new Set()) => (seen.has(a.id) ? 0 : 1 + Math.max(0, ...(a.requires || []).map((id) => (A.get(id) ? depthOf(A.get(id), new Set([...seen, a.id])) : 0))));
  const stepIdx = (a) => { const i = sc.ideal_path.findIndex((x) => x.action === a.id); return i < 0 ? 99 : i; };
  const bucket = (a) => { if (st.done.has(a.id)) return 3; const r = eng.why(a); return !r ? 0 : /^Not appropriate/.test(r) ? 2 : 1; };
  function sequence(list) {
    const key = (a) => [bucket(a), depthOf(a), ui.guide === false ? 0 : stepIdx(a), eng.costOf(a)];
    return list.slice().sort((a, b) => { const x = key(a), y = key(b); for (let i = 0; i < 4; i++) if (x[i] !== y[i]) return x[i] - y[i]; return a.label.localeCompare(b.label); });
  }
  const BUCKET = ['Ready now', 'After a first step', 'Not suitable now', 'Done'];
  function drawPal() {
    const list = $v('#sp-list'), keep = list.scrollTop, q = ui.q.trim(), rows = visible();
    const dn = (c) => sc.actions.filter((a) => a.category === c && st.done.has(a.id)).length;
    $v('#sp-tabs').innerHTML = CATS.filter(([c]) => sc.actions.some((a) => a.category === c)).map(([c, l]) => `<button class="${!q && ui.cat === c ? 'on' : ''}" data-tab="${c}">${l}${dn(c) ? `<i>${dn(c)}</i>` : ''}</button>`).join('');
    const sel = clamp(ui.sel, 0, Math.max(0, rows.length - 1)); ui.sel = sel;
    let lastB = -1;
    const head = (a) => { if (q) return ''; const b = bucket(a); if (b === lastB) return ''; lastB = b; return `<p class="oc-h">${BUCKET[b]}</p>`; };
    const mode = q ? '' : `<div class="oc-mode" role="group" aria-label="Order of the list"><button data-guide="1" class="${ui.guide === false ? '' : 'on'}" title="Listed in the order a clinician would do them">Guided order</button><button data-guide="0" class="${ui.guide === false ? 'on' : ''}" title="Listed neutrally, like an exam">Exam mode</button></div>`;
    list.innerHTML = mode + rows.map((a, i) => head(a) + ((a, i) => {
      const done = st.done.has(a.id), r = done ? '' : eng.why(a), inv = a.category === 'investigate', m = inv ? a.mod : '';
      const cost = eng.costOf(a), tat = inv ? eng.delayOf(a) : 0;
      return `<button class="oc ${done ? 'done' : ''} ${q && i === sel ? 'act' : ''}" role="option" data-a="${esc(a.id)}" ${done || r || st.over ? 'disabled' : ''} ${r ? `title="${esc(r)}"` : ''}>
        <span class="oc-th">${thumb(a)}</span><span class="oc-b"><span class="oc-t"><b>${esc(a.label)}</b>${done ? `<span class="oc-ok">${tick}</span>` : `<em>${cost} min</em>`}</span>
        ${(a.dose || a.detail) ? `<small>${esc(a.dose || a.detail)}</small>` : ''}${inv && !done && m ? `<small class="oc-tat">Result in about ${tat} min</small>` : ''}${r ? `<small class="oc-r">${esc(r)}</small>` : ''}${q ? `<small class="oc-c">${esc(CAT_NAME[a.category] || a.category)}</small>` : ''}</span></button>`;
    })(a, i)).join('') || '<p class="emp">No such order. Try another word.</p>';
    if (!list.dataset.bound) { list.dataset.bound = 1; list.addEventListener('click', (e) => { const g = e.target.closest('[data-guide]'); if (g) { ui.guide = g.dataset.guide === '1'; drawPal(); } }); }
    list.scrollTop = keep;
    const act = list.querySelector('.act'); if (act && act.scrollIntoView) act.scrollIntoView({ block: 'nearest' });
    const so = st.order.map((id) => A.get(id)), ol = $v('#oe-so'); $v('#oe-n').textContent = so.length ? `(${so.length})` : '';
    ol.innerHTML = so.length ? so.slice().reverse().map((a) => `<li><time>${clock(st.done.get(a.id).at)}</time><span>${esc(a.label)}</span></li>`).join('') : '<li class="emp">Nothing ordered yet.</li>';
  }

  // ---- state changes
  function refresh() {
    if (st.over) showOver();
    renderAll();
  }
  function showOver() {
    const o = $v('#wk-over'); if (!o.hidden) return;
    o.hidden = false; o.innerHTML = `<div class="ov-card"><small>Case closed</small><h3>${esc(st.why)}</h3><p>Your decisions are ready to review.</p><button class="wk-btn solid big" data-debrief>See the decision review</button></div>`;
    $v('[data-wait]').disabled = true; $v('[data-close]').textContent = 'Decision review';
  }
  function toast(r) {
    const t = $v('#wk-toast'); if (!t) return;
    if (ui.drawer && ui.mid === tabOf(r)) return; t.hidden = false; t.dataset.tab = tabOf(r); t.classList.remove('in'); void t.offsetWidth; t.classList.add('in');
    t.innerHTML = `<b>Result ready</b> ${esc(r.a.label)}<span>Open ${tabOf(r) === 'labs' ? 'Labs' : tabOf(r) === 'ecg' ? 'ECG' : 'Imaging'}</span>`;
    clearTimeout(ui.toastT); ui.toastT = setTimeout(() => { t.hidden = true; }, 5200);
  }
  const fx = (kind) => { if (reduced()) return; const m = $v('.wk-mon'); if (!m) return; const d = document.createElement('div'); d.className = `fx ${kind}`; d.innerHTML = kind === 'infuse' ? '<i></i><i></i><i></i><span>Infusing</span>' : ''; m.append(d); setTimeout(() => d.remove(), kind === 'shock' ? 900 : 3200); };
  const doOrder = (a) => {
    if (!a || st.over) return;
    if (eng.act(a)) {
      if (/defibril|\bshock\b|cardioversion/i.test(`${a.id} ${a.label}`)) fx('shock');
      else if (['treat', 'support'].includes(a.category) && /\biv\b|infus|bolus|fluid|saline|drip|inject|\bim\b/i.test(`${a.label} ${a.dose || ''} ${a.detail || ''}`)) fx('infuse');
      if (a.category === 'dispose' && !st.over) { eng.close(`You decided on disposition: ${a.label.toLowerCase()}.`); refresh(); }
      ui.chartNew.history = 0; ui.chartNew.exam = 0;
      if (a.category === 'assess' && a.result) { const k = isHist(a) ? 'history' : 'exam'; if (ui.chart !== k) ui.chartNew[k]++; }
      renderAll();
      if (playsMechanism(a)) showMech(a);
      const el = ROOT.querySelector(`.oc[data-a="${CSS.escape(a.id)}"]`); if (el) { el.classList.add('flash'); }
    }
  };

  ROOT.querySelector('.sim-play').addEventListener('click', (e) => {
    const go = e.target.closest('[data-go]'); if (go) { openTab(go.dataset.go); return; }
    const ph = e.target.closest('[data-phase]'); if (ph) { const id = ph.dataset.phase; return; }
    const gd = e.target.closest('[data-guide]'); if (gd) { ui.guide = gd.dataset.guide === '1'; drawPal(); renderJourney(); return; }
    if (e.target.closest('[data-dock]')) { ui.dockL = !ui.dockL; applyLayout(); return; }
    if (e.target.closest('[data-ord]')) { ui.ord = true; applyLayout(); setTimeout(() => $v('#sp-q')?.focus(), 360); return; }
    if (e.target.closest('[data-ord-x]')) { ui.ord = false; applyLayout(); return; }
    if (e.target.closest('[data-mt-x]')) { ui.drawer = false; renderMid(); applyLayout(); return; }
    const b = e.target.closest('button'); if (!b) return;
    if (b.dataset.open) { openTab(b.dataset.open); return; }
    if (b.dataset.replay !== undefined) { if (ui.lastMech) showMech(ui.lastMech.a); return; }
    if (b.dataset.a) { if (!b.disabled) doOrder(A.get(b.dataset.a)); }
    else if (b.dataset.tab) { ui.cat = b.dataset.tab; ui.q = ''; ui.sel = 0; $v('#sp-q').value = ''; $v('#sp-list').scrollTop = 0; drawPal(); $v('#sp-list').scrollTop = 0; }
    else if (b.dataset.mt) { if (ui.drawer && ui.mid === b.dataset.mt) { ui.drawer = false; renderMid(); applyLayout(); } else openTab(b.dataset.mt); }
    else if (b.dataset.ct) { ui.chart = b.dataset.ct; if (ui.chartNew[ui.chart]) ui.chartNew[ui.chart] = 0; renderChart(); }
    else if (b.dataset.study) { ui.study = b.dataset.study; renderImaging(); }
    else if (b.dataset.ecg) { ui.ecgSel = b.dataset.ecg; renderEcg(); }
    else if (b.dataset.ecgview) { ui.ecgView[b.dataset.ecgview] = ui.ecgView[b.dataset.ecgview] === 'drawn' ? 'real' : 'drawn'; renderEcg(); }
    else if (b.dataset.formal) { ui.formal[b.dataset.formal] = !ui.formal[b.dataset.formal]; renderEcg(); }
    else if (b.dataset.z) { const vw = b.closest('[data-viewer]'), z = ui.zoom[vw?.dataset.zk || ui.study]; if (!z) return; z.s = b.dataset.z === 'fit' ? 1 : clamp(z.s * (b.dataset.z === 'in' ? 1.35 : 1 / 1.35), 0.6, 6); if (b.dataset.z === 'fit' || z.s <= 1) { z.x = 0; z.y = 0; } const im = vw.querySelector('img, .plate'); if (im) im.style.transform = `translate(${z.x}px,${z.y}px) scale(${z.s})`; }
    else if (b.dataset.snd !== undefined) { ui.beep = !ui.beep; b.setAttribute('aria-pressed', String(ui.beep)); b.title = `Ward sounds: monitor, alarms and lab (${ui.beep ? 'on' : 'off'})`; snd.set(ui.beep); if (ui.beep) { snd.unlock(); beep(98); } }
    else if (b.dataset.wait !== undefined) { if (!st.over) { eng.wait(10); renderAll(); } }
    else if (b.dataset.close !== undefined) { if (!st.over) eng.close('You closed the case.'); debrief(); }
    else if (b.dataset.debrief !== undefined) debrief();
  });
  ROOT.addEventListener('click', (e) => { const n = e.target.closest('.sn'); if (n) { const o = n.classList.toggle('open'); n.setAttribute('aria-expanded', String(o)); } });
  ROOT.addEventListener('keydown', (e) => { if ((e.key === 'Enter' || e.key === ' ') && e.target.classList?.contains('sn')) { e.preventDefault(); e.target.click(); } });
  $v('#wk-toast').addEventListener('click', () => openTab($v('#wk-toast').dataset.tab));
  $v('#wk-mpane').addEventListener('change', (e) => { if (e.target.id === 'ecg-cmp') { ui.ecgCmp = e.target.value; renderEcg(); } });
  // pan and wheel zoom for the image viewer
  { let drag = null; const pane = $v('#wk-mpane');
    pane.addEventListener('pointerdown', (e) => { const v = e.target.closest('[data-viewer]'); if (!v || e.target.closest('button')) return; const z = ui.zoom[v.dataset.zk || ui.study]; if (!z) return; drag = { x: e.clientX, y: e.clientY, zx: z.x, zy: z.y, z }; v.setPointerCapture?.(e.pointerId); v.classList.add('pan'); });
    pane.addEventListener('pointermove', (e) => { if (!drag) return; drag.z.x = drag.zx + e.clientX - drag.x; drag.z.y = drag.zy + e.clientY - drag.y; const im = pane.querySelector('[data-viewer] img, [data-viewer] .plate'); if (im) im.style.transform = `translate(${drag.z.x}px,${drag.z.y}px) scale(${drag.z.s})`; });
    const end = () => { drag = null; pane.querySelector('[data-viewer]')?.classList.remove('pan'); }; pane.addEventListener('pointerup', end); pane.addEventListener('pointercancel', end);
    pane.addEventListener('wheel', (e) => { const v = e.target.closest('[data-viewer]'); const z = v && ui.zoom[v.dataset.zk || ui.study]; if (!v || !z) return; e.preventDefault(); z.s = clamp(z.s * (e.deltaY < 0 ? 1.12 : 1 / 1.12), 0.6, 6); const im = v.querySelector('img, .plate'); if (im) im.style.transform = `translate(${z.x}px,${z.y}px) scale(${z.s})`; }, { passive: false }); }

  const inp = $v('#sp-q');
  inp.addEventListener('focus', () => { if (!ui.ord) { ui.ord = true; applyLayout(); } });
  inp.addEventListener('input', (e) => { ui.q = e.target.value; ui.sel = 0; drawPal(); });
  inp.addEventListener('keydown', (e) => {
    const rows = visible();
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); if (rows.length) { ui.sel = (ui.sel + (e.key === 'ArrowDown' ? 1 : -1) + rows.length) % rows.length; drawPal(); } }
    else if (e.key === 'Enter') { e.preventDefault(); const a = rows[ui.sel] || rows[0]; if (a && !st.done.has(a.id) && !eng.why(a)) { doOrder(a); ui.q = ''; inp.value = ''; ui.sel = 0; drawPal(); ui.ord = false; applyLayout(); inp.blur(); } }
    else if (e.key === 'Escape') { ui.q = ''; inp.value = ''; ui.sel = 0; drawPal(); inp.blur(); ui.ord = false; applyLayout(); }
  });
  KEYFN = (e) => { if (ROOT.querySelector('.scene') && (e.key === 'Enter' || e.key === 'Escape')) { e.preventDefault(); e.stopPropagation(); startCase(); return; } if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k' && ROOT.querySelector('#sp-q')) { e.preventDefault(); e.stopPropagation(); ui.ord = true; applyLayout(); const i = ROOT.querySelector('#sp-q'); i.focus(); i.select(); } };
  document.addEventListener('keydown', KEYFN, true);

  // ---- image credits (licences ask for attribution; kept off the viewer)
  ROOT._credit = (e) => {
    const old = ROOT.querySelector('.cr-pop');
    if (!e.target.closest('[data-credits]')) { if (old && !e.target.closest('.cr-pop')) old.remove(); return; }
    if (old) { old.remove(); return; }
    const list = sc.images.filter((i) => i.credit || i.caption);
    const pop = document.createElement('div'); pop.className = 'cr-pop'; pop.setAttribute('role', 'dialog');
    pop.innerHTML = `<header><b>Image credits</b><button data-crx aria-label="Close">&times;</button></header><ul>${list.map((i) => `<li><b>${esc(i.caption || '')}</b><small>${esc(i.credit || 'Credit not recorded')}</small></li>`).join('')}</ul>`;
    pop.querySelector('[data-crx]').onclick = () => pop.remove();
    ROOT.appendChild(pop);
  };
  if (!ROOT._crOn) { ROOT._crOn = true; ROOT.addEventListener('click', (e) => ROOT._credit && ROOT._credit(e)); }

  // ---- start
  renderAll(); applyLayout(); new ResizeObserver(() => applyLayout()).observe($v('#wk-main'));
  ROOT.querySelector('.sim-play').addEventListener('animationend', (e) => e.target.classList?.remove('flash'), true);

  // ============================================================ decision review
  function debrief() {
    stopLoop();
    const lab = (id) => A.get(id)?.label || id;
    const steps = sc.ideal_path.map((s) => { const d = st.done.get(s.action), a = A.get(s.action); return { ...s, a, d, state: !d ? 'missed' : d.at <= s.by_minute + 0.001 ? 'ok' : 'late' }; });
    const inPath = new Set(steps.map((s) => s.action));
    const w = (a) => (a.kind === 'critical' ? 3 : 1.5);
    const tot = steps.reduce((n, s) => n + w(s.a), 0) || 1, got = steps.reduce((n, s) => n + w(s.a) * (s.state === 'ok' ? 1 : s.state === 'late' ? 0.5 : 0), 0);
    const taken = st.order.map((id) => A.get(id));
    const harm = taken.filter((a) => a.kind === 'harmful'), unn = taken.filter((a) => a.kind === 'unnecessary');
    // closing the case early does not cure the patient: steps still missing or late keep the illness unresolved, so the ending reflects them
    const sevEff = Math.min(10, st.sev + Math.min(6, steps.reduce((n, x) => n + (x.state === 'missed' ? (x.a?.kind === 'critical' ? 1.3 : 0.6) : x.state === 'late' ? 0.5 : 0), 0)));
    const end = sc.endings.find((e) => sevEff <= e.max_severity) || sc.endings[sc.endings.length - 1];
    const pHarm = Math.min(35, harm.length * 10), pUnn = Math.min(12, unn.length * 3), pOut = st.sev > 5 ? 10 : 0;
    const base = Math.round((got / tot) * 100), score = clamp(base - pHarm - pUnn - pOut, 0, 100);
    const nOk = steps.filter((s) => s.state === 'ok').length, nLate = steps.filter((s) => s.state === 'late').length, nMiss = steps.filter((s) => s.state === 'missed').length;
    const lvl = levelOf(st.sev);
    // the ideal run: the same case, the textbook steps in order, through the same effects
    const ide = engine(sc, {});
    for (const s of steps.slice().sort((a, b) => a.by_minute - b.by_minute)) ide.act(s.a, true);
    const horizon = Math.max(st.t, ide.st.t, 10);
    if (!ide.st.over) { ide.advance(Math.min(horizon, sc.time_limit)); ide.settle(); }
    const bestEnd = sc.endings.find((e) => ide.st.sev <= e.max_severity) || sc.endings[sc.endings.length - 1];
    const dose = (a) => (a && a.dose ? ` <span class="lg-dose">${esc(a.dose)}</span>` : '');

    // decisions: what the student did, with the verdict
    const verdict = (a) => {
      const s = steps.find((q) => q.action === a.id), d = st.done.get(a.id);
      if (a.kind === 'harmful') return ['harmful', 'Harmful', a.why];
      if (a.kind === 'unnecessary') return ['unn', 'Unnecessary', a.why];
      if (s && s.state === 'late') return ['late', 'Late', `Done at ${Math.round(d.at)} min, needed by ${s.by_minute} min. ${a.why || ''}`];
      if (a.kind === 'critical' || a.kind === 'helpful' || (s && s.state === 'ok')) return ['ok', 'Well-timed', a.why];
      return ['neu', 'Neutral', a.why || 'Neither helped nor harmed.'];
    };
    const feed = [...taken.map((a) => ({ t: st.done.get(a.id).at, a })), ...st.events.map((e) => ({ t: e.t, ev: e.text }))].sort((a, b) => a.t - b.t);
    const decisions = feed.map((f) => {
      if (f.ev) return `<li class="dv ev"><time>${clock(f.t)}</time><div><span class="vdc ev">Event</span><b>${esc(f.ev.split(/\s+/).slice(0, 14).join(' '))}${f.ev.split(/\s+/).length > 14 ? '...' : ''}</b></div><span class="dv-th">${art('monitor', { small: true, tone: 'clay' })}</span></li>`;
      const [k, name, why] = verdict(f.a);
      return `<li class="dv ${k}"><time>${clock(f.t)}</time><div><span class="vdc ${k}">${name}</span><b>${esc(f.a.label)}</b>${dose(f.a)}${sn(why || '', 12)}${(k === 'harmful' || k === 'unn') && f.a.better ? `<p class="sn1 bt">Instead: ${esc(f.a.better)}</p>` : ''}</div><span class="dv-th">${thumb(f.a)}</span></li>`;
    }).join('') || '<li class="emp">You did not take any action.</li>';
    const missed = steps.filter((s) => s.state !== 'ok');
    const missedHtml = missed.length ? missed.map((s) => `<li class="mst ${s.state}"><div class="ms-h"><span class="ms-th">${thumb(s.a)}</span><b>${esc(lab(s.action))}</b>${dose(s.a)}<span class="vdc ${s.state === 'late' ? 'late' : 'miss'}">${s.state === 'late' ? `Late: done at ${Math.round(s.d.at)} min` : 'Missed'}</span><em>needed by ${s.by_minute} min</em></div>
      <div class="ms-w"><small>The better way</small>${sn(s.a?.better || s.why || '', 14)}</div>${s.outcome_if_done ? `<div class="ms-o"><small>If you had done this</small>${sn(s.outcome_if_done, 22)}</div>` : ''}</li>`).join('')
      : '<li class="emp good">Nothing missed. Every key step was in time.</li>';
    const SECT = [['history', 'History'], ['examination', 'Examination'], ['investigations', 'Investigations'], ['management', 'Management'], ['pearls', 'Pearls']].filter(([k]) => sc.sections[k]);
    const D = { tab: 'jny', map: 'you', sel: '', note: SECT[0]?.[0] };
    const ring = `<svg viewBox="0 0 120 120" class="ring" role="img" aria-label="Score ${score} out of 100"><circle cx="60" cy="60" r="50" fill="none" stroke="#e4ebf7" stroke-width="10"/><circle cx="60" cy="60" r="50" fill="none" stroke="var(--sevc)" stroke-width="10" stroke-linecap="round" stroke-dasharray="${(score / 100) * 314} 314" transform="rotate(-90 60 60)"/><text x="60" y="64" text-anchor="middle" class="rn">${score}</text><text x="60" y="84" text-anchor="middle" class="rs">out of 100</text></svg>`;
    ROOT.innerHTML = `<div class="sim sim-deb wk" data-lv="${lvl}" style="--t:${tn}"><header class="wk-top"><button class="wk-back" data-back>${ico.back}<span>All cases</span></button><div class="wk-pt"><b>${esc(sc.title || sc.disease)}</b><span>Decision review</span><span class="wk-sep"></span><span>${clock(st.t)} of case time</span></div></header>
      <section class="rv-head">${ring}<div class="rv-end"><small>What happened to the patient</small><h3>${esc(end.title)}</h3><p>${esc(end.narrative || '')}</p></div>
        <div class="rv-stats"><div><b>${nOk}</b><span>key steps in time</span></div><div><b>${nLate}</b><span>late</span></div><div><b>${nMiss}</b><span>missed</span></div><div><b>${harm.length + unn.length}</b><span>harmful or unnecessary</span></div></div></section>
      <nav class="wk-tabs lg rv-tabs" id="rv-tabs"></nav>
      <section class="rv-body" id="rv-body"></section>
      <footer class="rv-foot"><button class="wk-btn solid" data-again>Try again</button><button class="wk-btn" data-list>Another case</button><button class="wk-btn" data-mcq>Practice MCQs</button>${sc.images.length ? '<button class="cr-btn" data-credits>Image credits</button>' : ''}<span class="rv-line">Score: key steps ${base}${pHarm ? `, harmful actions -${pHarm}` : ''}${pUnn ? `, unnecessary actions -${pUnn}` : ''}${pOut ? `, poor outcome -${pOut}` : ''}.</span>${sc.caution ? `<span class="rv-cau">${esc(sc.caution)}</span>` : ''}</footer></div>`;
    measure();
    const body = $v('#rv-body');
    const tabs = () => { $v('#rv-tabs').innerHTML = tabsHtml('rt', [['jny', 'Your journey'], ['dec', 'Your decisions', taken.length], ['miss', 'Missed or late', missed.length], ['how', 'How it could have gone'], ['notes', 'Notes'], ...(st.mcq ? [['mcq', 'Practice questions']] : [])], D.tab); };
    const view = () => {
      tabs(); ROOT.querySelector('.sim-deb')?.classList.toggle('jv', D.tab === 'jny');
      if (D.tab === 'jny') mountJourney();
      else if (D.tab === 'dec') body.innerHTML = `<ol class="dv-list nos">${decisions}</ol>`;
      else if (D.tab === 'miss') body.innerHTML = `<ul class="ms-list nos">${missedHtml}</ul>`;
      else if (D.tab === 'how') body.innerHTML = `<div class="how"><div class="how-c">${compare()}<div class="db-leg"><span class="l1"></span>What happened<span class="l2"></span>With the ideal approach</div></div><aside class="how-n"><small>With the ideal approach</small><h4>${esc(bestEnd.title)}</h4><p>${esc(bestEnd.narrative || '')}</p><small>What actually happened</small><h4 class="was">${esc(end.title)}</h4><p>${esc(end.narrative || '')}</p></aside></div>`;
      else if (D.tab === 'notes') body.innerHTML = SECT.length ? `<div class="nt"><nav>${SECT.map(([k, l]) => `<button class="${D.note === k ? 'on' : ''}" data-nt="${k}">${l}</button>`).join('')}</nav><article class="nos"><h4>${esc(SECT.find(([k]) => k === D.note)?.[1] || '')}</h4><p>${esc(sc.sections[D.note] || '')}</p></article></div>` : '<p class="emp big">No notes for this case.</p>';
      else if (D.tab === 'mcq') body.innerHTML = `<div class="mcq nos">${renderMcq(st.mcq)}</div>`;
    };
    // ---- the journey, opened up: every decision as a node with its verdict, reason and outcome
    let rj = null;
    const VCOL = { ok: '#3f7d3a', late: '#8c7021', harmful: '#a4532e', unn: '#7b4a8c', neu: '#8b9597' };
    const lineOf = (s0) => String(s0 || '').replace(/\s+/g, ' ').trim();
    function yourNodes() {
      const nodes = [{ id: 'start', kind: 'start', stage: 'arrival', t: 0, label: p.complaint || 'Arrival', art: art(/icu|critical/i.test(p.setting || '') ? 'icu' : /ward/i.test(p.setting || '') ? 'ward' : 'ambulance', { small: true }), color: '#6b7478' }];
      const seq = [...feed.map((f) => ({ k: f.t, f })), ...steps.filter((s0) => s0.state === 'missed').map((s0) => ({ k: s0.by_minute + 0.0005, miss: s0 }))].sort((a, b) => a.k - b.k);
      let last = 'arrival';
      seq.forEach((q, i) => {
        if (q.miss) { const s0 = q.miss; nodes.push({ id: `m_${s0.action}`, kind: 'ghost', stage: stageOf(s0.a), t: s0.by_minute, label: s0.a.label, chip: 'Missed', art: thumb(s0.a), a: s0.a, step: s0, vd: 'miss' }); return; }
        const f = q.f;
        if (f.ev) { nodes.push({ id: `ev${i}`, kind: 'event', stage: last, t: f.t, label: f.ev.split(/\s+/).slice(0, 10).join(' ') + (f.ev.split(/\s+/).length > 10 ? '...' : ''), text: f.ev, vd: 'ev' }); return; }
        const [k, name, why] = verdict(f.a), s0 = steps.find((x) => x.action === f.a.id); last = stageOf(f.a);
        nodes.push({ id: f.a.id, kind: 'action', stage: last, t: f.t, label: f.a.label, a: f.a, cat: f.a.category, art: thumb(f.a), vd: k, chip: name === 'Well-timed' ? 'In time' : name, line: lineOf(k === 'late' ? f.a.why : why), why, step: s0, color: VCOL[k] });
      });
      nodes.push({ id: 'end', kind: 'end', stage: 'dispo', t: st.t, label: end.title, sub: 'What happened to the patient', text: end.narrative, color: '#26262b' });
      return nodes;
    }
    let idealIx = 1;
    function idealNodes() { idealIx = 1;
      const nodes = [{ id: 'start', kind: 'start', stage: 'arrival', t: 0, label: p.complaint || 'Arrival', art: art('ambulance', { small: true }), color: '#6b7478' }];
      steps.slice().sort((a, b) => a.by_minute - b.by_minute).forEach((s0) => nodes.push({ id: `i_${s0.action}`, kind: 'action', stage: stageOf(s0.a), t: ide.st.done.get(s0.action)?.at ?? s0.by_minute, label: s0.a.label, a: s0.a, cat: s0.a.category, art: thumb(s0.a), vd: 'ok', chip: `Step ${idealIx++}`, line: lineOf(s0.outcome_if_done || s0.why), step: s0, ideal: true }));
      nodes.push({ id: 'end', kind: 'end', stage: 'dispo', t: ide.st.t, label: bestEnd.title, sub: 'With the ideal approach', text: bestEnd.narrative, color: '#1f7a74' });
      return nodes;
    }
    function sideFor(n) {
      const side = $v('#rv-side'); if (!side) return;
      const bx = (cls, h, t) => (t ? `<div class="dt-b ${cls}"><small>${h}</small>${esc(t)}</div>` : '');
      let h = '';
      if (n.kind === 'end') h = `<div class="dt-art">${art(n.color === '#1f7a74' ? 'ward' : 'icu', { tone: n.color === '#1f7a74' ? 'teal' : 'clay' })}</div><div class="dt-h"><span class="vdc ${n.color === '#1f7a74' ? 'ok' : 'neu'}">${n.sub}</span></div><h4>${esc(n.label)}</h4>${bx('why', 'Outcome', n.text)}`;
      else if (n.kind === 'start') h = `<div class="dt-art">${art('ambulance')}</div><h4>Arrival</h4>${bx('why', 'Triage', sc.triage || sc.intro)}`;
      else if (n.kind === 'event') h = `<div class="dt-art">${art('monitor', { tone: 'clay' })}</div><div class="dt-h"><time>${clock(n.t)}</time><span class="vdc ev">Event</span></div><h4>Something changed</h4>${bx('why', 'What happened', n.text)}`;
      else {
        const a = n.a, s0 = n.step, d = st.done.get(a.id), dz = a.dose || a.detail;
        const chip = n.kind === 'ghost' ? '<span class="vdc miss">Missed</span>' : `<span class="vdc ${n.vd}">${esc(n.chip)}</span>`;
        const whyT = n.ideal ? (s0.why || a.why) : n.kind === 'ghost' ? (s0.why || a.why) : n.why || a.why;
        const better = n.kind === 'action' && !n.ideal && (n.vd === 'ok') ? (a.better && a.better !== whyT ? a.better : '') : a.better || '';
        h = `<div class="dt-art">${thumbBig(a)}</div><div class="dt-h"><time>${n.kind === 'ghost' ? `needed by ${s0.by_minute} min` : n.ideal ? `by ${s0.by_minute} min` : clock(n.t)}</time>${chip}</div><h4>${esc(a.label)}${dz ? ` <span class="lg-dose">${esc(dz)}</span>` : ''}</h4>
          ${bx('why', 'Why', whyT)}${bx('bt', n.kind === 'ghost' || n.vd === 'harmful' || n.vd === 'unn' || n.vd === 'late' ? 'The better way' : 'Pearl', better)}${bx('out', n.kind === 'ghost' || n.ideal || n.vd === 'late' ? 'If you had done this' : 'What it achieved', s0?.outcome_if_done)}`;
      }
      const list = rj?.nodes.filter((q) => q.kind !== 'start') || [], ix = list.findIndex((q) => q.id === n.id);
      side.innerHTML = `${h}<div class="dt-n"><button data-dn="-1" ${ix <= 0 ? 'disabled' : ''}>Previous</button><button data-dn="1" ${ix < 0 || ix >= list.length - 1 ? 'disabled' : ''}>Next</button></div>`;
    }
    const thumbBig = (a) => { const im = a.image && sc.images.find((i) => i.id === a.image); return im ? `<img src="${esc(im.file)}" alt="" style="width:100%;height:100%;object-fit:cover">` : pick(a, { fresh: true }); };
    function mountJourney() {
      body.innerHTML = `<div class="rv-journey"><div class="rv-map"><div class="rv-tog"><button data-jm="you" class="${D.map === 'you' ? 'on' : ''}">Your journey</button><button data-jm="ideal" class="${D.map === 'ideal' ? 'on' : ''}">Ideal journey</button></div><div class="rv-host" style="flex:1;min-height:0;display:flex;flex-direction:column"></div></div><aside class="rv-side nos" id="rv-side"></aside></div>`;
      const nodes = D.map === 'ideal' ? idealNodes() : yourNodes();
      const first = nodes.find((q) => ['harmful', 'late', 'miss', 'unn'].includes(q.vd)) || nodes.find((q) => q.kind === 'action') || nodes[1] || nodes[0];
      D.sel = nodes.some((q) => q.id === D.sel) ? D.sel : first.id;
      rj = { nodes, map: journey(body.querySelector('.rv-host'), { mode: 'review', uid: 'r', selected: D.sel, onNode: (n) => { D.sel = n.id; sideFor(n); return ''; } }) };
      rj.map.update({ nodes }); sideFor(nodes.find((q) => q.id === D.sel));
    }
    // overlay line chart: severity (how sick) over case time, both runs
    function compare() {
      const Wd = 760, Hd = 380, L = 64, R = 18, T = 16, B = 34, tmax = horizon;
      const lowest = Math.min(...st.traj.map((q) => 10 - q.sev), ...ide.st.traj.map((q) => 10 - q.sev)), lo = clamp(Math.floor(lowest) - 1, 0, 7);
      const X = (t) => L + (t / tmax) * (Wd - L - R), Y = (s) => T + ((10 - s) / (10 - lo)) * (Hd - T - B);
      const line = (traj) => { const pts = []; for (const q of traj) { const l = pts[pts.length - 1]; if (!l || l.t !== q.t || l.sev !== q.sev) pts.push(q); } const lastP = pts[pts.length - 1]; if (lastP.t < tmax) pts.push({ t: tmax, sev: lastP.sev }); return pts.map((q, i) => `${i ? 'L' : 'M'}${X(q.t).toFixed(1)} ${Y(q.sev).toFixed(1)}`).join(' '); };
      const grid = [0, 0.25, 0.5, 0.75, 1].map((f) => lo + f * (10 - lo)).map((s) => `<line x1="${L}" x2="${Wd - R}" y1="${Y(s)}" y2="${Y(s)}" stroke="#e4ebf7"/>`).join('');
      const ax = `<text x="${L - 8}" y="${Y(lo) + 4}" text-anchor="end" class="ax">Worse</text><text x="${L - 8}" y="${Y(10) + 4}" text-anchor="end" class="ax">Better</text>`;
      const tk = Array.from({ length: 6 }, (_, i) => Math.round((tmax * i) / 5)).map((t) => `<text x="${X(t)}" y="${Hd - 10}" text-anchor="middle" class="ax">${t} min</text>`).join('');
      const marks = (eng2, cls) => eng2.st.marks.filter((m) => m.kind === 'action').map((m) => { const sev = (() => { let s = eng2.st.traj[0].sev; for (const q of eng2.st.traj) if (q.t <= m.t) s = q.sev; return s; })(); return `<circle cx="${X(m.t)}" cy="${Y(10 - sev)}" r="4" class="${cls}"><title>${esc(A.get(m.id).label)} (${Math.round(m.t)} min)</title></circle>`; }).join('');
      // y is 'stability' = 10 - severity so that higher on the chart is better
      const inv = (traj) => traj.map((q) => ({ t: q.t, sev: 10 - q.sev }));
      const evm = st.events.map((e) => `<path d="M${X(e.t)} ${Y(10 - ((() => { let s = st.traj[0].sev; for (const q of st.traj) if (q.t <= e.t) s = q.sev; return s; })())) - 8}l5.5 7-5.5 7-5.5-7z" fill="#a4532e" stroke="#fff" stroke-width="1.4"><title>${esc(e.text)}</title></path>`).join('');
      return `<svg viewBox="0 0 ${Wd} ${Hd}" class="db-chart" role="img" aria-label="The patient's condition over case time: what happened against the ideal approach">${grid}${ax}${tk}
        <path d="${line(inv(ide.st.traj))}" fill="none" stroke="#1f7a74" stroke-width="2.6" stroke-dasharray="7 5" stroke-linejoin="round" stroke-linecap="round"/>
        <path d="${line(inv(st.traj))}" fill="none" stroke="#a4532e" stroke-width="2.8" stroke-linejoin="round" stroke-linecap="round"/>${marks(ide, 'm2')}${marks(eng, 'm1')}${evm}</svg>`;
    }
    const renderMcq = (qs) => `<div class="sim-qs">${qs.questions.map((q, i) => `<div class="sim-q" data-q="${i}"><p><span>Q${i + 1}</span>${esc(q.stem)}</p><div class="sim-opts">${q.options.map((o, j) => `<button class="sim-opt" data-qo="${'ABCD'[j]}"><i>${'ABCD'[j]}</i>${esc(o)}</button>`).join('')}</div><div class="sim-fb" hidden></div></div>`).join('')}</div>${qs.caution ? `<p class="sim-note">${esc(qs.caution)}</p>` : ''}`;
    view();
    ROOT.querySelector('[data-back]').onclick = () => mountSim(ROOT, HOOKS);
    ROOT.querySelector('.sim-deb').addEventListener('click', async (e) => {
      const b = e.target.closest('button'); if (!b || b.disabled) return;
      if (b.dataset.rt) { D.tab = b.dataset.rt; view(); }
      else if (b.dataset.jm) { D.map = b.dataset.jm; D.sel = ''; mountJourney(); }
      else if (b.dataset.dn) { const list = rj.nodes.filter((q) => q.kind !== 'start'), ix = list.findIndex((q) => q.id === D.sel), nx = list[clamp(ix + +b.dataset.dn, 0, list.length - 1)]; if (nx) { D.sel = nx.id; rj.map.select(nx.id); sideFor(nx); } }
      else if (b.dataset.nt) { D.note = b.dataset.nt; view(); }
      else if (b.dataset.again !== undefined) play(sc, ref);
      else if (b.dataset.list !== undefined) mountSim(ROOT, HOOKS);
      else if (b.dataset.mcq !== undefined) {
        if (st.mcq) { D.tab = 'mcq'; view(); return; }
        b.disabled = true; const t0 = b.textContent; b.textContent = 'Preparing questions...';
        try { st.mcq = await api('/api/board/similar', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ about: sc.disease || sc.title, exam: course() || 'neetpg', n: 5 }) }); D.tab = 'mcq'; view(); b.disabled = false; b.textContent = 'Practice MCQs'; }
        catch (err) { b.disabled = false; b.textContent = t0; const ln = $v('.rv-line'); if (ln) { ln.textContent = err.message; ln.classList.add('err'); } }
      } else if (b.dataset.qo) {
        const q = st.mcq.questions[+b.closest('.sim-q').dataset.q], box = b.closest('.sim-q');
        box.querySelectorAll('.sim-opt').forEach((o) => { o.disabled = true; if (o.dataset.qo === q.answer) o.classList.add('ok'); });
        if (b.dataset.qo !== q.answer) b.classList.add('bad');
        const fb = box.querySelector('.sim-fb'); fb.hidden = false; fb.className = `sim-fb ${b.dataset.qo === q.answer ? 'ok' : 'bad'}`; fb.innerHTML = `<b>${b.dataset.qo === q.answer ? 'Correct.' : 'Answer: ' + esc(q.answer) + '.'}</b> ${esc(q.why)}`;
      }
    });
  }
}
