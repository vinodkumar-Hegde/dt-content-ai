// Admin → Check and verify → Diagram library, and → Labelled pictures. Both are the same one-screen page:
// filters on top, eight pictures on the left, the chosen one large on the right with what can be done to it.
import { ICON } from '/static/pipeline.js';
let A = null;
const $ = (s, r = document) => r.querySelector(s);
const onTab = (t) => !!document.querySelector(`nav.tabs [data-tab="${t}"].on`);
const PER = 8;
const dialog = (id, title, paras) => { let d = $('#' + id); if (!d) { d = document.createElement('dialog'); d.id = id; d.className = 'pl-dialog'; document.body.append(d); d.addEventListener('click', (e) => { if (e.target === d || e.target.closest('[data-pl-close]')) d.close(); }); }
  d.innerHTML = `<div class="pl-dbox"><div class="pl-dhead">${ICON.info}<h3>${title}</h3></div>${paras.map((p) => `<p>${p}</p>`).join('')}<div class="pl-dfoot"><button class="primary" data-pl-close autofocus>Got it</button></div></div>`; d.showModal(); };
const head = (title, right) => `<div class="pl-head"><span class="pl-ico">${ICON.organise}</span><div class="pl-ttl"><small>Stage 5 · Check and verify</small><h3>${title}</h3></div>
  <button class="pl-ibtn" data-gl="info" aria-label="What is this page?">${ICON.info}<span>What is this?</span></button>${right}<span class="pl-nav"><button class="small" data-pl-go="check">← Check and verify</button></span></div>`;
const pager = (total, offset) => { const pages = Math.max(1, Math.ceil(total / PER)), page = Math.floor(offset / PER) + 1;
  return `<span class="sr-pager"><button class="small" data-gl="prev" ${page <= 1 ? 'disabled' : ''}>←</button><span class="muted sm">${total ? `${page} of ${A.num(pages)}` : '0'}</span><button class="small" data-gl="nextp" ${page >= pages ? 'disabled' : ''}>→</button></span>`; };

// ================================================================ Diagram library: licensed diagrams found on the web, each waiting for a person
const L = { status: 'unreviewed', subject: '', section: '', q: '', offset: 0, sel: null, d: null };
const L_INFO = ['Diagram library', [
  'These are labelled diagrams the app found on Wikimedia Commons for each body system, only under licences that allow reuse. The licence, the author and the address each came from are kept with the picture and shown as its credit.',
  '<b>Nothing here reaches a student until a person approves it.</b> A search chose these pictures, so some are wrong, poor, or not what the title says.',
  '<b>What you do.</b> Look at the picture, correct its title or description if needed, then approve it or reject it. Your name is recorded on what you approve. Rejected pictures are kept in the Rejected list in case you change your mind.',
  'More diagrams are fetched from Add sources → “Look for more diagrams”.']];

export async function renderLibrary(helpers, quiet) {
  A = helpers; if (!quiet) $('#main').innerHTML = '<div class="empty">Loading…</div>';
  let d; try { d = await A.api('/api/admin/library/review?' + new URLSearchParams({ status: L.status, subject: L.subject, section: L.section, q: L.q, offset: L.offset })); } catch (e) { if (onTab('library')) $('#main').innerHTML = `<div class="empty">${A.esc(e.message)}</div>`; return; }
  if (!onTab('library')) return;
  if (!d.items.length && L.offset) { L.offset = Math.max(0, L.offset - PER); return renderLibrary(A, true); }
  L.d = d; if (!d.items.some((x) => x.id === L.sel)) L.sel = d.items[0]?.id || null;
  drawLibrary();
}
function drawLibrary() {
  const e = A.esc, d = L.d, c = d.counts, m = d.items.find((x) => x.id === L.sel);
  const chip = (val, label) => `<button class="mqa-chip ${L.status === val ? 'on' : ''}" data-gl-status="${val}">${label}</button>`;
  $('#main').innerHTML = `<div id="gl-root" data-page="library">${head('Diagram library', c.unreviewed ? `<span class="muted sm">${A.num(c.unreviewed)} waiting for a person. Students see only approved ones.</span>` : '<span class="okc sm">Every diagram has been looked at.</span>')}
    <div class="mqa-bar">${chip('unreviewed', `Waiting for you · ${A.num(c.unreviewed)}`)}${chip('approved', `Approved · ${A.num(c.approved)}`)}${chip('rejected', `Rejected · ${A.num(c.rejected)}`)}<i></i>
      <select data-gl-f="subject" aria-label="Subject"><option value="">All subjects</option>${d.subjects.map((x) => `<option ${x === L.subject ? 'selected' : ''}>${e(x)}</option>`).join('')}</select>
      <select data-gl-f="section" aria-label="Body system or section"><option value="">All systems</option>${d.sections.map((x) => `<option ${x === L.section ? 'selected' : ''}>${e(x)}</option>`).join('')}</select>
      <input type="text" data-gl-q placeholder="Find: heart, nephron…" value="${e(L.q)}" aria-label="Find a diagram">${pager(d.total, d.offset)}</div>
    ${!d.items.length ? '<div class="empty">Nothing here with these filters.</div>' : `<div class="mqa-two ila-two"><div class="ila-thumbs">${d.items.map((x) => `<button class="ila-thumb ${x.id === L.sel ? 'on' : ''}" data-gl-open="${x.id}" title="${e(x.title)}"><img src="/library/${e(x.file)}" alt="" loading="lazy"><small>${e(x.topic || x.title)}</small></button>`).join('')}</div>
      ${m ? `<div class="mqa-view ila-view"><div class="ila-img"><img src="/library/${e(m.file)}" alt="The diagram being checked"><small class="muted">${e(m.subject)} · ${e(m.section || 'General')} · ${e(m.topic || '')}</small></div>
        <div class="ila-form">
          <label>Title<input id="gl-title" type="text" value="${e(m.title)}"></label>
          <label>What it shows <small class="muted">students read this under the picture</small><textarea id="gl-cap" rows="4">${e(m.caption)}</textarea></label>
          <div class="ila-row"><span>Credit <small class="muted">shown with the picture</small></span><p>${e((m.author || 'Author not given').split('\n')[0].slice(0, 90))} · ${e(m.licence || 'licence not recorded')}${m.source_url && /^https?:/.test(m.source_url) ? ` · <a href="${e(m.source_url)}" target="_blank" rel="noopener">where it came from</a>` : ''}</p></div>
          ${m.licence ? '' : '<p class="warnc sm">No licence is recorded for this picture. Approve it only if you know it may be used.</p>'}
          <div class="mqa-acts">${m.status === 'approved' ? `<span class="okc sm">Approved${m.reviewed_by ? ' by ' + e(m.reviewed_by) : ''}</span><button class="small" data-gl="save">Save changes</button><button class="small" data-gl="wait">Withdraw</button><button class="small danger" data-gl="reject">Reject</button>`
            : m.status === 'rejected' ? '<span class="muted sm">Rejected: students never see it.</span><button class="small" data-gl="wait">Put it back in the waiting list</button>'
            : `<button class="primary small" data-gl="approve">${ICON.ok} Approve: students may see it</button><button class="small danger" data-gl="reject">Reject</button>`}</div>
          <small class="muted">After Approve or Reject the next waiting picture opens by itself.</small></div></div>` : ''}</div>`}</div>`;
}

// ================================================================ Labelled pictures: every figure found in the sources, with the book's caption and printed labels
const F = { subject: '', doc: 0, q: '', offset: 0, sel: null, d: null, docs: [], open: null };
const F_INFO = ['Labelled pictures', [
  'Every figure found in your books and picture sets. The caption is the book’s own, and the labels are the words printed inside the picture, read by the app with their position. No model describes the picture here, so nothing is guessed.',
  '<b>What students get.</b> “Name the label” questions hide one printed label and ask for it. The tutor also shows these figures next to its answers. Students get a figure only when its source is approved.',
  '<b>What you do.</b> Open a figure whose caption or labels were read wrongly and correct them, add a label by drawing a box, or delete a figure that should not be used. What you correct is kept even if the book is read again.',
  'Figures are found by themselves after a source is added. “Read this book’s pictures again” is only needed if a book’s figures look wrong as a whole.']];

export async function renderFigs(helpers, quiet, openEditor) {
  A = helpers; if (openEditor) F.open = openEditor;
  if (!quiet) $('#main').innerHTML = '<div class="empty">Loading…</div>';
  let d; try { const r = await A.api('/api/admin/kb/docs'); F.docs = r.docs.filter((x) => ['pdf', 'image', 'album'].includes(x.kind) && x.status === 'ready'); F.pics = r.pics || {};
    d = await A.api('/api/admin/kb/figures?' + new URLSearchParams({ limit: PER, offset: F.offset, subject: F.subject, doc_id: F.doc, q: F.q })); } catch (e) { if (onTab('figs')) $('#main').innerHTML = `<div class="empty">${A.esc(e.message)}</div>`; return; }
  if (!onTab('figs')) return;
  if (!d.items.length && F.offset) { F.offset = Math.max(0, F.offset - PER); return renderFigs(A, true); }
  F.d = d; if (!d.items.some((x) => x.id === F.sel)) F.sel = d.items[0]?.id || null;
  drawFigs();
}
function drawFigs() {
  const e = A.esc, d = F.d, m = d.items.find((x) => x.id === F.sel), book = F.docs.find((x) => x.id === F.doc), job = book && F.pics[book.id];
  $('#main').innerHTML = `<div id="gl-root" data-page="figs">${head('Labelled pictures', `<span class="muted sm">${A.num(d.total)} figure${d.total === 1 ? '' : 's'}${F.q || F.doc || F.subject ? ' with these filters' : ' found in your sources'}.</span>`)}
    <div class="mqa-bar"><select data-gl-f="subject" aria-label="Subject"><option value="">All subjects</option>${d.subjects.map((x) => `<option ${x === F.subject ? 'selected' : ''}>${e(x)}</option>`).join('')}</select>
      <select data-gl-f="doc" aria-label="Source" style="max-width:280px"><option value="0">All sources</option>${F.docs.filter((x) => !F.subject || x.subject === F.subject).map((x) => `<option value="${x.id}" ${x.id === F.doc ? 'selected' : ''}>${e(x.name.replace(/_/g, ' ').slice(0, 44))}</option>`).join('')}</select>
      <input type="text" data-gl-q placeholder="Find: stomach, ulnar nerve…" value="${e(F.q)}" aria-label="Find a figure">
      ${book && book.kind === 'pdf' ? (job && !job.finished ? `<span class="muted sm">${e(job.step || 'Reading')}${job.total ? ` · ${job.done} of ${job.total}` : ''}</span>` : '<button class="small" data-gl="reread">Read this book’s pictures again</button>') : ''}${pager(d.total, F.offset)}</div>
    ${!d.items.length ? '<div class="empty">No figure here with these filters.</div>' : `<div class="mqa-two ila-two"><div class="ila-thumbs">${d.items.map((x) => `<button class="ila-thumb ${x.id === F.sel ? 'on' : ''}" data-gl-open="${x.id}" title="${e(x.caption || 'No caption')}"><img src="${e(x.image)}" alt="" loading="lazy"><small>${e(x.page)} · ${x.labels.length} label${x.labels.length === 1 ? '' : 's'}</small></button>`).join('')}</div>
      ${m ? `<div class="mqa-view ila-view"><div class="ila-img"><div class="gl-boxed"><img src="${e(m.image)}" alt="The figure being checked">${m.labels.map((l, i) => `<i data-i="${i}" style="left:${l.x * 100}%;top:${l.y * 100}%;width:${l.w * 100}%;height:${l.h * 100}%"></i>`).join('')}</div>
          <small class="muted">${e(m.doc.replace(/_/g, ' ').slice(0, 60))}, ${e(m.page)}${m.edited ? ' · <span class="okc">corrected by a person</span>' : ''}</small></div>
        <div class="ila-form">
          <div class="ila-row"><span>The book’s caption</span><p>${e(m.caption) || '<span class="muted">No caption was found for this figure.</span>'}</p></div>
          ${m.description ? `<div class="ila-row"><span>Your description</span><p>${e(m.description)}</p></div>` : ''}
          <div class="ila-row"><span>Labels printed in the picture <small class="muted">${m.labels.length ? 'point at one to see where it is' : ''}</small></span><div class="gl-labs">${m.labels.map((l, i) => `<b data-i="${i}">${e(l.t)}</b>`).join('') || '<span class="muted sm">No label could be read. You can draw them yourself.</span>'}</div></div>
          <div class="mqa-acts"><button class="primary small" data-gl="edit">Correct the caption or labels</button><button class="small danger" data-gl="delete">Delete this figure</button></div></div></div>` : ''}</div>`}</div>`;
}

// ================================================================ events for both pages
const state = () => ($('#gl-root')?.dataset.page === 'figs' ? F : L);
const redraw = (quiet = true) => ($('#gl-root')?.dataset.page === 'figs' ? renderFigs(A, quiet) : renderLibrary(A, quiet));
document.addEventListener('click', async (ev) => {
  if (!ev.target.closest('#gl-root') || !A) return;
  const S = state(), figs = S === F;
  try {
    const o = ev.target.closest('[data-gl-open]'); if (o) { S.sel = +o.dataset.glOpen; return figs ? drawFigs() : drawLibrary(); }
    const c = ev.target.closest('[data-gl-status]'); if (c) { L.status = c.dataset.glStatus; L.offset = 0; L.sel = null; return redraw(); }
    const a = ev.target.closest('[data-gl]')?.dataset.gl; if (!a) return;
    if (a === 'info') return dialog('gl-dlg', ...(figs ? F_INFO : L_INFO));
    if (a === 'prev') { S.offset = Math.max(0, S.offset - PER); S.sel = null; return redraw(); }
    if (a === 'nextp') { S.offset += PER; S.sel = null; return redraw(); }
    if (figs) {
      const m = F.d.items.find((x) => x.id === F.sel);
      if (a === 'reread') { await A.api('/api/admin/kb/pictures/' + F.doc, { method: 'POST' }); A.toast('Reading this book’s pictures again. Your corrections are kept.'); return redraw(); }
      if (!m) return;
      if (a === 'edit') return F.open && F.open(m);
      if (a === 'delete') { if (!confirm('Delete this figure? Students will no longer get it, and picture questions will not use it.')) return; await A.api('/api/admin/kb/figures/' + m.id, { method: 'DELETE' }); A.toast('Deleted.'); return redraw(); }
      return;
    }
    const m = L.d.items.find((x) => x.id === L.sel); if (!m) return;
    const send = async (status, reviewer, msg) => { await A.api('/api/admin/library/review/' + m.id, { json: { status, reviewer, title: $('#gl-title')?.value, caption: $('#gl-cap')?.value } }); A.toast(msg); L.sel = null; return redraw(); };
    if (a === 'approve') { const who = A.who(); if (!who) return; return send('approved', who, 'Approved. Students may now see it, with its credit.'); }
    if (a === 'save') return send('approved', m.reviewed_by || A.who() || '', 'Saved.');
    if (a === 'reject') return send('rejected', A.who() || 'admin', 'Rejected. Students will never see it.');
    if (a === 'wait') return send('unreviewed', '', 'Back in the waiting list.');
  } catch (e) { A.toast(e.message, true); }
});
document.addEventListener('change', (ev) => {
  const f = ev.target.closest?.('#gl-root [data-gl-f]'); if (!f) return;
  const S = state(), k = f.dataset.glF; S[k] = k === 'doc' ? +f.value : f.value; if (k === 'subject') { S.section = ''; if (S === F) F.doc = 0; } S.offset = 0; S.sel = null; redraw();
});
document.addEventListener('keydown', (ev) => { const q = ev.target.closest?.('#gl-root [data-gl-q]'); if (q && ev.key === 'Enter') { const S = state(); S.q = q.value; S.offset = 0; S.sel = null; redraw(); } });
document.addEventListener('mouseover', (ev) => { const b = ev.target.closest?.('#gl-root .gl-labs b, #gl-root .gl-boxed i'); document.querySelectorAll('#gl-root .gl-on').forEach((x) => x.classList.remove('gl-on')); if (b) document.querySelectorAll(`#gl-root [data-i="${b.dataset.i}"]`).forEach((x) => x.classList.add('gl-on')); });
