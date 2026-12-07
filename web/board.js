// The whiteboard: the avatar draws here, step by step, while it explains.
// A lesson is a diagram type plus a list of steps. Layout is computed here (the
// language model never chooses coordinates), strokes are drawn progressively with a
// slight hand wobble, and the pen position is reported so the avatar can watch it.

const W = 1000, H = 600;
const INK = '#1c2b4a', SOFT = '#5b6880', PAPER = '#ffffff';
const MARK = ['#0d9488', '#2563eb', '#d97706', '#7c3aed', '#db2777', '#0891b2', '#65a30d', '#dc2626'];
const HAND = '"Edu SA Hand", "Handlee", "Shadows Into Light Two", "Patrick Hand", "Chalkboard SE", "Bradley Hand", "Segoe Print", "Comic Sans MS", "Kohinoor Devanagari", "Noto Sans Devanagari", cursive';
const BLUE = '#2563eb', RED = '#dc2626', AMBER = '#d97706', GREY = '#64748b';

const rnd = (seed) => () => { seed = (seed + 0x6d2b79f5) | 0; let t = Math.imul(seed ^ (seed >>> 15), 1 | seed); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
const clamp = (v, a = 0, b = 1) => Math.max(a, Math.min(b, v));
const win = (p, a, b) => clamp((p - a) / (b - a));

// ---- geometry helpers: everything becomes a polyline so it can be drawn progressively
function wobble(pts, seed, amp = 1.6) {
  const r = rnd(seed), out = [];
  for (let i = 0; i < pts.length - 1; i++) {
    const [x1, y1] = pts[i], [x2, y2] = pts[i + 1];
    const n = Math.max(1, Math.round(Math.hypot(x2 - x1, y2 - y1) / 26));
    for (let k = 0; k < n; k++) {
      const t = k / n, edge = i === 0 && k === 0;
      out.push([x1 + (x2 - x1) * t + (edge ? 0 : (r() - 0.5) * amp * 2), y1 + (y2 - y1) * t + (edge ? 0 : (r() - 0.5) * amp * 2)]);
    }
  }
  out.push(pts[pts.length - 1]);
  return out;
}
const line = (x1, y1, x2, y2) => [[x1, y1], [x2, y2]];
function rect(x, y, w, h, r = 10) {
  const p = [], arc = (cx, cy, a0) => { for (let i = 0; i <= 4; i++) { const a = a0 + (i / 4) * Math.PI / 2; p.push([cx + r * Math.cos(a), cy + r * Math.sin(a)]); } };
  p.push([x + r, y]); p.push([x + w - r, y]); arc(x + w - r, y + r, -Math.PI / 2);
  p.push([x + w, y + h - r]); arc(x + w - r, y + h - r, 0);
  p.push([x + r, y + h]); arc(x + r, y + h - r, Math.PI / 2);
  p.push([x, y + r]); arc(x + r, y + r, Math.PI); p.push([x + r + 2, y]);
  return p;
}
function ellipse(cx, cy, rx, ry, a0 = 0, a1 = Math.PI * 2, n = 40) {
  const p = [];
  for (let i = 0; i <= n; i++) { const a = a0 + (a1 - a0) * (i / n); p.push([cx + rx * Math.cos(a), cy + ry * Math.sin(a)]); }
  return p;
}
function bez(p0, p1, p2, p3, n = 20) {
  const p = [];
  for (let i = 0; i <= n; i++) {
    const t = i / n, u = 1 - t;
    p.push([u * u * u * p0[0] + 3 * u * u * t * p1[0] + 3 * u * t * t * p2[0] + t * t * t * p3[0], u * u * u * p0[1] + 3 * u * u * t * p1[1] + 3 * u * t * t * p2[1] + t * t * t * p3[1]]);
  }
  return p;
}
function wavy(x1, y1, x2, y2, amp, loops) {
  const p = [], n = loops * 12, dx = x2 - x1, dy = y2 - y1, len = Math.hypot(dx, dy), nx = -dy / len, ny = dx / len;
  for (let i = 0; i <= n; i++) { const t = i / n, s = Math.sin(t * loops * Math.PI * 2) * amp * Math.sin(Math.PI * Math.min(1, t * 6, (1 - t) * 6) / 2); p.push([x1 + dx * t + nx * s, y1 + dy * t + ny * s]); }
  return p;
}
const route = (...pts) => pts;   // right-angled vessel routes

// ---- anatomy schematics. parts: where to point (at) and where the label goes.
const L = (x, y) => ({ label: [x, y], align: 'right' }), Rr = (x, y) => ({ label: [x, y], align: 'left' }), C = (x, y) => ({ label: [x, y], align: 'center' });
export const FIGURES = {
  lungs: {
    title: 'schematic of the lungs and airways',
    strokes: [
      { pts: line(484, 58, 484, 196), color: INK, width: 3 }, { pts: line(516, 58, 516, 196), color: INK, width: 3 },
      ...[80, 104, 128, 152, 176].map((y) => ({ pts: line(486, y, 514, y), color: '#0891b2', width: 2 })),
      { pts: bez([455, 150], [380, 108], [290, 200], [265, 330], 22).concat(bez([265, 330], [248, 430], [255, 500], [300, 505], 14), bez([300, 505], [360, 512], [430, 500], [455, 470], 12), bez([455, 470], [463, 380], [463, 250], [455, 150], 16)), color: '#db2777', width: 3.5, fill: 'rgba(219,39,119,.05)' },
      { pts: bez([545, 150], [620, 108], [710, 200], [735, 330], 22).concat(bez([735, 330], [752, 430], [745, 500], [700, 505], 14), bez([700, 505], [640, 512], [600, 505], [575, 480], 10), bez([575, 480], [612, 430], [610, 372], [560, 340], 12), bez([560, 340], [547, 280], [547, 200], [545, 150], 12)), color: '#db2777', width: 3.5, fill: 'rgba(219,39,119,.05)' },
      { pts: line(455, 292, 312, 300), color: '#f472b6', width: 2 }, { pts: line(290, 240, 432, 494), color: '#f472b6', width: 2 }, { pts: line(712, 240, 592, 492), color: '#f472b6', width: 2 },
      { pts: line(498, 196, 402, 268), color: INK, width: 5 }, { pts: line(502, 196, 612, 286), color: INK, width: 5 },
      ...[[402, 268, 346, 226], [402, 268, 336, 330], [402, 268, 372, 404], [612, 286, 668, 236], [612, 286, 678, 360], [612, 286, 640, 424]].map(([a, b, c, d]) => ({ pts: line(a, b, c, d), color: INK, width: 2.6 })),
      ...[[336, 330], [678, 360]].flatMap(([x, y]) => [[-9, 9], [7, 12], [-2, -8 + 24]].map(([dx, dy]) => ({ pts: ellipse(x + dx, y + dy, 9, 9, 0, 7, 12), color: '#0d9488', fill: 'rgba(13,148,136,.22)', width: 2 }))),
      { pts: bez([215, 548], [360, 500], [640, 500], [785, 548], 26), color: AMBER, width: 4.5 },
    ],
    texts: [],
    parts: {
      'trachea': { at: [500, 110], ...Rr(800, 74), also: ['windpipe'] }, 'carina': { at: [500, 198], ...Rr(800, 122), also: ['bifurcation'] },
      'right main bronchus': { at: [450, 232], ...L(205, 150), also: ['right bronchus', 'right primary bronchus'] }, 'left main bronchus': { at: [558, 242], ...Rr(800, 180), also: ['left bronchus', 'left primary bronchus', 'main bronchi', 'bronchi', 'bronchus'] },
      'right upper lobe': { at: [360, 190], ...L(205, 205), also: ['right superior lobe', 'upper lobe', 'right lung'] }, 'right middle lobe': { at: [424, 352], ...L(205, 262), also: ['middle lobe'] },
      'bronchioles': { at: [372, 404], ...L(205, 324), also: ['bronchiole', 'terminal bronchioles', 'small airways'] }, 'right lower lobe': { at: [318, 446], ...L(205, 420), also: ['right inferior lobe', 'lower lobe'] },
      'pleura': { at: [262, 370], ...L(205, 476), also: ['pleural', 'pleural cavity', 'visceral pleura', 'parietal pleura'] },
      'left upper lobe': { at: [652, 196], ...Rr(800, 240), also: ['left superior lobe', 'lingula', 'left lung'] }, 'alveoli': { at: [680, 372], ...Rr(800, 372), also: ['alveolus', 'air sacs', 'gas exchange'] },
      'left lower lobe': { at: [686, 452], ...Rr(800, 440), also: ['left inferior lobe'] }, 'cardiac notch': { at: [600, 420], ...Rr(800, 500), also: ['notch', 'cardiac impression'] },
      'diaphragm': { at: [500, 512], ...C(500, 572), also: [] },
    },
  },
  heart: {
    title: 'schematic of the heart and circulation',
    strokes: [
      { pts: rect(430, 62, 140, 58), color: GREY }, { pts: rect(430, 508, 140, 56), color: GREY },
      { pts: rect(340, 190, 140, 110), color: BLUE, fill: 'rgba(37,99,235,.07)' }, { pts: rect(520, 190, 140, 110), color: RED, fill: 'rgba(220,38,38,.07)' },
      { pts: rect(340, 320, 140, 150), color: BLUE, fill: 'rgba(37,99,235,.07)' }, { pts: rect(520, 320, 140, 150), color: RED, width: 5.5, fill: 'rgba(220,38,38,.07)' },
      { pts: [[396, 303], [424, 317], [424, 303], [396, 317], [396, 303]], color: INK }, { pts: [[576, 303], [604, 317], [604, 303], [576, 317], [576, 303]], color: INK },
      { pts: route([340, 360], [282, 360], [282, 91], [430, 91]), color: BLUE, arrow: true, width: 3.5 },
      { pts: route([570, 91], [722, 91], [722, 232], [660, 232]), color: RED, arrow: true, width: 3.5 },
      { pts: route([660, 400], [762, 400], [762, 536], [570, 536]), color: RED, arrow: true, width: 3.5 },
      { pts: route([430, 536], [240, 536], [240, 246], [340, 246]), color: BLUE, arrow: true, width: 3.5 },
      { pts: ellipse(362, 208, 7, 7), color: AMBER, fill: AMBER }, { pts: ellipse(472, 296, 7, 7), color: AMBER, fill: AMBER },
    ],
    texts: [['Lungs', 500, 98, 20], ['Body', 500, 543, 20], ['RA', 410, 252, 24], ['LA', 590, 252, 24], ['RV', 410, 404, 24], ['LV', 590, 404, 24]],
    parts: {
      'right atrium': { at: [452, 216], ...L(205, 228), also: ['ra'] }, 'sa node': { at: [362, 208], ...L(205, 186), also: ['sinoatrial', 'sinus node', 'pacemaker'] },
      'av node': { at: [472, 296], ...L(205, 268), also: ['atrioventricular node'] }, 'tricuspid valve': { at: [410, 310], ...L(205, 308), also: ['tricuspid'] },
      'pulmonary valve': { at: [338, 360], ...L(205, 346), also: ['pulmonic'] }, 'right ventricle': { at: [372, 442], ...L(205, 408), also: ['rv'] },
      'pulmonary artery': { at: [282, 170], ...L(205, 132), also: ['pulmonary trunk'] }, 'vena cava': { at: [240, 450], ...L(205, 478), also: ['venae cavae', 'svc', 'ivc', 'systemic veins'] },
      'lungs': { at: [500, 90], ...C(500, 36), also: ['lung', 'pulmonary circulation'] }, 'body': { at: [500, 538], ...C(500, 590), also: ['systemic circulation', 'tissues'] },
      'left atrium': { at: [632, 272], ...Rr(800, 214), also: ['la'] }, 'pulmonary veins': { at: [722, 160], ...Rr(800, 150), also: ['pulmonary vein'] },
      'mitral valve': { at: [590, 310], ...Rr(800, 282), also: ['mitral', 'bicuspid'] }, 'left ventricle': { at: [628, 346], ...Rr(800, 340), also: ['lv'] },
      'aortic valve': { at: [662, 400], ...Rr(800, 400), also: [] }, 'aorta': { at: [762, 470], ...Rr(800, 470), also: ['systemic arteries'] },
      'septum': { at: [500, 395], ...Rr(800, 520), also: ['interventricular septum'] },
    },
  },
  neuron: {
    title: 'schematic of a neuron',
    strokes: [
      ...[[150, 92, 0.5], [190, 100, -0.4], [228, 88, 0.45], [112, 86, -0.5], [262, 84, 0.4]].flatMap(([deg, len, k]) => {
        const a = deg * Math.PI / 180, x0 = 230 + 56 * Math.cos(a), y0 = 300 - 56 * Math.sin(a), x1 = x0 + len * Math.cos(a), y1 = y0 - len * Math.sin(a);
        return [{ pts: line(x0, y0, x1, y1), color: INK, width: 3 }, { pts: line(x1, y1, x1 + 38 * Math.cos(a + k), y1 - 38 * Math.sin(a + k)), color: INK }, { pts: line(x1, y1, x1 + 34 * Math.cos(a - k), y1 - 34 * Math.sin(a - k)), color: INK }];
      }),
      { pts: ellipse(230, 300, 58, 58), color: INK, width: 3.5, fill: 'rgba(13,148,136,.08)' }, { pts: ellipse(230, 300, 19, 19), color: '#7c3aed', fill: 'rgba(124,58,237,.18)' },
      { pts: [[284, 282], [330, 296], [330, 304], [284, 318]], color: INK }, { pts: line(330, 300, 792, 300), color: INK, width: 3 },
      ...[350, 462, 574, 686].map((x) => ({ pts: rect(x, 283, 94, 34, 15), color: AMBER, fill: 'rgba(217,119,6,.14)', width: 3 })),
      ...[[884, 226], [896, 300], [884, 374]].flatMap(([x, y]) => [{ pts: bez([792, 300], [830, 300], [840, y], [x - 12, y], 12), color: INK }, { pts: ellipse(x, y, 11, 11), color: '#0d9488', fill: 'rgba(13,148,136,.25)' }]),
    ],
    texts: [],
    parts: {
      'dendrites': { at: [150, 232], ...C(130, 118), also: ['dendrite'] }, 'cell body': { at: [230, 345], ...C(230, 446), also: ['soma', 'perikaryon'] },
      'nucleus': { at: [230, 300], ...C(110, 500), also: [] }, 'axon hillock': { at: [306, 300], ...C(330, 196), also: ['hillock', 'trigger zone', 'initial segment'] },
      'axon': { at: [452, 300], ...C(440, 424), also: [] }, 'myelin sheath': { at: [620, 284], ...C(600, 196), also: ['myelin', 'schwann cell', 'oligodendrocyte'] },
      'node of ranvier': { at: [675, 300], ...C(690, 424), also: ['nodes of ranvier', 'ranvier', 'saltatory'] }, 'axon terminal': { at: [884, 226], ...C(850, 140), also: ['terminal', 'bouton', 'synaptic knob'] },
      'synapse': { at: [900, 374], ...C(860, 470), also: ['synaptic cleft', 'neurotransmitter'] },
    },
  },
  nephron: {
    title: 'schematic of a nephron',
    strokes: [
      { pts: line(118, 138, 206, 158), color: RED, width: 3.5, arrow: true }, { pts: line(206, 186, 118, 208), color: RED, width: 2.5, arrow: true },
      { pts: wavy(212, 150, 268, 192, 14, 3).concat(wavy(268, 150, 212, 192, 14, 3)), color: RED }, { pts: ellipse(240, 170, 56, 56, Math.PI * 0.82, Math.PI * 3.18), color: INK, width: 3.5 },
      { pts: wavy(296, 170, 432, 170, 22, 3), color: '#0d9488', width: 4.5 }, { pts: line(432, 170, 432, 470), color: '#0891b2', width: 2.5 },
      { pts: ellipse(467, 470, 35, 40, Math.PI, 0, 16), color: '#0891b2', width: 2.5 }, { pts: line(502, 470, 502, 204), color: '#7c3aed', width: 6 },
      { pts: wavy(502, 204, 640, 176, 18, 3), color: AMBER, width: 4.5 }, { pts: line(640, 176, 682, 196), color: AMBER, width: 4.5 },
      { pts: line(682, 110, 682, 548), color: INK, width: 5.5, arrow: true },
    ],
    texts: [],
    parts: {
      'glomerulus': { at: [240, 170], ...C(205, 56), also: ['glomerular', 'filtration'] }, "bowman's capsule": { at: [286, 206], ...C(215, 292), also: ['bowman', 'capsule'] },
      'afferent arteriole': { at: [158, 147], ...C(96, 96), also: ['afferent'] }, 'efferent arteriole': { at: [158, 198], ...C(92, 252), also: ['efferent'] },
      'proximal convoluted tubule': { at: [364, 170], ...C(400, 84), also: ['pct', 'proximal tubule'] }, 'descending limb': { at: [432, 320], ...C(318, 372), also: ['thin descending'] },
      'loop of henle': { at: [467, 508], ...C(467, 566), also: ['henle'] }, 'ascending limb': { at: [502, 330], ...C(594, 372), also: ['thick ascending', 'tal'] },
      'distal convoluted tubule': { at: [572, 188], ...C(600, 84), also: ['dct', 'distal tubule', 'macula densa'] }, 'collecting duct': { at: [682, 400], ...Rr(720, 400), also: ['collecting', 'adh', 'aldosterone'] },
    },
  },
};

for (const fig of Object.values(FIGURES)) for (const [key, part] of Object.entries(fig.parts)) part.key = key;

function findPart(fig, name) {
  const n = String(name).toLowerCase().replace(/[^a-z' ]/g, ' ').replace(/\s+/g, ' ').trim();
  let best = null, score = 0;
  for (const [key, part] of Object.entries(fig.parts)) {
    for (const k of [key, ...(part.also || [])]) {
      if (!k) continue;
      const s = n === k ? 100 + k.length : (n.includes(k) || (k.includes(n) && n.length > 3)) ? k.length : 0;
      if (s > score) { score = s; best = part; }
    }
  }
  return best;
}

// ---- layout: turn a lesson into drawing operations per step
// op kinds: poly {pts,color,width,fill,arrow,a,b}  text {str,x,y,size,color,align,maxw,bold,a,b}  list {items,x,y,size,maxw,a,b}
function layout(lesson) {
  const items = lesson.items, n = Math.max(items.length, lesson.count || 0);
  const head = [], steps = items.map(() => []), tail = [];
  const T = (str, x, y, size, o = {}) => ({ kind: 'text', str, x, y, size, color: INK, align: 'center', ...o });
  const P = (pts, seed, o = {}) => ({ kind: 'poly', pts: o.raw ? pts : wobble(pts, seed), color: INK, width: 2.6, ...o });

  if (lesson.type === 'figure') {
    head.push(T(lesson.title, 24, 34, 24, { bold: true, align: 'left', a: 0, b: 0.3, maxw: 380 }));
  } else if (lesson.type !== 'tree') {
    head.push(T(lesson.title, W / 2, 46, 32, { bold: true, a: 0, b: 0.7, maxw: 900 }));
    head.push(P(line(W / 2 - 170, 66, W / 2 + 170, 68), 3, { color: MARK[0], width: 3.5, a: 0.6, b: 1 }));
  }

  if (lesson.type === 'mindmap') {
    // A radial mind map: the topic in the centre, branches around it, their points beside each branch.
    const m = Math.max(n, 3), cx = 500, cy = m >= 6 ? 292 : 300, bw = 196, bh = 46, ry = m >= 6 ? 182 : 196;
    head.length = 0;
    head.push(P(ellipse(cx, cy, 128, 50, 0, 7, 40), 5, { color: MARK[0], width: 4, fill: MARK[0] + '1c', a: 0, b: 0.6 }));
    head.push(T(lesson.title, cx, cy, 22, { bold: true, maxw: 220, maxLines: 2, a: 0.4, b: 1 }));
    items.forEach((it, i) => {
      const a = -Math.PI / 2 + (i / m) * Math.PI * 2, x = cx + 322 * Math.cos(a), y = cy + ry * Math.sin(a);
      const col = MARK[(i + 1) % MARK.length], ops = steps[i];
      const kids = String(it.f[1] || '').split(/\s*[;•]\s*|\s*,\s+(?=[A-Z])/).map((s) => s.trim()).filter(Boolean).slice(0, 4);
      const vertical = Math.abs(Math.cos(a)) < 0.35;      // branch straight above or below the centre
      const sx = cx + 128 * Math.cos(a), sy = cy + 50 * Math.sin(a);
      const ex = vertical ? x : x - Math.sign(Math.cos(a)) * bw / 2, ey = vertical ? y - Math.sign(Math.sin(a)) * bh / 2 : y;
      ops.push(P(bez([sx, sy], [sx + 60 * Math.cos(a), sy + 60 * Math.sin(a)], [ex - 50 * Math.cos(a), ey - 50 * Math.sin(a)], [ex, ey], 16), i * 9 + 1, { color: col, width: 3.4, a: 0, b: 0.28 }));
      ops.push(P(rect(x - bw / 2, y - bh / 2, bw, bh, 20), i * 9 + 2, { color: col, width: 3, fill: col + '18', a: 0.2, b: 0.5 }));
      ops.push(T(it.f[0], x, y, 18, { bold: true, maxw: bw - 20, maxLines: 2, a: 0.4, b: 0.65 }));
      // Points go under the branch, except for a branch directly above the centre, where the connector runs: there they sit beside it.
      const beside = vertical && Math.sin(a) < 0;
      const lx = beside ? x + bw / 2 + 12 : x - bw / 2 + 8, ly = beside ? y - 12 : y + bh / 2 + 16;
      ops.push({ kind: 'list', items: kids, x: lx, y: ly, size: 14, maxw: bw - 6, color: INK, bullet: col, a: 0.6, b: 1 });
      it.box = beside ? [x - bw / 2 - 4, y - bh / 2 - 6, bw * 2 + 20, Math.max(bh, kids.length * 20) + 14] : [x - bw / 2 - 4, y - bh / 2 - 4, bw + 8, bh + kids.length * 20 + 24];
    });
    return { head, steps, tail };
  }
  if (lesson.type === 'formula') {
    const F = lesson.formula, lines = String(F.formula).split('\n');
    head.length = 0;
    head.push(T(F.subject, 40, 30, 15, { align: 'left', color: SOFT, bold: true, a: 0, b: 0.1 }));
    head.push(T(F.name, 40, 62, 30, { align: 'left', bold: true, maxw: 920, maxLines: 1, a: 0, b: 0.3 }));
    const fh = lines.length > 1 ? 150 : 110, fy = 96;
    head.push(P(rect(40, fy, 920, fh, 16), 601, { color: MARK[1], width: 3.2, fill: 'rgba(37,99,235,.06)', a: 0.25, b: 0.5 }));
    const size = lines.length > 1 ? 21 : Math.max(22, Math.min(36, 1500 / Math.max(F.formula.length, 30)));
    lines.forEach((ln, i) => head.push(T(ln, 500, fy + fh / 2 + (i - (lines.length - 1) / 2) * 40, size, { bold: true, color: '#1d4ed8', maxw: 880, maxLines: 2, a: 0.4 + 0.1 * i, b: 0.9 })));
    const y0 = fy + fh + 34;
    items.forEach((it, i) => {
      const [what, a] = it.f, ops = steps[i];
      it.box = null;
      if (what === 'where') {
        ops.push(T('Where', 40, y0, 15, { align: 'left', color: SOFT, bold: true, a: 0, b: 0.15 }));
        ops.push({ kind: 'list', items: F.where.slice(0, 6), x: 44, y: y0 + 30, size: 17, maxw: 430, color: INK, bullet: MARK[0], a: 0.1, b: 1 });
      } else if (what === 'example') {
        ops.push(P(rect(520, y0 - 14, 440, 118, 14), 620, { color: AMBER, width: 2.6, fill: 'rgba(217,119,6,.08)', a: 0, b: 0.3 }));
        ops.push(T('Worked example', 540, y0 + 8, 15, { align: 'left', color: '#92400e', bold: true, a: 0.2, b: 0.4 }));
        ops.push(T(F.example, 540, y0 + 58, 18, { align: 'left', maxw: 400, maxLines: 3, a: 0.35, b: 1 }));
        it.box = [520, y0 - 14, 440, 118];
      } else if (what === 'normal') {
        ops.push(T('Normal: ' + F.normal, 540, y0 + 136, 17, { align: 'left', bold: true, color: '#047857', maxw: 420, maxLines: 2, a: 0, b: 1 }));
      } else if (what === 'note') {
        ops.push(P(rect(40, 508, 920, 72, 12), 640, { color: MARK[0], width: 2.4, fill: 'rgba(13,148,136,.07)', a: 0, b: 0.3 }));
        ops.push(T(F.note, 58, 544, 16, { align: 'left', bold: true, color: '#0f766e', maxw: 884, maxLines: 2, a: 0.25, b: 1 }));
        it.box = [40, 508, 920, 72];
      }
    });
    return { head, steps, tail };
  }
  if (lesson.type === 'mcq') {
    const opts = lesson.options, k = opts.length, long = lesson.question.length > 240;
    head.length = 0;
    head.push(T(lesson.title, 30, 26, 16, { align: 'left', color: SOFT, bold: true, a: 0, b: 0.15 }));
    head.push(T(lesson.question, 30, 58, long ? 17 : 20, { align: 'left', top: true, maxw: 940, maxLines: 6, bold: true, a: 0, b: 0.6 }));
    const y0 = long ? 240 : 222, rh = Math.min(58, (520 - y0) / k);
    opts.forEach(([key, text], j) => {
      const y = y0 + j * rh;
      head.push(P(ellipse(52, y + rh / 2, 17, 17, 0, 7, 16), 300 + j, { color: INK, width: 2.4, a: 0.55 + 0.08 * j, b: 0.7 + 0.08 * j }));
      head.push(T(key, 52, y + rh / 2, 18, { bold: true, a: 0.6 + 0.08 * j, b: 0.72 + 0.08 * j }));
      head.push(T(text, 84, y + rh / 2, 18, { align: 'left', maxw: 500, maxLines: 2, a: 0.6 + 0.08 * j, b: 0.95 }));
    });
    const rowY = (letter) => { const j = opts.findIndex((o) => o[0] === letter); return j < 0 ? null : y0 + j * rh; };
    let clueN = 0;
    items.forEach((it, i) => {
      const [what, a, b, c] = it.f, ops = steps[i];
      it.box = null;
      if (what === 'clue') {
        const x = 30 + clueN * 318, y = y0 - 34; clueN++;
        ops.push(P(rect(x, y - 15, 300, 30, 12), i + 400, { color: AMBER, width: 2.2, fill: 'rgba(217,119,6,.10)', a: 0, b: 0.5 }));
        ops.push(T(a, x + 150, y, 15, { bold: true, color: '#92400e', maxw: 284, maxLines: 1, a: 0.35, b: 1 }));
        it.box = [x, y - 15, 300, 30];
      } else if (what === 'option') {
        const y = rowY(a); if (y == null) return;
        const cy = y + rh / 2, ok = b === 'RIGHT', col = ok ? '#059669' : RED;
        ops.push(P(ok ? [[40, cy], [49, cy + 10], [68, cy - 13]] : [[40, cy - 12], [64, cy + 12]], i + 420, { color: col, width: 4.5, a: 0, b: 0.3 }));
        if (!ok) ops.push(P([[64, cy - 12], [40, cy + 12]], i + 440, { color: col, width: 4.5, a: 0.25, b: 0.5 }));
        ops.push(T(c || '', 610, cy, 15, { align: 'left', color: col, bold: true, maxw: 360, maxLines: 2, a: 0.45, b: 1 }));
        it.box = [22, y + 3, 956, rh - 6];
      } else if (what === 'answer') {
        const y = rowY(a); if (y == null) return;
        ops.push(P(rect(22, y + 3, 574, rh - 6, 14), i + 460, { color: '#059669', width: 4, fill: 'rgba(5,150,105,.10)', a: 0, b: 0.7 }));
        it.box = [22, y + 3, 574, rh - 6];
      } else if (what === 'point') {
        ops.push(P(rect(22, 528, 956, 62, 12), i + 480, { color: MARK[1], width: 2.6, fill: 'rgba(37,99,235,.07)', a: 0, b: 0.4 }));
        ops.push(T('High-yield:  ' + a, 40, 559, 16, { align: 'left', bold: true, color: '#1d4ed8', maxw: 920, maxLines: 2, a: 0.3, b: 1 }));
        it.box = [22, 528, 956, 62];
      }
    });
    return { head, steps, tail };
  }
  if (lesson.type === 'image') {
    const solo = !items.length && !(lesson.count > 0);          // a library image shown by itself gets the whole board, above its caption
    const img = lesson.image, bx = 30, by = 84, bw = solo ? 940 : 590, bh = solo ? 410 : 490;
    const s = img && img.naturalWidth ? Math.min(bw / img.naturalWidth, bh / img.naturalHeight) : 1;
    const iw = img ? img.naturalWidth * s : bw, ih = img ? img.naturalHeight * s : bh, ix = bx + (bw - iw) / 2, iy = by + (bh - ih) / 2;
    head.push({ kind: 'image', img, x: ix, y: iy, w: iw, h: ih, a: 0.2, b: 1 });
    head.push(P(rect(ix - 3, iy - 3, iw + 6, ih + 6, 8), 500, { color: '#b9c4d6', width: 2, a: 0.6, b: 1 }));
    const GRID = { 'top-left': [0.2, 0.2], top: [0.5, 0.18], 'top-right': [0.8, 0.2], left: [0.18, 0.5], centre: [0.5, 0.5], center: [0.5, 0.5], right: [0.82, 0.5], 'bottom-left': [0.2, 0.8], bottom: [0.5, 0.82], 'bottom-right': [0.8, 0.8] };
    const rowH = Math.min(84, 470 / Math.max(items.length, 4));
    items.forEach((it, i) => {
      const col = MARK[i % MARK.length], ops = steps[i], y = 112 + i * rowH, g = GRID[it.f[1]];
      if (g) {
        const mx = ix + g[0] * iw, my = iy + g[1] * ih;
        ops.push(P(ellipse(mx, my, Math.min(iw, ih) * 0.16, Math.min(iw, ih) * 0.16, 0.3, 7, 26), i + 520, { color: col, width: 3.5, a: 0, b: 0.4 }));
        ops.push(P(ellipse(mx, my, 13, 13, 0, 7, 12), i + 540, { color: col, fill: col, raw: true, a: 0.3, b: 0.45 }));
        ops.push(T(String(i + 1), mx, my, 15, { bold: true, color: '#fff', a: 0.4, b: 0.5 }));
      } else ops.push(P(rect(ix - 8, iy - 8, iw + 16, ih + 16, 12), i + 560, { color: col, width: 3, a: 0, b: 0.4 }));
      ops.push(P(ellipse(660, y, 14, 14, 0, 7, 12), i + 580, { color: col, fill: col, raw: true, a: 0.35, b: 0.5 }));
      ops.push(T(String(i + 1), 660, y, 15, { bold: true, color: '#fff', a: 0.45, b: 0.55 }));
      ops.push(T(it.f[0], 686, y, 19, { align: 'left', bold: true, color: col, maxw: 290, maxLines: 2, a: 0.5, b: 1 }));
      it.box = [640, y - rowH / 2 + 4, 340, rowH - 8];
    });
    return { head, steps, tail };
  }

  if (lesson.type === 'flow' || lesson.type === 'cycle' && n > 8) {
    const cols = n <= 4 ? Math.max(n, 1) : n <= 9 ? 3 : 4, rows = Math.ceil(n / cols);
    const bw = Math.min(300, (W - 100 - (cols - 1) * 64) / cols), bh = Math.min(104, (H - 130 - (rows - 1) * 54) / rows);
    const gapx = cols > 1 ? (W - 100 - cols * bw) / (cols - 1) : 0, gapy = rows > 1 ? Math.min(70, (H - 130 - rows * bh) / (rows - 1)) : 0;
    const pos = (i) => { const r = Math.floor(i / cols), c = r % 2 ? cols - 1 - (i % cols) : i % cols; return [50 + c * (bw + gapx), 104 + r * (bh + gapy)]; };
    items.forEach((it, i) => {
      const [x, y] = pos(i), col = MARK[i % MARK.length], ops = steps[i];
      if (i > 0) {
        const [px, py] = pos(i - 1);
        const pts = py === y ? (px < x ? line(px + bw + 6, y + bh / 2, x - 8, y + bh / 2) : line(px - 6, y + bh / 2, x + bw + 8, y + bh / 2)) : line(px + bw / 2, py + bh + 6, x + bw / 2, y - 8);
        ops.push(P(pts, i * 7 + 1, { color: SOFT, arrow: true, a: 0, b: 0.25 }));
      }
      ops.push(P(rect(x, y, bw, bh), i * 7 + 2, { color: col, width: 3, fill: col + '14', a: 0.18, b: 0.6 }));
      ops.push(T(it.f[0], x + bw / 2, y + (it.f[1] ? bh * 0.36 : bh / 2), 22, { bold: true, maxw: bw - 18, a: 0.5, b: 0.82 }));
      if (it.f[1]) ops.push(T(it.f[1], x + bw / 2, y + bh * 0.72, 16, { color: SOFT, maxw: bw - 18, a: 0.7, b: 1 }));
      it.box = [x, y, bw, bh];
    });
  } else if (lesson.type === 'cycle') {
    const m = Math.max(n, 3), cx = 500, cy = 338, rx = 345, ry = 196, bw = 224, bh = 80;
    const ang = (i) => -Math.PI / 2 + (i / m) * Math.PI * 2, at = (a) => [cx + rx * Math.cos(a), cy + ry * Math.sin(a)];
    const arc = (i0, i1, seed, a, b) => { const a0 = ang(i0) + 0.36 * (Math.PI * 2 / m), a1 = ang(i1) - 0.36 * (Math.PI * 2 / m); return P(ellipse(cx, cy, rx * 0.86, ry * 0.8, a0, a1, 14), seed, { color: SOFT, arrow: true, a, b }); };
    items.forEach((it, i) => {
      const [x, y] = at(ang(i)), col = MARK[i % MARK.length], ops = steps[i];
      if (i > 0) ops.push(arc(i - 1, i, i * 5 + 1, 0, 0.25));
      ops.push(P(rect(x - bw / 2, y - bh / 2, bw, bh), i * 5 + 2, { color: col, width: 3, fill: PAPER, a: 0.18, b: 0.6 }));
      ops.push(T(it.f[0], x, y - (it.f[1] ? 13 : 0), 20, { bold: true, maxw: bw - 16, a: 0.5, b: 0.82 }));
      if (it.f[1]) ops.push(T(it.f[1], x, y + 18, 15, { color: SOFT, maxw: bw - 16, a: 0.7, b: 1 }));
      it.box = [x - bw / 2, y - bh / 2, bw, bh];
    });
    if (lesson.done && items.length >= 3 && items.length >= m) tail.push(arc(items.length - 1, items.length, 999, 0, 1));
  } else if (lesson.type === 'tree') {
    const m = Math.max(n, 1), cw = Math.min(300, 940 / m), x0 = (W - cw * m) / 2;
    head.push(P(rect(W / 2 - 230, 26, 460, 62, 16), 5, { color: MARK[0], width: 3.5, fill: MARK[0] + '14', a: 0, b: 0.6 }));
    head.push(T(lesson.title, W / 2, 57, 26, { bold: true, maxw: 440, a: 0.4, b: 1 }));
    items.forEach((it, i) => {
      const x = x0 + i * cw, col = MARK[(i + 1) % MARK.length], ops = steps[i];
      ops.push(P(bez([W / 2, 90], [W / 2, 130], [x + cw / 2, 110], [x + cw / 2, 150], 14), i * 9 + 1, { color: SOFT, a: 0, b: 0.25 }));
      ops.push(P(rect(x + 10, 152, cw - 20, 58), i * 9 + 2, { color: col, width: 3, fill: col + '14', a: 0.18, b: 0.5 }));
      ops.push(T(it.f[0], x + cw / 2, 181, m > 4 ? 17 : 20, { bold: true, maxw: cw - 30, a: 0.4, b: 0.65 }));
      const kids = String(it.f[1] || '').split(/\s*[;•]\s*|\s*,\s+(?=[A-Z])/).map((s) => s.trim()).filter(Boolean).slice(0, 7);
      ops.push({ kind: 'list', items: kids, x: x + 20, y: 244, size: m > 4 ? 15 : 17, maxw: cw - 34, color: INK, bullet: col, a: 0.6, b: 1 });
      it.box = [x + 6, 148, cw - 12, 420];
    });
  } else if (lesson.type === 'compare') {
    const cols = lesson.columns.length ? lesson.columns : ['A', 'B'], k = cols.length, x0 = 40, tw = 920, fw = 210, cw = (tw - fw) / k;
    const top = 92, hh = 54, rh = Math.min(92, (H - top - hh - 16) / Math.max(n, 4));
    head.push(P(rect(x0, top, tw, hh, 8), 11, { color: INK, width: 3, fill: '#eef4fb', a: 0.5, b: 0.8 }));
    cols.forEach((c, j) => {
      head.push(T(c, x0 + fw + cw * j + cw / 2, top + hh / 2, 22, { bold: true, color: MARK[(j + 1) % MARK.length], maxw: cw - 16, a: 0.7, b: 1 }));
      head.push(P(line(x0 + fw + cw * j, top, x0 + fw + cw * j, top + hh + rh * Math.max(items.length, 1)), 20 + j, { color: '#b9c4d6', width: 2, a: 0.8, b: 1 }));
    });
    items.forEach((it, i) => {
      const y = top + hh + i * rh, ops = steps[i];
      ops.push(P(line(x0, y + rh, x0 + tw, y + rh), i * 3 + 30, { color: '#b9c4d6', width: 2, a: 0, b: 0.25 }));
      ops.push(T(it.f[0], x0 + fw / 2, y + rh / 2, 18, { bold: true, maxw: fw - 16, a: 0.1, b: 0.45 }));
      for (let j = 0; j < k; j++) ops.push(T(it.f[1 + j] || '–', x0 + fw + cw * j + cw / 2, y + rh / 2, 17, { maxw: cw - 18, color: INK, a: 0.35 + 0.2 * j, b: Math.min(1, 0.75 + 0.2 * j) }));
      it.box = [x0, y, tw, rh];
    });
  } else if (lesson.type === 'graph') {
    const gx = 130, gy = 110, gw = 780, gh = 380;
    head.push(P(route([gx, gy - 8], [gx, gy + gh], [gx + gw + 10, gy + gh]), 41, { width: 3, a: 0.5, b: 0.9 }));
    head.push(T(lesson.axes[0] || '', gx + gw / 2, gy + gh + 44, 19, { color: SOFT, a: 0.8, b: 1 }));
    head.push(T(lesson.axes[1] || '', 56, gy + gh / 2, 19, { color: SOFT, a: 0.8, b: 1, rotate: -Math.PI / 2 }));
    const pt = (it) => { const m = String(it.f[0]).match(/(-?[\d.]+)\s*[, ]\s*(-?[\d.]+)/); return m ? [gx + clamp(+m[1] / 100) * gw, gy + gh - clamp(+m[2] / 100) * gh] : null; };
    let prev = null;
    items.forEach((it, i) => {
      const p = pt(it) || (prev ? [Math.min(gx + gw, prev[0] + 80), prev[1]] : [gx, gy + gh]), ops = steps[i], col = MARK[i % MARK.length];
      if (prev) { const mx = (prev[0] + p[0]) / 2; ops.push(P(bez(prev, [mx, prev[1]], [mx, p[1]], p, 18), i + 50, { color: INK, width: 3.6, raw: true, a: 0, b: 0.5 })); }
      ops.push(P(ellipse(p[0], p[1], 7, 7, 0, 7, 12), i + 70, { color: col, fill: col, raw: true, a: 0.42, b: 0.6 }));
      const up = p[1] < gy + 60 ? false : p[1] > gy + gh - 50 ? true : i % 2 === 0;
      ops.push(T(it.f[1] || '', clamp(p[0], gx + 70, gx + gw - 70), p[1] + (up ? -30 - (i % 4 === 2 ? 22 : 0) : 34), 17, { bold: true, color: col, maxw: 190, a: 0.55, b: 1 }));
      it.box = [p[0] - 100, p[1] - 56, 200, 112]; prev = p;
    });
  } else if (lesson.type === 'figure') {
    const fig = FIGURES[lesson.figure] || FIGURES.heart, k = fig.strokes.length;
    fig.strokes.forEach((s, j) => head.push(P(s.pts, 100 + j, { ...s, a: 0.3 + 0.6 * (j / k), b: 0.3 + 0.6 * ((j + 1) / k) + 0.08 })));
    fig.texts.forEach(([str, x, y, size]) => head.push(T(str, x, y, size, { bold: true, color: SOFT, a: 0.9, b: 1 })));
    const used = new Set();
    items.forEach((it, i) => {
      const part = findPart(fig, it.f[0]), col = MARK[i % MARK.length], ops = steps[i];
      let label = it.f[1] || it.f[0];
      if (part && /^[\x00-\x7F]*$/.test(label)) label = part.key.replace(/\b[a-z]/g, (c) => c.toUpperCase());   // English: always the proper anatomical name, not the model's nickname
      it.box = null;
      if (!part) return;                                   // not on this schematic: it is explained in speech only
      const [ax, ay] = part.at, [lx, ly] = part.label;
      ops.push(P(ellipse(ax, ay, 19, 19, 0.4, 7, 20), i + 200, { color: col, width: 3, a: 0, b: 0.35 }));
      it.box = [ax - 30, ay - 30, 60, 60];
      if (used.has(part)) return;                          // already labelled: point at it again, never stack a second label
      used.add(part);
      const ex = part.align === 'left' ? lx - 8 : part.align === 'right' ? lx + 8 : lx, ey = part.align === 'center' ? ly + (ly < ay ? 14 : -16) : ly;
      const d = Math.hypot(ex - ax, ey - ay) || 1;
      ops.push(P(line(ax + (ex - ax) / d * 20, ay + (ey - ay) / d * 20, ex, ey), i + 240, { color: col, width: 2, a: 0.3, b: 0.55 }));
      ops.push(T(label, lx, ly, 18, { bold: true, color: col, align: part.align, maxw: part.align === 'center' ? 176 : 190, a: 0.5, b: 1 }));
      it.box = [ax - 30, ay - 30, 60, 60];
    });
  }
  return { head, steps, tail };
}

export class Board {
  constructor(canvas, { onPen } = {}) {
    this.canvas = canvas; this.ctx = canvas.getContext('2d'); this.onPen = onPen || (() => {});
    this.lesson = null; this.cache = null; this.active = -1; this.wraps = new Map();
    new ResizeObserver(() => this._resize()).observe(canvas);
    this._resize();
    requestAnimationFrame((t) => this._frame(t));
  }

  get empty() { return !this.lesson; }

  start(header) {
    this.lesson = { formula: header.formula || null, question: header.question || '', options: header.options || [], image: header.image || null, title: header.title || 'Lesson', type: header.kind || 'flow', count: header.count || 0, columns: header.columns || [], axes: header.axes || [], figure: header.figure || '', items: [], done: false, t0: performance.now(), headDur: header.kind === 'figure' ? 2600 : header.kind === 'mcq' ? 1800 : 1100 };
    this.cache = null; this.active = -1; this.wraps.clear();
  }

  // Draw one step. Resolves when its strokes are finished.
  add(fields, duration = 1500) {
    const item = { f: fields, start: Math.max(performance.now(), this.lesson.t0 + this.lesson.headDur * 0.7), dur: duration };
    this.lesson.items.push(item); this.active = this.lesson.items.length - 1; this.cache = null;
    return new Promise((res) => setTimeout(res, item.start - performance.now() + duration));
  }

  // Show a finished page at once (used when flipping between the pages of a lesson).
  load(header, steps) {
    this.start(header);
    const past = performance.now() - 1e6;
    this.lesson.t0 = past;
    for (const f of steps) this.lesson.items.push({ f, start: past, dur: 1 });
    this.lesson.done = true; this.lesson.doneAt = past; this.active = -1; this.cache = null;
  }

  finish() { if (this.lesson) { this.lesson.done = true; this.lesson.doneAt = performance.now(); this.active = -1; this.cache = null; } }
  clear() { this.lesson = null; this.cache = null; }
  snapshot() { return this.lesson ? { header: { title: this.lesson.title, kind: this.lesson.type, count: this.lesson.count, columns: this.lesson.columns, axes: this.lesson.axes, figure: this.lesson.figure }, steps: this.lesson.items.map((i) => i.f) } : null; }
  toPNG() { return this.canvas.toDataURL('image/png'); }

  _resize() {
    const dpr = Math.min(window.devicePixelRatio || 1, 2), r = this.canvas.getBoundingClientRect();
    this.w = r.width; this.h = r.height;
    this.canvas.width = Math.max(1, Math.round(r.width * dpr)); this.canvas.height = Math.max(1, Math.round(r.height * dpr));
    this.scale = Math.min(this.w / W, this.h / H) || 1;
    this.ox = (this.w - W * this.scale) / 2; this.oy = (this.h - H * this.scale) / 2;
    this.dpr = dpr;
  }

  _wrap(ctx, op) {
    const key = op.str + '|' + op.size + '|' + op.maxw + '|' + (op.bold ? 1 : 0) + '|' + (op.maxLines || 3);
    let lines = this.wraps.get(key);
    if (lines) return lines;
    lines = [];
    let cur = '';
    for (const word of String(op.str).split(/\s+/)) {
      const next = cur ? cur + ' ' + word : word;
      if (op.maxw && cur && ctx.measureText(next).width > op.maxw) { lines.push(cur); cur = word; } else cur = next;
    }
    if (cur) lines.push(cur);
    lines = lines.slice(0, op.maxLines || 3);
    this.wraps.set(key, lines);
    return lines;
  }

  _poly(ctx, op, p) {
    if (p <= 0) return null;
    const pts = op.pts;
    let total = 0;
    const seg = [];
    for (let i = 1; i < pts.length; i++) { const d = Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]); seg.push(d); total += d; }
    let left = total * p, end = pts[0], dir = [1, 0];
    ctx.beginPath(); ctx.moveTo(pts[0][0], pts[0][1]);
    for (let i = 1; i < pts.length && left > 0; i++) {
      const d = seg[i - 1], t = d <= left ? 1 : left / d;
      end = [pts[i - 1][0] + (pts[i][0] - pts[i - 1][0]) * t, pts[i - 1][1] + (pts[i][1] - pts[i - 1][1]) * t];
      if (d > 0.01) dir = [(pts[i][0] - pts[i - 1][0]) / d, (pts[i][1] - pts[i - 1][1]) / d];
      ctx.lineTo(end[0], end[1]); left -= d;
    }
    if (op.fill && p >= 1) { ctx.fillStyle = op.fill; ctx.fill(); }
    ctx.strokeStyle = op.color; ctx.lineWidth = op.width || 2.6; ctx.lineCap = 'round'; ctx.lineJoin = 'round'; ctx.stroke();
    if (op.arrow && p >= 1) {
      const [x, y] = end, a = Math.atan2(dir[1], dir[0]);
      ctx.beginPath(); ctx.moveTo(x - 13 * Math.cos(a - 0.45), y - 13 * Math.sin(a - 0.45)); ctx.lineTo(x, y); ctx.lineTo(x - 13 * Math.cos(a + 0.45), y - 13 * Math.sin(a + 0.45)); ctx.stroke();
    }
    return p < 1 ? end : null;
  }

  _text(ctx, op, p) {
    if (p <= 0 || !op.str) return null;
    ctx.font = `${op.bold ? 700 : 500} ${op.size}px ${HAND}`;
    ctx.fillStyle = op.color; ctx.textAlign = op.align; ctx.textBaseline = 'middle';
    const lines = this._wrap(ctx, op), lh = op.size * 1.18, total = lines.join('').length;
    let shown = Math.ceil(total * p), pen = null;
    ctx.save(); ctx.translate(op.x, op.y); if (op.rotate) ctx.rotate(op.rotate);
    lines.forEach((ln, i) => {
      if (shown <= 0) return;
      const part = ln.slice(0, shown); shown -= ln.length;
      const y = op.top ? i * lh + lh / 2 : (i - (lines.length - 1) / 2) * lh;
      ctx.fillText(part, 0, y);
      if (p < 1 && shown <= 0) { const wd = ctx.measureText(part).width, full = ctx.measureText(ln).width; pen = [op.x + (op.align === 'center' ? -full / 2 + wd : op.align === 'right' ? -full + wd : wd), op.y + y]; }
    });
    ctx.restore();
    return op.rotate ? null : pen;
  }

  _list(ctx, op, p) {
    if (p <= 0) return null;
    ctx.font = `500 ${op.size}px ${HAND}`; ctx.textAlign = 'left'; ctx.textBaseline = 'middle';
    const total = op.items.join('').length || 1;
    let shown = Math.ceil(total * p), y = op.y, pen = null;
    for (const it of op.items) {
      if (shown <= 0) break;
      const lines = this._wrap(ctx, { str: it, size: op.size, maxw: op.maxw - 16 });
      ctx.fillStyle = op.bullet; ctx.beginPath(); ctx.arc(op.x + 4, y, 3.5, 0, 7); ctx.fill();
      ctx.fillStyle = op.color;
      for (const ln of lines) {
        if (shown <= 0) break;
        const part = ln.slice(0, shown); shown -= ln.length;
        ctx.fillText(part, op.x + 16, y);
        if (p < 1 && shown <= 0) pen = [op.x + 16 + ctx.measureText(part).width, y];
        y += op.size * 1.25;
      }
      y += op.size * 0.4;
    }
    return pen;
  }

  _ops(ctx, ops, p) {
    let pen = null;
    for (const op of ops) {
      const q = win(p, op.a ?? 0, op.b ?? 1);
      if (op.kind === 'image') { if (op.img && q > 0) { ctx.globalAlpha = q; ctx.drawImage(op.img, op.x, op.y, op.w, op.h); ctx.globalAlpha = 1; } continue; }
      const e = op.kind === 'poly' ? this._poly(ctx, op, q) : op.kind === 'list' ? this._list(ctx, op, q) : this._text(ctx, op, q);
      if (e) pen = e;
    }
    return pen;
  }

  _frame(t) {
    if (this.w > 2 && !document.hidden) this._draw(t);
    requestAnimationFrame((n) => this._frame(n));
  }

  _draw(t) {
    const ctx = this.ctx;
    ctx.setTransform(this.dpr, 0, 0, this.dpr, 0, 0);
    ctx.clearRect(0, 0, this.w, this.h);
    ctx.translate(this.ox, this.oy); ctx.scale(this.scale, this.scale);
    if (!this.lesson) return;
    const L = this.lesson;
    if (!this.cache) this.cache = layout(L);
    let pen = this._ops(ctx, this.cache.head, clamp((t - L.t0) / L.headDur));
    L.items.forEach((it, i) => {
      const p = clamp((t - it.start) / it.dur);
      if (i === this.active && it.box && p > 0) {         // soft highlighter behind what is being explained
        ctx.fillStyle = 'rgba(250, 204, 21, 0.20)';
        const [x, y, w, h] = it.box;
        ctx.beginPath(); ctx.roundRect(x - 8, y - 8, w + 16, h + 16, 16); ctx.fill();
      }
      const e = this._ops(ctx, this.cache.steps[i], p);
      if (e) pen = e;
    });
    if (L.done) { const e = this._ops(ctx, this.cache.tail, clamp((t - L.doneAt) / 900)); if (e) pen = e; }
    if (pen) {                                              // the pen tip
      ctx.fillStyle = '#0d9488'; ctx.beginPath(); ctx.arc(pen[0], pen[1], 5, 0, 7); ctx.fill();
      ctx.strokeStyle = 'rgba(13,148,136,.35)'; ctx.lineWidth = 6; ctx.beginPath(); ctx.arc(pen[0], pen[1], 10, 0, 7); ctx.stroke();
      const r = this.canvas.getBoundingClientRect();
      this.onPen(r.left + this.ox + pen[0] * this.scale, r.top + this.oy + pen[1] * this.scale);
    } else this.onPen(null);
  }
}
