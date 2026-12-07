// Mind map, flowchart and table questions: a map built from the verified books with some boxes emptied.
// The student taps an empty box and then the word that belongs there (or drags the word in). Drawn inside "My learning".
let H = null, M = null, subs = null, subject = '', kind = 'mind', turn = 0;
const $ = (s, r = document) => r.querySelector(s);
const post = async (path, json) => (await H.api(path, { json })).json();
const svg = (d) => `<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${d}</svg>`;
const KIND = {
  mind: ['Mind map', svg('<circle cx="12" cy="12" r="3"/><circle cx="4.500" cy="5.500" r="2"/><circle cx="19.500" cy="5.500" r="2"/><circle cx="4.500" cy="18.500" r="2"/><circle cx="19.500" cy="18.500" r="2"/><path d="M9.700 10 6 7M14.300 10 18 7M9.700 14 6 17M14.300 14 18 17"/>'), 'how the parts of a topic hang together'],
  flow: ['Flowchart', svg('<rect x="8" y="2.500" width="8" height="5" rx="1.500"/><rect x="2.500" y="16.500" width="8" height="5" rx="1.500"/><rect x="13.500" y="16.500" width="8" height="5" rx="1.500"/><path d="M12 7.500v4M6.500 16.500v-5h11v5"/>'), 'what follows what, step by step'],
  table: ['Table', svg('<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 9.500h18M3 14.500h18M10 4v16"/>'), 'two or three things compared side by side'],
};
const GEAR = `<span class="mq-gear" role="status">${svg('<circle cx="12" cy="12" r="3.200"/><path d="M12 2.500v3M12 18.500v3M2.500 12h3M18.500 12h3M5.300 5.300l2.100 2.100M16.600 16.600l2.100 2.100M5.300 18.700l2.100-2.100M16.600 7.400l2.100-2.100"/>')}</span>`;
const where = () => $('#path-page .tu-tab');

export async function renderMaps(box, helpers) {
  H = helpers;
  if (!subs) { box.innerHTML = `<div class="tu-panel mq"><p class="muted">${GEAR} Looking at what your books cover…</p></div>`; try { subs = await H.getJSON('/api/mapq/subjects'); } catch (e) { box.innerHTML = `<div class="tu-panel"><p class="muted">${H.esc(e.message)}</p></div>`; return; } }
  if (!subs.length) { box.innerHTML = '<div class="tu-panel"><span class="pt-kind">Maps and tables</span><p class="muted">None of your verified books is filed under a topic yet, so there is nothing to build a map from.</p></div>'; return; }
  if (!subject) subject = (subs.slice().sort((a, b) => b.maps - a.maps)[0]).subject;
  if (!M) return next(box);
  draw(box);
}
const head = (st) => `<div class="mq-head"><div class="mq-kinds" role="tablist">${Object.entries(KIND).map(([k, v]) => `<button role="tab" aria-selected="${k === kind}" class="${k === kind ? 'on' : ''}" data-mq-kind="${k}" title="${v[2]}">${v[1]}<span>${v[0]}</span></button>`).join('')}</div>
  <select id="mq-sub" aria-label="Subject">${subs.map((s) => `<option ${s.subject === subject ? 'selected' : ''} value="${H.esc(s.subject)}">${H.esc(s.subject)}</option>`).join('')}</select>
  <small class="muted">${st && st.done ? `${st.right} of ${st.boxes} boxes right so far` : 'Built from your verified books'}</small></div>`;

async function next(box) {
  box = box || where(); if (!box) return;
  const mine = ++turn;
  box.innerHTML = `<div class="tu-panel mq">${head(M && (M.fb || M.q).stats)}<div class="mq-wait">${GEAR}<b>Getting a ${KIND[kind][0].toLowerCase()} ready…</b><small class="muted">If none is ready for this subject it is built from your books now, which takes about 20 seconds. The next ones are prepared while you answer.</small></div></div>`;
  let q = null, err = '';
  try { q = await post('/api/mapq/next', { owner: H.sid, kind, subject }); } catch (e) { err = e.message; }
  if (mine !== turn) return;
  if (!q) { M = null; (where() || box).innerHTML = `<div class="tu-panel mq">${head()}<p class="tu-warn">${H.esc(err)}</p><p class="muted">Try another kind above, or another subject.</p></div>`; return; }
  M = { q, picks: {}, sel: null, fb: null };
  draw();
}

// ---- one box: text, an empty slot, a filled slot, or (after checking) right / wrong with the answer
function cell(b, tag = 'span', cls = '') {
  const e = H.esc, f = M.fb;
  if (!b.blank) return `<${tag} class="mq-box ${cls}">${e(b.text)}</${tag}>`;
  if (f) { const s = f.slots[b.slot]; return `<${tag} class="mq-box mq-slot ${s.ok ? 'right' : 'wrong'} ${cls}">${s.ok ? e(s.pick || s.answer) : `${s.pick ? `<s>${e(s.pick)}</s> ` : ''}<b>${e(s.answer)}</b>`}</${tag}>`; }
  const p = M.picks[b.slot];
  return `<${tag} class="mq-box mq-slot ${p ? 'filled' : 'empty'} ${M.sel === b.slot ? 'sel' : ''} ${cls}" data-mq-slot="${b.slot}" tabindex="0" role="button" aria-label="${p ? 'Filled with ' + e(p) + '. Press to empty it.' : 'Empty box. Press, then choose a word.'}">${p ? e(p) : '?'}</${tag}>`;
}
function mind(m) {
  const ns = m.nodes, root = ns[0], groups = [];
  for (const n of ns.slice(1)) { if (n.depth === 1 || !groups.length) groups.push({ head: n, kids: [] }); else groups[groups.length - 1].kids.push(n); }
  return `<div class="mq-mind"><div class="mq-root">${cell(root)}</div><div class="mq-branches" style="--n:${Math.min(groups.length, 4)}">${groups.map((g, i) => `<div class="mq-branch" style="--h:${(i * 47 + 212) % 360}">
    ${cell(g.head, 'span', 'mq-bh')}<div class="mq-kids">${g.kids.map((k) => cell(k, 'span', k.depth > 2 ? 'mq-deep' : '')).join('')}</div></div>`).join('')}</div></div>`;
}
function flow(m) {
  return `<div class="mq-flow">${m.rows.map((r, ri, all) => `<div class="mq-frow" style="--d:${r.depth}">${r.depth ? '<i class="mq-elbow"></i>' : ri ? '<i class="mq-down">↓</i>' : '<i class="mq-down"></i>'}${r.label ? `<em>${H.esc(r.label)}</em>` : ''}${r.boxes.map((b, i) => (i ? '<i class="mq-arrow">→</i>' : '') + cell(b, 'span', r.decision && i === 0 ? 'mq-dec' : '')).join('')}</div>`).join('')}</div>`;
}
function table(m) {
  return `<div class="mq-tablewrap"><table class="mq-table"><thead><tr>${m.head.map((h) => `<th>${H.esc(h)}</th>`).join('')}</tr></thead><tbody>${m.rows.map((r) => `<tr>${r.map((c, i) => (i === 0 ? `<th scope="row">${H.esc(c.text)}</th>` : `<td>${c.blank ? cell(c) : H.esc(c.text === '-' ? '–' : c.text)}</td>`)).join('')}</tr>`).join('')}</tbody></table></div>`;
}

function draw(box) {
  box = box || where(); if (!box || !M) return;
  const e = H.esc, q = M.q, f = M.fb, shape = f ? f.map : q.map;
  const used = Object.values(M.picks), left = q.bank.slice();
  for (const u of used) { const i = left.indexOf(u); if (i >= 0) left.splice(i, 1); }
  const filled = used.length, total = q.bank.length;
  const body = q.kind === 'mind' ? mind(shape) : q.kind === 'flow' ? flow(shape) : table(shape);
  const trust = (f || q).checked ? `Checked by ${e((f || q).reviewer)}` : 'Built from your verified books and checked line by line against them by the app. A teacher has not looked at this one yet.';
  box.innerHTML = `<div class="tu-panel mq">${head((f || q).stats)}
    <div class="mq-title"><h3>${e(q.name)}</h3><small class="muted">${e(q.subject)} · ${e(q.topic)}</small></div>
    <div class="mq-two"><div class="mq-stage">${body}</div>
      <aside class="mq-side">${f
        ? `<div class="pt-fb ${f.right === f.total ? 'ok' : 'no'}"><b>${f.right} of ${f.total} boxes right</b><p>${f.right === f.total ? 'Every box is where it belongs.' : 'The boxes in red show the right word in bold.'}</p><small class="muted">${e(f.source)}</small></div>
           <small class="muted">${trust}</small><div class="pt-go"><button class="pt-btn" data-mq-next>Next ${KIND[q.kind][0].toLowerCase()}</button></div>`
        : `<p class="pt-stem">Put each word back in its box.</p><small class="muted">Tap an empty box, then tap its word. Or drag a word onto a box. Tap a filled box to empty it.</small>
           <div class="mq-bank" aria-label="Words to place">${left.map((w) => `<button class="mq-chip" draggable="true" data-mq-word="${e(w)}">${e(w)}</button>`).join('') || '<small class="muted">All words placed.</small>'}</div>
           <div class="pt-go"><button class="pt-btn" data-mq-check ${filled ? '' : 'disabled'}>Check ${filled < total ? `(${filled} of ${total} placed)` : 'my answer'}</button><button class="pt-btn ghost" data-mq-idk>I don’t know</button></div>
           <small class="muted">${trust}</small>`}</aside></div></div>`;
}
const firstEmpty = () => [...document.querySelectorAll('.mq [data-mq-slot]')].map((x) => x.dataset.mqSlot).find((s) => !M.picks[s]);
function place(slot, word) { if (!slot || !word || M.fb) return; M.picks[slot] = word; M.sel = firstEmpty() && firstEmpty() !== slot ? null : null; draw(); }
async function submit(picks) {
  if (M.busy) return; M.busy = true;
  try { M.fb = await post('/api/mapq/answer', { owner: H.sid, token: M.q.token, picks }); } catch (e) { H.toast(e.message, true); }
  M.busy = false; draw();
}
export async function handleClick(ev) {
  const root = ev.target.closest('.mq'); if (!root) return false;
  const k = ev.target.closest('[data-mq-kind]');
  if (k) { if (k.dataset.mqKind !== kind || !M) { kind = k.dataset.mqKind; M = null; await next(); } return true; }
  if (!M) return false;
  if (ev.target.closest('[data-mq-next]')) { await next(); return true; }
  if (M.fb) return false;
  const s = ev.target.closest('[data-mq-slot]');
  if (s) { const id = s.dataset.mqSlot; if (M.picks[id]) { delete M.picks[id]; M.sel = id; } else M.sel = M.sel === id ? null : id; draw(); return true; }
  const w = ev.target.closest('[data-mq-word]');
  if (w) { place(M.sel || firstEmpty(), w.dataset.mqWord); return true; }
  if (ev.target.closest('[data-mq-check]')) { await submit(M.picks); return true; }
  if (ev.target.closest('[data-mq-idk]')) { await submit({}); return true; }
  return false;
}
document.addEventListener('change', (ev) => { if (ev.target.id === 'mq-sub') { subject = ev.target.value; M = null; next(); } });
document.addEventListener('keydown', (ev) => { if ((ev.key === 'Enter' || ev.key === ' ') && ev.target.matches?.('.mq [data-mq-slot]')) { ev.preventDefault(); ev.target.click(); } });
document.addEventListener('dragstart', (ev) => { const w = ev.target.closest?.('[data-mq-word]'); if (w) { ev.dataTransfer.setData('text/plain', w.dataset.mqWord); ev.dataTransfer.effectAllowed = 'move'; } });
document.addEventListener('dragover', (ev) => { const s = ev.target.closest?.('.mq [data-mq-slot]'); if (s) { ev.preventDefault(); s.classList.add('over'); } });
document.addEventListener('dragleave', (ev) => ev.target.closest?.('.mq [data-mq-slot]')?.classList.remove('over'));
document.addEventListener('drop', (ev) => { const s = ev.target.closest?.('.mq [data-mq-slot]'); if (s && M && !M.fb) { ev.preventDefault(); place(s.dataset.mqSlot, ev.dataTransfer.getData('text/plain')); } });
