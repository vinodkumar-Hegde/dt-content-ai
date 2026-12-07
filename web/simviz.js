// Visual layer of the Disease analysis workstation: the case journey map, the live patient-response model (six organ
// systems + severity), and the treatment mechanism animation. Pure DOM/SVG, no dependencies. Used by sim.js.
import { art, pick, kindOf } from './simart.js';

const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const reduced = () => matchMedia('(prefers-reduced-motion: reduce)').matches;
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
const TEAL = '#1f7a74', OCHRE = '#b8922f', CLAY = '#a4532e';
const lerpHex = (a, b, t) => { const p = (h) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16)); const A = p(a), B = p(b); return '#' + A.map((x, i) => Math.round(x + (B[i] - x) * t).toString(16).padStart(2, '0')).join(''); };
const healthColor = (h) => (h >= 62 ? TEAL : h >= 38 ? OCHRE : CLAY);

// ====================================================================== stages
export const STAGES = [['arrival', 'Arrival'], ['assess', 'Assessment'], ['invest', 'Investigations'], ['treat', 'Treatment'], ['proc', 'Procedures and consults'], ['dispo', 'Disposition']];
export const stageOf = (a) => ({ assess: 'assess', investigate: 'invest', treat: 'treat', support: 'treat', procedure: 'proc', consult: 'proc', dispose: 'dispo' }[a.category] || 'assess');
const STAGE_COL = { arrival: '#6b7478', assess: '#2f6f80', invest: '#7b4a8c', treat: '#1f7a74', proc: '#a4532e', dispo: '#26262b' };
const STAGE_ICO = {
  arrival: '<path d="M3 15V9h11l4 4h3v2M3 15h2m14 0h-2M7 18a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM16 18a2 2 0 1 0 0-4 2 2 0 0 0 0 4z"/>',
  assess: '<path d="M6 3v6a4 4 0 0 0 8 0V3M10 13v2a5 5 0 0 0 10 0v-2.500"/><circle cx="20" cy="11" r="2"/>',
  invest: '<path d="M9 3h6M10 3v6l-5 9a2 2 0 0 0 2 3h10a2 2 0 0 0 2-3l-5-9V3M7.500 15h9"/>',
  treat: '<path d="M10.500 20.500a4.950 4.950 0 0 1-7-7l10-10a4.950 4.950 0 0 1 7 7zM8.500 8.500l7 7"/>',
  proc: '<path d="M3 21l3.500-7M20.500 3.500c-7 .5-12 4-14 10.500l3.500 3.500c6.500-2 10-7 10.500-14z"/>',
  dispo: '<path d="M5 21V4h9v17M3 21h18M14 6l5 2v13M10.500 13v.1"/>',
};
const ico = (d, c = 'currentColor', s = 16, w = 1.9) => `<svg viewBox="0 0 24 24" width="${s}" height="${s}" fill="none" stroke="${c}" stroke-width="${w}" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${d}</svg>`;
const SYS_ICO = {
  heart: '<path d="M12 20s-7-4.400-7-10a4 4 0 0 1 7-2.500A4 4 0 0 1 19 10c0 5.600-7 10-7 10z"/>',
  lungs: '<path d="M12 4v9M12 8c-2-1-5 1-6 5s-1 6 2 6 4-3 4-6M12 8c2-1 5 1 6 5s1 6-2 6-4-3-4-6"/>',
  perfusion: '<path d="M12 3s6 6.500 6 11a6 6 0 0 1-12 0c0-4.500 6-11 6-11z"/>',
  brain: '<path d="M9 4.500a3 3 0 0 0-3 3 3 3 0 0 0-2 3 3 3 0 0 0 1.500 2.600A3 3 0 0 0 9 19.500a3 3 0 0 0 3-1V6a2 2 0 0 0-3-1.500zM15 4.500a3 3 0 0 1 3 3 3 3 0 0 1 2 3 3 3 0 0 1-1.500 2.600A3 3 0 0 1 15 19.500a3 3 0 0 1-3-1"/>',
  kidney: '<path d="M14 4c-4 0-7 3-7 8s3 8 7 8c2 0 3-1 3-3 0-1-2-1-2-3s2-2 2-3c0-2-1-7-3-7z"/>',
  metabolic: '<path d="M9 3h6M10 3v6l-5 9a2 2 0 0 0 2 3h10a2 2 0 0 0 2-3l-5-9V3"/>',
};
export const SYS = [['heart', 'Heart'], ['lungs', 'Lungs'], ['perfusion', 'Circulation'], ['brain', 'Brain'], ['kidney', 'Kidneys'], ['metabolic', 'Metabolic']];
const SYS_KEYS = SYS.map(([k]) => k);

// ====================================================================== treatment response (explicit or derived)
const KEY = [
  { id: 'antiplatelet', re: /aspirin|clopidogrel|ticagrelor|prasugrel|antiplatelet|p2y12|dual antiplatelet/i, mech: ['The drug blocks the platelet receptor (COX-1 or P2Y12)', 'Thromboxane A2 and ADP signalling fall', 'Platelets stop clumping on the ruptured plaque'], onset: 10, sys: { heart: 4, perfusion: 3 }, marker: 'platelet aggregation',
    harm: ['The drug blocks platelet function', 'Bleeding risk rises in this patient', 'Blood loss worsens the circulation'], hsys: { perfusion: -8, heart: -4 } },
  { id: 'anticoag', re: /heparin|enoxaparin|fondaparinux|anticoag|lmwh|\bufh\b|bivalirudin/i, mech: ['Heparin binds antithrombin III', 'Factor Xa and thrombin are switched off', 'The clot stops growing'], onset: 5, sys: { heart: 3, perfusion: 2 }, marker: 'clot growth',
    harm: ['Heparin switches off clotting factors', 'A bleeding site keeps oozing', 'Blood loss worsens the circulation'], hsys: { perfusion: -9, heart: -3 } },
  { id: 'nitrate', re: /nitro|glyceryl|\bgtn\b|\bntg\b|isosorbide|nitrate/i, mech: ['Nitrate releases nitric oxide in vascular smooth muscle', 'cGMP rises and veins and coronaries relax', 'Preload and wall stress fall, chest pain eases'], onset: 3, sys: { heart: 4, perfusion: -2 }, marker: 'chest pain',
    harm: ['Nitrate dilates veins and arteries', 'Preload falls in a preload-dependent heart', 'Cardiac output and blood pressure drop sharply'], hsys: { heart: -6, perfusion: -15, brain: -4, kidney: -3 }, hmarker: 'blood pressure' },
  { id: 'opioid', re: /morphine|fentanyl|opioid|pethidine|tramadol|analges|diamorphine/i, mech: ['The opioid binds mu receptors in brain and cord', 'Pain signals dampen and sympathetic drive falls', 'Heart rate and oxygen demand come down'], onset: 3, sys: { heart: 3, perfusion: -1, brain: -1 }, marker: 'pain score',
    harm: ['The opioid depresses the brainstem', 'Breathing slows and pressure dips', 'Oxygen falls'], hsys: { lungs: -10, brain: -8, perfusion: -4 }, hmarker: 'SpO2' },
  { id: 'oxygen', re: /oxygen|\bo2\b|nasal prong|non-?rebreather|face mask|high-?flow/i, mech: ['Oxygen is delivered to the alveoli', 'Alveolar PO2 and haemoglobin saturation rise', 'Tissues receive more oxygen'], onset: 1, sys: { lungs: 10, heart: 2, brain: 3, metabolic: 3 }, marker: 'SpO2',
    harm: ['Excess oxygen constricts blood vessels', 'Coronary flow falls slightly', 'No benefit when saturation is already normal'], hsys: { heart: -2, perfusion: -2 }, hmarker: 'coronary flow' },
  { id: 'fluid', re: /saline|ringer|fluid|bolus|dextrose|crystalloid|colloid|volume/i, mech: ['Fluid fills the intravascular space', 'Preload and stroke volume rise', 'Blood pressure and organ perfusion improve'], onset: 3, sys: { perfusion: 12, kidney: 6, heart: 3, brain: 3 }, marker: 'blood pressure',
    harm: ['The fluid load expands the circulating volume', 'A failing heart cannot pump it on and the lungs fill', 'Oxygenation falls'], hsys: { lungs: -12, heart: -5 }, hmarker: 'SpO2' },
  { id: 'insulin', re: /insulin/i, mech: ['Insulin binds its receptor on muscle and fat cells', 'GLUT4 moves to the cell surface', 'Glucose and potassium move into cells'], onset: 20, sys: { metabolic: 12, kidney: 3, brain: 3 }, marker: 'glucose',
    harm: ['Insulin drives glucose into cells', 'Blood glucose falls too far', 'The brain runs short of fuel'], hsys: { brain: -14, metabolic: -8 }, hmarker: 'glucose' },
  { id: 'betablocker', re: /metoprolol|atenolol|propranolol|bisoprolol|carvedilol|beta-?blocker|esmolol|labetalol/i, mech: ['The drug blocks beta-1 receptors in the heart', 'Heart rate and contractility fall', 'Oxygen demand drops'], onset: 5, sys: { heart: 4 }, marker: 'heart rate',
    harm: ['Beta-1 blockade cuts heart rate and contractility', 'Cardiac output falls in an already failing pump', 'Blood pressure drops and the patient becomes drowsy'], hsys: { heart: -10, perfusion: -15, brain: -6 }, hmarker: 'blood pressure' },
  { id: 'lytic', re: /tenecteplase|alteplase|streptokinase|thrombolys|fibrinoly|reteplase|\btpa\b|lysis/i, mech: ['The activator binds fibrin inside the clot', 'Plasminogen is converted to plasmin', 'Plasmin dissolves fibrin and the artery reopens'], onset: 20, sys: { heart: 14, perfusion: 8, lungs: 2 }, marker: 'clot burden',
    harm: ['The drug dissolves clots everywhere', 'A bleeding site opens up', 'Blood loss worsens the circulation'], hsys: { perfusion: -14, brain: -8 }, hmarker: 'blood pressure' },
  { id: 'pci', re: /\bpci\b|angioplast|stent|reperfusion|revasculari|primary pci|cath lab|thrombectomy/i, mech: ['A guidewire crosses the blocked artery', 'A balloon opens it and a stent holds it', 'Blood flow to the muscle is restored (TIMI 3)'], onset: 5, sys: { heart: 22, perfusion: 10, metabolic: 4, kidney: 2 }, marker: 'troponin',
    harm: ['The procedure is done on an unstable patient', 'Contrast and vessel injury add strain', 'Cardiac output falls'], hsys: { heart: -8, perfusion: -8, kidney: -5 }, hmarker: 'blood pressure' },
  { id: 'shock', re: /defibril|cardioversion|\bshock\b/i, mech: ['The shock depolarises every heart cell at once', 'The chaotic electrical activity stops', 'The sinus node takes over again'], onset: 0, sys: { heart: 25, perfusion: 20, brain: 10, lungs: 5 }, marker: 'heart rhythm',
    harm: ['A shock is delivered to a rhythm that does not need it', 'The heart is stunned', 'Rhythm and pressure may worsen'], hsys: { heart: -10, perfusion: -8 }, hmarker: 'heart rhythm' },
  { id: 'antiarr', re: /amiodarone|lidocaine|lignocaine|antiarrhythm|procainamide|sotalol/i, mech: ['The drug blocks potassium and sodium channels', 'The action potential lengthens', 'Ectopic beats and re-entry settle'], onset: 10, sys: { heart: 8, perfusion: 3 }, marker: 'ectopic beats',
    harm: ['The drug slows conduction and contractility', 'Cardiac output falls', 'Blood pressure drops'], hsys: { heart: -8, perfusion: -10 }, hmarker: 'blood pressure' },
  { id: 'atropine', re: /atropine|glycopyrr/i, mech: ['Atropine blocks muscarinic receptors on the SA node', 'Vagal tone falls', 'Heart rate rises'], onset: 1, sys: { heart: 8, perfusion: 6 }, marker: 'heart rate rising' },
  { id: 'vasopressor', re: /noradrenaline|norepinephrine|adrenaline|epinephrine|dopamine|dobutamine|vasopressin|inotrope|vasopress|phenylephrine/i, mech: ['The drug stimulates alpha-1 and beta-1 receptors', 'Vessels constrict and the heart squeezes harder', 'Mean pressure and organ perfusion rise'], onset: 2, sys: { perfusion: 14, heart: 4, brain: 4, kidney: 3 }, marker: 'blood pressure',
    harm: ['The drug raises vascular tone and heart rate', 'Oxygen demand and arrhythmia risk rise', 'The strained heart worsens'], hsys: { heart: -10, perfusion: -4 }, hmarker: 'heart rhythm' },
  { id: 'antibiotic', re: /cillin|cef|ceph|azithro|doxy|vancomycin|meropenem|pip(?:eracillin)?|gentamicin|amikacin|ciprofloxacin|levofloxacin|metronidazole|antibiotic|antimicrobial|clinda|artesunate|antimalarial|acyclovir/i, mech: ['The antimicrobial binds its target in the germ', 'Growth stops or the germ dies', 'Toxin load and inflammation fall'], onset: 60, sys: { metabolic: 8, perfusion: 4, lungs: 3 }, marker: 'CRP' },
  { id: 'bronchodilator', re: /salbutamol|albuterol|ipratropium|nebul|bronchodil|aminophylline|terbutaline|levosalbutamol|formoterol/i, mech: ['The drug binds beta-2 receptors on airway muscle', 'cAMP rises and smooth muscle relaxes', 'Airways widen and airflow improves'], onset: 5, sys: { lungs: 14, heart: -1 }, marker: 'peak flow' },
  { id: 'diuretic', re: /furosemide|frusemide|diuretic|torsemide|bumetanide|mannitol/i, mech: ['The drug blocks the Na-K-2Cl pump in the loop of Henle', 'Salt and water are lost in the urine', 'Preload and lung congestion fall'], onset: 15, sys: { lungs: 10, heart: 4, kidney: 2, perfusion: -2 }, marker: 'urine output',
    harm: ['The diuretic removes salt and water', 'Preload falls in a preload-dependent heart', 'Cardiac output and pressure drop'], hsys: { perfusion: -8, heart: -4, kidney: -4 }, hmarker: 'blood pressure' },
  { id: 'steroid', re: /hydrocortisone|dexamethasone|prednisolone|methylprednisolone|steroid|budesonide/i, mech: ['The steroid binds the glucocorticoid receptor', 'Inflammatory gene expression is switched off', 'Swelling and airway or tissue inflammation settle'], onset: 30, sys: { lungs: 6, metabolic: 3 }, marker: 'inflammation' },
  { id: 'anticonv', re: /diazepam|lorazepam|midazolam|phenytoin|levetiracetam|valpro|clonazepam|phenobarb|anticonvuls/i, mech: ['The drug enhances GABA inhibition', 'Neurons are less able to fire in bursts', 'The seizure stops'], onset: 3, sys: { brain: 12, metabolic: 2 }, marker: 'seizure activity' },
  { id: 'statin', re: /statin/i, mech: ['The statin blocks HMG-CoA reductase', 'The liver makes less cholesterol and takes up more LDL', 'The plaque stabilises over time'], onset: 90, sys: { heart: 2 }, marker: 'LDL cholesterol' },
  { id: 'transfusion', re: /transfusion|packed red|\bprbc\b|whole blood|fresh frozen|\bffp\b|blood products?/i, mech: ['Donor red cells carry oxygen', 'Haemoglobin and circulating volume rise', 'Oxygen delivery and blood pressure improve'], onset: 10, sys: { perfusion: 12, brain: 4, heart: 3, metabolic: 4 }, marker: 'haemoglobin' },
  { id: 'calcium', re: /calcium (?:gluconate|chloride)/i, mech: ['Calcium stabilises the cardiac cell membrane', 'The threshold potential is restored', 'Arrhythmia risk falls'], onset: 2, sys: { heart: 10 }, marker: 'ECG changes' },
  { id: 'antipyretic', re: /paracetamol|acetaminophen|ibuprofen|antipyretic/i, mech: ['The drug inhibits prostaglandin synthesis in the hypothalamus', 'The temperature set-point resets', 'Fever falls'], onset: 20, sys: { metabolic: 2 }, marker: 'temperature' },
  { id: 'airway', re: /intubat|endotrach|ventilat|\bniv\b|bipap|cpap|mechanical ventilation/i, mech: ['The airway is secured with a tube or mask', 'The ventilator delivers controlled breaths', 'Oxygen rises and the work of breathing falls'], onset: 3, sys: { lungs: 14, brain: 3 }, marker: 'SpO2',
    harm: ['Sedation and positive pressure reduce venous return', 'Cardiac output and pressure fall', 'The patient is more unstable than before'], hsys: { perfusion: -12, heart: -4 }, hmarker: 'blood pressure' },
  { id: 'drain', re: /chest drain|thoracostomy|needle decompression|pleural/i, mech: ['A tube enters the pleural space', 'Air or fluid drains under a water seal', 'The lung re-expands'], onset: 2, sys: { lungs: 16, perfusion: 4 }, marker: 'SpO2' },
  { id: 'surgery', re: /surgery|laparotomy|operat|theatre|appendicectomy|resection|cabg|drainage|excision|repair|section/i, mech: ['The source of the illness is removed or repaired', 'Bleeding or infection is controlled', 'Physiology can recover'], onset: 10, sys: { perfusion: 8, metabolic: 8, heart: 3 }, marker: 'lactate' },
  { id: 'iv', re: /cannula|iv access|iv line|wide-bore/i, mech: ['A cannula enters a vein', 'A route for fluids and drugs is ready', 'Treatment can start without delay'], onset: 0, sys: {}, marker: '' },
];
const MK_UP = /spo2|saturation|pressure|\bbp\b|flow|output|haemoglobin|peak|ejection|gcs|rising|perfusion|cardiac output/i;
const norm = (v) => String(v || '').toLowerCase();
export function responseFor(a) {
  const ex = a.response && typeof a.response === 'object' ? a.response : null;
  const lab = `${a.label || ''} ${a.dose || ''} ${a.detail || ''} ${a.id || ''}`, harmful = a.kind === 'harmful';
  const hit = KEY.find((k) => k.re.test(lab));
  const sysOf = (o) => { const out = {}; for (const k of SYS_KEYS) { const v = +o?.[k]; if (v) out[k] = clamp(Math.round(v), -30, 30); } return out; };
  let mech, sys, marker, onset, note = '';
  if (ex) {
    mech = (Array.isArray(ex.mechanism) ? ex.mechanism : []).map((s) => String(s).trim()).filter(Boolean).slice(0, 4);
    sys = sysOf(ex.systems); marker = String(ex.marker || ''); onset = clamp(Math.round(+ex.onset || 0), 0, 180); note = String(ex.note || '');
  }
  if (!mech || mech.length < 2) {
    const nm = String(a.label || 'The treatment').replace(/\s+\(.*$/, '');
    if (hit) { mech = harmful && hit.harm ? hit.harm : hit.mech; sys = ex ? sys : harmful ? (hit.hsys || Object.fromEntries(Object.keys(hit.sys).map((k) => [k, -8]))) : hit.sys; marker = marker || (harmful ? hit.hmarker || hit.marker : hit.marker); onset = ex ? onset : hit.onset; }
    else if (harmful) { mech = [`${nm} is given`, 'It is not suited to this patient\'s condition', 'The patient gets worse']; sys = ex ? sys : { heart: -6, perfusion: -8 }; onset = ex ? onset : 2; }
    else { mech = [`${nm} is given`, 'It acts on its target in the body', 'The effect builds over the next minutes']; sys = ex ? sys : a.kind === 'unnecessary' || a.kind === 'neutral' ? {} : { heart: 2, perfusion: 2 }; onset = ex ? onset : 5; }
  }
  sys = sys || {}; onset = onset ?? 0;
  if (!ex && a.kind === 'unnecessary') sys = Object.fromEntries(Object.entries(sys).map(([k, v]) => [k, Math.round(v * 0.3)]));
  const net = Object.values(sys).reduce((n, v) => n + v, 0);
  return { mechanism: mech, onset, systems: sys, marker, note, harm: harmful || net < 0, explicit: !!ex, known: !!hit || !!ex };
}
// does this action get a mechanism animation?
export const playsMechanism = (a) => a.category === 'treat' || ((a.category === 'procedure' || a.category === 'support') && (!!a.response || KEY.some((k) => k.re.test(`${a.label} ${a.dose || ''} ${a.detail || ''}`) && k.id !== 'iv')));
// the tracked marker as a small curve: 24 points 0..1 (1 = high on the chart)
export function markerCurve(marker, harm) {
  const m = norm(marker), n = 24, pts = [];
  const plateau = /troponin/.test(m), up = MK_UP.test(m) && !/heart rate$|pain|glucose/.test(m);
  const goodUp = up && !/pain|glucose|lactate|aggregation|ectopic|clot|crp|ldl|temperature|heart rate|inflammation|seizure/.test(m);
  for (let i = 0; i < n; i++) {
    const x = i / (n - 1);
    if (plateau && !harm) pts.push(x < 0.45 ? 0.15 + 0.8 * Math.sin((x / 0.45) * Math.PI / 2) : 0.95 - 0.04 * ((x - 0.45) / 0.55));
    else if (m && /rhythm/.test(m)) pts.push(harm ? 0.75 - 0.4 * x : 0.2 + 0.7 / (1 + Math.exp(-(x - 0.35) * 14)));
    else { const dirUp = harm ? !goodUp : goodUp; const s = 1 / (1 + Math.exp(-(x - 0.38) * 8)); pts.push(dirUp ? 0.2 + 0.7 * s : 0.9 - 0.7 * s); }
  }
  return { pts, label: marker || '', up: pts[n - 1] > pts[0] };
}

// ====================================================================== the patient model
const RHYTHM_HEART = { vf: 4, asystole: 0, vt: 16, af: 58, brady: 62, st_elev: 62, sinus_tach: 74, sinus: 96 };
function derive(v, sev, organ) {
  const mapp = v.dbp + (v.sbp - v.dbp) / 3, si = v.hr / Math.max(30, v.sbp);
  let heart = Math.min(RHYTHM_HEART[v.rhythm] ?? 94, 100 - (v.hr > 100 ? (v.hr - 100) * 0.45 : v.hr < 55 ? (55 - v.hr) * 1.0 : 0));
  heart -= sev * 1.5 + (organ === 'heart' ? sev * 0.5 : 0);
  const lungs = 100 - Math.max(0, 97 - v.spo2) * 4.2 - (v.rr > 22 ? (v.rr - 22) * 1.4 : v.rr < 10 ? (10 - v.rr) * 3 : 0) - (organ === 'lungs' ? sev * 1.5 : 0);
  const perf = 100 - (mapp < 70 ? (70 - mapp) * 2.2 : 0) - (v.sbp < 100 ? (100 - v.sbp) * 1.5 : 0) - (si > 0.9 ? (si - 0.9) * 40 : 0) - sev * 2.2 - (v.rhythm === 'vf' || v.rhythm === 'asystole' ? 60 : 0);
  const brain = ((v.gcs - 3) / 12) * 100 - Math.max(0, 60 - perf) * 0.5 - Math.max(0, 90 - v.spo2) * 1.5 - (organ === 'brain' ? sev * 1.5 : 0);
  const metabolic = 100 - sev * 3 - Math.max(0, 70 - perf) * 0.9 - Math.max(0, 94 - v.spo2) * 2 - Math.max(0, v.temp - 38) * 6 - Math.max(0, 35.5 - v.temp) * 6;
  const kidney = 100 - Math.max(0, 70 - perf) * 1.3 - sev * 1.5 - Math.max(0, 50 - metabolic) * 0.4 - (organ === 'kidney' ? sev * 1.5 : 0);
  return { heart, lungs, perfusion: perf, brain, kidney, metabolic };
}
const SEV_WORD = ['Stable', 'Guarded', 'Unstable', 'Critical'];
const stWord = (h) => (h >= 80 ? 'Good' : h >= 60 ? 'Fair' : h >= 40 ? 'Strained' : h >= 20 ? 'Failing' : 'Critical');

const GAUGE_DEF = `<defs><linearGradient id="sg%u" x1="0" x2="1"><stop offset="0" stop-color="${TEAL}"/><stop offset=".5" stop-color="${OCHRE}"/><stop offset="1" stop-color="${CLAY}"/></linearGradient></defs>`;
let GU = 0;
function sevGauge(big) {
  const u = ++GU, r = 52, cx = 70, cy = 66;
  const arc = `M${cx - r} ${cy}A${r} ${r} 0 0 1 ${cx + r} ${cy}`;
  return `<svg viewBox="0 0 140 ${big ? 86 : 80}" class="sg" role="img" aria-label="Overall severity">${GAUGE_DEF.replace('%u', u)}<path d="${arc}" fill="none" stroke="#e7eeec" stroke-width="12" stroke-linecap="round"/><path d="${arc}" fill="none" stroke="url(#sg${u})" stroke-width="12" stroke-linecap="round" opacity=".92"/><g class="sg-n" style="transform:rotate(-90deg);transform-origin:${cx}px ${cy}px"><path d="M${cx} ${cy - r + 8}L${cx - 4.500} ${cy}L${cx + 4.500} ${cy}z" fill="#26262b"/></g><circle cx="${cx}" cy="${cy}" r="6" fill="#26262b"/><circle cx="${cx}" cy="${cy}" r="2.400" fill="#fff"/></svg>`;
}

const VIS = {
  heart: `<svg viewBox="0 0 120 80" class="pv" aria-hidden="true"><circle class="pv-trk" cx="60" cy="40" r="27"/><circle class="pv-arc" cx="60" cy="40" r="27" pathLength="100" transform="rotate(-90 60 40)"/><circle class="pv-rip" cx="60" cy="40" r="17"/><path class="pv-hrt" d="M60 54.500s-14.500-8.500-14.500-19.500a8 8 0 0 1 14.500-4.300A8 8 0 0 1 74.500 35c0 11-14.500 19.500-14.500 19.500z"/></svg>`,
  lungs: `<svg viewBox="0 0 120 80" class="pv" aria-hidden="true"><g transform="translate(-2 6) scale(1.15)"><g class="pv-lg"><path class="pv-lobe" d="M26 10c-8 1-15 10-15 28 0 10 4 15 10 14s9-8 9-15V10zM30 10v27c0 8 3 14 9 15s10-4 10-14c0-18-8-27-15-28z"/><path d="M28 3v13" stroke="currentColor" stroke-width="2.200" stroke-linecap="round"/></g></g><clipPath id="lw%u"><rect x="58" y="10" width="62" height="60"/></clipPath><g clip-path="url(#lw%u)"><path class="pv-wave" d="M58 40q7.750-22 15.500 0t15.500 0 15.500 0 15.500 0 15.500 0 15.500 0 15.500 0"/></g></svg>`,
  perfusion: `<svg viewBox="0 0 120 80" class="pv" aria-hidden="true"><rect class="pv-pipe" x="6" y="18" width="108" height="28" rx="14"/><rect class="pv-lvl" x="8" y="20" width="30" height="24" rx="12"/><line class="pv-flow" x1="16" y1="32" x2="104" y2="32"/><circle class="pv-cap" cx="38" cy="64" r="5.500"/><circle class="pv-cap" cx="60" cy="64" r="5.500"/><circle class="pv-cap" cx="82" cy="64" r="5.500"/></svg>`,
  brain: `<svg viewBox="0 0 120 80" class="pv" aria-hidden="true"><path class="pv-trk" d="M12 70A48 48 0 0 1 108 70" pathLength="100"/><path class="pv-arc" d="M12 70A48 48 0 0 1 108 70" pathLength="100"/><g transform="translate(-14 -8) scale(1.23)"><path class="pv-brn" d="M52 54c-4 0-7-3-6-7-3-1-4-5-2-8 1-3 4-4 7-3 1-3 5-4 8-2 3-2 7-1 8 2 3-1 6 1 7 4 1 3-1 6-3 7 1 4-2 7-6 7z"/><path class="pv-brn2" d="M60 36v18"/></g></svg>`,
  kidney: `<svg viewBox="0 0 120 80" class="pv" aria-hidden="true"><g transform="translate(-7 -2) scale(1.12)"><path class="pv-kid" d="M48 10c-10 0-16 8-14 18 2 8 8 12 16 10 4-1 4-6 8-6s4 5 8 6c8 2 14-2 16-10 2-10-4-18-14-18-6 0-8 4-10 4s-4-4-10-4z"/></g><circle class="pv-drp" cx="60" cy="50" r="3.400"/><circle class="pv-drp d2" cx="60" cy="50" r="3.400"/><circle class="pv-drp d3" cx="60" cy="50" r="3.400"/></svg>`,
  metabolic: `<svg viewBox="0 0 120 80" class="pv" aria-hidden="true"><path d="M12 70A48 48 0 0 1 32 31" class="pv-seg" stroke="${CLAY}"/><path d="M32 31A48 48 0 0 1 88 31" class="pv-seg" stroke="${OCHRE}"/><path d="M88 31A48 48 0 0 1 108 70" class="pv-seg" stroke="${TEAL}"/><g class="pv-ndl" style="transform:rotate(0deg);transform-origin:60px 70px"><path d="M60 70L60 30" stroke="#26262b" stroke-width="2.800" stroke-linecap="round"/></g><circle cx="60" cy="70" r="5.500" fill="#26262b"/></svg>`,
};
const tileHtml = ([k, name], small) => `<div class="pt-tile" data-s="${k}"><div class="pt-vis" style="--c:${TEAL}">${VIS[k].replace(/%u/g, ++GU)}</div><div class="pt-meta"><span class="pt-ic">${ico(SYS_ICO[k], 'currentColor', 15, 1.9)}</span><b>${name}</b><span class="pt-tr" aria-hidden="true"></span></div><div class="pt-bar"><i></i></div><div class="pt-st"><span class="pt-w">--</span><small class="pt-x"></small></div></div>`;

export function createPatient(sc, eng, A) {
  const st = eng.st, org = sc.organ || '';
  const base = derive(sc.baseline, sc.start_severity, org);
  const off = Object.fromEntries(SYS_KEYS.map((k) => [k, sc.systems && typeof sc.systems[k] === 'number' ? clamp(sc.systems[k], 0, 100) - base[k] : 0]));
  const target = {}, shown = {}, trend = {}, lastT = {}, since = {};
  let sevShown = sc.start_severity, sevTarget = sc.start_severity, init = false;
  const views = { tab: null, strip: null };
  let dirty = false;
  const lit = new Map();
  const pendingList = [];
  const resp = new Map();
  const respOf = (a) => { if (!resp.has(a.id)) resp.set(a.id, responseFor(a)); return resp.get(a.id); };
  function sync() {
    const d = derive(st.target, st.sev, org);
    pendingList.length = 0;
    for (const id of st.order) {
      const a = A.get(id); if (!a || !(a.category === 'treat' || a.category === 'procedure' || a.category === 'support')) continue;
      const r = respOf(a), at = st.done.get(id).at, ready = st.t >= at + r.onset - 1e-9;
      for (const [k, v] of Object.entries(r.systems)) if (ready) d[k] += v;
      if (!ready && Object.keys(r.systems).length) pendingList.push({ a, left: Math.max(1, Math.ceil(at + r.onset - st.t - 1e-9)), harm: r.harm });
    }
    for (const k of SYS_KEYS) {
      const t = clamp(d[k] + off[k], 0, 100);
      if (target[k] != null && Math.abs(t - target[k]) >= 1) { trend[k] = t > target[k] ? 1 : -1; lastT[k] = st.t; }
      target[k] = t;
      if (!init) shown[k] = t;
      since[k] = lastT[k] == null ? 0 : lastT[k];
      if (trend[k] && st.t - lastT[k] > 25) trend[k] = 0;
    }
    sevTarget = st.sev; init = true;
    paint(true);
  }
  const ARROW = { 1: '<svg viewBox="0 0 16 16" width="14" height="14"><path d="M3 11l5-6 5 6" fill="none" stroke="currentColor" stroke-width="2.200" stroke-linecap="round" stroke-linejoin="round"/></svg>', '-1': '<svg viewBox="0 0 16 16" width="14" height="14"><path d="M3 5l5 6 5-6" fill="none" stroke="currentColor" stroke-width="2.200" stroke-linecap="round" stroke-linejoin="round"/></svg>', 0: '<svg viewBox="0 0 16 16" width="14" height="14"><path d="M3 8h10" fill="none" stroke="currentColor" stroke-width="2.200" stroke-linecap="round"/></svg>' };
  const sysText = (k) => {
    const v = st.vit;
    if (k === 'heart') return ['vf', 'asystole'].includes(v.rhythm) ? 'No output' : `${Math.round(v.hr)} bpm`;
    if (k === 'lungs') return `${Math.round(v.spo2)}% SpO2`;
    if (k === 'perfusion') return `${Math.round(v.sbp)}/${Math.round(v.dbp)}`;
    if (k === 'brain') return `GCS ${Math.round(v.gcs)}`;
    if (k === 'kidney') return shown.kidney >= 70 ? 'Urine good' : shown.kidney >= 40 ? 'Urine low' : 'Urine very low';
    return shown.metabolic >= 75 ? 'Balanced' : shown.metabolic >= 50 ? 'Mild acidosis' : 'Acidotic';
  };
  function paintTile(root, k) {
    const t = root.querySelector(`.pt-tile[data-s="${k}"]`); if (!t) return;
    const h = shown[k], c = healthColor(h), v = st.vit, vis = t.querySelector('.pt-vis');
    vis.style.setProperty('--c', c); t.dataset.lv = h >= 62 ? '0' : h >= 38 ? '1' : '2';
    t.querySelector('.pt-bar i').style.width = `${h.toFixed(1)}%`; t.querySelector('.pt-bar i').style.background = c;
    t.querySelector('.pt-w').textContent = stWord(h); t.querySelector('.pt-w').style.color = c; t.querySelector('.pt-x').textContent = sysText(k);
    const tr = t.querySelector('.pt-tr'), d = trend[k] || 0; if (tr.dataset.d !== String(d)) { tr.dataset.d = String(d); tr.innerHTML = ARROW[d]; tr.style.color = d > 0 ? TEAL : d < 0 ? CLAY : '#9aa6a3'; }
    const set = (sel, fn) => { const e = t.querySelector(sel); if (e) fn(e); };
    const durOf = (e, name, val) => { if (Math.abs((+e.dataset[name] || 0) - val) > 0.03 * val || !e.dataset[name]) { e.dataset[name] = val; e.style.animationDuration = `${val}s`; } };
    if (k === 'heart') {
      const arrest = ['vf', 'asystole'].includes(v.rhythm), dur = arrest ? 0 : +(60 / clamp(v.hr, 30, 200)).toFixed(2);
      set('.pv-arc', (e) => { e.style.strokeDasharray = `${(h * (v.rhythm === 'vf' ? 0.4 : 1)).toFixed(1)} 100`; });
      set('.pv-hrt', (e) => { e.style.animation = arrest ? 'none' : ''; if (!arrest) durOf(e, 'dd', dur); }); set('.pv-rip', (e) => { e.style.display = arrest ? 'none' : ''; if (!arrest) durOf(e, 'dd', dur); });
      set('.pv-hrt', (e) => { e.style.opacity = arrest ? '.4' : '1'; });
    } else if (k === 'lungs') {
      const dur = +(60 / clamp(v.rr, 4, 50)).toFixed(2); set('.pv-lg', (e) => durOf(e, 'dd', dur)); set('.pv-wave', (e) => { durOf(e, 'dd', dur); e.style.strokeWidth = v.spo2 < 90 ? 2.800 : 2.200; });
      set('.pv-lobe', (e) => { e.style.fill = lerpHex('#d9ecea', c, 0.35); });
    } else if (k === 'perfusion') {
      const mapp = v.dbp + (v.sbp - v.dbp) / 3, dur = +clamp(2.4 - (mapp - 40) / 60 * 1.9, 0.5, 2.6).toFixed(2);
      set('.pv-flow', (e) => durOf(e, 'dd', dur)); set('.pv-lvl', (e) => { e.style.width = `${(Math.max(4, h) / 100 * 104).toFixed(1)}px`; });
      t.querySelectorAll('.pv-cap').forEach((e, i) => { e.style.fill = h > 25 + i * 22 ? c : '#e3e9e7'; });
    } else if (k === 'brain') set('.pv-arc', (e) => { e.style.strokeDasharray = `${h.toFixed(1)} 100`; });
    else if (k === 'kidney') { const dur = +(0.8 + (1 - h / 100) * 2.4).toFixed(2); t.querySelectorAll('.pv-drp').forEach((e, i) => { durOf(e, 'dd', dur); e.style.animationDelay = `${(i * dur / 3).toFixed(2)}s`; }); }
    else if (k === 'metabolic') set('.pv-ndl', (e) => { e.style.transform = `rotate(${(-82 + h * 1.64).toFixed(1)}deg)`; });
  }
  function paintSev(root) {
    const sev = clamp(sevShown, 0, 10), lv = sev <= 2.5 ? 0 : sev <= 4.5 ? 1 : sev <= 7 ? 2 : 3;
    const n = root.querySelector('.sg-n'); if (n) n.style.transform = `rotate(${(-90 + (sev / 10) * 180).toFixed(1)}deg)`;
    const w = root.querySelector('.ps-sevw, .pt-sevw'); if (w) { w.textContent = SEV_WORD[lv]; w.style.color = [TEAL, '#6f8a2c', OCHRE, CLAY][lv]; }
    root.dataset.lv = lv;
  }
  function stripCell(k) { return `<button class="ps-c" data-s="${k}" data-go="patient" title="${SYS.find((s) => s[0] === k)[1]}" aria-label="${SYS.find((s) => s[0] === k)[1]}"><svg viewBox="0 0 36 36" width="34" height="34"><circle cx="18" cy="18" r="14" fill="none" stroke="#e3e9e7" stroke-width="4"/><circle class="ps-a" cx="18" cy="18" r="14" fill="none" stroke="${TEAL}" stroke-width="4" stroke-linecap="round" pathLength="100" stroke-dasharray="100 100" transform="rotate(-90 18 18)"/></svg><span class="ps-i" style="color:${TEAL}">${ico(SYS_ICO[k], 'currentColor', 14, 2)}</span><span class="ps-tr"></span></button>`; }
  function paint(force) {
    for (const k of ['tab', 'strip']) { const v = views[k]; if (v && v.el && !v.el.isConnected) v.el = null; }
    if (views.tab?.el) { const r = views.tab.el; for (const k of SYS_KEYS) paintTile(r, k); paintSev(r.querySelector('.pt-sev') || r); const pe = r.querySelector('.pt-pend'); if (pe) { const html = pendingList.length ? pendingList.slice(0, 4).map((p) => `<span class="pp ${p.harm ? 'h' : ''}"><i></i>${esc(p.a.label)} <em>${p.left} min</em></span>`).join('') : '<span class="pp none">No treatment is waiting to take effect</span>'; if (pe.dataset.h !== html) { pe.dataset.h = html; pe.innerHTML = html; } } }
    if (views.strip?.el) {
      const r = views.strip.el;
      for (const k of SYS_KEYS) { const c = r.querySelector(`.ps-c[data-s="${k}"]`); if (!c) continue; const h = shown[k], col = healthColor(h); const a = c.querySelector('.ps-a'); a.style.stroke = col; a.setAttribute('stroke-dasharray', `${h.toFixed(1)} 100`); c.querySelector('.ps-i').style.color = col; c.dataset.lv = h >= 62 ? '0' : h >= 38 ? '1' : '2'; const tr = c.querySelector('.ps-tr'), d = trend[k] || 0; if (tr.dataset.d !== String(d)) { tr.dataset.d = String(d); tr.innerHTML = d ? ARROW[d] : ''; tr.style.color = d > 0 ? TEAL : CLAY; } }
      const sev = clamp(sevShown, 0, 10); const f = r.querySelector('.ps-m'); if (f) f.style.left = `${(sev * 10).toFixed(1)}%`; const w = r.querySelector('.ps-sevw'); const lv = sev <= 2.5 ? 0 : sev <= 4.5 ? 1 : sev <= 7 ? 2 : 3; if (w) { w.textContent = SEV_WORD[lv]; w.style.color = [TEAL, '#6f8a2c', OCHRE, CLAY][lv]; }
    }
  }
  function tick(dt) {
    if (!init) return;
    let moving = false;
    for (const k of SYS_KEYS) { const d = target[k] - shown[k]; if (Math.abs(d) > 0.05) { shown[k] += reduced() ? d : d * Math.min(1, dt * (k === 'kidney' ? 0.7 : 1.5)); moving = true; } else shown[k] = target[k]; }
    const sd = sevTarget - sevShown; if (Math.abs(sd) > 0.01) { sevShown += reduced() ? sd : sd * Math.min(1, dt * 1.4); moving = true; } else sevShown = sevTarget;
    if (moving || dirty) { paint(); dirty = false; }
  }
  function litSystems(keys, bad) {
    for (const k of keys) for (const v of [views.tab, views.strip]) { const t = v?.el?.querySelector(`[data-s="${k}"]`); if (t) { t.classList.remove('lit', 'lit-bad'); void t.offsetWidth; t.classList.add(bad ? 'lit-bad' : 'lit'); setTimeout(() => t.classList.remove('lit', 'lit-bad'), 3200); } }
  }
  return {
    sync, tick, respOf, lit: litSystems, health: () => ({ ...shown }),
    mountTab(el) {
      el.innerHTML = `<div class="pt"><div class="pt-grid">${SYS.map((s) => tileHtml(s)).join('')}</div><aside class="pt-side"><div class="pt-sev" data-lv="0"><small>Overall condition</small>${sevGauge(true)}<b class="pt-sevw">Stable</b><div class="pt-leg"><span>Calm</span><span>Critical</span></div></div><div class="pt-last" id="pt-last"></div><div class="pt-pend"></div></aside></div>`;
      views.tab = { el: el.firstElementChild }; dirty = true; paint(true);
      for (const k of SYS_KEYS) paintTile(el, k);
    },
    mountStrip(el) {
      el.innerHTML = `<div class="ps"><div class="ps-cells">${SYS_KEYS.map(stripCell).join('')}</div><div class="ps-sev" data-go="patient" title="Overall condition"><span class="ps-bar"><i class="ps-m"></i></span><b class="ps-sevw">Stable</b></div></div>`;
      views.strip = { el: el.firstElementChild }; paint(true);
    },
    lastBox: () => views.tab?.el?.querySelector('#pt-last') || null,
  };
}

// ====================================================================== mechanism animation (overlay)
const GLYPH = [
  '<path d="M6 4v6l5 4v6M18 4v6l-5 4"/><circle cx="12" cy="14" r="2"/>',      // receptor
  '<path d="M18 7a7 7 0 1 0 0 10l-6-5z"/><circle cx="9" cy="10" r="1.200"/>',  // enzyme
  '<circle cx="6" cy="7" r="2.200"/><circle cx="12" cy="13" r="2.200"/><circle cx="18" cy="19" r="2.200"/><path d="M7.500 8.500l3 3M13.500 14.500l3 3"/>', // cascade
  '<path d="M12 20s-7-4.400-7-10a4 4 0 0 1 7-2.500A4 4 0 0 1 19 10c0 5.600-7 10-7 10z"/>',
];
export function mechanism(host, spec, hooks = {}) {
  host.querySelector('.mx')?.remove();
  const el = document.createElement('div'); el.className = `mx ${spec.harm ? 'bad' : ''}`; el.setAttribute('role', 'dialog'); el.setAttribute('aria-label', 'How the treatment works');
  const steps = spec.steps.slice(0, 4), N = steps.length + 1, col = spec.harm ? CLAY : TEAL;
  const mk = markerCurve(spec.marker, spec.harm);
  const eff = SYS.map(([k, n]) => ({ k, n, d: spec.systems[k] || 0 }));
  el.innerHTML = `<div class="mx-card"><header class="mx-h"><span class="mx-art">${spec.art}</span><div class="mx-t"><small>${spec.harm ? 'Adverse effect in this patient' : 'How it works'}</small><b>${esc(spec.title)}</b>${spec.dose ? `<span>${esc(spec.dose)}</span>` : ''}</div><button class="mx-x" data-mx-close aria-label="Close">${ico('<path d="M6 6l12 12M18 6L6 18"/>', 'currentColor', 18, 2.200)}</button></header>
    <div class="mx-path" id="mx-path"><svg class="mx-svg"></svg></div>
    <footer class="mx-eff"><div class="mx-chips"><small>Effect on the patient</small><div class="mx-cl">${eff.map((e) => `<span class="mx-chip ${e.d ? (e.d > 0 ? 'up' : 'dn') : 'zero'}" data-s="${e.k}">${ico(SYS_ICO[e.k], 'currentColor', 14, 2)}<b>${e.n}</b><i>${e.d ? (e.d > 0 ? '+' : '') + e.d : ''}</i></span>`).join('')}</div></div>
      <div class="mx-mk"><small>${esc(spec.marker || 'Response')}</small><svg viewBox="0 0 120 46" preserveAspectRatio="xMidYMid meet"><path class="mx-axis" d="M2 44H118M2 2V44"/><path class="mx-curve" d="${mk.pts.map((p, i) => `${i ? 'L' : 'M'}${(2 + (i / (mk.pts.length - 1)) * 114).toFixed(1)} ${(44 - p * 40).toFixed(1)}`).join('')}" pathLength="100" stroke="${col}"/></svg></div></footer></div>`;
  host.append(el);
  const pathEl = el.querySelector('#mx-path'), svg = el.querySelector('.mx-svg');
  let alive = true; const done = [];
  const close = () => { alive = false; el.classList.add('out'); setTimeout(() => el.remove(), reduced() ? 0 : 260); hooks.onClose?.(); };
  el.addEventListener('click', (e) => { if (e.target.closest('[data-mx-close]') || e.target === el) close(); });
  // layout: a zigzag of nodes joined by curved connectors
  const W = pathEl.clientWidth || 560, Hh = pathEl.clientHeight || 280, nw = Math.min(W * 0.52, 300), nh = Math.min(54, (Hh - 20) / N - 6);
  const pos = Array.from({ length: N }, (_, i) => ({ x: (i % 2 ? W - nw - 14 : 14) + nw / 2, y: 10 + nh / 2 + (i * (Hh - nh - 20)) / Math.max(1, N - 1) }));
  const nodes = pos.map((p, i) => {
    const last = i === N - 1, n = document.createElement('div'); n.className = `mx-n ${last ? 'fin' : ''}`; n.style.cssText = `left:${p.x - nw / 2}px;top:${p.y - nh / 2}px;width:${nw}px;height:${nh}px`;
    n.innerHTML = `<span class="mx-g" style="color:${col}">${ico(GLYPH[last ? 3 : i % 3], 'currentColor', 20, 1.8)}</span><span class="mx-s">${last ? (spec.harm ? 'Effect on the patient: worsens' : 'Effect on the patient') : esc(steps[i])}</span>`;
    pathEl.append(n); return n;
  });
  const paths = [];
  for (let i = 0; i < N - 1; i++) {
    const a = pos[i], b = pos[i + 1], x1 = a.x, y1 = a.y + nh / 2, x2 = b.x, y2 = b.y - nh / 2, my = (y1 + y2) / 2;
    const d = `M${x1} ${y1}C${x1} ${my} ${x2} ${my} ${x2} ${y2}`;
    const g = document.createElementNS('http://www.w3.org/2000/svg', 'path'); g.setAttribute('d', d); g.setAttribute('class', 'mx-c'); g.setAttribute('stroke', col); svg.append(g); paths.push(g);
  }
  svg.setAttribute('width', W); svg.setAttribute('height', Hh);
  const dot = document.createElementNS('http://www.w3.org/2000/svg', 'g'); dot.setAttribute('class', 'mx-dot');
  dot.innerHTML = `<circle r="9" fill="${col}" opacity=".18"/><circle r="5.500" fill="${col}"/><circle r="2" cx="-1.500" cy="-1.500" fill="#fff" opacity=".8"/>`; svg.append(dot);
  const showAll = () => { nodes.forEach((n) => n.classList.add('on')); paths.forEach((p) => p.classList.add('done')); el.classList.add('fin'); dot.style.display = 'none'; hooks.arrive?.(); };
  const raf = () => new Promise((r) => requestAnimationFrame(r));
  const run = async () => {
    if (reduced()) { showAll(); return; }
    const pos0 = pos[0]; dot.setAttribute('transform', `translate(${pos0.x} ${pos0.y})`);
    await new Promise((r) => setTimeout(r, 200)); nodes[0].classList.add('on');
    for (let i = 0; i < paths.length && alive; i++) {
      const p = paths[i], L = p.getTotalLength(), dur = 700; p.style.strokeDasharray = L; p.style.strokeDashoffset = L; p.classList.add('draw');
      const t0 = performance.now();
      while (alive) { const t = clamp((performance.now() - t0) / dur, 0, 1), e = t * t * (3 - 2 * t), pt = p.getPointAtLength(L * e); dot.setAttribute('transform', `translate(${pt.x} ${pt.y})`); p.style.strokeDashoffset = L * (1 - e); if (t >= 1) break; await raf(); }
      if (!alive) return; nodes[i + 1].classList.add('on'); await new Promise((r) => setTimeout(r, 380));
    }
    if (!alive) return; el.classList.add('fin'); hooks.arrive?.(); dot.style.display = 'none';
  };
  requestAnimationFrame(() => requestAnimationFrame(run));
  const auto = setTimeout(() => { if (alive && !el.matches(':hover')) close(); }, 15000);
  return { close, el, stop: () => clearTimeout(auto) };
}

// ====================================================================== journey map
// A clinical pathway map: six stage lanes share the width evenly, steps stack inside their lane in the order the
// clinician took them, connectors are orthogonal with rounded corners and run only through the gutters and the gaps
// between rows. Nothing on the map shows or depends on minutes.
const fmtClock = (t) => { const s = Math.max(0, Math.round(t * 60)); return `${String(Math.floor(s / 3600) * 60 + Math.floor((s % 3600) / 60)).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}`; };
export const clockText = fmtClock;
const SUB = { assess: 'Done', treat: 'Given', support: 'Done', procedure: 'Done', consult: 'Arranged', dispose: 'Decided', investigate: 'Reported' };
// polyline -> path with rounded corners
function orth(pts, r = 9) {
  let d = `M${pts[0][0]} ${pts[0][1]}`;
  for (let i = 1; i < pts.length - 1; i++) {
    const [px, py] = pts[i - 1], [x, y] = pts[i], [nx, ny] = pts[i + 1];
    const l1 = Math.hypot(x - px, y - py), l2 = Math.hypot(nx - x, ny - y), rr = Math.min(r, l1 / 2, l2 / 2);
    if (rr < 1) { d += `L${x} ${y}`; continue; }
    d += `L${x + ((px - x) / l1) * rr} ${y + ((py - y) / l1) * rr}Q${x} ${y} ${x + ((nx - x) / l2) * rr} ${y + ((ny - y) / l2) * rr}`;
  }
  const L = pts[pts.length - 1]; return d + `L${L[0]} ${L[1]}`;
}

export function journey(host, o = {}) {
  const review = o.mode === 'review';
  host.innerHTML = `<div class="jm ${review ? 'rv' : ''}"><div class="jm-cam"></div><div class="jm-tools"><button data-jz="in" aria-label="Zoom in">${ico('<path d="M12 5v14M5 12h14"/>', 'currentColor', 16, 2.200)}</button><button data-jz="out" aria-label="Zoom out">${ico('<path d="M5 12h14"/>', 'currentColor', 16, 2.200)}</button><button data-jz="fit" aria-label="Fit the whole map">${ico('<path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/>', 'currentColor', 16, 2)}</button></div><div class="jm-card" hidden></div></div>`;
  const root = host.firstElementChild, cam = root.querySelector('.jm-cam'), card = root.querySelector('.jm-card');
  let model = { nodes: [] }, V = { s: 1, x: 0, y: 0, auto: true }, W = 0, H = 0, ins = { l: 12, r: 12, t: 12, b: 12, ...(o.insets || {}) };
  let posMap = new Map(), bh = 0, focus = null, seen = new Set(), prevState = new Map(), selected = o.selected || '', lastKey = '';
  const apply = () => { cam.style.transform = `translate(${V.x.toFixed(1)}px,${V.y.toFixed(1)}px) scale(${V.s.toFixed(3)})`; };
  const measure = () => { const r = root.getBoundingClientRect(); W = r.width; H = r.height; };
  function place() {
    if (!W) return;
    const Hf = Math.max(200, H - ins.t - ins.b);
    V.s = 1; V.x = 0; V.y = 0;
    if (bh > Hf + 2 && focus) { const fy = focus.y + focus.h / 2; V.y = -clamp(fy - (ins.t + Hf / 2), 0, bh - Hf); }
    apply();
  }
  function build() {
    measure(); if (!W || !H) return;
    const ns = model.nodes, cols = STAGES.map(([k]) => k), n6 = cols.length;
    const Wf = Math.max(320, W - ins.l - ins.r), Hf = Math.max(200, H - ins.t - ins.b);
    const GX = clamp(Wf * 0.014, 14, 26), laneW = (Wf - GX * (n6 - 1)) / n6, pad = clamp(laneW * 0.04, 5, 8), nodeW = laneW - pad * 2;
    const headH = 48, GY = 16, counts = cols.map((c) => ns.filter((n) => n.stage === c).length), rowsMax = Math.max(1, ...counts);
    const avail = Hf - headH - 16, hMax = review ? 112 : 96, hMin = review ? 100 : 56;
    const h = clamp((avail - (rowsMax - 1) * GY) / rowsMax, hMin, hMax);
    bh = headH + rowsMax * (h + GY) + 4; const laneH = Math.max(Hf, bh);
    root.classList.toggle('sh', h < 68); root.classList.toggle('nar', nodeW < 112); root.classList.toggle('big', nodeW >= 160);
    const pos = new Map(), row = cols.map(() => 0), lx = (c) => ins.l + c * (laneW + GX);
    for (const n of ns) {
      const c = Math.max(0, cols.indexOf(n.stage)), r = row[c]++, small = n.kind === 'now' ? Math.min(h, 42) : n.kind === 'event' ? Math.min(h, review ? 70 : 60) : h;
      pos.set(n.id, { id: n.id, col: c, row: r, x: lx(c) + pad, y: ins.t + headH + r * (h + GY) + (h - small) / 2, w: nodeW, h: small, slotY: ins.t + headH + r * (h + GY), slotH: h, n });
    }
    posMap = pos;
    // connectors
    const edges = []; let prev = null;
    for (const n of ns) {
      if (n.kind === 'ghost') { if (prev) edges.push({ a: prev, b: n, kind: 'ghost' }); continue; }
      if (prev) edges.push({ a: prev, b: n, kind: n.kind === 'event' || prev.kind === 'event' ? 'event' : n.kind === 'now' ? 'active' : 'main' });
      prev = n;
    }
    const route = (A, B) => {
      const ay = A.y + A.h / 2, by = B.y + B.h / 2;
      if (A.col === B.col) {
        if (B.row === A.row + 1) return [[A.x + A.w / 2, A.y + A.h], [B.x + B.w / 2, B.y]];
        const gx = A.x + A.w + pad + GX / 2 - 2; return [[A.x + A.w, ay], [gx, ay], [gx, by], [B.x + B.w, by]];
      }
      const dir = B.col > A.col ? 1 : -1, xa = dir > 0 ? A.x + A.w + pad + GX / 2 : A.x - pad - GX / 2, xb = dir > 0 ? B.x - pad - GX / 2 : B.x + B.w + pad + GX / 2;
      const p0 = [dir > 0 ? A.x + A.w : A.x, ay], p1 = [xa, ay], pend = [dir > 0 ? B.x : B.x + B.w, by];
      if (Math.abs(B.col - A.col) === 1) return Math.abs(ay - by) < 1 ? [p0, pend] : [p0, p1, [xa, by], pend];
      const yg = B.slotY - GY / 2; return [p0, p1, [xa, yg], [xb, yg], [xb, by], pend];
    };
    const u = o.uid || '';
    let svg = `<defs>${[['8aa8a4', 'g'], ['1f7a74', 't'], ['a4532e', 'c']].map(([c, id]) => `<marker id="ar${id}${u}" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="8" markerHeight="8" orient="auto"><path d="M1.500 1.500L8.500 5 1.500 8.500z" fill="#${c}"/></marker>`).join('')}</defs>`;
    cols.forEach((_, i) => { if (i < n6 - 1) { const x1 = lx(i) + laneW, y = ins.t + 22; svg += `<path d="M${x1 - 4} ${y}L${x1 + GX + 4} ${y}" stroke="#aebdb9" stroke-width="2" stroke-dasharray="2 4" stroke-linecap="round" marker-end="url(#arg${u})" fill="none"/>`; } });
    edges.forEach((e) => {
      const A = pos.get(e.a.id), B = pos.get(e.b.id); if (!A || !B) return;
      const cls = { main: 'jm-e', event: 'jm-e ev', ghost: 'jm-e gh', active: 'jm-e act' }[e.kind], mk = e.kind === 'event' || e.kind === 'ghost' ? 'c' : e.kind === 'active' ? 't' : 'g';
      svg += `<path class="${cls}" d="${orth(route(A, B))}" marker-end="url(#ar${mk}${u})" fill="none"/>`;
    });
    const used = new Set(ns.map((n) => n.stage)), curStage = ns.find((n) => n.kind === 'now')?.stage;
    let html = '', lanes = '';
    STAGES.forEach(([k, name], i) => {
      const cnt = ns.filter((n) => n.stage === k && n.kind === 'action').length, cur = curStage === k;
      lanes += `<div class="jm-lane ${used.has(k) ? 'on' : ''} ${cur ? 'cur' : ''}" style="left:${lx(i)}px;top:${ins.t}px;width:${laneW}px;height:${laneH}px;--k:${STAGE_COL[k]}"></div>`;
      html += `<div class="jm-h ${used.has(k) ? 'on' : ''} ${cur ? 'cur' : ''}" style="left:${lx(i) + pad}px;top:${ins.t + 8}px;width:${nodeW}px;--k:${STAGE_COL[k]}"><span class="jm-hi">${ico(STAGE_ICO[k], '#fff', 14, 2.200)}</span><b>${name}</b>${cnt ? `<i>${cnt}</i>` : ''}</div>`;
    });
    const lastAct = [...ns].reverse().find((n) => n.kind === 'action');
    for (const n of ns) {
      const p = pos.get(n.id), isNew = !seen.has(n.id), was = prevState.get(n.id), fill = was === 'pending' && !n.pending;
      const st = `left:${p.x}px;top:${p.y}px;width:${p.w}px;height:${p.h}px;--k:${n.color || '#2f6f80'}`;
      const cn = `jm-n k-${n.kind} ${n.cat ? 'c-' + n.cat : ''} ${n.pending ? 'pending' : ''} ${isNew ? 'nw' : ''} ${fill ? 'fill' : ''} ${n.id === selected ? 'sel' : ''} ${n.vd ? 'v-' + n.vd : ''} ${!review && lastAct && lastAct.id === n.id && !o.noCur ? 'cur' : ''}`;
      if (n.kind === 'now') html += `<div class="${cn}" style="${st}"><i class="jm-pul"></i><b>You are here</b></div>`;
      else if (n.kind === 'event') html += `<button class="${cn}" style="${st}" data-id="${esc(n.id)}"><i class="jm-dia"><svg viewBox="0 0 24 24" width="12" height="12" fill="none" stroke="#fff" stroke-width="3" stroke-linecap="round"><path d="M12 6v7M12 18v.1"/></svg></i><span><small>Event</small><b>${esc(n.label)}</b></span></button>`;
      else if (n.kind === 'end') html += `<button class="${cn}" style="${st}" data-id="${esc(n.id)}"><span class="jm-flag">${ico('<path d="M5 21V4M5 5h12l-2 4 2 4H5"/>', '#fff', 14, 2)}</span><span><b>${esc(n.label)}</b><small>${esc(n.sub || '')}</small></span></button>`;
      else if (n.kind === 'ghost') html += `<button class="${cn}" style="${st}" data-id="${esc(n.id)}"><span class="jm-th">${n.art || ''}</span><b class="jm-lb">${esc(n.label)}</b><span class="jm-sub"><em class="jm-chip miss">${esc(n.chip || 'Missed')}</em></span></button>`;
      else if (review && n.kind !== 'start') html += `<button class="${cn}" style="${st}" data-id="${esc(n.id)}"><span class="jm-top"><span class="jm-th">${n.art || ''}</span><em class="jm-chip ${n.vd || ''}">${esc(n.chip || '')}</em></span><b class="jm-lb">${esc(n.label)}</b><span class="jm-why">${esc(n.line || '')}</span></button>`;
      else {
        const sub = n.kind === 'start' ? 'Triage' : n.pending ? 'Pending' : SUB[n.cat === 'investigate' && !n.done ? 'assess' : n.cat] || 'Done';
        html += `<button class="${cn}" style="${st}" data-id="${esc(n.id)}"><span class="jm-th">${n.art || ''}${n.pending ? '<i class="jm-spin"></i>' : ''}</span><b class="jm-lb">${esc(n.label)}</b><span class="jm-sub">${n.pending ? '<i class="jm-clk"></i>' : n.kind === 'start' ? '' : '<i class="jm-tk"></i>'}${sub}</span></button>`;
      }
    }
    cam.style.width = `${W}px`; cam.style.height = `${Math.max(H, ins.t + bh + 10)}px`;
    cam.innerHTML = `${lanes}<svg class="jm-svg" width="${W}" height="${Math.max(H, ins.t + bh + 10)}">${svg}</svg>${html}`;
    ns.forEach((n) => { seen.add(n.id); prevState.set(n.id, n.pending ? 'pending' : 'done'); });
    const now = ns.find((n) => n.kind === 'now') || ns[ns.length - 1]; focus = now ? pos.get(now.id) : null;
    if (review && selected && pos.get(selected)) focus = pos.get(selected);
  }
  function update(m, keepView) {
    model = m; const keep = keepView && !V.auto ? { ...V } : null; build();
    if (keep) { V = keep; apply(); } else place();
  }
  function setInsets(i) { const n = { ...ins, ...i }; if (n.l === ins.l && n.r === ins.r && n.t === ins.t && n.b === ins.b) return; ins = n; build(); V.auto = true; place(); }
  const zoomAt = (f, cx, cy) => { cx = cx ?? W / 2; cy = cy ?? H / 2; const ns = clamp(V.s * f, 0.4, 2.4), k = ns / V.s; V.x = cx - (cx - V.x) * k; V.y = cy - (cy - V.y) * k; V.s = ns; V.auto = false; apply(); };
  root.addEventListener('click', (e) => {
    const z = e.target.closest('[data-jz]'); if (z) { if (z.dataset.jz === 'fit') { V.auto = true; place(); } else zoomAt(z.dataset.jz === 'in' ? 1.25 : 0.8); return; }
    if (e.target.closest('[data-jcard-x]')) { card.hidden = true; selected = ''; root.querySelectorAll('.jm-n.sel').forEach((x) => x.classList.remove('sel')); return; }
    const n = e.target.closest('.jm-n[data-id]'); if (n && !moved) { selectNode(n.dataset.id, n); return; }
  });
  function selectNode(id, el) {
    const node = model.nodes.find((q) => q.id === id); if (!node) return;
    selected = id; const pp = posMap.get(id); if (review && pp) { focus = pp; if (V.auto) place(); }
    root.querySelectorAll('.jm-n.sel').forEach((x) => x.classList.remove('sel')); (el || cam.querySelector(`.jm-n[data-id="${CSS.escape(id)}"]`))?.classList.add('sel');
    if (o.onNode) { const html = o.onNode(node); if (html) { card.hidden = false; card.innerHTML = `<button class="jm-cx" data-jcard-x aria-label="Close">${ico('<path d="M6 6l12 12M18 6L6 18"/>', 'currentColor', 16, 2.200)}</button>${html}`; } }
  }
  const ptrs = new Map(); let moved = false, dragStart = null, pinch0 = null;
  root.addEventListener('pointerdown', (e) => { o.onDown?.(e); if (e.target.closest('.jm-tools,.jm-card')) return; ptrs.set(e.pointerId, { x: e.clientX, y: e.clientY }); moved = false; if (ptrs.size === 1) dragStart = { x: e.clientX, y: e.clientY, vx: V.x, vy: V.y }; if (ptrs.size === 2) { const [a, b] = [...ptrs.values()]; pinch0 = { d: Math.hypot(a.x - b.x, a.y - b.y), s: V.s }; } });
  root.addEventListener('pointermove', (e) => {
    if (!ptrs.has(e.pointerId)) return; ptrs.set(e.pointerId, { x: e.clientX, y: e.clientY });
    if (ptrs.size === 2 && pinch0) { const [a, b] = [...ptrs.values()], d = Math.hypot(a.x - b.x, a.y - b.y), r = root.getBoundingClientRect(); const ns = clamp(pinch0.s * d / pinch0.d, 0.4, 2.4), cx = (a.x + b.x) / 2 - r.left, cy = (a.y + b.y) / 2 - r.top, k = ns / V.s; V.x = cx - (cx - V.x) * k; V.y = cy - (cy - V.y) * k; V.s = ns; V.auto = false; moved = true; cam.style.transition = 'none'; apply(); return; }
    if (ptrs.size === 1 && dragStart) { const dx = e.clientX - dragStart.x, dy = e.clientY - dragStart.y; if (Math.abs(dx) + Math.abs(dy) > 5) { moved = true; root.classList.add('pan'); } if (moved) { V.x = dragStart.vx + dx; V.y = dragStart.vy + dy; V.auto = false; cam.style.transition = 'none'; apply(); } }
  });
  const up = (e) => { ptrs.delete(e.pointerId); if (ptrs.size < 2) pinch0 = null; if (!ptrs.size) { dragStart = null; root.classList.remove('pan'); cam.style.transition = ''; setTimeout(() => { moved = false; }, 0); } };
  root.addEventListener('pointerup', up); root.addEventListener('pointercancel', up);
  root.addEventListener('wheel', (e) => { if (e.target.closest('.jm-card')) return; e.preventDefault(); const r = root.getBoundingClientRect(); zoomAt(e.deltaY < 0 ? 1.12 : 1 / 1.12, e.clientX - r.left, e.clientY - r.top); }, { passive: false });
  let rw = 0, rh = 0; const ro = new ResizeObserver(() => { const r = root.getBoundingClientRect(); if (Math.abs(r.width - rw) < 2 && Math.abs(r.height - rh) < 2) return; rw = r.width; rh = r.height; if (model.nodes.length) { build(); if (V.auto) place(); } }); ro.observe(root);
  return { update, setInsets, fit: () => { V.auto = true; place(); }, select: (id) => selectNode(id), closeCard: () => { card.hidden = true; }, destroy: () => ro.disconnect(), root };
}
export { art, pick, kindOf, esc };
