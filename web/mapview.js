// Interactive mind map / flowchart for the student page: natural colours, icons, curved connectors,
// pan / zoom (wheel, buttons, drag, pinch) and a click-to-explain card on every node.
// diagram.js calls drawMap() only when renderDiagram is given opts.interactive.
const esc = (s) => String(s ?? '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const INK = '#26262b', MUTED = '#6b6b73';
const ACCENTS = ['#1f7a74', '#3f7d3a', '#8c7021', '#8a5a2e', '#7b4a8c', '#2f6f80', '#9a5a6a'];
const FONT = 'ui-sans-serif,system-ui,-apple-system,"Segoe UI",Roboto,sans-serif';
let uid = 0;

// ---------- icons: 24x24, stroke only ----------
const I = {
  heart: 'M12 20s-7.5-4.6-7.5-10.3A4.2 4.2 0 0 1 12 7.2a4.2 4.2 0 0 1 7.5 2.5C19.500 15.400 12 20 12 20z',
  lung: 'M12 3v9 M12 7c-1 2.500-3 3-4 3 M12 7c1 2.500 3 3 4 3 M9 8.500C6 8.500 4 13 4 17c0 2.200 2 2.600 4 1.600 1.500-.8 1-3 1-4.600V9 M15 8.500c3 0 5 4.500 5 8.500 0 2.200-2 2.600-4 1.600-1.500-.8-1-3-1-4.600V9',
  brain: 'M9 4.500a3 3 0 0 0-3 3 3 3 0 0 0-2 3 3 3 0 0 0 1.500 2.600A3 3 0 0 0 9 19.500a3 3 0 0 0 3-1V6a2 2 0 0 0-3-1.500z M15 4.500a3 3 0 0 1 3 3 3 3 0 0 1 2 3 3 3 0 0 1-1.500 2.600A3 3 0 0 1 15 19.500a3 3 0 0 1-3-1 M9 9.500h1.500 M15 9.500h-1.500 M9 14h1.500 M15 14h-1.500',
  kidney: 'M14.500 3.500C10.500 3.500 7 7 7 12s3.500 8.500 7.500 8.500c2.200 0 3-1.500 3-3 0-1.200-1.500-1.800-1.500-3.500s1.500-2.500 1.500-4C17.500 7 17 3.500 14.500 3.500z M12.500 10.500c-1.200.5-1.200 2.500 0 3',
  liver: 'M3 10c0-2.500 2.500-4 6-4h11c0 6.500-3 11-9.500 11-4 0-6.500-2-7.500-7z M10 12a2 2 0 0 0 3.500 0 M14 6.500v4',
  stomach: 'M9 3v5c-4 1-5.500 5-4.500 8s4 5 8 4.500 7.500-4 6.500-8.500c-.6-2.500-3-3-5-3.500V3 M9 3h5',
  bone: 'M8.500 9.500l6 6 M6 9.500a2.500 2.500 0 1 1 1.700-4.300A2.500 2.500 0 1 1 11 8.500 M13 15.500a2.500 2.500 0 1 1 4.300 1.700 2.500 2.500 0 1 1-4.300 1.600',
  eye: 'M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12z M12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6z',
  ear: 'M7 9.500a5 5 0 0 1 10 0c0 3-3 4-3 7a3 3 0 0 1-5.500 1.500 M10 9.500a2 2 0 0 1 4 0',
  drop: 'M12 3s6 6.500 6 11a6 6 0 0 1-12 0c0-4.500 6-11 6-11z M9.500 14.500a2.500 2.500 0 0 0 2 2.500',
  pill: 'M10.500 20.500a4.950 4.950 0 0 1-7-7l10-10a4.950 4.950 0 0 1 7 7z M8.500 8.500l7 7',
  syringe: 'M15 4l5 5 M13 6l5 5 M16.500 7.500L8 16l-3 .5.5-3L14 5 M3 21l3-3 M10 14l2 2 M7 11l2 2',
  microscope: 'M6 21h12 M8 21a6 6 0 0 0 6.500-8.500 M9.500 3.500l3-1 3 8.500-3 1z M7.500 7l3-1 M9 17h4',
  stethoscope: 'M6 3v6a4 4 0 0 0 8 0V3 M5 3h2 M13 3h2 M10 13v2a5 5 0 0 0 10 0v-2.500 M20 8.500a2 2 0 1 0 0 4 2 2 0 0 0 0-4z',
  bug: 'M12 8a4 5 0 0 1 4 5v1a4 4 0 0 1-8 0v-1a4 5 0 0 1 4-5z M9 8a3 3 0 0 1 6 0 M4 13h4 M16 13h4 M5 7l3 3 M19 7l-3 3 M5 20l3-3 M19 20l-3-3',
  virus: 'M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8z M12 3v3 M12 18v3 M3 12h3 M18 12h3 M5.500 5.500L7.600 7.600 M16.400 16.400l2.100 2.100 M18.500 5.500l-2.100 2.100 M7.600 16.400l-2.100 2.100',
  shield: 'M12 3l8 3v6c0 5-3.500 8-8 9-4.500-1-8-4-8-9V6z M9 12l2 2 4-4',
  flask: 'M9 3h6 M10 3v6L4.500 19a1.500 1.500 0 0 0 1.300 2h12.400a1.500 1.500 0 0 0 1.300-2L14 9V3 M7.500 15h9',
  scalpel: 'M3 21l3.500-7 M20.500 3.500c-7 .5-12 4-14 10.500l3.500 3.500c6.500-2 10-7 10.500-14z M12 12l-4 4',
  thermo: 'M14 14.800V5a2 2 0 0 0-4 0v9.800a4 4 0 1 0 4 0z M12 9v8',
  warning: 'M12 3.500L2.500 20h19z M12 10v4.500 M12 17.200v.3',
  clock: 'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18z M12 7v5l3.500 2',
  dna: 'M8 3c0 5 8 5 8 9s-8 4-8 9 M16 3c0 5-8 5-8 9s8 4 8 9 M9.500 6.500h5 M9.500 17.500h5 M8.500 12h7',
  cell: 'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18z M10.500 8.500a3 3 0 1 0 0 6 3 3 0 0 0 0-6z M16 16.500h.01 M16.500 9.500h.01',
  nerve: 'M12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6z M12 9V4 M9.600 10.200L5 7 M14.400 10.200L19 7 M12 15v3l-3 3 M12 18l3 3',
  muscle: 'M4 16c.5-5 3.500-8.500 8-8.500 3 0 3.500 2.500 5.500 2.500 2 0 2.500 1.500 2.500 3 0 3.500-4 6-9 6-4 0-7.500-.5-7-3z M9 12c1 .8 2.500 1 4 .5',
  baby: 'M12 4a5 5 0 1 0 0 10 5 5 0 0 0 0-10z M9.500 9h.01 M14.500 9h.01 M10.500 11.500c1 .8 2 .8 3 0 M8.500 15c-2.500 1-3.500 3-3.500 6 M15.500 15c2.500 1 3.500 3 3.500 6 M12 4c.5-1 1.800-1.200 2.200-.3',
  pregnant: 'M10 3a2 2 0 1 0 0 4 2 2 0 0 0 0-4z M9.500 8c-1.500 2.500-1 5 .5 7 M9.500 8c3.500 0 6.500 2.500 6 6.500a6 6 0 0 1-3 4.300V21 M10 15v6',
  xray: 'M5 3h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2z M12 7v10 M8.500 9h7 M9 12h6 M9.500 15h5',
  ecg: 'M2 12.500h5l2.200-6.500 4 12.500 2.300-6H22',
  gear: 'M12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6z M12 2.500v3 M12 18.500v3 M2.500 12h3 M18.500 12h3 M5.300 5.300l2.100 2.100 M16.600 16.600l2.100 2.100 M18.700 5.300l-2.100 2.100 M7.400 16.600l-2.100 2.100',
  question: 'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18z M9.500 9.500a2.500 2.500 0 1 1 3.600 2.200c-.7.400-1.100 1-1.100 1.800 M12 17v.01',
  check: 'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18z M8 12.500l3 3 5-6',
  doc: 'M6 3h8.500L19 7.500V21H6z M14 3v5h5 M9 12.500h7 M9 16.500h7',
};
export const ICON_NAMES = Object.keys(I);
export const ICONS = I;
// first match wins; order matters (specific before general)
const RULES = [
  [/pregnan|gestat|antenatal|obstet|labou?r|placent|eclamp|trimester/, 'pregnant'],
  [/neonat|newborn|infant|child|paediatric|pediatric|\bbaby\b|congenital/, 'baby'],
  [/heart|cardi|coronar|myocard|atrial|ventric|infarct|angina|valv|aort/, 'heart'],
  [/ecg|ekg|arrhythm|rhythm|tachy|brady|fibrillation|pulse|murmur/, 'ecg'],
  [/lung|pulmon|respirat|airway|bronch|asthma|copd|pleur|pneumo|breath|oxygen|ventilat|dyspn/, 'lung'],
  [/brain|cerebr|cranial|neuro|stroke|seizure|epilep|mening|consciou|cognit|psych|dementia|coma/, 'brain'],
  [/nerve|neuron|synap|reflex|motor|sensory|plexus|palsy/, 'nerve'],
  [/kidney|renal|nephr|glomerul|dialysis|urine|urinary|uraemi|uremi|diuretic/, 'kidney'],
  [/liver|hepat|bile|biliary|jaundice|cirrho|bilirubin/, 'liver'],
  [/stomach|gastr|ulcer|oesoph|esoph|bowel|intestin|colon|vomit|diarrh|digest|abdom/, 'stomach'],
  [/bone|fractur|skelet|joint|arthr|osteo|spine|vertebr|cartilag/, 'bone'],
  [/muscle|myo|tendon|contract|weakness/, 'muscle'],
  [/\beye\b|ocular|retina|vision|visual|cornea|glaucoma|optic|pupil/, 'eye'],
  [/\bear\b|hearing|deaf|cochlea|vestib|otitis|tinnitus/, 'ear'],
  [/blood|anaemi|anemi|haem|hem[ao]|platelet|clot|coagul|bleed|transfus|plasma|serum|haemoglobin/, 'drop'],
  [/immun|antibod|allerg|vaccin|autoimmun|antigen|inflamm|complement/, 'shield'],
  [/virus|viral|hiv|hepatitis b|covid|influenza|herpes/, 'virus'],
  [/infect|bacter|microb|organism|pathogen|sepsis|fung|parasit|malaria|tubercul|\btb\b|culture|antibiotic/, 'bug'],
  [/dna|gene|genetic|chromosom|mutation|inherit|hereditary/, 'dna'],
  [/cell|cellular|histolog|cytolog|tissue|membrane|mitochond/, 'cell'],
  [/fever|temperature|pyrexia|hypothermia|heat/, 'thermo'],
  [/surg|operat|incision|resect|biopsy|excision|transplant|drain|ligat|amputat/, 'scalpel'],
  [/inject|\biv\b|intraven|infusion|vaccin|subcut|intramus|insulin|\bim\b/, 'syringe'],
  [/drug|therap|treat|dose|medic|manage|pharma|antibiotic|analges|steroid|tablet|prescri|regimen|agent/, 'pill'],
  [/x-?ray|\bct\b|\bmri\b|scan|imaging|radiolog|ultrasound|echo|angiogra|radiograph/, 'xray'],
  [/microscop|smear|stain|histopath|pathology|morpholog|gram/, 'microscope'],
  [/diagnos|test|investig|\blab\b|laborator|assay|marker|level|sample|screen|criteria|glucose|serolog|ph\b|abg/, 'flask'],
  [/examin|sign|symptom|clinical|history|present|feature|auscult|palpat|inspect/, 'stethoscope'],
  [/complicat|danger|emergency|critical|risk|shock|fatal|death|severe|warning|toxic|poison|arrest|crisis|acute/, 'warning'],
  [/time|duration|onset|stage|phase|course|prognos|hour|day|week|chronic|follow-?up|timing/, 'clock'],
  [/mechanism|pathogen|patho|physiolog|cause|aetiol|etiol|process|pathway|metabol|function|mode of/, 'gear'],
  [/\?|\bwhy\b|\bwhat\b|\bwhen\b|\bhow\b|\bif\b|\bis\b|\bare\b|\bdoes\b/, 'question'],
  [/normal|stable|recover|success|improv|resolv|cure|target|goal|achiev/, 'check'],
];
export function pickIcon(label, decision) {
  if (decision) return 'question';
  const t = String(label || '').toLowerCase();
  for (const [re, name] of RULES) if (re.test(t)) return name;
  return 'doc';
}
export const iconSvg = (name, size = 18, color = 'currentColor') => `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="${color}" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${I[name] || I.doc}"/></svg>`;
const iconG = (name, cx, cy, size, color) => { const s = size / 24; return `<g transform="translate(${(cx - size / 2).toFixed(1)} ${(cy - size / 2).toFixed(1)}) scale(${s.toFixed(3)})" fill="none" stroke="${color}" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="${I[name] || I.doc}"/></g>`; };

// ---------- text measuring ----------
let ctx = null;
const meas = (s, size, weight) => {
  try { ctx = ctx || document.createElement('canvas').getContext('2d'); ctx.font = `${weight} ${size}px ${FONT}`; return ctx.measureText(s).width; }
  catch { return s.length * size * 0.56; }
};
function wrapPx(text, size, weight, maxW) {
  const out = []; let cur = '';
  for (const w of String(text).split(/\s+/)) {
    if (cur && meas(cur + ' ' + w, size, weight) > maxW) { out.push(cur); cur = w; } else cur = cur ? cur + ' ' + w : w;
  }
  if (cur) out.push(cur);
  return out.length ? out : [''];
}
function textEl(lines, x, cy, size, weight, fill, anchor = 'start') {
  const lh = size * 1.3, y0 = cy - ((lines.length - 1) * lh) / 2;
  return `<text font-size="${size}" font-weight="${weight}" fill="${fill}" font-family='${FONT}' text-anchor="${anchor}">${lines.map((l, i) => `<tspan x="${x.toFixed(1)}" y="${(y0 + i * lh + size * 0.35).toFixed(1)}">${esc(l)}</tspan>`).join('')}</text>`;
}
// ---------- expand / collapse ----------
const REG = new Map();   // drawing id -> { p, type, topic, collapsed:Set } so a click can redraw the same outline with branches folded
let regId = 0;
const kids = (n, col) => (col && col.has(n.i) ? [] : n.children);
const hidden = (n) => n.children.length;
const allNodes = (p) => { const a = []; const w = (n) => { a.push(n); n.children.forEach(w); }; p.roots.forEach(w); return a; };
// a long outline opens folded: the first two levels show, deeper branches open on a tap
const startFolded = (p, depth = 2) => { const col = new Set(); if (p.count > 14) for (const n of allNodes(p)) { if (n.depth === undefined) continue; if (n.depth >= depth && n.children.length) col.add(n.i); } return col; };
const markDepth = (p) => { const w = (n, d) => { n.depth = d; n.children.forEach((c) => w(c, d + 1)); }; p.roots.forEach((r) => w(r, 0)); };
function toggler(n, x, y, col, accent) {
  const open = !col.has(n.i), cnt = allNodes({ roots: [n] }).length - 1;
  return `<g class="mv-t" data-tog="${n.i}" role="button" tabindex="0" aria-label="${open ? 'Collapse' : 'Expand'} ${esc(n.text)}"><circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="11" fill="#fff" stroke="${accent}" stroke-width="1.5"/>`
    + (open ? `<path d="M${(x - 4.5).toFixed(1)} ${y.toFixed(1)}h9" stroke="${accent}" stroke-width="1.8" stroke-linecap="round"/>`
            : `<text x="${x.toFixed(1)}" y="${(y + 4).toFixed(1)}" text-anchor="middle" font-size="11" font-weight="700" fill="${accent}" font-family='${FONT}'>${cnt}</text>`) + `</g>`;
}
const pathOf = (n) => { const a = []; for (let q = n.parent; q; q = q.parent) a.unshift(q.text); return a; };
const dataAttrs = (n, topic) => `data-node="${esc(n.text)}" data-path="${esc(JSON.stringify(pathOf(n)))}" tabindex="0" role="button" aria-label="${esc(n.text)}"`;
const entry = (n, fresh, k) => { const isNew = fresh === undefined ? true : n.i >= fresh; return isNew ? ` mv-new" style="--d:${Math.min(k, 36)}` : ''; };

// ---------- node card ----------
function card(n, cx, cy, accent, fresh, root, icon) {
  const size = n.fs, weight = n.fw;
  // n.w, n.h, n.lines, n.tw already set; (cx, cy) is the centre
  const x = cx - n.w / 2, y = cy - n.h / 2, bd = root ? 17 : 14.5, bx = x + 12 + bd;
  return `<g class="mv-n${entry(n, fresh, n.i)}" ${dataAttrs(n)}><rect class="mv-box" x="${x.toFixed(1)}" y="${y.toFixed(1)}" width="${n.w.toFixed(1)}" height="${n.h.toFixed(1)}" rx="${Math.min(14, n.h / 2).toFixed(1)}" fill="#fff" stroke="${accent}" stroke-width="${root ? 2.2 : 1.5}"/>`
    + `<circle cx="${bx.toFixed(1)}" cy="${cy.toFixed(1)}" r="${bd}" fill="${accent}" fill-opacity=".12"/>${iconG(icon, bx, cy, root ? 22 : 18, accent)}`
    + textEl(n.lines, x + 12 + bd * 2 + 10, cy, size, weight, INK) + '</g>';
}
function sizeCard(n, size, weight, maxText, root) {
  n.fs = size; n.fw = weight; n.lines = wrapPx(n.text, size, weight, maxText);
  n.tw = Math.max(...n.lines.map((l) => meas(l, size, weight)));
  const bd = root ? 17 : 14.5;
  n.w = 12 + bd * 2 + 10 + n.tw + 16;
  n.h = Math.max(root ? 54 : 46, n.lines.length * size * 1.3 + 22);
}

// ---------- mind map ----------
function mind(p, topic, fresh, fold) {
  fold = fold || new Set();
  const root = p.roots[0];
  const GAP = 58, SLOT = 14;
  const tag = (n, parent) => { n.parent = parent; n.children.forEach((c) => tag(c, n)); }; tag(root, null);
  const size = (n, d) => { sizeCard(n, d === 0 ? 17 : d === 1 ? 15 : 14.5, d === 0 ? 700 : d === 1 ? 650 : 500, d === 0 ? 210 : 200, d === 0); n.children.forEach((c) => size(c, d + 1)); };
  size(root, 0);
  const sides = [[], []]; root.children.forEach((c, i) => { c.bi = i; sides[i % 2].push(c); });
  const done = [];
  const layout = (list, dir) => {
    const out = []; let slot = 0;
    const go = (n, cx, d, col) => {
      n.cx = cx; n.col = col; n.d = d;
      const ks = kids(n, fold);
      if (!ks.length) { n.cy = slot + n.h / 2; slot += n.h + SLOT; }
      else { ks.forEach((c) => go(c, cx + dir * (n.w / 2 + GAP + c.w / 2), d + 1, col)); n.cy = (ks[0].cy + ks[ks.length - 1].cy) / 2; }
      out.push(n);
    };
    list.forEach((c) => go(c, dir * (root.w / 2 + GAP + c.w / 2), 1, ACCENTS[c.bi % ACCENTS.length]));
    out.forEach((n) => { n.cy -= slot / 2; }); done.push(...out);
  };
  layout(sides[0], 1); layout(sides[1], -1);
  root.cx = 0; root.cy = 0; root.col = INK; root.d = 0;
  const all = [root, ...done];
  const PAD = 24;
  const minX = Math.min(...all.map((n) => n.cx - n.w / 2)) - PAD, maxX = Math.max(...all.map((n) => n.cx + n.w / 2)) + PAD;
  const minY = Math.min(...all.map((n) => n.cy - n.h / 2)) - PAD, maxY = Math.max(...all.map((n) => n.cy + n.h / 2)) + PAD;
  let edges = '', boxes = '';
  for (const a of all) for (const b of kids(a, fold)) {
    const dir = b.cx >= a.cx ? 1 : -1, x1 = a.cx + dir * a.w / 2, y1 = a.cy, x2 = b.cx - dir * b.w / 2, y2 = b.cy, mx = (x1 + x2) / 2;
    edges += `<path class="mv-e${entry(b, fresh, b.i)}" d="M${x1.toFixed(1)} ${y1.toFixed(1)} C${mx.toFixed(1)} ${y1.toFixed(1)} ${mx.toFixed(1)} ${y2.toFixed(1)} ${x2.toFixed(1)} ${y2.toFixed(1)}" fill="none" stroke="${b.col}" stroke-opacity=".7" stroke-width="${b.d === 1 ? 2.4 : 1.7}" stroke-linecap="round"/>`;
  }
  for (const n of all) {
    boxes += card(n, n.cx, n.cy, n.col, fresh, n === root, pickIcon(n.text));
    if (hidden(n) && n !== root) { const dir = n.cx >= 0 ? 1 : -1; boxes += toggler(n, n.cx + dir * (n.w / 2 + 14), n.cy, fold, n.col); }
  }
  return svgWrap(minX, minY, maxX - minX, maxY - minY, '', edges + boxes);
}

// ---------- flowchart ----------
function flow(p, topic, fresh, fold) {
  fold = fold || new Set();
  const GX = 34, GY = 66;
  const tag = (n, parent) => { n.parent = parent; n.children.forEach((c) => tag(c, n)); }; p.roots.forEach((r) => tag(r, null));
  const size = (n, d) => {
    n.d = d;
    if (n.decision) {
      n.lines = wrapPx(n.text, 14.5, 650, 150); n.tw = Math.max(...n.lines.map((l) => meas(l, 14.5, 650)));
      const th = n.lines.length * 14.5 * 1.3; n.w = Math.max(140, n.tw * 1.67 + 8); n.h = Math.max(78, th * 2.5);
    } else sizeCard(n, d === 0 ? 16 : 14.5, d === 0 ? 700 : 600, 200, d === 0);
    n.children.forEach((c) => size(c, d + 1));
  };
  const span = (n) => { const ks = kids(n, fold); n.sw = Math.max(n.w, ks.reduce((a, c) => a + span(c), 0) + Math.max(0, ks.length - 1) * GX + 0); return n.sw; };
  const place = (n, left, top) => {
    const ks = kids(n, fold);
    n.x = left + n.sw / 2; n.y = top;
    const tot = ks.reduce((a, c) => a + c.sw, 0) + Math.max(0, ks.length - 1) * GX;
    let x = left + (n.sw - tot) / 2;
    for (const c of ks) { place(c, x, top + n.h + GY + (ks.some((k) => k.label) ? 8 : 0)); x += c.sw + GX; }
  };
  p.roots.forEach((r) => size(r, 0)); p.roots.forEach(span);
  let left = 0; for (const r of p.roots) { place(r, left, 0); left += r.sw + 70; }
  const all = []; const walk = (n) => { all.push(n); kids(n, fold).forEach(walk); }; p.roots.forEach(walk);
  const PAD = 26;
  const minX = Math.min(...all.map((n) => n.x - n.w / 2)) - PAD, maxX = Math.max(...all.map((n) => n.x + n.w / 2)) + PAD;
  const minY = -PAD, maxY = Math.max(...all.map((n) => n.y + n.h + (hidden(n) ? 14 : 0))) + PAD;
  const id = 'mvah' + ++uid;
  const colOf = (n) => (n.decision ? ACCENTS[2] : n.d === 0 ? ACCENTS[0] : n.children.length ? ACCENTS[5] : ACCENTS[1]);
  let edges = '', boxes = '', labels = '';
  for (const n of all) {
    for (const c of kids(n, fold)) {
      const x1 = n.x, y1 = n.y + n.h, x2 = c.x, y2 = c.y, d = (y2 - y1) * 0.5;
      edges += `<path class="mv-e${entry(c, fresh, c.i)}" d="M${x1.toFixed(1)} ${y1.toFixed(1)} C${x1.toFixed(1)} ${(y1 + d).toFixed(1)} ${x2.toFixed(1)} ${(y2 - d).toFixed(1)} ${x2.toFixed(1)} ${(y2 - 2).toFixed(1)}" fill="none" stroke="#8d8d94" stroke-width="1.8" stroke-linecap="round" marker-end="url(#${id})"/>`;
      if (c.label) {
        const neg = /^(no|false|absent|negative|not)/i.test(c.label), lx = x1 + (x2 - x1) * 0.35, ly = y1 + d * 0.85, w = meas(c.label, 12.5, 700) + 16;
        labels += `<g class="mv-e${entry(c, fresh, c.i)}"><rect x="${(lx - w / 2).toFixed(1)}" y="${(ly - 11).toFixed(1)}" width="${w.toFixed(1)}" height="22" rx="11" fill="#fff" stroke="${neg ? ACCENTS[6] : ACCENTS[1]}" stroke-width="1.2"/><text x="${lx.toFixed(1)}" y="${(ly + 4.4).toFixed(1)}" text-anchor="middle" font-size="12.5" font-weight="700" fill="${neg ? ACCENTS[6] : ACCENTS[1]}" font-family='${FONT}'>${esc(c.label)}</text></g>`;
      }
    }
    const col = colOf(n);
    if (n.decision) {
      boxes += `<g class="mv-n${entry(n, fresh, n.i)}" ${dataAttrs(n)}><polygon class="mv-box" points="${n.x.toFixed(1)},${n.y.toFixed(1)} ${(n.x + n.w / 2).toFixed(1)},${(n.y + n.h / 2).toFixed(1)} ${n.x.toFixed(1)},${(n.y + n.h).toFixed(1)} ${(n.x - n.w / 2).toFixed(1)},${(n.y + n.h / 2).toFixed(1)}" fill="#fff" stroke="${col}" stroke-width="1.8" stroke-linejoin="round"/>${textEl(n.lines, n.x, n.y + n.h / 2, 14.5, 650, INK, 'middle')}</g>`;
    } else boxes += card(n, n.x, n.y + n.h / 2, col, fresh, n.d === 0, pickIcon(n.text));
    if (hidden(n)) boxes += toggler(n, n.x, n.y + n.h + 2, fold, col);
  }
  const defs = `<defs><marker id="${id}" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="8" markerHeight="8" orient="auto"><path d="M1 1.500 8.500 5 1 8.500" fill="none" stroke="#8d8d94" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/></marker></defs>`;
  return svgWrap(minX, minY, maxX - minX, maxY - minY, defs, edges + labels + boxes);
}
function svgWrap(x, y, w, h, defs, body) {
  return `<svg class="mv-svg" xmlns="http://www.w3.org/2000/svg" viewBox="${x.toFixed(1)} ${y.toFixed(1)} ${w.toFixed(1)} ${h.toFixed(1)}" width="${w.toFixed(1)}" height="${h.toFixed(1)}" role="img">${defs}${body}</svg>`;
}

export function drawMap(p, type, opts = {}) {
  const topic = opts.topic || '';
  if (type === 'mind' && p.roots.length > 1) { p.roots[0].children.push(...p.roots.slice(1)); p.roots.length = 1; }
  markDepth(p);
  const streaming = Number.isFinite(opts.fresh);
  const fold = streaming ? new Set() : startFolded(p, type === 'mind' ? 2 : 4);
  const id = ++regId; REG.set(id, { p, type, topic, fold }); if (REG.size > 80) REG.delete(REG.keys().next().value);
  const svg = type === 'mind' ? mind(p, topic, opts.fresh, fold) : flow(p, topic, opts.fresh, fold);
  const foldable = p.count > 14 && allNodes(p).some((n) => n.children.length);
  const btn = (act, label, d) => `<button type="button" data-act="${act}" title="${label}" aria-label="${label}"><svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="${d}"/></svg></button>`;
  const txtBtn = (act, label) => `<button type="button" class="mv-tb" data-act="${act}">${label}</button>`;
  return `<div class="mv${opts.sketch ? ' sketch' : ''}" data-topic="${esc(topic)}" data-mv="${id}"><div class="mv-vp"><div class="mv-world">${svg}</div></div>`
    + `<div class="mv-ctl" role="group" aria-label="Zoom">${btn('in', 'Zoom in', 'M12 5v14M5 12h14')}${btn('out', 'Zoom out', 'M5 12h14')}${btn('fit', 'Fit to screen', 'M4 9V5h4M20 9V5h-4M4 15v4h4M20 15v4h-4')}${btn('reset', 'Reset to 100%', 'M5 12a7 7 0 1 0 2.100-5 M5 4v4h4')}${foldable ? txtBtn('expand', 'Expand all') + txtBtn('collapse', 'Collapse') : ''}</div>`
    + `<div class="mv-hint">Tap a box to learn more. Tap the − / + badge to fold or open a branch.</div></div>`;
}

// ---------- the interactive element ----------
const exam = () => { let c = ''; try { c = (localStorage.getItem('course') || '').toLowerCase(); } catch {} return /neet/.test(c) ? 'neetpg' : /fmge|next/.test(c) ? 'fmge' : 'mbbs'; };
const memo = new Map();
let keep = null;   // last view the student set, reused while a map is redrawn as lines stream in

class MapView {
  constructor(el) { this.el = el; this.init(); }
  init() {
    const el = this.el; this.querySelector = (q) => el.querySelector(q); this.getBoundingClientRect = () => el.getBoundingClientRect(); this.appendChild = (c) => el.appendChild(c); this.dataset = el.dataset; this.addEventListener = (...a) => el.addEventListener(...a);
    this.vp = this.querySelector('.mv-vp'); this.world = this.querySelector('.mv-world');
    const s = this.world.firstElementChild; this.W = +s.getAttribute('width'); this.H = +s.getAttribute('height');
    this.topic = this.dataset.topic || '';
    this.k = 1; this.x = 0; this.y = 0; this.touched = false; this.ptrs = new Map(); this.cardEl = null;
    if (keep && keep.touched && keep.topic === this.topic && performance.now() - keep.t < 8000) { Object.assign(this, { k: keep.k, x: keep.x, y: keep.y, touched: true }); this.apply(); }
    else this.fit(false);
    this.ro = new ResizeObserver(() => { if (!this.touched) this.fit(false); });
    this.ro.observe(this.vp);
    this.addEventListener('click', (e) => { const b = e.target.closest('[data-act]'); if (b) this.act(b.dataset.act); });
    this.vp.addEventListener('wheel', (e) => this.wheel(e), { passive: false });
    this.vp.addEventListener('pointerdown', (e) => this.down(e));
    this.vp.addEventListener('pointermove', (e) => this.move(e));
    for (const t of ['pointerup', 'pointercancel']) this.vp.addEventListener(t, (e) => this.up(e));
    this.vp.addEventListener('keydown', (e) => { const t = e.target.closest?.('.mv-t'); if (t && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); this.toggle(+t.dataset.tog); return; } const g = e.target.closest?.('.mv-n'); if (g && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); this.open(g); } });
    this.addEventListener('keydown', (e) => { if (e.key === 'Escape') this.closeCard(); });
  }
  size() { return [this.vp.clientWidth || 800, this.vp.clientHeight || 500]; }
  apply(smooth) {
    this.world.classList.toggle('smooth', !!smooth);
    this.world.style.transform = `translate(${this.x.toFixed(2)}px,${this.y.toFixed(2)}px) scale(${this.k.toFixed(4)})`;
    this.querySelector('[data-act=in]').disabled = this.k >= 4; this.querySelector('[data-act=out]').disabled = this.k <= 0.15;
    keep = { topic: this.topic, touched: this.touched, k: this.k, x: this.x, y: this.y, t: performance.now() };
  }
  fit(smooth = true) {
    const [vw, vh] = this.size(), m = 24;
    this.k = Math.max(0.15, Math.min((vw - m * 2) / this.W, (vh - m * 2) / this.H, 1.5));
    this.x = (vw - this.W * this.k) / 2; this.y = (vh - this.H * this.k) / 2; this.touched = false; this.apply(smooth); if (!smooth && keep) keep.touched = false;
  }
  zoomAt(factor, px, py, smooth) {
    const k2 = Math.max(0.15, Math.min(4, this.k * factor)), r = k2 / this.k;
    this.x = px - (px - this.x) * r; this.y = py - (py - this.y) * r; this.k = k2; this.touched = true; this.apply(smooth);
  }
  redraw() {
    const r = REG.get(+this.el.dataset.mv); if (!r) return;
    const svg = r.type === 'mind' ? mind(r.p, r.topic, Infinity, r.fold) : flow(r.p, r.topic, Infinity, r.fold);
    this.world.innerHTML = svg; const s = this.world.firstElementChild; this.W = +s.getAttribute('width'); this.H = +s.getAttribute('height');
    if (!this.touched) this.fit(true); else this.apply(true);
  }
  toggle(i) {
    const r = REG.get(+this.el.dataset.mv); if (!r) return; this.closeCard();
    if (r.fold.has(i)) r.fold.delete(i); else r.fold.add(i);
    this.redraw();
  }
  act(a) {
    this.closeCard();
    if (a === 'expand' || a === 'collapse') {
      const r = REG.get(+this.el.dataset.mv); if (!r) return; r.fold.clear();
      if (a === 'collapse') for (const n of allNodes(r.p)) if (n.children.length && n.depth >= 1) r.fold.add(n.i);
      this.touched = false; this.redraw(); return;
    } const [vw, vh] = this.size();
    if (a === 'in') this.zoomAt(1.3, vw / 2, vh / 2, true);
    else if (a === 'out') this.zoomAt(1 / 1.3, vw / 2, vh / 2, true);
    else if (a === 'fit') this.fit(true);
    else if (a === 'reset') { this.k = 1; this.x = (vw - this.W) / 2; this.y = (vh - this.H) / 2; this.touched = true; this.apply(true); }
  }
  local(e) { const r = this.vp.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; }
  wheel(e) {
    e.preventDefault(); this.closeCard();
    const mouse = Math.abs(e.deltaY) >= 40 && e.deltaX === 0 && Number.isInteger(e.deltaY);
    if (e.ctrlKey || mouse || e.deltaMode === 1) { const [px, py] = this.local(e); this.zoomAt(Math.exp(-e.deltaY * (e.ctrlKey ? 0.01 : 0.0016)), px, py, false); }
    else { this.x -= e.deltaX; this.y -= e.deltaY; this.touched = true; this.apply(false); }
  }
  down(e) {
    if (e.pointerType === 'mouse' && e.button !== 0) return;
    this.ptrs.set(e.pointerId, { x: e.clientX, y: e.clientY, sx: e.clientX, sy: e.clientY, node: e.target.closest?.('.mv-n') });
    if (!e.target.closest?.('.mv-n')) this.closeCard();
    if (this.ptrs.size === 2) { this.closeCard(); const [a, b] = [...this.ptrs.values()]; this.pinch = { d: Math.hypot(a.x - b.x, a.y - b.y) || 1 }; }
    this.moved = false;
  }
  move(e) {
    const p = this.ptrs.get(e.pointerId); if (!p) return;
    const dx = e.clientX - p.x, dy = e.clientY - p.y;
    if (this.ptrs.size >= 2) {
      const old = [...this.ptrs.values()], oc = [(old[0].x + old[1].x) / 2, (old[0].y + old[1].y) / 2], od = Math.hypot(old[0].x - old[1].x, old[0].y - old[1].y) || 1;
      p.x = e.clientX; p.y = e.clientY;
      const [a, b] = [...this.ptrs.values()], nc = [(a.x + b.x) / 2, (a.y + b.y) / 2], nd = Math.hypot(a.x - b.x, a.y - b.y) || 1;
      const r = this.vp.getBoundingClientRect();
      this.x += nc[0] - oc[0]; this.y += nc[1] - oc[1];
      this.zoomAt(nd / od, nc[0] - r.left, nc[1] - r.top, false); this.moved = true; return;
    }
    if (!this.moved && Math.hypot(e.clientX - p.sx, e.clientY - p.sy) < 5) return;
    if (!this.moved) { this.moved = true; this.closeCard(); try { this.vp.setPointerCapture(e.pointerId); } catch {} this.vp.classList.add('grab'); }
    p.x = e.clientX; p.y = e.clientY; this.x += dx; this.y += dy; this.touched = true; this.apply(false);
  }
  up(e) {
    const p = this.ptrs.get(e.pointerId); this.ptrs.delete(e.pointerId);
    if (!this.ptrs.size) this.vp.classList.remove('grab');
    const tg = e.target.closest?.('.mv-t');
    if (p && !this.moved && tg && e.type === 'pointerup') this.toggle(+tg.dataset.tog);
    else if (p && !this.moved && p.node && e.type === 'pointerup') this.open(p.node);
    if (!this.ptrs.size) this.moved = false;
  }
  closeCard() { this.cardEl?.remove(); this.cardEl = null; this.querySelector('.mv-n.sel')?.classList.remove('sel'); }
  async open(g) {
    this.closeCard(); g.classList.add('sel');
    const node = g.dataset.node; let path = []; try { path = JSON.parse(g.dataset.path || '[]'); } catch {}
    const c = this.cardEl = document.createElement('div'); c.className = 'mv-card'; c.setAttribute('role', 'dialog');
    c.innerHTML = `<div class="mv-ct"><b>${esc(node)}</b></div><div class="mv-cb"><span class="mv-dots"><i></i><i></i><i></i></span></div><button type="button" class="mv-x">Close</button>`;
    c.addEventListener('pointerdown', (e) => e.stopPropagation()); c.addEventListener('wheel', (e) => e.stopPropagation());
    c.querySelector('.mv-x').addEventListener('click', () => this.closeCard());
    this.appendChild(c); this.place(c, g);
    const key = [this.topic, node, exam()].join('|'); let text = memo.get(key);
    if (!text) {
      try {
        const r = await fetch('/api/node/explain', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ topic: this.topic, node, path, exam: exam() }) });
        const j = await r.json().catch(() => ({})); if (!r.ok) throw new Error(j.detail || 'Could not load this explanation.');
        text = j.text; memo.set(key, text);
      } catch (e) { if (this.cardEl === c) { c.querySelector('.mv-cb').innerHTML = `<p class="mv-err">${esc(e.message || 'Could not load this explanation.')}</p>`; this.place(c, g); } return; }
    }
    if (this.cardEl !== c) return;
    c.querySelector('.mv-cb').innerHTML = String(text).split('\n').filter(Boolean).map((l) => `<p>${esc(l)}</p>`).join('');
    this.place(c, g);
  }
  place(c, g) {
    const R = this.getBoundingClientRect(), r = g.getBoundingClientRect(), cw = c.offsetWidth, ch = c.offsetHeight, gap = 12;
    let x = r.right - R.left + gap; if (x + cw > R.width - 8) x = r.left - R.left - cw - gap; if (x < 8) x = Math.max(8, Math.min(R.width - cw - 8, r.left - R.left));
    let y = r.top - R.top + r.height / 2 - ch / 2; y = Math.max(8, Math.min(R.height - ch - 8, y));
    if (x + cw > R.width - 8 || (r.left - R.left < x + cw && r.right - R.left > x)) y = Math.min(R.height - ch - 8, r.bottom - R.top + gap);   // no side room: put it under the node
    c.style.left = x + 'px'; c.style.top = y + 'px';
  }
}
const boot = (root) => { for (const el of (root.matches?.('.mv') ? [root] : []).concat([...(root.querySelectorAll?.('.mv') || [])])) if (!el._mv) el._mv = new MapView(el); };
try { new MutationObserver((ms) => { for (const m of ms) m.addedNodes.forEach((n) => n.nodeType === 1 && boot(n)); }).observe(document.documentElement, { childList: true, subtree: true }); boot(document); } catch {}
