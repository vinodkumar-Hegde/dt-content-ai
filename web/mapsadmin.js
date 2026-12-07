// Admin → Check and verify → Maps and tables. The mind maps, flowcharts and tables students complete:
// see each one, correct its lines, approve it under your name, hide it or remove it, and build more from the verified books.
import { ICON, gear } from '/static/pipeline.js';
let A = null, D = null, sel = null, f = { status: 'draft', kind: '', subject: '', offset: 0 }, timer = null;
const $ = (s, r = document) => r.querySelector(s);
const onTab = () => !!document.querySelector('nav.tabs [data-tab="maps"].on');
const KN = { mind: 'Mind map', flow: 'Flowchart', table: 'Table' };
const ST = { draft: 'Waiting for you', approved: 'Approved', hidden: 'Hidden from students' };
const INFO = ['Maps and tables', [
  'Students get a mind map, a flowchart or a table with some boxes emptied, and put the words back. It is on their “Maps and tables” page.',
  '<b>Where they come from.</b> The app writes each one from the passages of your verified books on one sub-topic, then checks every line against those passages. A line with a word or number the passages do not contain is removed.',
  '<b>What you do.</b> Open one, read it, and press <b>Approve</b> if it is right. Use <b>Edit</b> to correct or remove a line, <b>Hide</b> to keep it from students, <b>Remove</b> to delete it.',
  'Students can already practise on maps that are waiting; they are told a teacher has not checked them yet. Approved maps are asked first and show your name.',
  '<b>Build more</b> makes maps for the sub-topics your verified books cover. A turning gear shows while it works; each map takes about 20 seconds.']];

export async function renderMaps(helpers, quiet) {
  A = helpers; if (!quiet) $('#main').innerHTML = '<div class="empty">Loading…</div>';
  const q = new URLSearchParams({ subject: f.subject, kind: f.kind, status: f.status, offset: f.offset });
  let d = null; try { d = await A.api('/api/admin/mapq?' + q); } catch (e) { if (onTab()) $('#main').innerHTML = `<div class="empty">${A.esc(e.message)}</div>`; return; }
  if (!onTab()) return;
  D = d; if (!sel || !d.maps.some((m) => m.id === sel)) sel = d.maps[0]?.id || null;
  draw();
  clearTimeout(timer); if (d.job.running) timer = setTimeout(() => { if ($('#mqa-root') && onTab()) renderMaps(A, true); }, 4000);
}
const box = (b, cls = '') => `<span class="mq-box ${cls}">${A.esc(b.text)}</span>`;
function shape(m) {
  const s = m.shape, e = A.esc;
  if (m.kind === 'table') return `<div class="mq-tablewrap"><table class="mq-table"><thead><tr>${s.head.map((h) => `<th>${e(h)}</th>`).join('')}</tr></thead><tbody>${s.rows.map((r) => `<tr>${r.map((c, i) => (i ? `<td>${e(c.text === '-' ? '–' : c.text)}</td>` : `<th scope="row">${e(c.text)}</th>`)).join('')}</tr>`).join('')}</tbody></table></div>`;
  if (m.kind === 'flow') return `<div class="mq-flow">${s.rows.map((r, ri, all) => `<div class="mq-frow" style="--d:${r.depth}">${r.depth ? '<i class="mq-elbow"></i>' : ri ? '<i class="mq-down">↓</i>' : '<i class="mq-down"></i>'}${r.label ? `<em>${e(r.label)}</em>` : ''}${r.boxes.map((b, i) => (i ? '<i class="mq-arrow">→</i>' : '') + box(b, r.decision && i === 0 ? 'mq-dec' : '')).join('')}</div>`).join('')}</div>`;
  const ns = s.nodes, groups = [];
  for (const n of ns.slice(1)) { if (n.depth === 1 || !groups.length) groups.push({ head: n, kids: [] }); else groups[groups.length - 1].kids.push(n); }
  return `<div class="mq-mind"><div class="mq-root">${box(ns[0])}</div><div class="mq-branches" style="--n:${Math.min(groups.length, 4)}">${groups.map((g, i) => `<div class="mq-branch" style="--h:${(i * 47 + 212) % 360}">${box(g.head, 'mq-bh')}<div class="mq-kids">${g.kids.map((k) => box(k, k.depth > 2 ? 'mq-deep' : '')).join('')}</div></div>`).join('')}</div></div>`;
}
function draw() {
  const e = A.esc, d = D, c = d.counts, m = d.maps.find((x) => x.id === sel), j = d.job;
  const chip = (key, val, label) => `<button class="mqa-chip ${f[key] === val ? 'on' : ''}" data-mqa-f="${key}" data-v="${val}">${label}</button>`;
  const pages = Math.max(1, Math.ceil(d.total / 8)), page = Math.floor(d.offset / 8) + 1;
  $('#main').innerHTML = `<div id="mqa-root">
    <div class="pl-head"><span class="pl-ico">${ICON.map}</span><div class="pl-ttl"><small>Stage 5 · Check and verify</small><h3>Maps and tables</h3></div>
      <button class="pl-ibtn" data-mqa="info" aria-label="What is this page?">${ICON.info}<span>What is this?</span></button>
      ${j.running ? `<span class="mqa-job">${gear(`Building ${j.done + 1} of ${j.total}: ${e(j.now)}`)}</span>` : j.finished && Date.now() / 1000 - j.finished < 600 ? `<span class="muted sm">Last build made ${j.made} of ${j.total}. The rest had too little in the books.</span>` : ''}
      <span class="pl-nav"><button class="small" data-pl-go="check">← Check and verify</button><button class="primary small" data-mqa="build" ${j.running ? 'disabled' : ''}>Build more</button></span></div>
    <div class="mqa-bar">${chip('status', 'draft', `Waiting for you · ${c.draft}`)}${chip('status', 'approved', `Approved · ${c.approved}`)}${chip('status', 'hidden', `Hidden · ${c.hidden}`)}<i></i>
      ${chip('kind', '', 'All kinds')}${Object.entries(KN).map(([k, v]) => chip('kind', k, `${v} · ${d.kinds[k] || 0}`)).join('')}<i></i>
      <select data-mqa-sub aria-label="Subject"><option value="">All subjects</option>${d.subjects.map((s) => `<option ${s === f.subject ? 'selected' : ''}>${e(s)}</option>`).join('')}</select>
      <span class="sr-pager"><button class="small" data-mqa="prev" ${page <= 1 ? 'disabled' : ''}>←</button><span class="muted sm">${d.total ? `${page} of ${pages}` : '0'}</span><button class="small" data-mqa="nextp" ${page >= pages ? 'disabled' : ''}>→</button></span></div>
    ${!d.maps.length ? `<div class="empty">${c.draft + c.approved + c.hidden === 0 ? 'No maps have been built yet. Press <b>Build more</b>: the app makes them from your verified books, and you check them here.' : 'Nothing here with these filters.'}</div>` : `
    <div class="mqa-two"><div class="mqa-list">${d.maps.map((x) => `<button class="mqa-row ${x.id === sel ? 'on' : ''}" data-mqa-open="${x.id}"><b>${e(x.name)}</b><small>${KN[x.kind]} · ${e(x.subject)} · ${e(x.topic)}</small><small class="${x.status === 'approved' ? 'okc' : x.status === 'draft' ? 'warnc' : ''}">${x.status === 'approved' ? 'Approved by ' + e(x.reviewer) : ST[x.status]}${x.tries ? ` · ${x.tries} student${x.tries > 1 ? 's' : ''} tried, ${x.right_pct}% of boxes right` : ''}</small></button>`).join('')}</div>
      ${m ? `<div class="mqa-view"><div class="mqa-vhead"><b>${e(m.name)}</b><span class="muted sm">${KN[m.kind]}${m.edited ? ' · edited by hand' : ''}${m.dropped ? ` · ${m.dropped} line${m.dropped > 1 ? 's' : ''} the books did not support were removed` : ''}</span></div>
        <div class="mq-stage mqa-stage">${shape(m)}</div><small class="muted">Written from: ${e(m.source) || 'verified books'}</small>
        <div class="mqa-acts">${m.status !== 'approved' ? `<button class="primary small" data-mqa="approve">${ICON.ok} Approve</button>` : '<button class="small" data-mqa="unapprove">Withdraw approval</button>'}
          <button class="small" data-mqa="edit">${ICON.edit} Edit</button>${m.status === 'hidden' ? '<button class="small" data-mqa="show">Show to students</button>' : '<button class="small" data-mqa="hide">Hide</button>'}
          <button class="small" data-mqa="rebuild" ${j.running ? 'disabled' : ''}>Build again</button><button class="small danger" data-mqa="remove">Remove</button></div></div>` : ''}</div>`}</div>`;
}
function dialog(html) {
  let d = $('#mqa-dlg'); if (!d) { d = document.createElement('dialog'); d.id = 'mqa-dlg'; d.className = 'pl-dialog'; document.body.append(d); d.addEventListener('click', (e) => { if (e.target === d || e.target.closest('[data-pl-close]')) d.close(); }); }
  d.innerHTML = `<div class="pl-dbox">${html}</div>`; d.showModal(); return d;
}
const save = async (id, json, msg) => { await A.api('/api/admin/mapq/' + id, { json }); A.toast(msg); await renderMaps(A, true); };
document.addEventListener('click', async (ev) => {
  if (!ev.target.closest('#mqa-root, #mqa-dlg') || !A) return;
  const m = D?.maps.find((x) => x.id === sel);
  try {
    const o = ev.target.closest('[data-mqa-open]'); if (o) { sel = +o.dataset.mqaOpen; return draw(); }
    const c = ev.target.closest('[data-mqa-f]'); if (c) { f[c.dataset.mqaF] = c.dataset.v; f.offset = 0; sel = null; return renderMaps(A, true); }
    const b = ev.target.closest('[data-mqa]'); if (!b) return;
    const a = b.dataset.mqa;
    if (a === 'info') return dialog(`<div class="pl-dhead">${ICON.info}<h3>${INFO[0]}</h3></div>${INFO[1].map((p) => `<p>${p}</p>`).join('')}<div class="pl-dfoot"><button class="primary" data-pl-close autofocus>Got it</button></div>`);
    if (a === 'prev') { f.offset = Math.max(0, f.offset - 8); sel = null; return renderMaps(A, true); }
    if (a === 'nextp') { f.offset += 8; sel = null; return renderMaps(A, true); }
    if (a === 'build') return dialog(`<div class="pl-dhead">${ICON.map}<h3>Build more maps</h3></div>
      <p>The app writes them from your verified books, one sub-topic at a time, and keeps only lines the books state. They arrive here as “Waiting for you”.</p>
      <label class="mqa-lab">Subject<select id="mqa-bs"><option value="">Every subject with a verified book</option>${D.subjects.map((s) => `<option ${s === f.subject ? 'selected' : ''}>${A.esc(s)}</option>`).join('')}</select></label>
      <div class="mqa-lab">Kinds<span class="mqa-checks">${Object.entries(KN).map(([k, v]) => `<label><input type="checkbox" value="${k}" checked> ${v}</label>`).join('')}</span></div>
      <label class="mqa-lab">How many<select id="mqa-bn"><option value="6">6 (about 2 minutes)</option><option value="12" selected>12 (about 4 minutes)</option><option value="30">30 (about 10 minutes)</option><option value="60">60 (about 20 minutes)</option></select></label>
      <p class="muted sm">You can leave this page while it works. Students’ questions take priority, so it may run slower when the tutor is busy.</p>
      <div class="pl-dfoot"><button data-pl-close>Cancel</button><button class="primary" data-mqa="build-go">Start building</button></div>`);
    if (a === 'build-go') { const dl = $('#mqa-dlg'), kinds = [...dl.querySelectorAll('.mqa-checks input:checked')].map((x) => x.value); if (!kinds.length) return A.toast('Choose at least one kind.', true);
      const r = await A.api('/api/admin/mapq/build', { json: { subject: $('#mqa-bs').value, kinds, limit: +$('#mqa-bn').value } }); dl.close(); A.toast(`Building ${r.started} maps. They will appear here as each one finishes.`); return renderMaps(A, true); }
    if (!m) return;
    if (a === 'approve') { const who = A.who(); if (!who) return; return save(m.id, { status: 'approved', reviewer: who }, 'Approved. Students are told it was checked by you.'); }
    if (a === 'unapprove') return save(m.id, { status: 'draft' }, 'Approval withdrawn.');
    if (a === 'hide') return save(m.id, { status: 'hidden' }, 'Hidden. Students no longer get it.');
    if (a === 'show') return save(m.id, { status: 'draft' }, 'Students can get it again.');
    if (a === 'remove') { if (!confirm(`Remove the ${KN[m.kind].toLowerCase()} “${m.name}”? This cannot be undone.`)) return; await A.api('/api/admin/mapq/' + m.id, { method: 'DELETE' }); A.toast('Removed.'); sel = null; return renderMaps(A, true); }
    if (a === 'rebuild') { if (!confirm('Write this one again from the books? Your edits to it will be lost.')) return; await A.api('/api/admin/mapq/build', { json: { skill: m.skill, name: m.name, kinds: [m.kind], force: true, limit: 1 } }); A.toast('Building it again. About 20 seconds.'); return renderMaps(A, true); }
    if (a === 'edit') { const tip = m.kind === 'table' ? 'One row per line, cells separated by “ | ”. The first line is the headings. Put “-” in a cell to leave it empty.' : m.kind === 'flow' ? 'One step per line. “A -> B” puts two boxes in a chain. Start a line with two spaces to put it under the line above. “? ” starts a decision; “[Yes] ” labels a branch.' : 'One idea per line. The first line is the centre. Two spaces at the start put a line under the one above it.';
      return dialog(`<div class="pl-dhead">${ICON.edit}<h3>Edit: ${A.esc(m.name)}</h3></div><p class="muted sm">${tip}</p><textarea id="mqa-lines" class="mqa-ta" spellcheck="false" rows="${Math.min(18, m.lines.length + 2)}">${A.esc(m.lines.join('\n'))}</textarea>
        <div class="pl-dfoot"><button data-pl-close>Cancel</button><button class="primary" data-mqa="edit-save">Save</button></div>`); }
    if (a === 'edit-save') { await A.api('/api/admin/mapq/' + m.id, { json: { lines: $('#mqa-lines').value.split('\n') } }); $('#mqa-dlg').close(); A.toast('Saved. Students get the corrected version.'); return renderMaps(A, true); }
  } catch (e) { A.toast(e.message, true); }
});
document.addEventListener('change', (ev) => { if (ev.target.matches?.('[data-mqa-sub]')) { f.subject = ev.target.value; f.offset = 0; sel = null; renderMaps(A, true); } });
