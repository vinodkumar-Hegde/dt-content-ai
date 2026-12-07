// "Read the image": a real figure from the verified books (scan, microscopy, clinical photo, tracing, diagram) with its caption hidden.
// Up to three steps on the same image: recognise it, look closer, apply it. Drawn inside My learning → Picture questions.
let H = null, Q = null, subject = '', kind = '', turn = 0, busy = false;
const $ = (s, r = document) => r.querySelector(s);
const post = async (path, json) => (await H.api(path, { json })).json();
const where = () => $('#path-page .pic-body') || $('#path-page .tu-tab');
const STEP = { recognise: ['Recognise', 'Which description fits?'], notice: ['Look closer', 'What can be seen?'], apply: ['Apply it', 'An exam question on the same thing'] };

export async function renderImages(box, helpers) {
  H = helpers;
  if (!Q) return next(box);
  draw(box);
}
async function next(box) {
  box = box || where(); if (!box) return;
  const mine = ++turn;
  box.innerHTML = '<div class="tu-panel il"><p class="muted">Choosing an image from your books…</p></div>';
  let q = null, err = '';
  try { q = await post('/api/imagelab/next', { owner: H.sid, subject, kind }); } catch (e) { err = e.message; }
  if (mine !== turn) return;
  if (!q) { Q = null; (where() || box).innerHTML = `<div class="tu-panel il"><span class="pt-kind">Read the image</span><p class="tu-warn">${H.esc(err)}</p>${kind ? '<div class="pt-go"><button class="pt-btn ghost" data-il-kind="">Try all kinds of image</button></div>' : ''}</div>`; return; }
  Q = q; subject = q.subject;
  draw();
}
function draw(box) {
  box = box || where(); if (!box || !Q) return;
  const e = H.esc, q = Q, st = q.stats, last = q.results[q.results.length - 1];
  const sub = q.subjects.find((s) => s.subject === subject) || { kinds: {} };
  const kinds = Object.entries(sub.kinds).filter(([, n]) => n >= 4);
  const dots = q.plan.map((t, i) => { const r = q.results[i]; return `<span class="${r ? (r.ok ? 'ok' : 'no') : i === q.at ? 'on' : ''}"><i>${r ? (r.ok ? '✓' : '✕') : i + 1}</i>${STEP[t][0]}</span>`; }).join('');
  const opts = (s, r) => `<div class="pt-opts">${s.options.map((o) => { let c = ''; if (r) c = o[0] === r.answer ? 'right' : o[0] === r.pick ? 'wrong' : 'dim'; return `<button class="pt-opt ${c}" data-il-pick="${e(o[0])}" ${r ? 'disabled' : ''}><i>${e(o[0])}</i><span>${e(o[1])}</span></button>`; }).join('')}</div>`;
  const fb = last ? `<div class="pt-fb ${last.ok ? 'ok' : 'no'}"><b>${last.ok ? 'Right' : last.pick === '?' ? 'The answer' : 'Not right'}: ${e(last.right)}</b>${last.why ? `<p>${e(last.why)}</p>` : ''}</div>` : '';
  const side = q.done
    ? `<div class="il-end"><b>${q.results.filter((r) => r.ok).length} of ${q.n} steps right on this image</b>
        ${q.results.map((r) => `<p class="${r.ok ? 'okc' : 'noc'}"><i>${r.ok ? '✓' : '✕'}</i> <span>${STEP[r.type][0]}:</span> ${e(r.right)}</p>`).join('')}
        ${q.notice && q.notice.length ? `<p class="muted il-note"><span>What to notice:</span> ${q.notice.map((x) => e(x)).join(' · ')}</p>` : ''}</div>
       ${last && last.why ? `<details class="tu-src"><summary>Why, for the exam question</summary><p>${e(last.why)}</p></details>` : ''}
       <div class="pt-go"><button class="pt-btn" data-il-next>Next image</button></div>`
    : `${q.at && last ? fb : ''}<p class="il-ask"><small>Step ${q.at + 1} of ${q.n} · ${STEP[q.step.type][1]}</small>${e(q.step.ask)}</p>${opts(q.step)}
       <button class="pt-btn ghost pt-idk" data-il-pick="?">I don’t know</button>`;
  box.innerHTML = `<div class="tu-panel il">
    <div class="pq-head"><span class="pt-kind">Read the image</span>
      <select id="il-sub" aria-label="Subject">${q.subjects.map((s) => `<option ${s.subject === subject ? 'selected' : ''} value="${e(s.subject)}">${e(s.subject)} · ${s.figures} images</option>`).join('')}</select>
      <select id="il-kind" aria-label="Kind of image"><option value="">All kinds of image</option>${kinds.map(([k, n]) => `<option value="${k}" ${k === kind ? 'selected' : ''}>${e(KN[k] || k)} · ${n}</option>`).join('')}</select>
      <small class="muted">${st.steps ? `${st.right} of ${st.steps} steps right so far` : 'Real figures from your verified books, caption hidden'}</small></div>
    <div class="il-dots">${dots}</div>
    <div class="pq-two"><div class="pq-figwrap il-fig"><img src="${e(q.image)}" alt="A figure from a textbook with its caption hidden">
        <small class="il-tag">${e(q.kind_name)}</small>${q.caption ? `<p class="il-cap">${e(q.caption)}<br><small class="muted">${e(q.source || '')}</small></p>` : ''}</div>
      <div class="pq-side">${side}<small class="muted">${q.checked ? 'Checked by ' + e(q.reviewer) + '.' : 'The image and every answer are from your verified books. A teacher has not yet checked how the app read this image.'}</small></div></div></div>`;
}
const KN = { radiograph: 'X-ray', ct_or_mri: 'CT or MRI', ultrasound: 'Ultrasound', histology: 'Microscopy', clinical_photo: 'Clinical photo', gross_specimen: 'Specimen', ecg_or_trace: 'ECG or tracing', endoscopy_or_fundus: 'Endoscopy or fundus', diagram: 'Diagram' };
export async function handleClick(ev) {
  if (!ev.target.closest('.il')) return false;
  const k = ev.target.closest('[data-il-kind]'); if (k) { kind = k.dataset.ilKind; Q = null; await next(); return true; }
  if (!Q) return false;
  if (ev.target.closest('[data-il-next]')) { await next(); return true; }
  const b = ev.target.closest('[data-il-pick]');
  if (b && !Q.done && !busy) { busy = true; try { Q = await post('/api/imagelab/answer', { owner: H.sid, token: Q.token, pick: b.dataset.ilPick }); } catch (e) { H.toast(e.message, true); } busy = false; draw(); return true; }
  return false;
}
document.addEventListener('change', (ev) => {
  if (ev.target.id === 'il-sub') { subject = ev.target.value; kind = ''; Q = null; next(); }
  if (ev.target.id === 'il-kind') { kind = ev.target.value; Q = null; next(); }
});
