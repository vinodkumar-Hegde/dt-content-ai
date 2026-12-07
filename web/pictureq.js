// Picture questions: a labelled figure from the verified books with one label covered. Drawn inside "My learning".
let H = null, P = null, subs = null, subject = '';
const $ = (s, r = document) => r.querySelector(s);
const post = async (path, json) => (await H.api(path, { json })).json();

export async function renderPictures(box, helpers) {
  H = helpers;
  if (!subs) { box.innerHTML = '<p class="muted">Finding labelled figures in your books…</p>'; try { subs = await H.getJSON('/api/picture/subjects'); } catch (e) { box.innerHTML = `<p class="muted">${H.esc(e.message)}</p>`; return; } }
  if (!subs.length) { box.innerHTML = '<div class="tu-panel"><span class="pt-kind">Picture questions</span><p class="muted">None of your verified books has figures with readable labels yet.</p></div>'; return; }
  if (!subject) subject = subs[0].subject;
  if (!P) return next(box);
  draw(box);
}
async function next(box) {
  box = box || ($('#path-page .pic-body') || $('#path-page .tu-tab'));
  try { P = { q: await post('/api/picture/next', { owner: H.sid, subject }), fb: null, picked: null }; } catch (e) { box.innerHTML = `<div class="tu-panel"><p class="tu-warn">${H.esc(e.message)}</p></div>`; return; }
  draw(box);
}
function draw(box) {
  box = box || ($('#path-page .pic-body') || $('#path-page .tu-tab')); if (!box || !P) return;
  const e = H.esc, q = P.q, f = P.fb, st = (f || q).stats, b = q.box;
  // the cover sits exactly on the printed label; after answering it is removed and the label is outlined instead
  const mark = f ? `<span class="pq-mark shown" style="left:${b.x * 100}%;top:${b.y * 100}%;width:${b.w * 100}%;height:${b.h * 100}%"></span>`
    : `<span class="pq-mark" style="left:${(b.x - 0.008) * 100}%;top:${(b.y - 0.008) * 100}%;width:${(b.w + 0.016) * 100}%;height:${(b.h + 0.016) * 100}%">?</span>`;
  box.innerHTML = `<div class="tu-panel pq">
    <div class="pq-head"><span class="pt-kind">Picture question</span><select id="pq-sub">${subs.map((s) => `<option ${s.subject === subject ? 'selected' : ''} value="${e(s.subject)}">${e(s.subject)} · ${s.figures} figures</option>`).join('')}</select>
      <small class="muted">${st.answered ? `${st.right} of ${st.answered} right so far` : 'From the labelled figures in your verified books'}</small></div>
    <div class="pq-two"><div class="pq-figwrap"><div class="pq-fig"><img src="${e(q.image)}" alt="A labelled figure with one label covered">${mark}</div></div>
      <div class="pq-side"><p class="pt-stem">Which label is covered by the <b>?</b> on this figure?</p>
        <div class="pt-opts">${q.options.map((o) => { let c = ''; if (f) c = o[0] === f.answer ? 'right' : o[0] === P.picked ? 'wrong' : 'dim'; return `<button class="pt-opt ${c}" data-pq-pick="${e(o[0])}" ${f ? 'disabled' : ''}><i>${e(o[0])}</i><span>${e(o[1])}</span></button>`; }).join('')}</div>
        ${f ? `<div class="pt-fb ${f.ok ? 'ok' : 'no'}"><b>${f.ok ? 'Right' : P.picked === '?' ? 'It is: ' + e(f.label) : 'Not right: it is ' + e(f.label)}</b>${f.caption ? `<p>${e(f.caption)}</p>` : ''}<small class="muted">${e(q.source)}</small>
            <div class="pt-go" style="justify-content:flex-end"><button class="pt-btn" data-pq-next>Next picture</button></div></div>`
          : '<button class="pt-btn ghost pt-idk" data-pq-pick="?">I don’t know</button>'}</div></div></div>`;
}
export async function handleClick(ev) {
  if (!P || !ev.target.closest('.pq')) return false;
  const b = ev.target.closest('[data-pq-pick]');
  if (b && !P.fb && !P.busy) { P.busy = true; P.picked = b.dataset.pqPick; try { P.fb = await post('/api/picture/answer', { owner: H.sid, token: P.q.token, pick: P.picked }); } catch (e) { H.toast(e.message, true); P.picked = null; } P.busy = false; draw(); return true; }
  if (ev.target.closest('[data-pq-next]')) { await next(); return true; }
  return false;
}
document.addEventListener('change', (ev) => { if (ev.target.id === 'pq-sub') { subject = ev.target.value; next(); } });
