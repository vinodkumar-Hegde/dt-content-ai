// Draws a flowchart or a mind map from a plain outline. Used by the admin editor (live preview) and the student page.
//   flowchart: one box per line; "A -> B -> C" chains boxes; an indented line branches from the box above;
//              "? text" is a decision; "[Yes] text" labels the arrow into the box.
//   mind map : one idea per line; indentation makes sub-ideas.
// Flat 2D: white boxes, coloured outlines, no fills.
const esc = (s) => String(s ?? '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const INK = '#1b2357', BLUE = '#1e88ff', AMBER = '#d97706', GREEN = '#059669', GREY = '#94a3b8';
const PALETTE = ['#1e88ff', '#059669', '#d97706', '#7c3aed', '#dc2626', '#0891b2', '#db2777'];
import { drawMap } from '/static/mapview.js';
let uid = 0;

export function parse(text, type) {
  const roots = [], stack = [];        // stack entries: { indent, node (end of the line's chain), parent (where the line attached) }
  let count = 0;
  for (const raw of String(text || '').replace(/\t/g, '  ').split('\n')) {
    if (!raw.trim() || raw.trim().startsWith('#')) continue;
    const indent = raw.length - raw.trimStart().length, labelled = /^\s*\[[^\]]*\]/.test(raw);
    while (stack.length && stack[stack.length - 1].indent > indent) stack.pop();
    const top = stack[stack.length - 1];
    let parent = top ? top.node : null;
    if (top && top.indent === indent) {
      // same level: an alternative branch ([Yes]/[No], or any mind-map sibling) or, for a plain line, the next step
      if (type === 'mind' || labelled) { parent = top.parent; stack.pop(); }
    }
    let prev = parent;
    const body = raw.trim().replace(/^(?:[-*\u2022]|\d+[.)])\s+/, '');
    for (const seg of type === 'mind' ? [body] : body.split(/\s*->\s*/)) {
      let t = seg, label = '', decision = false, m;
      if ((m = t.match(/^\[([^\]]*)\]\s*(.*)$/))) { label = m[1].trim(); t = m[2]; }
      if (type !== 'mind' && (m = t.match(/^\?\s*(.*)$/))) { decision = true; t = m[1]; }
      if (!t.trim()) continue;
      const node = { text: t.trim(), label, decision, children: [], i: count };
      (prev ? prev.children : roots).push(node);
      prev = node; count++;
    }
    if (prev && prev !== parent) stack.push({ indent, node: prev, parent });
  }
  return { roots, count };
}

function wrap(text, max) {
  const out = []; let cur = '';
  for (const w of text.split(/\s+/)) { if (cur && (cur + ' ' + w).length > max) { out.push(cur); cur = w; } else cur = cur ? cur + ' ' + w : w; }
  if (cur) out.push(cur);
  return out;
}
const txt = (lines, cx, cy, size, weight = 500, fill = INK) => {
  const lh = size * 1.28, y0 = cy - ((lines.length - 1) * lh) / 2;
  return `<text x="${cx}" text-anchor="middle" font-size="${size}" font-weight="${weight}" fill="${fill}" font-family="ui-sans-serif,system-ui,-apple-system,Segoe UI,Roboto,sans-serif">${lines.map((l, i) => `<tspan x="${cx}" y="${(y0 + i * lh + size * 0.36).toFixed(1)}">${esc(l)}</tspan>`).join('')}</text>`;
};

function flow(p, fresh = Infinity) {
  const GX = 26, GY = 52;
  const size = (n) => { n.lines = wrap(n.text, n.decision ? 18 : 24); const cw = Math.max(...n.lines.map((l) => l.length)) * 7.1; n.w = Math.max(96, Math.min(230, cw + 30)) * (n.decision ? 1.3 : 1); n.h = (n.lines.length * 17 + 20) * (n.decision ? 1.55 : 1); n.children.forEach(size); };
  const span = (n) => { n.sw = Math.max(n.w, n.children.reduce((a, c) => a + span(c), 0) + Math.max(0, n.children.length - 1) * GX); return n.sw; };
  const place = (n, left, top) => {
    n.x = left + n.sw / 2; n.y = top;
    const tot = n.children.reduce((a, c) => a + c.sw, 0) + Math.max(0, n.children.length - 1) * GX;
    let x = left + (n.sw - tot) / 2;
    for (const c of n.children) { place(c, x, top + n.h + GY + (n.children.some((k) => k.label) ? 10 : 0)); x += c.sw + GX; }
  };
  let left = 10, W = 0, H = 0;
  p.roots.forEach(size); p.roots.forEach(span);
  for (const r of p.roots) { place(r, left, 10); left += r.sw + 60; }
  const all = []; const walk = (n, depth) => { n.depth = depth; all.push(n); n.children.forEach((c) => walk(c, depth + 1)); }; p.roots.forEach((r) => walk(r, 0));
  W = Math.max(...all.map((n) => n.x + n.w / 2)) + 10; H = Math.max(...all.map((n) => n.y + n.h)) + 12;
  const id = 'ah' + ++uid;
  let edges = '', boxes = '';
  for (const n of all) {
    for (const c of n.children) {
      const x1 = n.x, y1 = n.y + n.h, x2 = c.x, y2 = c.y, d = (y2 - y1) * 0.5;
      edges += `<path class="${c.i >= fresh ? 'fresh' : ''}" pathLength="1" d="M${x1} ${y1} C${x1} ${y1 + d} ${x2} ${y2 - d} ${x2} ${y2 - 1}" fill="none" stroke="${GREY}" stroke-width="1.8" marker-end="url(#${id})"/>`;
      if (c.label) edges += `<text x="${(x1 + x2) / 2 + (x2 >= x1 ? 4 : -4)}" y="${y1 + d * 0.9}" text-anchor="${x2 >= x1 ? 'start' : 'end'}" font-size="12" font-weight="700" fill="${/^(no|false|absent|negative)/i.test(c.label) ? '#dc2626' : GREEN}" paint-order="stroke" stroke="#fff" stroke-width="4" font-family="ui-sans-serif,system-ui,sans-serif">${esc(c.label)}</text>`;
    }
    const col = n.depth === 0 ? BLUE : n.decision ? AMBER : n.children.length ? INK : GREEN, sw = n.depth === 0 ? 2.8 : 2;
    boxes += `<g class="${n.i >= fresh ? 'fresh' : ''}">`;
    if (n.decision) boxes += `<polygon points="${n.x},${n.y} ${n.x + n.w / 2},${n.y + n.h / 2} ${n.x},${n.y + n.h} ${n.x - n.w / 2},${n.y + n.h / 2}" fill="#fff" stroke="${col}" stroke-width="${sw}"/>`;
    else boxes += `<rect x="${n.x - n.w / 2}" y="${n.y}" width="${n.w}" height="${n.h}" rx="${n.depth === 0 || !n.children.length ? n.h / 2.4 : 10}" fill="#fff" stroke="${col}" stroke-width="${sw}"/>`;
    boxes += txt(n.lines, n.x, n.y + n.h / 2, 13, n.depth === 0 ? 700 : 600) + '</g>';
  }
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${W} ${H}" width="${W}" style="max-width:100%;height:auto" role="img"><defs><marker id="${id}" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 1 9 5 0 9Z" fill="${GREY}"/></marker></defs>${edges}${boxes}</svg>`;
}

function mind(p, fresh = Infinity) {
  const root = p.roots[0]; if (p.roots.length > 1) root.children.push(...p.roots.slice(1));
  const GAP = 44, TEXT = 13;
  const size = (n, d) => { n.lines = wrap(n.text, d === 0 ? 16 : 22); n.w = Math.max(...n.lines.map((l) => l.length)) * (d === 0 ? 8.4 : 6.9) + (d === 0 ? 40 : 26); n.h = n.lines.length * (d === 0 ? 20 : 16.5) + (d === 0 ? 24 : 14); n.children.forEach((c) => size(c, d + 1)); };
  size(root, 0);
  const sides = [[], []]; root.children.forEach((c, i) => sides[i % 2].push(c));
  const out = [];
  const layout = (list, dir, color0) => {
    let slot = 0;
    const go = (n, cx, d, col) => {
      n.cx = cx; n.col = col; n.d = d;
      if (!n.children.length) { n.cy = slot + n.h / 2; slot += n.h + 12; }
      else { n.children.forEach((c) => go(c, cx + dir * (n.w / 2 + GAP + c.w / 2), d + 1, col)); n.cy = (n.children[0].cy + n.children[n.children.length - 1].cy) / 2; }
      out.push(n);
    };
    list.forEach((c, i) => go(c, dir * (root.w / 2 + GAP + c.w / 2), 1, PALETTE[(i * 2 + (dir > 0 ? 0 : 1)) % PALETTE.length]));
    const top = list.length ? Math.min(...out.filter((n) => list.includes(n) || true).map((n) => n.cy)) : 0;
    return slot;
  };
  const mark = out.length;
  const hR = layout(sides[0], 1), nR = out.length;
  const hL = layout(sides[1], -1);
  const right = out.slice(mark, nR), left = out.slice(nR);
  const shift = (arr, h) => arr.forEach((n) => { n.cy -= h / 2; });
  shift(right, hR); shift(left, hL);
  root.cx = 0; root.cy = 0; root.col = INK; root.d = 0;
  const all = [root, ...out];
  const minX = Math.min(...all.map((n) => n.cx - n.w / 2)) - 12, maxX = Math.max(...all.map((n) => n.cx + n.w / 2)) + 12;
  const minY = Math.min(...all.map((n) => n.cy - n.h / 2)) - 12, maxY = Math.max(...all.map((n) => n.cy + n.h / 2)) + 12;
  let edges = '', boxes = '';
  const link = (a, b, dir) => {
    const x1 = a.cx + dir * a.w / 2, y1 = a.cy, x2 = b.cx - dir * b.w / 2, y2 = b.cy, mx = (x1 + x2) / 2;
    edges += `<path class="${b.i >= fresh ? 'fresh' : ''}" pathLength="1" d="M${x1} ${y1} C${mx} ${y1} ${mx} ${y2} ${x2} ${y2}" fill="none" stroke="${b.col}" stroke-width="${b.d === 1 ? 2.6 : 1.8}" stroke-linecap="round"/>`;
  };
  const draw = (n) => {
    const root0 = n === root;
    boxes += `<g class="${n.i >= fresh ? 'fresh' : ''}"><rect x="${n.cx - n.w / 2}" y="${n.cy - n.h / 2}" width="${n.w}" height="${n.h}" rx="${Math.min(n.h / 2, 16)}" fill="#fff" stroke="${n.col}" stroke-width="${root0 ? 3 : n.d === 1 ? 2.4 : 1.6}"/>` + txt(n.lines, n.cx, n.cy, root0 ? 16 : n.d === 1 ? 13.5 : TEXT - 0.5, root0 ? 800 : n.d === 1 ? 700 : 500) + '</g>';
  };
  for (const n of all) for (const c of n.children) link(n, c, c.cx >= n.cx ? 1 : -1);
  all.forEach(draw);
  const W = maxX - minX, H = maxY - minY;
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="${minX} ${minY} ${W} ${H}" width="${W}" style="max-width:100%;height:auto" role="img">${edges}${boxes}</svg>`;
}

export function renderDiagram(block, opts = {}) {
  const type = block.type === 'mind' ? 'mind' : 'flow';
  const p = parse(block.text, type);
  if (!p.count) return '<p style="color:#5d6b89;margin:8px 0">Write the outline on the left and the drawing appears here.</p>';
  if (opts.interactive) { try { return drawMap(p, type, opts); } catch (e) { return `<p style="color:#9a5a6a">This outline could not be drawn: ${esc(e.message)}</p>`; } }
  const fresh = opts.fresh ?? Infinity;
  try {
    const svg = type === 'mind' ? mind(p, fresh) : flow(p, fresh);
    if (!opts.sketch) return svg;
    const id = 'wob' + ++uid;                                       // hand-drawn: the lines wobble a little, like a pen
    return svg.replace(/(<svg[^>]*>)/, `$1<defs><filter id="${id}" x="-2%" y="-2%" width="104%" height="104%"><feTurbulence type="fractalNoise" baseFrequency="0.02" numOctaves="2" seed="4"/><feDisplacementMap in="SourceGraphic" scale="3.2"/></filter></defs><g filter="url(#${id})">`).replace('</svg>', '</g></svg>').replace('<svg ', '<svg class="sketch" ');
  } catch (e) { return `<p style="color:#dc2626">This outline could not be drawn: ${esc(e.message)}</p>`; }
}

export const nodeCount = (text, type) => parse(text, type).count;

export const EXAMPLES = {
  flow: 'Chest pain -> 12-lead ECG\n? ST elevation\n  [Yes] Primary PCI -> Antiplatelets -> Statin\n  [No] Troponin\n    ? Raised\n      [Yes] NSTEMI pathway\n      [No] Look for other causes',
  mind: 'Shoulder joint\n  Type\n    Ball and socket\n    Synovial\n  Movements\n    Flexion\n    Abduction\n  Rotator cuff\n    Supraspinatus\n    Infraspinatus\n    Teres minor\n    Subscapularis',
};
