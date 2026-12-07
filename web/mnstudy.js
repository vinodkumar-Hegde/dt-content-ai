// Interactive mnemonics: a grid you can filter by subject and by what you still need to revise, and a study view per mnemonic
// with three ways to learn it: Learn (tap to reveal), Recall (think first, then check yourself) and Quiz (multiple choice).
// Your progress (best score, mastered) is kept in this browser only.
import { ICONS } from '/static/mapview.js';
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const KEY = 'mn-progress';
const prog = () => { try { return JSON.parse(localStorage.getItem(KEY) || '{}'); } catch { return {}; } };
const setProg = (id, patch) => { const p = prog(); p[id] = { ...(p[id] || {}), ...patch }; try { localStorage.setItem(KEY, JSON.stringify(p)); } catch {} };
const shuffle = (a) => { a = [...a]; for (let i = a.length - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [a[i], a[j]] = [a[j], a[i]]; } return a; };
const $ = (s, r = document) => r.querySelector(s);
const ICON_OF = { Anatomy: 'bone', Physiology: 'heart', Biochemistry: 'flask', Pathology: 'microscope', Pharmacology: 'pill', Microbiology: 'bug', Medicine: 'stethoscope', Surgery: 'scalpel',
  'Obstetrics & Gynaecology': 'pregnant', Paediatrics: 'baby', Dermatology: 'cell', Orthopaedics: 'bone', Psychiatry: 'brain', Ophthalmology: 'eye', ENT: 'ear', Radiology: 'xray', 'Forensic Medicine': 'doc', 'Community Medicine': 'shield', Anaesthesia: 'syringe' };
const icon = (sub, size = 30) => `<svg viewBox="0 0 24 24" width="${size}" height="${size}" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="${ICONS[ICON_OF[sub] || 'doc']}"/></svg>`;
// a row of letter tiles: the first letter of each thing to remember, so a mnemonic is seen as a shape, not read as a paragraph
const tiles = (m, max = 12) => `<span class="mn-tiles">${m.items.slice(0, max).map(([k], i) => `<i style="--d:${i}">${esc((k.match(/[A-Za-z0-9]/) || [''])[0].toUpperCase())}</i>`).join('')}${m.items.length > max ? `<b>+${m.items.length - max}</b>` : ''}</span>`;
const PAL = ['#2f7f79', '#3d6fb5', '#9a6a2a', '#7a5aa6', '#b5546a', '#4f8a3c', '#1f7f9a', '#a8602f'];
const col = (sub) => PAL[[...String(sub)].reduce((n, c) => n + c.charCodeAt(0), 0) % PAL.length];
// the phrase with the letters that spell the answer picked out in the subject colour, so the link between phrase and items is visible
function hl(m) {
  const words = String(m.phrase).split(/\s+/).filter(Boolean), init = (w) => (w.replace(/[^A-Za-z0-9]/g, '')[0] || '').toLowerCase();
  const keys = m.items.map(([k]) => (k[0] || '').toLowerCase());
  if (words.length > 1 && words.length === keys.length && words.every((w, i) => init(w) === keys[i])) {
    return words.map((w) => { const j = w.search(/[A-Za-z0-9]/); return `${esc(w.slice(0, j))}<em>${esc(w[j])}</em>${esc(w.slice(j + 1))}`; }).join(' ');
  }
  if (words.length === 1 && /^[A-Za-z0-9.]+$/.test(words[0]) && words[0].replace(/\./g, '').length >= 3) return `<em>${esc(words[0])}</em>`;
  return esc(m.phrase);
}

export function initMnemonics({ getJSON, toast }) {
  const st = { subject: '', q: '', f: 'all', items: [], all: [], subjects: [], timer: 0 };
  const view = () => $('#v-mnemonics');

  async function load() {
    try {
      const r = await getJSON(`/api/mnemonics?q=${encodeURIComponent(st.q)}`);
      st.every = r.items; draw();
    } catch (e) { toast(e.message, true); }
  }
  const inSubject = () => (st.subject ? st.every.filter((m) => m.subject === st.subject) : st.every);
  const shown = () => inSubject().filter((m) => st.f === 'all' || (st.f === 'done') === !!prog()[m.id]?.mastered);
  st.all = []; st.every = [];
  const card = (m, P) => { const p = P[m.id] || {};
    return `<button class="mn-card ${p.mastered ? 'done' : ''}" data-open="${m.id}" style="--c:${col(m.subject)}">${tiles(m, 10)}<span class="mn-title">${esc(m.title)}</span>
      <span class="mn-foot"><span>${m.items.length} to remember</span><span class="mn-badge">${p.mastered ? '✓ Mastered' : p.best != null ? `Best ${p.best}%` : ''}</span></span></button>`; };
  function draw() {
    const P = prog(), every = st.every, bySub = {};
    every.forEach((m) => (bySub[m.subject] ||= []).push(m));
    st.all = shown();   // what the study view steps through
    const feat = !st.q && !st.subject && every.length ? every[Math.floor(Date.now() / 864e5) % every.length] : null;
    $('#mn-feature').innerHTML = feat ? `<div class="mn-fe" style="--c:${col(feat.subject)}">${tiles(feat, 10)}<div><span class="mn-meta"><i></i>Today's mnemonic · ${esc(feat.subject)}</span><h3>${esc(feat.title)}</h3></div><button data-open="${feat.id}">Try it</button></div>` : '';
    if (!st.subject && !st.q) {                                       // landing: one tile per subject
      $('#mn-subj').innerHTML = ''; $('#mn-filter').innerHTML = '';
      $('#mn-list').className = 'mn-subjects';
      $('#mn-list').innerHTML = Object.entries(bySub).sort().map(([sub, ms]) => { const d = ms.filter((m) => P[m.id]?.mastered).length;
        return `<button class="mn-sub" data-ms="${esc(sub)}" style="--c:${col(sub)}"><span class="mn-ico">${icon(sub)}</span><span class="mn-sn">${esc(sub)}</span><span class="mn-sc">${ms.length} mnemonic${ms.length === 1 ? '' : 's'}</span><span class="mn-bar"><i style="width:${Math.round((d / ms.length) * 100)}%"></i></span></button>`; }).join('') || '<div class="muted">No mnemonics yet.</div>';
      return;
    }
    const list = shown(), done = inSubject().filter((m) => P[m.id]?.mastered).length;
    $('#mn-subj').innerHTML = st.subject ? `<button class="mn-back" data-ms="">‹ All subjects</button><span class="mn-crumb" style="--c:${col(st.subject)}"><span class="mn-ico sm">${icon(st.subject, 22)}</span>${esc(st.subject)}</span>` : `<button class="mn-back" data-clear>‹ Clear search</button>`;
    $('#mn-filter').innerHTML = `<div class="mn-seg" role="group" aria-label="Show">${[['all', 'All'], ['todo', 'To revise'], ['done', 'Mastered']].map(([k, l]) => `<button data-mf="${k}" class="${st.f === k ? 'on' : ''}">${l}</button>`).join('')}</div>
      <span class="mn-score">${done} of ${inSubject().length} mastered</span><button class="mn-quizall" data-quizall ${list.length ? '' : 'disabled'}>Quiz me</button>`;
    const groups = {}; list.forEach((m) => ((groups[st.subject ? m.topic || 'General' : m.subject] ||= []).push(m)));   // subject > topic
    $('#mn-list').className = 'mn-groups';
    $('#mn-list').innerHTML = Object.entries(groups).map(([g, ms]) => `<section><h4>${esc(g)}<small>${ms.length}</small></h4><div class="mn-list">${ms.map((m) => card(m, P)).join('')}</div></section>`).join('') || '<div class="muted">Nothing here. Try another filter.</div>';
  }

  // ---------------- study view
  let cur = null;   // { m, mode, shownSet, qs, qi, score, rc }
  const overlay = () => $('#mn-study');
  function openStudy(id, mode = 'learn') {
    const m = st.all.find((x) => x.id === +id); if (!m) return;
    cur = { m, mode, seen: new Set(), qs: null, qi: 0, score: 0, rc: 0, got: 0, shown: false };
    overlay().hidden = false; document.body.classList.add('mn-lock'); drawStudy();
  }
  const close = () => { overlay().hidden = true; document.body.classList.remove('mn-lock'); cur = null; draw(); };
  const step = (d) => { const l = shown(), i = l.findIndex((x) => x.id === cur.m.id); const n = l[(i + d + l.length) % l.length]; if (n) openStudy(n.id, cur.mode === 'quiz' ? 'learn' : cur.mode); };

  function frame(body) {
    const m = cur.m, P = prog()[m.id] || {};
    overlay().innerHTML = `<div class="mn-sheet" role="dialog" aria-label="${esc(m.title)}">
      <header><div><span class="mn-meta">${esc(m.subject)}${m.topic ? ' · ' + esc(m.topic) : ''}</span><h3>${esc(m.title)}</h3></div>
        <div class="mn-nav"><button data-act="prev" aria-label="Previous mnemonic">‹</button><button data-act="next" aria-label="Next mnemonic">›</button><button data-act="close" aria-label="Close">✕</button></div></header>
      <div class="mn-modes" role="tablist">${[['learn', 'Learn'], ['recall', 'Recall'], ['quiz', 'Quiz']].map(([k, l]) => `<button role="tab" data-mode="${k}" class="${cur.mode === k ? 'on' : ''}">${l}</button>`).join('')}
        <span class="mn-best">${P.mastered ? '✓ Mastered' : P.best != null ? 'Best ' + P.best + '%' : ''}</span></div>
      <div class="mn-body">${body}</div>${m.note ? `<p class="mn-note">${esc(m.note)}</p>` : ''}</div>`;
  }
  function drawStudy() {
    if (!cur) return;
    const m = cur.m;
    if (cur.mode === 'learn') {
      frame(`${tiles(m, 14)}<p class="mn-fphrase big">${hl(m)}</p><p class="mn-hint">Tap a line to see what it stands for.</p>
        <ol class="mn-rows">${m.items.map(([k, t], i) => `<li class="${cur.seen.has(i) ? 'on' : ''}" data-i="${i}" tabindex="0"><b>${esc(k)}</b><span>${esc(t)}</span></li>`).join('')}</ol>
        <div class="mn-actions"><button data-act="revealall">Show all</button><button data-act="hideall">Hide all</button><button class="go" data-mode="recall">Test myself</button></div>`);
    } else if (cur.mode === 'recall') {
      if (cur.rc >= m.items.length) {
        const pct = Math.round((cur.got / m.items.length) * 100); setProg(m.id, { best: Math.max(prog()[m.id]?.best || 0, pct), ...(pct === 100 ? { mastered: true } : {}) });
        return frame(`<div class="mn-end"><div class="mn-big">${cur.got} of ${m.items.length}</div><p>${pct === 100 ? 'Every item recalled. Marked as mastered.' : 'Go over the ones you missed, then try again.'}</p>
          <div class="mn-actions"><button data-act="again">Try again</button><button class="go" data-mode="quiz">Take the quiz</button></div></div>`);
      }
      const [k, t] = m.items[cur.rc];
      frame(`<div class="mn-seg-bar">${m.items.map((_, i) => `<i class="${i < cur.rc ? 'on' : i === cur.rc ? 'now' : ''}"></i>`).join('')}</div>
        <div class="mn-rc"><span class="mn-hint">Item ${cur.rc + 1} of ${m.items.length} · “${esc(m.phrase)}”</span><div class="mn-key">${esc(k)}</div>
        ${cur.shown ? `<div class="mn-ans">${esc(t)}</div><div class="mn-actions"><button data-act="again1">Not yet</button><button class="go" data-act="got">Got it</button></div>` : `<p class="mn-hint">What does it stand for? Think first.</p><div class="mn-actions"><button class="go" data-act="show">Show answer</button></div>`}</div>`);
    } else {
      if (!cur.qs) cur.qs = makeQuiz([m], m.items.length);
      drawQuiz();
    }
  }

  // ---------------- quiz (one mnemonic, or a mixed set)
  function makeQuiz(list, n) {
    const pool = st.all.flatMap((x) => x.items.map(([, t]) => t));
    const picks = shuffle(list.flatMap((m) => m.items.map(([k, t], i) => ({ m, k, t, i })))).slice(0, n);
    return picks.map((p) => {
      const own = p.m.items.map((x) => x[1]).filter((t) => t !== p.t);
      const wrong = shuffle([...new Set([...shuffle(own).slice(0, 3), ...shuffle(pool).filter((t) => t !== p.t && !own.includes(t))])]).slice(0, 3);
      return { ...p, opts: shuffle([p.t, ...wrong]), picked: null };
    });
  }
  function drawQuiz() {
    const q = cur.qs[cur.qi], m = cur.m;
    if (!q) {
      const pct = Math.round((cur.score / cur.qs.length) * 100);
      if (!cur.mixed) setProg(m.id, { best: Math.max(prog()[m.id]?.best || 0, pct), ...(pct === 100 ? { mastered: true } : {}) });
      else for (const id of new Set(cur.qs.map((x) => x.m.id))) { const mine = cur.qs.filter((x) => x.m.id === id), okp = Math.round((mine.filter((x) => x.picked === x.t).length / mine.length) * 100); setProg(id, { best: Math.max(prog()[id]?.best || 0, okp), ...(okp === 100 ? { mastered: true } : {}) }); }
      const html = `<div class="mn-end"><div class="mn-big">${cur.score} of ${cur.qs.length}</div><p>${pct === 100 ? 'Perfect. Marked as mastered.' : pct >= 70 ? 'Good. A little more revision and it is yours.' : 'Open Learn and go through it once more.'}</p>
        <div class="mn-actions"><button data-act="again">Try again</button>${cur.mixed ? '' : '<button class="go" data-act="next">Next mnemonic</button>'}</div></div>`;
      return cur.mixed ? mixedFrame(html) : frame(html);
    }
    const body = `<div class="mn-seg-bar">${cur.qs.map((x, i) => `<i class="${x.picked == null ? (i === cur.qi ? 'now' : '') : x.picked === x.t ? 'on' : 'bad'}"></i>`).join('')}</div>
      <p class="mn-q"><span class="mn-hint">${esc(q.m.title)} · “${esc(q.m.phrase)}”</span>Item ${q.i + 1}: what does <b>${esc(q.k)}</b> stand for?</p>
      <div class="mn-opts">${q.opts.map((o, i) => `<button data-opt="${i}" class="${q.picked == null ? '' : o === q.t ? 'ok' : o === q.picked ? 'bad' : ''}" ${q.picked == null ? '' : 'disabled'}>${esc(o)}</button>`).join('')}</div>
      ${q.picked != null ? `<div class="mn-actions"><button class="go" data-act="qnext">${cur.qi + 1 === cur.qs.length ? 'See result' : 'Next'}</button></div>` : ''}`;
    cur.mixed ? mixedFrame(body) : frame(body);
  }
  function mixedFrame(body) {
    overlay().innerHTML = `<div class="mn-sheet" role="dialog" aria-label="Quiz"><header><div><span class="mn-meta">Mixed quiz</span><h3>${cur.qs.length} questions from your current list</h3></div><div class="mn-nav"><button data-act="close" aria-label="Close">✕</button></div></header><div class="mn-body">${body}</div></div>`;
  }
  function openMixed() {
    const l = shown(); if (!l.length) return;
    cur = { m: l[0], mixed: true, mode: 'quiz', qs: makeQuiz(l, Math.min(10, l.reduce((a, m) => a + m.items.length, 0))), qi: 0, score: 0, seen: new Set() };
    overlay().hidden = false; document.body.classList.add('mn-lock'); drawQuiz();
  }

  // ---------------- events
  const root = () => document.getElementById('v-mnemonics');
  const bind = () => {
    $('#mn-q').addEventListener('input', () => { clearTimeout(st.timer); st.q = $('#mn-q').value; st.timer = setTimeout(load, 250); });
    const pick = (e) => { const b = e.target.closest('[data-ms]'); if (b) { st.subject = b.dataset.ms; st.f = 'all'; draw(); } if (e.target.closest('[data-clear]')) { st.q = ''; $('#mn-q').value = ''; load(); } };
    $('#mn-subj').addEventListener('click', pick); $('#mn-list').addEventListener('click', pick); $('#mn-feature').addEventListener('click', (e) => { const c = e.target.closest('[data-open]'); if (c) openStudy(c.dataset.open); });
    $('#mn-filter').addEventListener('click', (e) => { const f = e.target.closest('[data-mf]'); if (f) { st.f = f.dataset.mf; draw(); } if (e.target.closest('[data-quizall]')) openMixed(); });
    $('#mn-list').addEventListener('click', (e) => { const c = e.target.closest('[data-open]'); if (c) openStudy(c.dataset.open); });
    overlay().addEventListener('click', (e) => {
      if (e.target === overlay()) return close();
      if (!cur) return;
      const md = e.target.closest('[data-mode]'), a = e.target.closest('[data-act]')?.dataset.act, i = e.target.closest('[data-i]'), o = e.target.closest('[data-opt]');
      if (md) { cur.mode = md.dataset.mode; cur.qs = null; cur.qi = 0; cur.score = 0; cur.rc = 0; cur.got = 0; cur.shown = false; return drawStudy(); }
      if (i && cur.mode === 'learn') { const k = +i.dataset.i; cur.seen.has(k) ? cur.seen.delete(k) : cur.seen.add(k); return drawStudy(); }
      if (o) { const q = cur.qs[cur.qi]; if (q.picked != null) return; q.picked = q.opts[+o.dataset.opt]; if (q.picked === q.t) cur.score++; return drawQuiz(); }
      switch (a) {
        case 'close': return close();
        case 'prev': return step(-1);
        case 'next': return cur.mixed ? close() : step(1);
        case 'revealall': cur.m.items.forEach((_, k) => cur.seen.add(k)); return drawStudy();
        case 'hideall': cur.seen.clear(); return drawStudy();
        case 'show': cur.shown = true; return drawStudy();
        case 'got': cur.got++; cur.rc++; cur.shown = false; return drawStudy();
        case 'again1': cur.rc++; cur.shown = false; return drawStudy();
        case 'qnext': cur.qi++; return drawQuiz();
        case 'again': Object.assign(cur, { qs: cur.mixed ? makeQuiz(shown(), cur.qs.length) : null, qi: 0, score: 0, rc: 0, got: 0, shown: false }); return cur.mixed ? drawQuiz() : drawStudy();
      }
    });
    document.addEventListener('keydown', (e) => {
      if (!cur || overlay().hidden) return;
      if (e.key === 'Escape') close();
      else if (e.key === 'ArrowRight' && !cur.mixed) step(1);
      else if (e.key === 'ArrowLeft' && !cur.mixed) step(-1);
      else if ((e.key === 'Enter' || e.key === ' ') && e.target.closest?.('li[data-i]')) { e.preventDefault(); e.target.click(); }
    });
  };
  bind();
  return load;
}
