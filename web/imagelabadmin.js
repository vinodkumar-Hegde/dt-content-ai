// Admin → Check and verify → Image analysis. What the image analyser read from every figure, next to what the book says about it.
// The admin can correct the kind and the description, tick or untick a feature, approve, reject, or have a figure read again.
import { ICON, gear } from '/static/pipeline.js';
let A = null, D = null, sel = null, f = { status: 'usable', kind: '', subject: '', offset: 0 }, timer = null;
const $ = (s, r = document) => r.querySelector(s);
const onTab = () => !!document.querySelector('nav.tabs [data-tab="imagelab"].on');
const INFO = ['Image analysis', [
  'Every figure in your sources is read by the image analyser. It runs by itself after a book is added (about 20 seconds a figure), and you can watch it on the Processing page.',
  '<b>What it records.</b> The kind of image (X-ray, CT or MRI, microscopy, clinical photo, ECG, diagram…), the region, and the features it can see. Each feature is compared with the book’s own words for that figure: a green tick means the book says it too; grey means only the analyser said it, and it is never asked.',
  '<b>What students get.</b> “Read the image”: the figure with its caption hidden, then up to three steps. Recognise: which description fits, among descriptions of other images of the same kind. Look closer: which feature can be seen. Apply it: an exam question from your bank on the same thing. Every answer is the book’s or the bank’s.',
  '<b>What you do.</b> Check the kind and the description (it is the book’s caption without the figure number), correct them if needed, and approve. Reject a figure that should not be asked. Approved figures are asked first and show your name.',
  '<b>Chest X-rays</b> are also read by a specialist model (TorchXRayVision, prepared with MONAI), which gives a percentage for 18 findings. It was trained on real hospital films, so on a small printed figure treat it as a hint. A finding it is fairly sure of is added to the features, and is asked only if the book says the same.', 'The first analyser is the app’s built-in vision model. It tells kinds of image apart well but is not a diagnostic tool: it never supplies a diagnosis, the book does. More specialist models (CT, MRI, microscopy) can be added the same way.']];

export async function renderImageLab(helpers, quiet) {
  A = helpers; if (!quiet) $('#main').innerHTML = '<div class="empty">Loading…</div>';
  let d = null; try { d = await A.api('/api/admin/imagelab?' + new URLSearchParams({ kind: f.kind, status: f.status, subject: f.subject, offset: f.offset })); } catch (e) { if (onTab()) $('#main').innerHTML = `<div class="empty">${A.esc(e.message)}</div>`; return; }
  if (!onTab()) return;
  if (quiet && $('#ila-root input:focus, #ila-root select:focus')) return;        // do not redraw under the admin's typing
  D = d; if (!sel || !d.figures.some((x) => x.chunk_id === sel)) sel = d.figures[0]?.chunk_id || null;
  draw();
  clearTimeout(timer); if (d.summary.job.running || d.summary.pending) timer = setTimeout(() => { if ($('#ila-root') && onTab()) renderImageLab(A, true); }, 20000);
}
function draw() {
  const e = A.esc, d = D, c = d.counts, s = d.summary, m = d.figures.find((x) => x.chunk_id === sel);
  const chip = (val, label) => `<button class="mqa-chip ${f.status === val ? 'on' : ''}" data-ila-status="${val}">${label}</button>`;
  const pages = Math.max(1, Math.ceil(d.total / 8)), page = Math.floor(d.offset / 8) + 1;
  $('#main').innerHTML = `<div id="ila-root">
    <div class="pl-head"><span class="pl-ico">${ICON.organise}</span><div class="pl-ttl"><small>Stage 5 · Check and verify</small><h3>Image analysis</h3></div>
      <button class="pl-ibtn" data-ila="info" aria-label="What is this page?">${ICON.info}<span>What is this?</span></button>
      ${s.pending ? `<span class="mqa-job">${gear(`${A.num(s.read)} figures analysed, ${A.num(s.pending)} to go. It runs by itself.`)}</span>` : `<span class="muted sm">All ${A.num(s.read)} figures analysed.</span>`}
      <span class="pl-nav"><button class="small" data-pl-go="check">← Check and verify</button></span></div>
    <div class="mqa-bar">${chip('usable', `Ready to ask, waiting for you · ${A.num(c.usable)}`)}${chip('approved', `Approved · ${A.num(c.approved)}`)}${chip('unusable', `Cannot be asked · ${A.num(c.unusable)}`)}${chip('rejected', `Rejected · ${A.num(c.rejected)}`)}<i></i>
      <select data-ila-kind aria-label="Kind of image"><option value="">All kinds</option>${Object.entries(d.kind_names).filter(([k]) => d.kinds[k]).map(([k, v]) => `<option value="${k}" ${k === f.kind ? 'selected' : ''}>${e(v)} · ${A.num(d.kinds[k])}</option>`).join('')}</select>
      <select data-ila-sub aria-label="Subject"><option value="">All subjects</option>${d.subjects.map((x) => `<option ${x === f.subject ? 'selected' : ''}>${e(x)}</option>`).join('')}</select>
      <span class="sr-pager"><button class="small" data-ila="prev" ${page <= 1 ? 'disabled' : ''}>←</button><span class="muted sm">${d.total ? `${page} of ${A.num(pages)}` : '0'}</span><button class="small" data-ila="nextp" ${page >= pages ? 'disabled' : ''}>→</button></span></div>
    ${!d.figures.length ? `<div class="empty">${s.read ? 'Nothing here with these filters.' : 'No figure has been analysed yet. It starts by itself a couple of minutes after the app starts.'}</div>` : `
    <div class="mqa-two ila-two"><div class="ila-thumbs">${d.figures.map((x) => `<button class="ila-thumb ${x.chunk_id === sel ? 'on' : ''}" data-ila-open="${x.chunk_id}" title="${e(x.key || x.caption || 'No caption')}"><img src="${e(x.image)}" alt="" loading="lazy"><small>${e(x.kind_name)}</small></button>`).join('')}</div>
      ${m ? `<div class="mqa-view ila-view"><div class="ila-img"><img src="${e(m.image)}" alt="The figure being checked"><small class="muted">${e(m.doc.replace(/_/g, ' ').slice(0, 60))}, ${e(m.loc)} · ${m.stats.w || '?'}×${m.stats.h || '?'}${m.stats.grey ? ' · greyscale' : ' · colour'}</small></div>
        <div class="ila-form">
          <label>Kind of image <small class="muted">read from the pixels by the analyser</small><select id="ila-kind">${Object.entries(d.kind_names).map(([k, v]) => `<option value="${k}" ${k === m.kind ? 'selected' : ''}>${e(v)}</option>`).join('')}</select></label>
          <label>What it shows <small class="muted">the book’s caption without its number; this is the right answer students must pick</small><input id="ila-key" type="text" value="${e(m.key)}" placeholder="No usable caption: type what the figure shows to make it askable"></label>
          <div class="ila-row"><span>The book’s caption</span><p>${e(m.caption) || '<span class="muted">This figure has no caption in the book.</span>'}</p></div>
          <div class="ila-row"><span>The analyser saw</span><p>${e(m.shows) || '–'}${m.region ? ` <small class="muted">(${e(m.region)})</small>` : ''}</p></div>
          <div class="ila-row"><span>Features <small class="muted">ticked ones may be asked</small></span><div class="ila-feats">${m.features.map((x, i) => `<label class="${x.book ? 'in' : ''}"><input type="checkbox" data-ila-feat="${i}" ${x.book ? 'checked' : ''}> ${e(x.t)} <small>${x.book ? 'the book says it too' : 'analyser only'}</small></label>`).join('') || '<span class="muted sm">None read.</span>'}</div></div>
          ${m.stats.scan && m.stats.scan.task ? `<div class="ila-row ila-scan"><span>Chest X-ray model <small class="muted">a second opinion for you; a research model, not a diagnosis</small></span><p>${(m.stats.scan.findings || []).slice(0, 5).map((x) => `<b class="${x.p >= 0.62 ? 'hi' : ''}">${e(x.name)} ${Math.round(x.p * 100)}%</b>`).join(' ') || e(m.stats.scan.error || 'No finding')}</p></div>` : m.stats.scan && m.kind === 'radiograph' ? `<p class="muted sm">${e(m.stats.scan.note)}</p>` : ''}
          ${m.error ? `<p class="warnc sm">Could not be read: ${e(m.error)}</p>` : ''}
          <div class="mqa-acts">${m.status !== 'approved' ? `<button class="primary small" data-ila="approve">${ICON.ok} Save and approve</button>` : `<span class="okc sm">Approved by ${e(m.reviewer)}</span><button class="small" data-ila="unapprove">Withdraw</button>`}
            <button class="small" data-ila="save">Save changes</button><button class="small" data-ila="again">Read again</button>${m.status === 'rejected' ? '<button class="small" data-ila="unreject">Use it again</button>' : '<button class="small danger" data-ila="reject">Reject: never ask</button>'}</div></div></div>` : ''}</div>`}</div>`;
}
function form(m) {
  const feats = m.features.map((x, i) => ({ t: x.t, book: !!$(`[data-ila-feat="${i}"]`)?.checked }));
  return { kind: $('#ila-kind').value, key: $('#ila-key').value, features: feats };
}
document.addEventListener('click', async (ev) => {
  if (!ev.target.closest('#ila-root, #ila-dlg') || !A) return;
  const m = D?.figures.find((x) => x.chunk_id === sel);
  const save = async (json, msg) => { await A.api('/api/admin/imagelab/' + m.chunk_id, { json }); A.toast(msg); return renderImageLab(A); };
  try {
    const o = ev.target.closest('[data-ila-open]'); if (o) { sel = +o.dataset.ilaOpen; return draw(); }
    const c = ev.target.closest('[data-ila-status]'); if (c) { f.status = c.dataset.ilaStatus; f.offset = 0; sel = null; return renderImageLab(A); }
    const b = ev.target.closest('[data-ila]'); if (!b) return;
    const a = b.dataset.ila;
    if (a === 'info') { let d = $('#ila-dlg'); if (!d) { d = document.createElement('dialog'); d.id = 'ila-dlg'; d.className = 'pl-dialog'; document.body.append(d); d.addEventListener('click', (e) => { if (e.target === d || e.target.closest('[data-pl-close]')) d.close(); }); }
      d.innerHTML = `<div class="pl-dbox"><div class="pl-dhead">${ICON.info}<h3>${INFO[0]}</h3></div>${INFO[1].map((p) => `<p>${p}</p>`).join('')}<div class="pl-dfoot"><button class="primary" data-pl-close autofocus>Got it</button></div></div>`; return d.showModal(); }
    if (a === 'prev') { f.offset = Math.max(0, f.offset - 8); sel = null; return renderImageLab(A); }
    if (a === 'nextp') { f.offset += 8; sel = null; return renderImageLab(A); }
    if (!m) return;
    if (a === 'approve') { const who = A.who(); if (!who) return; return save({ ...form(m), status: 'approved', reviewer: who }, 'Approved. It is asked first, and students see it was checked by you.'); }
    if (a === 'save') return save(form(m), 'Saved.');
    if (a === 'unapprove') return save({ status: 'draft' }, 'Approval withdrawn.');
    if (a === 'reject') return save({ status: 'rejected' }, 'Rejected. Students will not get this figure.');
    if (a === 'unreject') return save({ status: 'draft' }, 'It can be asked again.');
    if (a === 'again') { b.disabled = true; A.toast('Reading the figure again. About 20 seconds.'); await A.api(`/api/admin/imagelab/${m.chunk_id}/again`, { method: 'POST' }); return renderImageLab(A); }
  } catch (e) { A.toast(e.message, true); }
});
document.addEventListener('change', (ev) => {
  if (ev.target.matches?.('[data-ila-kind]')) { f.kind = ev.target.value; f.offset = 0; sel = null; renderImageLab(A); }
  if (ev.target.matches?.('[data-ila-sub]')) { f.subject = ev.target.value; f.offset = 0; sel = null; renderImageLab(A); }
});
