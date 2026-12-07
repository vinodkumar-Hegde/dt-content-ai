// Lessons made of knowledge points (worked example, then practice) and the timed quiz. Drawn inside "My path".
let H = null, back = null;      // helpers from the app; what to do when the student leaves
let Z = null;                   // the lesson step on screen: { ...step, picked, feedback, book }
let Q = null;                   // the quiz on screen: { sid, questions, answers, at, endAt, done }
let tick = null;
const $ = (s, r = document) => r.querySelector(s);
const post = async (path, json) => (await H.api(path, { json })).json();
const cap = (s) => s.charAt(0).toUpperCase() + s.slice(1);
const uid = () => 'k' + (crypto.randomUUID?.() || String(Math.random()).slice(2) + Date.now()).replace(/[^a-z0-9]/gi, '');
const when = (ts) => { const d = Math.round((ts - Date.now() / 1000) / 86400); return d <= 0 ? 'today' : d === 1 ? 'tomorrow' : `in ${d} days`; };
export const setup = (helpers, onLeave) => { H = helpers; back = onLeave; };
export const active = () => !!(Z || Q);

// ---------------------------------------------------------------- lesson
export async function startLesson(skill) {
  const r = await post('/api/path/lesson/start', { owner: H.sid, skill });     // throws when the topic has no knowledge points: the caller falls back
  show(r); return true;
}
export function resumeLesson(step) { show(step); }
function show(step) { Z = { ...step, picked: null, feedback: null, book: null, t0: Date.now() }; Q = null; draw(); if (Z.phase === 'example' && !Z.done) loadBook(); }

async function loadBook() {
  const kp = Z.kp, sid = Z.sid;
  try { const r = await post('/api/teach/lesson', { owner: H.sid, key: uid(), skill: Z.skill, name: kp }); if (Z && Z.sid === sid && Z.kp === kp && Z.phase === 'example') { Z.book = r; draw(); } }
  catch (e) { if (Z && Z.sid === sid && Z.kp === kp) { Z.book = { abstained: true, note: e.message, text: '', cites: [] }; draw(); } }
}

function dots() { return `<div class="lz-dots">${Array.from({ length: Z.kp_total }, (_, i) => `<i class="${i + 1 < Z.kp_no ? 'done' : i + 1 === Z.kp_no ? 'on' : ''}"></i>`).join('')}</div>`; }

function draw() {
  const box = $('#path-page'); if (!box || !Z) return; const e = H.esc;
  if (Z.done) { const d = Z.done, msg = {
      passed: `Every point passed. ${e(d.topic)} is now counted as known; first revision ${when(d.next_due)}.`,
      stopped: `Stopped at “${e(cap(d.stopped_at || ''))}”. The points you passed are kept. Do something else, then come back to this one: you will get different questions.`,
      remedial: `Stopped at “${e(cap(d.stopped_at || ''))}” for the second time. ${d.remedial.length ? 'This point rests on ' + d.remedial.map(e).join(', ') + ': a review of that is on your list now.' : 'Read the lesson on it from your books again before the next try.'}`,
      no_questions: 'There are no more unseen questions on this point. What you passed is kept.' }[d.outcome] || '';
    box.innerHTML = `<div class="pt-sit"><div class="pt-done"><span class="pt-kind">Lesson ${d.outcome === 'passed' ? 'passed' : 'paused'}</span><h3>${d.points_passed.length} point${d.points_passed.length === 1 ? '' : 's'} passed · ${d.right} of ${d.n} right</h3><p>${msg}</p>
      ${d.points_passed.length ? `<p class="muted">Passed: ${d.points_passed.map((x) => e(cap(x))).join(', ')}</p>` : ''}<div class="pt-go"><button class="pt-btn" data-lz="leave">Back to my path</button></div></div></div>`;
    return; }
  const head = `<div class="pt-sithead"><button class="pt-btn ghost" data-lz="leave">Leave</button><div><span class="pt-kind">Lesson · ${e(Z.topic)}</span><b>${e(cap(Z.kp))}</b></div><span class="pt-count">Point ${Z.kp_no} of ${Z.kp_total}</span></div>${dots()}`;
  if (Z.phase === 'example') { const x = Z.example, b = Z.book;
    box.innerHTML = `<div class="pt-sit">${head}
      <div class="lz-two"><div class="lz-card"><span class="pt-kind">From your books</span>
          ${b ? (b.text ? `<p class="tu-text">${e(b.text).replace(/\[(\d+)\]/g, '<sup class="tu-c">$1</sup>')}</p><small class="muted">${[...new Set((b.cites || []).map((c) => `${c.doc.replace(/\.pdf$/i, '').replace(/_/g, ' ').slice(0, 40)}, ${c.loc}`))].slice(0, 3).map(e).join(' · ')}</small>` : `<p class="tu-warn">${e(b.note || 'Your verified books have no supported passage on this point.')}</p>`) : '<p class="muted">Reading your verified books…</p>'}</div>
        <div class="lz-card"><span class="pt-kind">Worked example</span><p class="pt-stem">${e(x.stem)}</p>
          <ol type="A" class="lz-ex">${x.options.map((o) => `<li class="${o[0] === x.answer ? 'key' : ''}">${e(o[1])}${o[0] === x.answer ? ' ✓' : ''}</li>`).join('')}</ol>
          ${x.explanation ? `<p class="lz-why">${e(x.explanation).slice(0, 900)}</p><small class="muted">Key and explanation from the question bank.</small>` : ''}</div></div>
      <div class="pt-go" style="justify-content:flex-end"><small class="muted">Next: questions on this point. Two right, with the last one right, passes it.</small><button class="pt-btn" data-lz="practise">I have read it: practise</button></div></div>`;
    return; }
  const q = Z.question, f = Z.feedback;
  box.innerHTML = `<div class="pt-sit">${head}<small class="muted">Practice question ${Z.kp_asked + (f ? 0 : 1)} · ${Z.kp_right} right so far on this point · two right, the last one right, passes it</small>
    <p class="pt-stem">${e(q.stem)}</p>
    <div class="pt-opts">${q.options.map((o) => { let c = ''; if (f) c = o[0] === f.answer ? 'right' : o[0] === Z.picked ? 'wrong' : 'dim'; return `<button class="pt-opt ${c}" data-lz-pick="${e(o[0])}" ${f ? 'disabled' : ''}><i>${e(o[0])}</i><span>${e(o[1])}</span></button>`; }).join('')}</div>
    ${f ? `<div class="pt-fb ${f.ok ? 'ok' : 'no'}"><b>${f.ok ? 'Right' : Z.picked === '?' ? 'Now you know' : 'Not right'} · +${f.points} points</b>${f.explanation ? `<p>${e(f.explanation).slice(0, 1100)}</p><small class="muted">Explanation from the question bank.</small>` : ''}
        <div class="pt-go" style="justify-content:flex-end"><button class="pt-btn" data-lz="next">${f.next.done ? 'Finish' : f.next.phase === 'example' ? 'Point passed: next point' : 'Next question'}</button></div></div>`
      : '<button class="pt-btn ghost pt-idk" data-lz-pick="?">I don’t know</button>'}</div>`;
}

async function pick(letter) {
  if (!Z || Z.feedback || Z.busy) return; Z.busy = true; Z.picked = letter;
  try { Z.feedback = await post('/api/path/answer', { owner: H.sid, sid: Z.sid, qid: Z.question.id, pick: letter, secs: (Date.now() - Z.t0) / 1000 }); Z.kp_asked += 1; Z.kp_right += Z.feedback.ok ? 1 : 0; }
  catch (e) { H.toast(e.message, true); Z.picked = null; }
  Z.busy = false; draw();
}

// ---------------------------------------------------------------- quiz
export async function startQuiz() { const r = await post('/api/path/quiz/start', { owner: H.sid }); showQuiz(r); }
export function resumeQuiz(r) { showQuiz(r); }
function showQuiz(r) {
  Z = null; clearInterval(tick);
  if (r.done) { Q = { sid: r.sid, done: r.done }; return drawQuiz(); }
  let saved = {}; try { const s = JSON.parse(localStorage.getItem('quiz-live') || '{}'); if (s.sid === r.sid) saved = s.answers || {}; } catch {}
  Q = { sid: r.sid, questions: r.questions, answers: saved, at: 0, endAt: Date.now() + r.left * 1000, total: r.seconds, t0: Date.now() };
  tick = setInterval(() => { if (!Q || Q.done) return clearInterval(tick); const left = Math.max(0, Math.round((Q.endAt - Date.now()) / 1000)); const el = $('#qz-clock'); if (el) el.textContent = `${Math.floor(left / 60)}:${String(left % 60).padStart(2, '0')}`; if (!left) submitQuiz(); }, 1000);
  drawQuiz();
}
function drawQuiz() {
  const box = $('#path-page'); if (!box || !Q) return; const e = H.esc;
  if (Q.done) { const d = Q.done;
    box.innerHTML = `<div class="pt-sit"><div class="pt-done"><span class="pt-kind">Quiz marked</span><h3>${d.right} of ${d.n} right</h3>
      <p>${d.remedial.length ? 'A review is now on your list for: ' + d.remedial.map(e).join(', ') + '.' : 'Nothing missed. No reviews added.'}</p></div>
      ${d.items.map((r, i) => `<details class="qz-item ${r.ok ? 'ok' : 'no'}"><summary><b>${i + 1}. ${r.ok ? 'Right' : r.pick === '?' ? 'Not answered' : 'Wrong'}</b> <span>${e(r.stem.slice(0, 110))}${r.stem.length > 110 ? '…' : ''}</span> <small class="muted">${e(r.topic)}</small></summary>
        <p class="pt-stem">${e(r.stem)}</p><ol type="A" class="lz-ex">${r.options.map((o) => `<li class="${o[0] === r.answer ? 'key' : ''}">${e(o[1])}${o[0] === r.answer ? ' ✓' : ''}${o[0] === r.pick && !r.ok ? ' (your answer)' : ''}</li>`).join('')}</ol>${r.explanation ? `<p class="lz-why">${e(r.explanation).slice(0, 900)}</p>` : ''}</details>`).join('')}
      <div class="pt-go" style="justify-content:flex-end"><button class="pt-btn" data-lz="leave">Back to my path</button></div></div>`;
    return; }
  const q = Q.questions[Q.at], n = Q.questions.length, done = Object.keys(Q.answers).length;
  box.innerHTML = `<div class="pt-sit"><div class="pt-sithead"><span class="pt-count">Question ${Q.at + 1} of ${n}</span><div><span class="pt-kind">Timed quiz</span><b>Everything you know, mixed</b></div><b id="qz-clock" class="qz-clock">–</b></div>
    <div class="lz-dots">${Q.questions.map((x, i) => `<i class="${Q.answers[x.id] ? 'done' : ''} ${i === Q.at ? 'on' : ''}" data-qz-go="${i}"></i>`).join('')}</div>
    <p class="pt-stem">${e(q.stem)}</p>
    <div class="pt-opts">${q.options.map((o) => `<button class="pt-opt ${Q.answers[q.id] === o[0] ? 'chosen' : ''}" data-qz-pick="${e(o[0])}"><i>${e(o[0])}</i><span>${e(o[1])}</span></button>`).join('')}</div>
    <div class="pt-go" style="justify-content:space-between"><small class="muted">No help and no answers until you submit. ${done} of ${n} answered.</small><span class="pt-go"><button class="pt-btn ghost" data-qz-go="${Math.max(0, Q.at - 1)}" ${Q.at ? '' : 'disabled'}>Back</button>
      ${Q.at < n - 1 ? `<button class="pt-btn" data-qz-go="${Q.at + 1}">Next</button>` : ''}<button class="pt-btn ${Q.at === n - 1 ? '' : 'ghost'}" data-lz="submit">Submit the quiz</button></span></div></div>`;
}
async function submitQuiz() {
  if (!Q || Q.done || Q.busy) return; Q.busy = true; clearInterval(tick);
  try { const r = await post('/api/path/quiz/submit', { owner: H.sid, sid: Q.sid, answers: Q.answers, secs: (Date.now() - Q.t0) / 1000 }); localStorage.removeItem('quiz-live'); Q = { sid: r.sid, done: r.done }; }
  catch (e) { H.toast(e.message, true); Q.busy = false; }
  drawQuiz();
}

// ---------------------------------------------------------------- clicks (path.js asks this first; true = handled here)
export async function handleClick(ev) {
  if (!Z && !Q) return false;
  const t = ev.target, d = (k) => t.closest(`[data-${k}]`); let b;
  if ((b = d('lz-pick'))) { pick(b.dataset.lzPick); return true; }
  if ((b = d('qz-pick'))) { Q.answers[Q.questions[Q.at].id] = b.dataset.qzPick; try { localStorage.setItem('quiz-live', JSON.stringify({ sid: Q.sid, answers: Q.answers })); } catch {} drawQuiz(); return true; }
  if ((b = d('qz-go'))) { Q.at = +b.dataset.qzGo; drawQuiz(); return true; }
  if (!(b = d('lz'))) return false;
  const a = b.dataset.lz;
  try {
    if (a === 'leave') { Z = null; Q = null; clearInterval(tick); back(); }
    else if (a === 'practise') show(await post('/api/path/lesson/practise', { owner: H.sid, sid: Z.sid }));
    else if (a === 'next') show({ ...Z.feedback.next, skill: Z.feedback.next.skill || Z.skill });
    else if (a === 'submit') { const left = Q.questions.length - Object.keys(Q.answers).length; if (left && !confirm(`${left} question${left === 1 ? ' is' : 's are'} not answered. Submit anyway?`)) return true; await submitQuiz(); }
  } catch (e) { H.toast(e.message, true); }
  return true;
}
