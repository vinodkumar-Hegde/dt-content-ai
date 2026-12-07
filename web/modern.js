// The modern layer: loaded after the app. It adds no new data of its own; it reads the same APIs the rest of the app uses.
//  1. calm layout: an empty chat does not take a third of the page; on a content page it folds away until a question is asked
//  2. Home "Today": a previous-year question with its solution, a formula, and the subjects, ready without asking
const app = document.getElementById('app');
const esc = (s) => String(s ?? '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));

// ---- 1. calm layout
{
  const tg = document.getElementById('chat-toggle');
  if (app && tg) {
    let manual = false, auto = false;
    tg.addEventListener('click', (e) => { if (e.isTrusted) { manual = true; auto = false; app.classList.remove('chat-auto'); } });
    const calm = () => {
      if (manual) return;
      const empty = !app.classList.contains('has-chat'), home = app.classList.contains('is-home'), off = app.classList.contains('chat-off');
      if (!home && empty && !off) { app.classList.add('chat-off', 'chat-auto'); auto = true; }
      else if (auto && (home || !empty) && off) { app.classList.remove('chat-off', 'chat-auto'); auto = false; }
    };
    new MutationObserver(calm).observe(app, { attributes: true, attributeFilter: ['class'] });
    document.getElementById('chat-fab')?.addEventListener('click', () => { manual = true; app.classList.remove('chat-auto'); });
    calm();
  }
}

// ---- 2. Home: Today
{
  const day = Math.floor(Date.now() / 864e5);
  let data = null;
  const load = async () => {
    if (data) return data;
    try {
      const head = await (await fetch('/api/pyq?limit=1')).json();
      const q = head.total ? (await (await fetch(`/api/pyq?limit=1&offset=${(day * 7919) % head.total}`)).json()).items[0] : null;
      const list = await (await fetch('/api/formulas')).json();
      data = { q, f: Array.isArray(list) && list.length ? list[day % list.length] : null, subjects: head.subjects || [] };
    } catch { data = { q: null, f: null, subjects: [] }; }
    return data;
  };
  const build = async () => {
    const foot = document.getElementById('chat-foot');
    if (!foot || foot.querySelector('.today')) return;
    const d = await load();
    if (foot.querySelector('.today')) return;
    const q = d.q, f = d.f, el = document.createElement('section');
    el.className = 'today';
    el.innerHTML = '<div class="td-grid">'
      + (q ? `<article class="td-card td-q"><header><span>Question of the day</span><em>${esc(q.subject)}</em></header><p>${esc(q.stem)}</p>
          <div class="td-opts">${q.options.map(([k, t]) => `<button type="button" data-k="${esc(k)}"><b>${esc(k)}</b><span>${esc(t)}</span></button>`).join('')}</div>
          <div class="td-sol" hidden><b>Answer ${esc(q.answer)}</b><p>${esc(String(q.explanation || '').replace(/\s+/g, ' ').slice(0, 420))}</p></div></article>` : '')
      + (f ? `<article class="td-card td-f"><header><span>Formula of the day</span><em>${esc(f.subject)}</em></header><h4>${esc(f.name)}</h4><code>${esc(f.formula)}</code><p>${esc(f.normal || f.say || '')}</p></article>` : '')
      + '</div>'
      + (d.subjects.length ? `<div class="td-subj"><span>Previous-year questions</span>${d.subjects.slice(0, 12).map((s) => `<button type="button" data-subj="${esc(s.subject)}">${esc(s.subject)}</button>`).join('')}</div>` : '');
    el.addEventListener('click', (e) => {
      const o = e.target.closest('.td-opts button');
      if (o && q) {
        const card = o.closest('.td-q');
        card.querySelectorAll('.td-opts button').forEach((b) => { b.disabled = true; b.classList.toggle('ok', b.dataset.k === q.answer); });
        if (o.dataset.k !== q.answer) o.classList.add('bad');
        card.querySelector('.td-sol').hidden = false;
      }
      const s = e.target.closest('[data-subj]');
      if (s) { const inp = document.getElementById('ask-input'); if (inp) { inp.value = 'Previous-year questions on ' + s.dataset.subj; inp.focus(); } }
    });
    foot.append(el);
  };
  build();
}
