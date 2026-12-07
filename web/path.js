// "My path": the student's side of the learning engine. Today's tasks, one question at a time with the reason after each, and a map of what is known.
import * as T from '/static/teachui.js';
import * as LZ from '/static/lessonui.js';
import * as PQ from '/static/pictureq.js';
import * as MQ from '/static/mapq.js';
import * as IL from '/static/imagelab.js';
let picMode = 'read';
let tab = 'today', lessonTask = null;
let H = null;          // helpers handed over by the app: { sid, getJSON, api, toast, esc, ask }
let O = null;          // the latest overview from the server
let S = null;          // the open sitting: { head, question, picked, feedback, t0 }
const KIND = {
  check: { name: 'Find my level', verb: 'Start', tone: 'blue', why: 'A short set across the subject, so the work that follows starts at your level.' },
  review: { name: 'Revise', verb: 'Revise', tone: 'amber', why: 'Due today: a few questions keep this topic from fading.' },
  fix: { name: 'Repair', verb: 'Repair', tone: 'red', why: 'Your answers here have been shaky.' },
  quiz: { name: 'Quiz', verb: 'Start', tone: 'violet', why: 'Timed, and mixed across everything you know. No help and no answers until the end; each miss brings a review of that topic.' },
  learn: { name: 'New topic', verb: 'Start', tone: 'green', why: 'Next in the syllabus.' },
  quick: { name: 'Quick check', verb: 'Check', tone: 'violet', why: 'Your level suggests you may already know this. Two right answers and it is skipped.' },
};
const LEVEL = { known: 'Known', learning: 'Learning', weak: 'Needs repair', likely: 'Probably known', new: 'Not started' };
const $ = (s, r = document) => r.querySelector(s);
const days = (ts) => { const d = Math.round((ts - Date.now() / 1000) / 86400); return d <= 0 ? 'today' : d === 1 ? 'tomorrow' : `in ${d} days`; };

export async function loadPath(helpers) {
  H = helpers; T.setHelpers(helpers); LZ.setup(helpers, () => loadPath(H));
  const box = $('#path-page'); if (!box) return;
  if (!O) {
    box.innerHTML = '<p class="muted">Working out your path…</p>';
    const slow = setTimeout(() => { if (!O && box.isConnected) box.innerHTML = '<p class="muted">Still working. The app can be busy for a minute after it starts; this clears by itself. If it does not, press the reload button.</p>'; }, 6000);
    try { O = await H.getJSON('/api/path?owner=' + H.sid); } catch (e) { clearTimeout(slow); box.innerHTML = `<p class="muted">${H.esc(e.message)}</p>`; return; }
    clearTimeout(slow);
  } else {
    try { O = await H.getJSON('/api/path?owner=' + H.sid); } catch (e) { box.innerHTML = `<p class="muted">${H.esc(e.message)}</p>`; return; }
  }
  if (LZ.active()) return;
  if (S) return drawSitting();
  draw();
}

const TABS = [['today', 'Today'], ['subjects', 'My subjects'], ['pictures', 'Picture questions'], ['maps', 'Maps and tables'], ['essay', 'Essay exam'], ['revision', 'Revision'], ['doubt', 'Ask a doubt']];
const tabs = () => `<nav class="tu-tabs">${TABS.map(([k, l]) => `<button class="${tab === k ? 'on' : ''}" data-pt-tab="${k}">${l}</button>`).join('')}</nav>`;
const ring = (pct, size = 54) => { const r = size / 2 - 5, c = 2 * Math.PI * r; return `<svg class="pt-ring" width="${size}" height="${size}" viewBox="0 0 ${size} ${size}" aria-hidden="true"><circle cx="${size / 2}" cy="${size / 2}" r="${r}" fill="none" stroke="var(--line)" stroke-width="5"/><circle cx="${size / 2}" cy="${size / 2}" r="${r}" fill="none" stroke="var(--accent)" stroke-width="5" stroke-linecap="round" stroke-dasharray="${c}" stroke-dashoffset="${c * (1 - Math.min(100, pct) / 100)}" transform="rotate(-90 ${size / 2} ${size / 2})"/></svg>`; };
const taskTitle = (k) => (k.kind === 'check' ? `Find my level in ${k.subject}` : k.topic);
const taskMeta = (k, e) => `${k.kind === 'check' || k.kind === 'quiz' ? '' : e(k.subject) + ' · '}${typeof k.n === 'number' ? k.n + ' questions' : e(k.n)}${k.minutes ? ' · ' + k.minutes + ' min' : ''} · ${k.points} points`;
const taskWhy = (k, e) => (k.lesson ? 'Taught point by point from your books, each with a worked example, then practised: ' + k.points_list.map((x) => e(x)).join(', ') + '.' : e(KIND[k.kind].why));

function draw() {
  const box = $('#path-page'), e = H.esc;
  if (tab === 'lesson') { box.innerHTML = '<div class="tu-tab"></div>'; return T.renderLesson($('.tu-tab', box), lessonTask); }
  if (tab === 'subjects') return drawSubjects();
  if (tab !== 'today') {
    box.innerHTML = tabs() + '<div class="tu-tab"></div>';
    const names = O.subjects.map((s) => s.subject);
    if (tab === 'pictures') { const t = $('.tu-tab', box);
      t.innerHTML = `<div class="pic-switch" role="tablist"><button role="tab" class="${picMode === 'read' ? 'on' : ''}" data-pic-mode="read"><b>Read the image</b><small>Scans, microscopy, clinical photos: recognise, look closer, apply</small></button><button role="tab" class="${picMode === 'label' ? 'on' : ''}" data-pic-mode="label"><b>Name the label</b><small>A labelled diagram with one label covered</small></button></div><div class="pic-body"></div>`;
      return picMode === 'read' ? IL.renderImages($('.pic-body', t), H) : PQ.renderPictures($('.pic-body', t), H); }
    if (tab === 'maps') return MQ.renderMaps($('.tu-tab', box), H);
    return tab === 'revision' ? T.renderRevision($('.tu-tab', box)) : tab === 'essay' ? T.renderEssay($('.tu-tab', box), names) : T.renderDoubt($('.tu-tab', box), names);
  }
  // ---- Today: one thing to do next, the numbers that matter, the rest of the day's list, and shortcuts
  const t = O.today, goal = O.rules.daily_xp, pct = Math.min(100, Math.round(100 * t.points / goal));
  const first = O.tasks[0], rest = O.tasks.slice(1);
  const hero = O.resume
    ? `<div class="pt-hero t-blue"><span class="pt-kind">Pick up where you stopped</span><h3>You left a task part-way</h3><p>Your place is kept, with the same question waiting.</p><div class="pt-go"><button class="pt-btn big" data-pt-resume="${e(O.resume.sid)}">Continue</button></div></div>`
    : first ? `<div class="pt-hero t-${KIND[first.kind].tone}"><span class="pt-kind">Next up · ${KIND[first.kind].name}</span><h3>${e(taskTitle(first))}</h3><p>${taskWhy(first, e)}</p><small>${taskMeta(first, e)}</small>
        <div class="pt-go">${(first.kind === 'learn' || first.kind === 'fix') && !first.lesson ? '<button class="pt-btn ghost" data-pt-teach="0">Teach me first</button>' : ''}<button class="pt-btn big" data-pt-start="0">${KIND[first.kind].verb}</button></div></div>`
    : `<div class="pt-hero"><span class="pt-kind">All done</span><h3>${O.all.topics ? 'Nothing is due right now' : 'The question bank is being prepared'}</h3><p>${O.all.topics ? 'Open My subjects to work ahead, write an essay, or ask a doubt.' : 'Come back in a few minutes.'}</p></div>`;
  const list = (O.resume ? O.tasks : rest).map((k) => { const i = O.tasks.indexOf(k), K = KIND[k.kind];
    return `<div class="pt-task t-${K.tone}"><div><span class="pt-kind">${K.name}${k.kind === 'learn' && k.started ? ' · continue' : ''}</span><b>${e(taskTitle(k))}</b><small>${taskMeta(k, e)}</small></div>
      <div class="pt-go">${(k.kind === 'learn' || k.kind === 'fix') && !k.lesson ? `<button class="pt-btn ghost" data-pt-teach="${i}">Teach me first</button>` : ''}<button class="pt-btn" data-pt-start="${i}">${K.verb}</button></div></div>`; }).join('');
  box.innerHTML = `${tabs()}
    <div class="pt-dash">${hero}
      <div class="pt-tiles">
        <div class="pt-stat row">${ring(pct)}<div><b>${t.points}<small> / ${goal}</small></b><span>points today</span></div></div>
        <div class="pt-stat"><b>${O.streak}</b><span>day${O.streak === 1 ? '' : 's'} in a row</span></div>
        <div class="pt-stat row">${ring(O.all.topics ? 100 * O.all.known / O.all.topics : 0)}<div><b>${O.all.known}<small> / ${O.all.topics}</small></b><span>topics known</span></div></div>
        <div class="pt-stat"><b>${O.all.answers ? Math.round(100 * O.all.right / O.all.answers) + '%' : '–'}</b><span>right so far · ${O.all.answers} answers</span></div>
      </div></div>
    ${list ? `<h3 class="pt-h">Also on today's list</h3><div class="pt-grid2">${list}</div>` : ''}
    <h3 class="pt-h">Or choose what to do</h3>
    <div class="pt-quick">
      <button data-pt-tab="subjects"><b>My subjects</b><small>${O.all.known} of ${O.all.topics} topics known. Pick any topic.</small></button>
      <button data-pt-tab="pictures"><b>Picture questions</b><small>Read real images from your books: scans, slides, photos, diagrams.</small></button>
      <button data-pt-tab="maps"><b>Maps and tables</b><small>Complete a mind map, a flowchart or a table from your books.</small></button>
      <button data-pt-tab="essay"><b>Essay exam</b><small>Timed, with a pad to draw your diagram. Marked against your books.</small></button>
      <button data-pt-tab="doubt"><b>Ask a doubt</b><small>Answered from your books, with the page.</small></button>
      <button data-pt-tab="revision"><b>My revision</b><small>What you saved, brought back when due.</small></button>
      <button data-pt-nav="test"><b>Timed test</b><small>Grand, subject or topic test with exam marking.</small></button>
    </div>`;
}

// ---- My subjects: one card per subject; opening one shows its topics
function drawSubjects() {
  const box = $('#path-page'), e = H.esc, focus = O.student.focus || [];
  const open = O.subjects.find((s) => s.subject === O._open);
  const panel = open ? `<div class="pt-open"><div class="pt-openhead"><b>${e(open.subject)}</b><small class="muted">${open.known} of ${open.total} topics known${open.pct != null ? ` · level ${open.pct}%` : ''}</small>
        ${open.ready >= 3 ? `<button class="pt-btn ghost" data-pt-check="${e(open.subject)}">${open.checked ? 'Check my level again' : 'Find my level'}</button>` : ''}<button class="pt-btn ghost" data-pt-open="${e(open.subject)}">Close</button></div>
      <div class="pt-legend"><span class="lv-known">Known</span><span class="lv-learning">Learning</span><span class="lv-weak">Needs repair</span><span class="lv-likely">Probably known</span><span class="lv-new">Not started</span></div>
      <div class="pt-topics">${open.topics.map((x) => `<button class="pt-chip lv-${x.level}" ${x.questions ? '' : 'disabled'} data-pt-topic="${e(x.key)}" data-lv="${x.level}" title="${x.questions ? '' : 'No questions filed under this topic yet'}">${e(x.topic)}<small>${x.questions ? (x.level === 'known' ? 'revise ' + days(x.due) : x.pct != null ? x.pct + '%' : LEVEL[x.level]) : 'no questions yet'}</small></button>`).join('')}</div></div>` : '';
  box.innerHTML = `${tabs()}
    <p class="muted pt-note">Open a subject to see its topics and start any of them. Star up to three subjects and your new topics come from them; with none starred, the syllabus order is followed.</p>
    ${panel}
    <div class="pt-cards">${O.subjects.map((s) => { const w = s.total ? Math.round(100 * s.known / s.total) : 0;
      return `<div class="pt-card ${O._open === s.subject ? 'on' : ''} ${s.ready ? '' : 'empty'}"><button class="pt-cardmain" data-pt-open="${e(s.subject)}" ${s.ready ? '' : 'disabled'}>${ring(w, 46)}<span><b>${e(s.subject)}</b><small>${s.ready ? `${s.known} of ${s.total} topics known${s.pct != null ? ` · level ${s.pct}%` : ''}` : 'no questions filed yet'}</small></span></button>
        ${s.ready ? `<button class="pt-star ${focus.includes(s.subject) ? 'on' : ''}" data-pt-focus="${e(s.subject)}" title="${focus.includes(s.subject) ? 'Working on this: click to stop' : 'Work on this subject'}" aria-pressed="${focus.includes(s.subject)}">${focus.includes(s.subject) ? '★' : '☆'}</button>` : ''}</div>`; }).join('')}</div>`;
}

async function begin(kind, skill, subject) {
  if ((kind === 'learn' || kind === 'fix') && skill) { try { if (await LZ.startLesson(skill)) return; } catch { /* no knowledge points for this topic: the plain task follows */ } }
  try { const r = await (await H.api('/api/path/start', { json: { owner: H.sid, kind, skill: skill || '', subject: subject || '' } })).json(); open(r); } catch (e) { H.toast(e.message, true); }
}
function open(r) { S = { head: r, question: r.question, picked: null, feedback: null, t0: Date.now(), done: r.done || null, right: 0 }; drawSitting(); }

function drawSitting() {
  const e = H.esc, box = $('#path-page'), h = S.head, K = KIND[h.kind] || KIND.learn;
  if (S.done) {
    const d = S.done, msg = {
      placed: `Your level in ${e(d.subject)} is set at ${d.pct}%. Your tasks now start from there.`,
      passed: `${e(d.topic)} is now counted as known. First revision ${days(d.next_due)}.`,
      more: `Not there yet (${d.pct}%). Read the topic with the tutor, then take it again: it stays on your list.`,
      kept: `Still solid. Next revision ${days(d.next_due)}.`, shaky: `This one slipped a little. It comes back tomorrow.`,
      lost: `This topic needs learning again. It is back on your list as a new topic.`,
      skipped: `Both right: ${e(d.topic)} is counted as known without the full task.`, learn: `This one is worth learning properly. It is on your list as a new topic.` }[d.outcome] || '';
    box.innerHTML = `<div class="pt-sit"><div class="pt-done"><span class="pt-kind">${K.name} finished</span><h3>${d.right} of ${d.n} right</h3><p>${msg}</p>
      ${d.weak?.length ? `<p class="muted">Missed: ${d.weak.map(e).join(', ')}</p>` : ''}${d.strong?.length ? `<p class="muted">Strong: ${d.strong.map(e).join(', ')}</p>` : ''}
      <div class="pt-go">${d.topic && (d.outcome === 'more' || d.outcome === 'learn' || d.outcome === 'lost') ? `<button class="pt-btn ghost" data-pt-teachtopic="${e(d.topic)}|${e(d.subject)}">Teach me this topic</button>` : ''}<button class="pt-btn" data-pt-back>Back to my path</button></div></div></div>`;
    return;
  }
  const q = S.question, f = S.feedback;
  box.innerHTML = `<div class="pt-sit">
    <div class="pt-sithead"><button class="pt-btn ghost" data-pt-back>Save and exit</button><div><span class="pt-kind">${K.name}</span><b>${e(h.kind === 'check' ? h.subject : h.topic)}</b></div><span class="pt-count">${h.at} of ${h.total}</span></div>
    <div class="pt-bar"><i style="width:${Math.round(100 * (h.at - (f ? 0 : 1)) / h.total)}%"></i></div>
    ${h.kind === 'check' ? `<small class="muted">Topic: ${e(S.qTopic || h.q_topic || '')}</small>` : ''}
    <p class="pt-stem">${e(q.stem)}</p>
    <div class="pt-opts">${q.options.map((o) => { const L = o[0]; let c = ''; if (f) c = L === f.answer ? 'right' : L === S.picked ? 'wrong' : 'dim';
      return `<button class="pt-opt ${c}" data-pt-pick="${e(L)}" ${f ? 'disabled' : ''}><i>${e(L)}</i><span>${e(o[1])}</span></button>`; }).join('')}</div>
    ${f ? '' : '<button class="pt-btn ghost pt-idk" data-pt-pick="?">I don’t know</button><small class="muted pt-idknote">Better than a guess: it keeps your level honest and brings the right teaching.</small>'}
    ${f ? `<div class="pt-fb ${f.ok ? 'ok' : 'no'}"><b>${f.ok ? 'Right' : S.picked === '?' ? 'Now you know' : 'Not right'} · +${f.points} points</b><small>Your level in ${e(f.q_topic)} is now ${f.pct}%${f.moved ? `, ${f.moved > 0 ? 'up' : 'down'} ${Math.abs(f.moved)}` : ''}.</small>
        ${f.explanation ? `<p>${e(f.explanation).slice(0, 1400)}</p><small class="muted">Explanation from the question bank.</small>` : '<p class="muted">The bank has no written explanation for this one.</p>'}
        ${f.counted === false ? '<small class="muted">You had seen this question or opened help on it, so it is kept on record but not counted as new evidence.</small>' : ''}
        ${T.feedbackButtons({ sid: S.head.sid, qid: q.id, attempt: f.attempt, ok: f.ok, question: q, answer: f.answer, resumeLabel: f.next.done ? 'Back to finish this task' : `Back to question ${h.at + 1} of ${h.total}` }, !!f.next.done)}</div>` : ''}
  </div>`;
}

async function pick(letter) {
  if (!S || S.feedback || S.busy) return;
  S.busy = true; S.picked = letter;
  try { S.feedback = await (await H.api('/api/path/answer', { json: { owner: H.sid, sid: S.head.sid, qid: S.question.id, pick: letter, secs: (Date.now() - S.t0) / 1000 } })).json(); }
  catch (e) { H.toast(e.message, true); S.picked = null; }
  S.busy = false; drawSitting();
}

function next() {
  const n = S.feedback.next;
  if (n.done) { S.done = n.done; S.feedback = null; return drawSitting(); }
  S = { head: n, question: n.question, picked: null, feedback: null, t0: Date.now(), done: null }; drawSitting();
}

document.addEventListener('click', async (ev) => {
  if (!H || !ev.target.closest('#path-page')) return;
  const t = ev.target, d = (k) => t.closest(`[data-${k}]`);
  let b;
  try { if (await LZ.handleClick(ev)) return; { const pm = ev.target.closest('[data-pic-mode]'); if (pm) { picMode = pm.dataset.picMode; return draw(); } } if (await IL.handleClick(ev)) return; if (await PQ.handleClick(ev)) return; if (await MQ.handleClick(ev)) return; if (await T.handleClick(ev, () => draw())) return; } catch (e) { console.error('teach UI:', e); return H.toast(e.message, true); }
  if ((b = d('pt-tab'))) { tab = b.dataset.ptTab; return draw(); }
  if ((b = d('pt-start'))) { const k = O.tasks[+b.dataset.ptStart]; if (k.kind === 'quiz') { try { await LZ.startQuiz(); } catch (e) { H.toast(e.message, true); } return; } return begin(k.kind, k.skill, k.subject); }
  if ((b = d('pt-teach'))) { lessonTask = O.tasks[+b.dataset.ptTeach]; tab = 'lesson'; return draw(); }
  if (d('pt-begin')) { const k = lessonTask; tab = 'today'; return begin(k.kind, k.skill, k.subject); }
  if ((b = d('pt-teachtopic'))) { const [tp, sb] = b.dataset.ptTeachtopic.split('|'); S = null; lessonTask = { skill: `${sb}|${tp}`.toLowerCase(), topic: tp, subject: sb, kind: 'learn', n: O?.tasks.find((k) => k.kind === 'learn')?.n || 6 }; tab = 'lesson'; return draw(); }
  if ((b = d('pt-resume'))) { try { const r = await H.getJSON(`/api/path/resume?owner=${H.sid}&sid=${b.dataset.ptResume}`); r.kind === 'lesson' ? LZ.resumeLesson(r) : r.kind === 'quiz' ? LZ.resumeQuiz(r) : open(r); } catch (e) { H.toast(e.message, true); } return; }
  if ((b = d('pt-check'))) return begin('check', '', b.dataset.ptCheck);
  if ((b = d('pt-topic'))) { const lv = b.dataset.lv; return begin(lv === 'known' ? 'review' : lv === 'weak' ? 'fix' : lv === 'likely' ? 'quick' : 'learn', b.dataset.ptTopic); }
  if ((b = d('pt-focus'))) { let f = [...(O.student.focus || [])]; const s = b.dataset.ptFocus; f = f.includes(s) ? f.filter((x) => x !== s) : [...f, s].slice(-3);
    try { await H.api('/api/path/student', { json: { owner: H.sid, focus: f } }); } catch (e) { return H.toast(e.message, true); } return loadPath(H); }
  if ((b = d('pt-open'))) { O._open = O._open === b.dataset.ptOpen ? '' : b.dataset.ptOpen; return draw(); }
  if ((b = d('pt-nav'))) return document.querySelector(`#rail [data-nav="${b.dataset.ptNav}"]`)?.click();
  if ((b = d('pt-pick'))) return pick(b.dataset.ptPick);
  if (d('pt-next')) return next();
  if (d('pt-why')) { const q = S.question, a = q.options.find((o) => o[0] === S.feedback.answer); return H.ask(`Explain this exam question and why the answer is "${a ? a[1] : S.feedback.answer}":\n${q.stem}\n${q.options.map((o) => o[0] + '. ' + o[1]).join('\n')}`); }
  if (d('pt-back')) { S = null; tab = 'today'; return loadPath(H); }
});
document.addEventListener('toggle', (ev) => { const s = ev.target.closest?.('[data-pt-sub]'); if (s && O && s.open) O._open = s.dataset.ptSub; }, true);
document.addEventListener('keydown', (ev) => {
  if (!S || S.done || /INPUT|TEXTAREA/.test(document.activeElement?.tagName || '') || document.activeElement?.isContentEditable) return;
  if (!$('#path-page .pt-sit')?.offsetParent) return;
  const k = ev.key.toUpperCase();
  if (!S.feedback && S.question.options.some((o) => o[0] === k)) { ev.preventDefault(); pick(k); }
  else if (S.feedback && ev.key === 'Enter') { ev.preventDefault(); next(); }
});
