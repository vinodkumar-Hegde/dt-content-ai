// The student's side of the teaching engine: help after an answer, a fresh follow-up question, the personal revision page, essay practice, and a direct doubt.
// It draws inside the "My path" page and never touches the open task there, so that task resumes exactly where it was.
import * as X from '/static/essayexam.js';
let H = null;                 // helpers from the app: { sid, getJSON, api, toast, esc }
let C = null;                 // the answered question help is about: { sid, qid, attempt, ok, question, answer }
let P = null;                 // the latest help reply
let F = null;                 // a fresh follow-up question in progress: { head, question, feedback, picked, from }
let R = { data: null, open: null, reveal: null };
let E = { rubric: null, result: null, list: [], busy: '' };
let D = { reply: null, busy: false };
let L = { task: null, menu: null, name: '', busy: false, reply: null };
const outBox = () => $('#tu-help') || $('#tu-doubt-out') || $('#tu-lesson-out');
const $ = (s, r = document) => r.querySelector(s);
const uid = () => 'k' + (crypto.randomUUID?.() || String(Math.random()).slice(2) + Date.now()).replace(/[^a-z0-9]/gi, '');
const when = (ts) => { const d = Math.round((ts - Date.now() / 1000) / 86400); return d <= 0 ? 'today' : d === 1 ? 'tomorrow' : `in ${d} days`; };
const post = async (path, json) => (await H.api(path, { json })).json();
export const setHelpers = (h) => { H = h; };

// ---- shared pieces
const cited = (text) => H.esc(text).replace(/\[(\d+)\]/g, '<sup class="tu-c">$1</sup>');
function sources(cites) {
  if (!cites?.length) return '';
  return `<details class="tu-src"><summary>Source: ${cites.map((c) => `${H.esc(c.doc.replace(/\.pdf$/i, '').replace(/_/g, ' ').slice(0, 46))}, ${H.esc(c.loc)}`).filter((v, i, a) => a.indexOf(v) === i).slice(0, 3).join(' · ')}</summary>
    ${cites.map((c) => `<p><b>${c.n}.</b> <i>${H.esc(c.doc.replace(/_/g, ' '))}, ${H.esc(c.loc)}</i><br>“${H.esc(c.quote)}”</p>`).join('')}</details>`;
}
function figure(f, hide) {
  if (!f) return '';
  const labels = (Array.isArray(f.labels) ? f.labels.map((l) => l.t || l.text || l) : String(f.labels || '').split(';')).map((l) => H.esc(String(l).trim())).filter(Boolean);   // the book's labels come as a list or as one line
  return `<figure class="tu-fig"><img src="${H.esc(f.image)}" alt="" loading="lazy"><figcaption>${H.esc(f.caption || '')} <small>${H.esc((f.doc || '').replace(/_/g, ' ').slice(0, 40))} ${H.esc(f.loc || '')}</small></figcaption>
    ${labels.length ? `<details ${hide ? '' : 'open'}><summary>${hide ? 'Reveal the labels printed in the book' : 'Labels printed in the book'} (${labels.length})</summary><ol>${labels.map((l) => `<li>${l}</li>`).join('')}</ol></details>` : ''}</figure>`;
}
const ACTION = { lesson: 'Lesson, from your books', answer: 'From your books', explain: 'Why this is the answer', compare: 'The difference between the two', prerequisite: 'First, what this rests on', image: 'Look at the figure', check: 'Noted', clarify: 'One question first', simpler: 'In simpler words', apply: 'Apply it' };

// ---- buttons under the feedback of an answered question (called by path.js)
export function feedbackButtons(ctx, isLast) {
  C = ctx; P = null; F = null;
  return `<div class="pt-go tu-row">
      <button class="pt-btn ghost" data-tu="mistake">${ctx.ok ? 'Explain this' : 'Explain my mistake'}</button>
      ${ctx.ok ? '<button class="pt-btn ghost" data-tu="guess">I guessed</button>' : ''}
      <button class="pt-btn ghost" data-tu="save-q">Save to revision</button>
      <button class="pt-btn" data-pt-next>${isLast ? 'Finish the task' : 'Next question'}</button></div>
    <div id="tu-help"></div>`;
}

async function ask(request, extra = {}) {
  const box = $('#tu-help'); if (!box) return;
  box.innerHTML = `<div class="tu-panel"><p class="muted">${request === 'mistake' && !C.ok ? 'One moment…' : 'Looking in your verified books…'}</p></div>`;
  try { P = await post('/api/teach/help', { owner: H.sid, key: uid(), request, sid: C?.sid || '', qid: C?.qid || 0, attempt: C?.attempt || 0, ...extra }); }
  catch (e) { box.innerHTML = `<div class="tu-panel"><p class="tu-warn">${H.esc(e.message)}</p></div>`; return; }
  drawHelp();
}

function nextActions(p) {
  const fu = p.followup || {}, b = [];
  if (p.action === 'clarify') return '';
  if (fu.available) b.push(`<button class="pt-btn" data-tu="fresh">${p.action === 'apply' ? 'Open the question' : 'Test myself: one new question on this'}</button>`);
  if (p.text && !p.abstained && p.action !== 'simpler' && p.action !== 'image' && p.action !== 'check' && p.action !== 'apply') b.push('<button class="pt-btn ghost" data-tu="simpler">Explain more simply</button>');
  if (C?.qid && p.action !== 'image') b.push('<button class="pt-btn ghost" data-tu="visual">Show a picture from my books</button>');
  b.push('<button class="pt-btn ghost" data-tu="save-h">Save to revision</button>');
  const note = fu.available ? (fu.reviewed ? '' : '<small class="muted">The fresh question comes from the question bank and has not yet been reviewed by faculty.</small>')
    : (fu.reason ? `<small class="muted">${H.esc(fu.reason)}${fu.transfer ? ' So whether you can apply this to a new question has not been checked yet.' : ''}</small>` : '');
  return `<div class="pt-go tu-row">${b.join('')}</div>${note}`;
}

function drawHelp() {
  const box = outBox(); if (!box || !P) return;
  const e = H.esc, p = P;
  if (F) return drawFresh(box);
  let body = '';
  if (p.action === 'clarify') {
    body = `<p>${e(p.text)}</p><div class="tu-pick">${p.options.map((o) => `<button class="pt-chip ${o[0] === p.picked ? 'mine' : ''}" data-tu-opt="${e(o[0])}"><b>${e(o[0])}</b> ${e(o[1])}${o[0] === p.picked ? ' <small>your answer</small>' : ''}</button>`).join('')}</div>
      <div class="pt-go tu-row"><button class="pt-btn" data-tu="compare" disabled>Explain the difference</button><button class="pt-btn ghost" data-tu="explain">Skip: just explain the answer</button></div>`;
  } else {
    body = `${p.compared ? `<p class="tu-cmp"><b>${e(p.compared[0])}</b> and <b>${e(p.compared[1])}</b></p>` : ''}${p.prerequisite ? `<p class="muted">This question rests on <b>${e(p.prerequisite.topic)}</b>, which is not yet marked as known for you.</p>` : ''}
      ${p.text ? `<p class="tu-text">${cited(p.text)}</p>` : ''}${p.supported ? `<p class="tu-text">${e(p.supported)}</p>` : ''}${p.note ? `<p class="tu-warn">${e(p.note)}</p>` : ''}
      ${(p.figures || []).map((f) => figure(f, p.action === 'image')).join('')}${sources(p.cites)}${nextActions(p)}`;
  }
  box.innerHTML = `<div class="tu-panel"><span class="pt-kind">${p.reasoned ? 'Reasoned step by step' : p.worked ? 'Worked out by calculation' : ACTION[p.action] || 'Help'}</span>${body}<div id="tu-save"></div></div>`;
}

// ---- a fresh question, answered beside the task
async function fresh(from) {
  try { const r = await post('/api/teach/followup', from); F = { head: r, question: r.question, feedback: null, picked: null, t0: Date.now(), from }; }
  catch (e) { return H.toast(e.message, true); }
  from.rev_id ? drawReveal() : drawHelp();
}
function drawFresh(box) {
  const e = H.esc, q = F.question, f = F.feedback;
  box.innerHTML = `<div class="tu-panel"><span class="pt-kind">Testing yourself · one new question on ${e(F.head.topic)}</span><small class="muted">This is extra: it checks the explanation worked. Your task is waiting where you left it.</small>${F.head.reviewed ? '' : '<small class="muted">From the question bank, not yet reviewed by faculty.</small>'}
    <p class="pt-stem">${e(q.stem)}</p><div class="pt-opts">${q.options.map((o) => { let c = ''; if (f) c = o[0] === f.answer ? 'right' : o[0] === F.picked ? 'wrong' : 'dim'; return `<button class="pt-opt ${c}" data-tu-fpick="${e(o[0])}" ${f ? 'disabled' : ''}><i>${e(o[0])}</i><span>${e(o[1])}</span></button>`; }).join('')}</div>
    ${f ? `<div class="pt-fb ${f.ok ? 'ok' : 'no'}"><b>${f.ok ? 'Right, on a question you had not seen.' : 'Not right this time.'}</b>${f.explanation ? `<p>${e(f.explanation).slice(0, 900)}</p><small class="muted">Explanation from the question bank.</small>` : ''}
      <div class="pt-go"><button class="pt-btn" data-tu="fresh-done">${F.from.rev_id ? 'Back to my revision' : C?.resumeLabel || 'Done'}</button></div></div>` : ''}</div>`;
}
async function freshPick(letter) {
  if (!F || F.feedback || F.busy) return; F.busy = true; F.picked = letter;
  try { F.feedback = await post('/api/path/answer', { owner: H.sid, sid: F.head.sid, qid: F.question.id, pick: letter, secs: (Date.now() - F.t0) / 1000 }); } catch (e) { H.toast(e.message, true); F.picked = null; }
  F.busy = false; drawFresh(F.from.rev_id ? $('#tu-reveal-fresh') : outBox());
}

// ---- save to revision
function saveForm(kind, ref, suggestion) {
  const box = $('#tu-save') || $('#tu-help'); if (!box) return;
  const html = `<div class="tu-saveform"><label>What should you be asked when this comes back? <small class="muted">Your own words work best.</small></label><textarea id="tu-sp" rows="2">${H.esc(suggestion || '')}</textarea>
    <label>My note <small class="muted">(personal: only you see it, and it is never treated as checked teaching)</small></label><textarea id="tu-sn" rows="2" placeholder="Optional"></textarea>
    <div class="pt-go"><button class="pt-btn" data-tu="save-go">Save</button></div></div>`;
  if (box.id === 'tu-save') box.innerHTML = html; else box.innerHTML = `<div class="tu-panel"><span class="pt-kind">Save to revision</span>${html}</div>`;
  box._save = { kind, ...ref };
  $('#tu-sp')?.focus();
}
async function saveGo(btn) {
  const box = btn.closest('#tu-save, #tu-help, #tu-essay-save'); const ref = box?._save; if (!ref) return;
  try { const r = await post('/api/teach/save', { owner: H.sid, ...ref, prompt: $('#tu-sp', box).value, note: $('#tu-sn', box).value }); box.innerHTML = `<p class="tu-ok">Saved. ${r.already ? 'It was already on your list: your wording was updated.' : 'It comes back tomorrow.'}</p>`; R.data = null; }
  catch (e) { H.toast(e.message, true); }
}

// ---- my revision
export async function renderRevision(box) {
  if (!R.data) { box.innerHTML = '<p class="muted">Loading…</p>'; try { R.data = await H.getJSON('/api/teach/revision?owner=' + H.sid); } catch (e) { box.innerHTML = `<p class="muted">${H.esc(e.message)}</p>`; return; } }
  if (R.reveal) return drawReveal();
  const e = H.esc, d = R.data, pr = d.progress, KN = { mcq: 'Question', doubt: 'Doubt', topic: 'Topic', image: 'Figure', essay: 'Essay' };
  const stat = (v, label, none) => `<div class="pt-stat"><b>${v.n ? Math.round(100 * v.r / v.n) + '%' : '–'}</b><span>${label}</span><small class="muted">${v.n ? `${v.r} of ${v.n}` : none}</small></div>`;
  const row = (x, due) => `<div class="pt-task ${due ? 't-amber' : ''}"><div><span class="pt-kind">${KN[x.kind] || x.kind}${x.topic ? ' · ' + e(x.topic) : ''}</span><b>${e(x.prompt)}</b><small>${due ? 'Due now' : 'Comes back ' + when(x.due)} · recalled ${x.tries} time${x.tries === 1 ? '' : 's'}</small></div>
    <div class="pt-go"><button class="pt-btn ghost" data-tu-del="${x.id}">Remove</button><button class="pt-btn" data-tu-open="${x.id}">${due ? 'Recall it' : 'Recall early'}</button></div></div>`;
  const open = R.open && [...d.due, ...d.later].find((x) => x.id === R.open);
  box.innerHTML = `<p class="muted pt-note">Three kinds of evidence, kept apart. Formal test scores are on the Test page and are not mixed in here.</p>
    <div class="pt-top">${stat(pr.independent, 'First answers without help', 'no answers yet')}${stat(pr.after_help, 'Fresh question after help', 'not measured yet')}${stat(pr.delayed, 'Fresh question after a delay', 'not measured yet')}
      <div class="pt-stat"><b>${pr.guided}</b><span>Answers with help or repeats</span><small class="muted">kept, but not counted as knowing</small></div></div>
    ${open ? `<div class="tu-panel"><span class="pt-kind">Recall first</span><p class="pt-stem">${e(open.prompt)}</p><textarea id="tu-recall" rows="4" placeholder="Write what you remember, then see the answer."></textarea>
      <div class="pt-go"><button class="pt-btn ghost" data-tu="rev-close">Not now</button><button class="pt-btn" data-tu="rev-show">Show the answer</button></div></div>` : ''}
    <h3 class="pt-h">Due now (${d.due.length})</h3>${d.due.map((x) => row(x, true)).join('') || '<p class="muted">Nothing is due.</p>'}
    <h3 class="pt-h">Coming back later (${d.later.length})</h3>${d.later.map((x) => row(x, false)).join('') || '<p class="muted">Use “Save to revision” after a question, an explanation or an essay and it will appear here.</p>'}`;
}
function drawReveal() {
  const box = $('#path-page .tu-tab'); if (!box) return; const e = H.esc, v = R.reveal;
  const q = v.question;
  box.innerHTML = `<div class="tu-panel"><span class="pt-kind">${e(v.prompt)}</span>
    <div class="tu-mine"><b>What I wrote just now</b><p>${e(v.my_recall || '(nothing written)')}</p></div>
    ${v.verified ? `<div class="tu-ver"><b>From your verified books</b>${v.verified.text ? `<p class="tu-text">${cited(v.verified.text)}</p>` : `<p class="tu-warn">${e(v.verified.note || 'No supported explanation was available.')}</p>`}${sources(v.verified.cites)}</div>` : ''}
    ${q ? `<div class="tu-ver"><b>The question${q.reviewed ? '' : ' <small class="muted">(question bank, not yet reviewed by faculty)</small>'}</b><p>${e(q.stem)}</p><ol type="A">${q.options.map((o) => `<li class="${o[0] === q.answer ? 'tu-key' : ''}">${e(o[1])}${o[0] === q.answer ? ' ✓' : ''}</li>`).join('')}</ol></div>` : ''}
    ${v.figure ? figure(v.figure, false) : ''}
    ${v.essay ? `<div class="tu-ver"><b>Your essay: ${v.essay.score} of ${v.essay.marks}</b><ul>${v.essay.points.filter((p) => p.covered !== 'yes').map((p) => `<li>${e(p.point)}</li>`).join('') || '<li>Every point was covered.</li>'}</ul></div>` : ''}
    ${v.my_note ? `<div class="tu-mine"><b>My note</b> <small class="muted">personal, not checked</small><p>${e(v.my_note)}</p></div>` : ''}
    <div id="tu-reveal-fresh"></div>
    ${v.graded ? `<p class="tu-ok">Comes back ${when(v.graded.due)}.</p>` : '<p class="muted">How well did you recall it? This only moves the date this item comes back. It is not counted as knowing the topic.</p>'}
    <div class="pt-go tu-row">${v.graded ? '' : '<button class="pt-btn ghost" data-tu-grade="forgot">Forgot</button><button class="pt-btn ghost" data-tu-grade="partly">Partly</button><button class="pt-btn" data-tu-grade="got">Got it</button>'}
      ${v.fresh_check?.available && !F ? '<button class="pt-btn ghost" data-tu="rev-fresh">Check with a fresh question</button>' : ''}${v.graded ? '<button class="pt-btn" data-tu="rev-back">Back to my revision</button>' : ''}</div>
    ${!v.fresh_check?.available && v.fresh_check?.reason ? `<small class="muted">${e(v.fresh_check.reason)} So retention on a new question could not be checked.</small>` : ''}</div>`;
  if (F) drawFresh($('#tu-reveal-fresh'));
}

// ---- essay practice
export async function renderEssay(box, subjects) {
  const e = H.esc;
  if (!E.loaded) { E.loaded = true; H.getJSON('/api/teach/essays?owner=' + H.sid).then((l) => { E.list = l; const el = $('#tu-essay-list'); if (el) el.innerHTML = essayList(); }).catch(() => {}); }   // only the list is redrawn, so a question being typed is not wiped
  if (E.result) return drawEssayResult(box);
  if (E.rubric) return X.drawExam(box, E, H);
  box.innerHTML = `<div class="tu-panel"><span class="pt-kind">Essay exam</span>
      <p class="muted">Type a theory question as it appears in your university paper. You then write against the clock on an answer sheet, with a pad to draw your diagram by hand. When you hand in, each point is marked against your verified books and your diagram is set beside the book's figure.</p>
      <label>Question</label><textarea id="tu-eq" rows="2" placeholder="Describe the brachial plexus under the headings: formation, branches and applied anatomy.">${e(E.q || '')}</textarea>
      <div class="pt-go tu-row" style="justify-content:flex-start"><select id="tu-es">${subjects.map((s) => `<option ${s === (E.subject || 'Anatomy') ? 'selected' : ''}>${e(s)}</option>`).join('')}</select>
        <select id="tu-em"><option value="10">10 marks · 15 minutes</option><option value="5">5 marks · 8 minutes</option></select><button class="pt-btn" data-tu="essay-start" ${E.busy ? 'disabled' : ''}>${E.busy || 'Start the exam'}</button></div></div>
    <h3 class="pt-h">My essays</h3><div id="tu-essay-list">${essayList()}</div>`;
}
const essayList = () => E.list.map((x) => `<div class="pt-task"><div><b>${H.esc(x.question)}</b><small>${x.score} of ${x.marks} · attempt ${x.attempt}</small></div><div class="pt-go"><button class="pt-btn ghost" data-tu-again="${H.esc(x.question)}">Write it again</button></div></div>`).join('') || '<p class="muted">None yet.</p>';
function wc() { const t = $('#tu-essay'), o = $('#tu-wc'); if (t && o) o.textContent = (t.value.match(/\w+/g) || []).length + ' words'; }
function drawEssayResult(box) {
  const e = H.esc, r = E.result, ICON = { yes: ['Covered', 'ok'], partly: ['Partly', 'part'], no: ['Missed', 'no'] };
  const bySec = {}; r.points.forEach((p) => (bySec[p.section || 'Points'] ||= []).push(p));
  box.innerHTML = `<div class="tu-panel"><span class="pt-kind">Marked · attempt ${r.attempt}</span><h3 class="tu-score">${r.score} <small>of ${r.marks}</small>${r.previous != null ? ` <small class="muted">last time ${r.previous}</small>` : ''}</h3>
    <p class="muted">${r.rubric_status === 'reviewed' ? `Marked against a list reviewed by ${e(r.reviewer)}.` : 'Marked against points from your verified books. The list has not yet been reviewed by faculty: treat the mark as a guide.'} A point is credited only where your own words show it.</p>
    ${Object.entries(bySec).map(([sec, pts]) => `<h4>${e(sec)}</h4>${pts.map((p) => `<div class="tu-pt ${ICON[p.covered][1]}"><b>${ICON[p.covered][0]}</b><div><p>${e(p.point)}</p>${p.your_words ? `<small class="muted">You wrote: “${e(p.your_words)}”</small>` : ''}
      ${p.covered !== 'yes' ? `<details class="tu-src"><summary>Where the book says it: ${e(p.doc.replace(/_/g, ' ').slice(0, 40))}, ${e(p.loc)}</summary><p>“${e(p.quote)}”</p></details>` : ''}</div></div>`).join('')}`).join('')}
    <h4>How it is written</h4>${r.structure.map((s) => `<div class="tu-pt ${s.ok ? 'ok' : 'part'}"><b>${s.ok ? 'Good' : 'Improve'}</b><div><p>${e(s.text)}</p></div></div>`).join('')}
    ${X.resultExtra(r, H)}
    <div class="pt-go tu-row"><button class="pt-btn ghost" data-tu="essay-save">Save to revision</button><button class="pt-btn ghost" data-tu="essay-new">Different question</button><button class="pt-btn" data-tu="essay-rewrite">Rewrite and mark again</button></div><div id="tu-essay-save"></div></div>`;
}

// ---- a lesson before a task: the student picks from what the exam asks most on this topic
export async function renderLesson(box, task) {
  const e = H.esc;
  if (!L.task || L.task.skill !== task.skill) { L = { task, menu: null, name: '', busy: false, reply: null }; }
  if (!L.menu) { box.innerHTML = '<p class="muted">Finding what the exam asks most on this topic…</p>'; try { L.menu = await H.getJSON('/api/teach/lessons?skill=' + encodeURIComponent(task.skill)); } catch (x) { box.innerHTML = `<p class="muted">${e(x.message)}</p>`; return; } }
  box.innerHTML = `<div class="tu-panel"><span class="pt-kind">Learn first · ${e(task.subject)}</span><h3 class="tu-lh">${e(task.topic)}</h3>
      ${L.menu.length ? `<p class="muted">Counted from the question bank: what exam questions on this topic ask about most. Choose one and it is taught from your verified books, then you can try a question on it.</p>
      <div class="tu-menu">${L.menu.map((m) => `<button class="pt-chip ${L.name === m.name ? 'on' : ''}" data-tu-lesson="${e(m.name)}" ${L.busy ? 'disabled' : ''}><b>${e(m.name.charAt(0).toUpperCase() + m.name.slice(1))}</b><small>asked in ${m.asked} questions</small></button>`).join('')}</div>`
      : '<p class="muted">Your verified books and the question bank do not yet give a lesson list for this topic. You can still start the questions.</p>'}
      <div class="pt-go tu-row"><button class="pt-btn ghost" data-pt-tab="today">Back</button><button class="pt-btn" data-pt-begin="1">Start the ${task.n} questions</button></div></div>
    ${L.busy ? '<div class="tu-panel"><p class="muted">Reading your verified books…</p></div>' : ''}<div id="tu-lesson-out"></div>`;
  if (L.reply && !L.busy) { P = L.reply; C = null; drawHelp(); }
}

// ---- a direct doubt
export function renderDoubt(box, subjects) {
  const e = H.esc;
  box.innerHTML = `<div class="tu-panel"><span class="pt-kind">Ask a doubt</span><p class="muted">Answered only from your verified books, with the page shown. If the books do not cover it, you are told so and the doubt goes to the faculty.</p>
    <textarea id="tu-dq" rows="2" placeholder="Why does injury to the upper trunk of the brachial plexus cause the waiter's tip position?">${e(D.q || '')}</textarea>
    <div class="pt-go tu-row" style="justify-content:flex-start"><select id="tu-ds">${subjects.map((s) => `<option ${s === (D.subject || 'Anatomy') ? 'selected' : ''}>${e(s)}</option>`).join('')}</select><button class="pt-btn" data-tu="doubt-go" ${D.busy ? 'disabled' : ''}>${D.busy ? 'Looking in your books…' : 'Ask'}</button></div></div><div id="tu-doubt-out"></div>`;
  if (D.reply) { P = D.reply; C = null; drawHelp(); }
}

// ---- clicks (path.js asks this first; true means it was handled here)
export async function handleClick(ev, redraw) {
  const t = ev.target, d = (k) => t.closest(`[data-${k}]`); let b;
  if ((b = d('tu-opt'))) { b.classList.toggle('on'); const on = [...document.querySelectorAll('[data-tu-opt].on')]; if (on.length > 2) on[0].classList.remove('on'); const go = $('[data-tu="compare"]'); if (go) go.disabled = document.querySelectorAll('[data-tu-opt].on').length !== 2; return true; }
  if ((b = d('tu-fpick'))) { freshPick(b.dataset.tuFpick); return true; }
  if ((b = d('tu-open'))) { R.open = +b.dataset.tuOpen; redraw(); setTimeout(() => $('#tu-recall')?.focus(), 30); return true; }
  if ((b = d('tu-del'))) { if (!confirm('Remove this from your revision?')) return true; try { await H.api(`/api/teach/revision/${b.dataset.tuDel}?owner=${H.sid}`, { method: 'DELETE' }); R.data = null; redraw(); } catch (e) { H.toast(e.message, true); } return true; }
  if ((b = d('tu-grade'))) { try { R.reveal.graded = await post(`/api/teach/revision/${R.reveal.id}/grade`, { owner: H.sid, grade: b.dataset.tuGrade }); R.data = null; drawReveal(); } catch (e) { H.toast(e.message, true); } return true; }
  if ((b = d('tu-again'))) { E.q = b.dataset.tuAgain; redraw(); return true; }
  if ((b = d('tu-lesson'))) { L.name = b.dataset.tuLesson; L.busy = true; L.reply = null; F = null; redraw();
    try { L.reply = await post('/api/teach/lesson', { owner: H.sid, key: uid(), skill: L.task.skill, name: L.name }); } catch (x) { H.toast(x.message, true); } L.busy = false; redraw(); return true; }
  if (!(b = d('tu'))) return false;
  const a = b.dataset.tu;
  if (a === 'mistake' || a === 'guess' || a === 'explain' || a === 'visual' || a === 'apply') { F = null; await ask(a); }
  else if (a === 'compare') { const on = [...document.querySelectorAll('[data-tu-opt].on')].map((x) => x.dataset.tuOpt); await ask('compare', { a: on[0], b: on[1] }); }
  else if (a === 'simpler') { const prev = P.id; if (C) await ask('simpler', { prev }); else { try { P = await post('/api/teach/help', { owner: H.sid, key: uid(), request: 'simpler', prev }); if ($('#tu-lesson-out')) L.reply = P; else D.reply = P; drawHelp(); } catch (e) { H.toast(e.message, true); } } }
  else if (a === 'fresh') await fresh({ owner: H.sid, help_id: P.id });
  else if (a === 'fresh-done') { const rev = F?.from.rev_id; F = null; if (rev) { R.reveal = null; R.data = null; redraw(); } else drawHelp(); }
  else if (a === 'save-q') saveForm('mcq', { qid: C.qid }, '');
  else if (a === 'save-h') saveForm(C?.qid ? 'doubt' : 'doubt', { help_id: P.id }, P.compared ? `What is the difference between ${P.compared[0]} and ${P.compared[1]}?` : P.lesson ? `What are the key facts about the ${P.lesson}?` : (D.q && !C ? D.q : ''));
  else if (a === 'save-go') await saveGo(b);
  else if (a === 'rev-close') { R.open = null; redraw(); }
  else if (a === 'rev-show') { try { R.reveal = await post(`/api/teach/revision/${R.open}/try`, { owner: H.sid, recall: $('#tu-recall').value }); R.open = null; drawReveal(); } catch (e) { H.toast(e.message, true); } }
  else if (a === 'rev-fresh') await fresh({ owner: H.sid, rev_id: R.reveal.id });
  else if (a === 'rev-back') { R.reveal = null; R.data = null; redraw(); }
  else if (a === 'essay-start') { E.q = $('#tu-eq').value; E.subject = $('#tu-es').value; E.busy = 'Reading your books…'; redraw();
    try { E.rubric = await post('/api/teach/essay/rubric', { question: E.q, subject: E.subject, marks: +$('#tu-em').value }); E.draft = ''; E.strokes = []; E.startedAt = 0; } catch (e) { H.toast(e.message, true); } E.busy = ''; redraw(); }
  else if (a === 'essay-mark') { E.draft = $('#tu-essay').value; const extra = X.collect(E); E.busy = 'Marking…'; redraw();
    try { E.result = await post('/api/teach/essay/mark', { owner: H.sid, key: uid(), rubric_id: E.rubric.id, text: E.draft, ...extra }); E.loaded = false; } catch (e) { H.toast(e.message, true); } E.busy = ''; redraw(); }
  else if (a === 'essay-rewrite') { E.result = null; E.startedAt = 0; redraw(); }
  else if (a === 'essay-new') { if (E.rubric && !E.result && (E.draft || (E.strokes || []).length) && !confirm('Leave this exam? What you have written and drawn will be lost.')) return true; E.rubric = null; E.result = null; E.draft = ''; E.strokes = []; E.startedAt = 0; redraw(); }
  else if (a === 'essay-save') { const box = $('#tu-essay-save'); box.innerHTML = `<div class="tu-saveform"><label>What should you be asked when this comes back?</label><textarea id="tu-sp" rows="2">${H.esc('Write the points I missed in: ' + E.result.question)}</textarea><label>My note <small class="muted">(personal)</small></label><textarea id="tu-sn" rows="2"></textarea><div class="pt-go"><button class="pt-btn" data-tu="save-go">Save</button></div></div>`; box._save = { kind: 'essay', essay_id: E.result.id }; }
  else if (a === 'doubt-go') { D.q = $('#tu-dq').value; D.subject = $('#tu-ds').value; D.busy = true; D.reply = null; redraw();
    try { D.reply = await post('/api/teach/help', { owner: H.sid, key: uid(), request: 'direct', text: D.q, subject: D.subject }); } catch (e) { H.toast(e.message, true); } D.busy = false; redraw(); }
  return true;
}
document.addEventListener('input', (ev) => { if (ev.target.id === 'tu-essay') wc(); });
