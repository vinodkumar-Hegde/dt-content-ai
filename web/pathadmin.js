// Admin → Learning engine. Five steps in order: sort the questions, say which topics come first, set the rules, watch the students, check doubtful questions.
let A = null, D = null, openSub = '', labPage = 0, timer = null, pre = { s1: '', t1: '', s2: '', t2: '' };
import { stepify } from '/static/steps.js';
const $ = (s, r = document) => r.querySelector(s);
const onTab = (t) => !!document.querySelector(`nav.tabs [data-tab="${t}"].on`);      // a page that finishes loading late must not draw over the page the admin has moved to

const pc = (a, b) => (b ? Math.round(100 * a / b) : 0);

export async function renderPathAdmin(helpers, quiet) {
  A = helpers;
  if (!quiet) $('#main').innerHTML = '<div class="empty">Loading…</div>';
  try { D = await A.api('/api/admin/path'); } catch (e) { return A.toast(e.message, true); }
  try { D.links = await A.api('/api/admin/path/links'); } catch { D.links = { suggested: [], job: {} }; }
  if (!onTab('path')) return;
  draw();
  clearTimeout(timer);
  const c = D.coverage;
  if (c.build.running || c.sort.running) timer = setTimeout(() => { if ($('#pa-root')) renderPathAdmin(A, true); }, 5000);
}

function draw() {
  const e = A.esc, c = D.coverage, subs = c.subjects;
  const topics = subs.reduce((n, s) => n + s.topics.length, 0), ready = subs.reduce((n, s) => n + s.topics.length - s.thin, 0);
  const total = subs.reduce((n, s) => n + s.total, 0), filed = subs.reduce((n, s) => n + s.filed, 0);
  const waiting = subs.reduce((n, s) => n + s.labels.filter((l) => !l.skill && l.guess && l.n >= 20).length, 0);
  const busy = c.build.running ? `Sorting by label: subject ${c.build.done + 1} of ${c.build.total}…` : c.sort.running ? `Reading questions one by one: ${e(c.sort.subject)} ${A.num(c.sort.done)} of ${A.num(c.sort.total)}…` : '';
  if (!openSub) openSub = (subs.find((x) => x.labels.some((l) => !l.skill && l.guess && l.n >= 20)) || subs[0]).subject;
  const cur = subs.find((x) => x.subject === openSub) || subs[0];
  const rows = subs.map((s) => { const r = c.sort_report[s.subject] || {}, w = s.labels.filter((l) => !l.skill && l.guess && l.n >= 20).length;
    return `<button class="sr-row ${s.subject === cur.subject ? 'on' : ''}" data-pa-open="${e(s.subject)}"><b>${e(s.subject)}</b><small>${pc(s.filed, s.total)}% of questions filed · ${s.topics.length - s.thin} of ${s.topics.length} topics ready${w ? ` · <span class="warnc">${w} labels waiting</span>` : ''}${r.precision ? ` · reading pass ${Math.round(r.precision * 100)}% right` : ''}</small></button>`; }).join('');
  const allTopics = (sub) => (subs.find((s) => s.subject === sub)?.topics || []).map((t) => `<option value="${e(t.key)}">${e(t.topic)}</option>`).join('');
  const subOpts = (sel) => '<option value="">Subject…</option>' + subs.map((s) => `<option ${s.subject === sel ? 'selected' : ''}>${e(s.subject)}</option>`).join('');
  const R = D.rules, RI = D.rule_info;
  $('#main').innerHTML = `<div class="ov" id="pa-root">
    <section class="kpis k4">${A.kpi(ready, 'Topics ready', `of ${topics}: each has 15 or more questions`)}${A.kpi(filed, 'Questions in use', `of ${A.num(total)} usable in the bank`)}${A.kpi(D.totals.week, 'Answers this week', `${A.num(D.totals.answers)} in all`)}${A.kpi(D.students.length, 'Students on a path', '')}</section>
    <section class="card"><div class="ch"><h3>How the engine works</h3></div><p class="sm" style="line-height:1.65;margin:0">Every syllabus topic is a skill. Each answer a student gives moves the engine's estimate of how well they know that topic, and of how hard that question is. Each day it gives every student their own list: revision that has come due, weak topics to repair, then the next new topic. No AI model writes any of this: the questions and keys come from your question bank, and the rules are the settings in step 3.</p></section>

    <section class="card"><div class="ch"><h3>Step 1 · Sort the questions into topics</h3><small class="muted">A topic needs at least 15 questions before students can work on it.</small></div>
      ${busy ? `<p class="okc sm">${busy}</p>` : ''}${c.build.error || c.sort.error ? `<p class="warnc sm">${e(c.build.error || c.sort.error)}</p>` : ''}
      <p class="sm" style="margin:0 0 10px">The app first files questions by the bank's own label, only where the label plainly matches a topic. ${waiting ? `<b>${waiting} labels are waiting for you</b>: open a subject and accept or change the suggestion.` : ''} Then it can file the rest by reading each question and comparing it with questions already filed. It tests itself first and files only where it is right 9 times in 10.</p>
      <div class="row-f"><button class="small" data-pa-build ${busy ? 'disabled' : ''}>Sort by label again</button><button class="primary small" data-pa-sort="" ${busy ? 'disabled' : ''}>File the rest by reading each question (all subjects)</button></div>
      <div class="sr-cols pa-cols"><div class="sr-col"><h4>Subject</h4>${rows}</div><div class="sr-col wide">${subject(cur)}</div></div></section>

    <section class="card"><div class="ch"><h3>Step 2 · Which topics come first</h3><small class="muted">Optional. A student is not given a topic until the ones it needs are known.</small></div>
      <div class="row-f" style="gap:8px"><div><label>Topic</label><div style="display:flex;gap:6px"><select id="pa-s1">${subOpts(pre.s1)}</select><select id="pa-t1">${allTopics(pre.s1)}</select></div></div>
        <div><label>needs this first</label><div style="display:flex;gap:6px"><select id="pa-s2">${subOpts(pre.s2)}</select><select id="pa-t2">${allTopics(pre.s2)}</select></div></div><button class="primary small" data-pa-preadd>Add</button></div>
      ${D.prereqs.length ? `<table class="tb"><tbody>${D.prereqs.map((p, i) => `<tr><td><b>${e(p.topic)}</b> <small class="muted">${e(p.subject)}</small></td><td>needs</td><td><b>${e(p.needs_topic)}</b> <small class="muted">${e(p.needs_subject)}</small></td><td><label class="sm muted">and exercises it <input type="number" min="0" max="100" step="10" value="${Math.round((p.weight || 0) * 100)}" data-pa-w="${i}" style="width:70px"> %</label></td><td><button class="small danger" data-pa-predel="${i}">Remove</button></td></tr>`).join('')}</tbody></table>
      <p class="sm muted" style="margin:6px 0 0">“Exercises it” is how much of the earlier topic a student practises while working on the later one. At 50%, passing work on the later topic pushes the earlier topic's revision back by half its gap, and failing a review of the earlier topic pulls the later one forward. Leave 0 when the earlier topic is only needed for understanding.</p>` : '<p class="muted sm" style="margin:0">None yet. Without any, topics are given in syllabus order.</p>'}
      <h4 style="margin:16px 0 6px">Suggested links <button class="small" data-pa-suggest ${D.links.job.running ? 'disabled' : ''}>${D.links.job.running ? `Measuring… ${D.links.job.done} of ${D.links.job.total}` : 'Measure from the question bank'}</button></h4>
      ${D.links.suggested.length ? `<table class="tb"><tbody>${D.links.suggested.slice(0, 12).map((x, i) => `<tr><td><b>${e(x.topic)}</b> <small class="muted">${e(x.subject)}</small></td><td>uses</td><td><b>${e(x.needs_topic)}</b> <small class="muted">${e(x.needs_subject)}</small></td><td>in ${Math.round(x.weight * 100)}% of its questions</td><td><button class="small primary" data-pa-accept="${i}">Accept</button></td></tr>`).join('')}</tbody></table>` : '<p class="muted sm" style="margin:0">None to suggest. A suggestion needs one topic\'s exam questions to name another topic\'s main points; a subject expert can add links above at any time.</p>'}</section>

    <section class="card"><div class="ch"><h3>Step 3 · Rules</h3><small class="muted">Changes apply to every student from their next question.</small></div>
      <div class="pa-rules">${Object.keys(RI).map((k) => `<label class="pa-rule"><span><b>${e(RI[k].label)}</b>${RI[k].help ? `<small class="muted">${e(RI[k].help)}</small>` : ''}</span><input type="number" data-pa-rule="${k}" min="${RI[k].min}" max="${RI[k].max}" value="${R[k]}"><small class="muted">${RI[k].min} to ${RI[k].max} · usual ${RI[k].default}</small></label>`).join('')}</div>
      <button class="primary small" data-pa-rules>Save the rules</button></section>

    <section class="card"><div class="ch"><h3>Step 4 · Students</h3><small class="muted">Who is working, and where the whole group struggles.</small></div>
      ${D.students.length ? `<table class="tb"><thead><tr><th>Student</th><th>Answers</th><th>Right</th><th>Topics known</th><th>This week</th><th>Last seen</th><th></th></tr></thead><tbody>${D.students.slice(0, 40).map((s) => `<tr><td>${e(s.label)}</td><td>${A.num(s.c)}</td><td>${pc(s.ok, s.c)}%</td><td>${s.known}</td><td>${s.week}</td><td>${A.ago(s.last)}</td><td><button class="small danger" data-pa-forget="${e(s.owner)}">Reset</button></td></tr>`).join('')}</tbody></table>` : '<p class="muted sm" style="margin:0">No student has answered a question on My path yet.</p>'}
      ${D.hardest.length ? `<h4 style="margin:16px 0 6px">Hardest topics for the group</h4><table class="tb"><tbody>${D.hardest.map((h) => `<tr><td><b>${e(h.topic)}</b> <small class="muted">${e(h.subject)}</small></td><td>${h.right}% right</td><td>${h.answers} answers · ${h.students} student${h.students === 1 ? '' : 's'}</td></tr>`).join('')}</tbody></table>` : ''}</section>

    <section class="card"><div class="ch"><h3>Step 5 · Questions to check</h3><small class="muted">Six or more answers and at most one in four right. Often a wrong key or unclear wording.</small></div>
      ${D.suspects.length ? D.suspects.map((q) => `<div class="pa-q"><p><b>${e(q.subject)}</b> · ${q.right} of ${q.n} right · students chose ${q.picks.map((p) => `${e(p[0])} ×${p[1]}`).join(', ')}</p><p>${e(q.stem)}</p><ol type="A">${q.options.map((o) => `<li class="${o[0] === q.answer ? 'okc' : ''}">${e(o[1])}${o[0] === q.answer ? ' (key)' : ''}</li>`).join('')}</ol>
        <button class="small ${q.flagged ? '' : 'danger'}" data-pa-flag="${q.id}" data-on="${q.flagged ? 0 : 1}">${q.flagged ? 'Put back in use' : 'Take out of use'}</button></div>`).join('') : '<p class="muted sm" style="margin:0">Nothing to check yet. Questions appear here once enough students have answered them.</p>'}</section>
  </div>`;
  if (pre.t1) $('#pa-t1').value = pre.t1; if (pre.t2) $('#pa-t2').value = pre.t2;
  stepify($('#pa-root'), 'path');
}

function subject(s) {
  const e = A.esc, opts = (sel) => '<option value="">Leave out</option>' + s.topics.map((t) => `<option value="${e(t.key)}" ${t.key === sel ? 'selected' : ''}>${e(t.topic)}</option>`).join('');
  const wait = s.labels.filter((l) => !l.skill), done = s.labels.filter((l) => l.skill);
  const row = (l, i, list) => `<div class="pa-lab"><span><b>${e(l.label || '(no label)')}</b> <small class="muted">${A.num(l.n)} questions${l.manual ? ' · set by hand' : ''}</small></span><select data-pa-lsel="${list}:${i}">${opts(l.skill || l.guess)}</select><button class="small ${l.skill ? '' : 'primary'}" data-pa-lset="${list}:${i}">${l.skill ? 'Change' : 'File here'}</button></div>`;
  return `<div class="pa-sub"><div class="pa-chips">${s.topics.map((t) => `<span class="pa-chip ${t.questions < 15 ? 'thin' : ''}">${e(t.topic)} <b>${A.num(t.questions)}</b></span>`).join('')}</div>
    <div class="row-f" style="margin:10px 0"><b>${e(s.subject)}</b><span class="muted sm">${A.num(s.filed)} of ${A.num(s.total)} questions filed</span><button class="small" data-pa-sort="${e(s.subject)}">File the rest by reading each question</button></div>
    <h4>Labels waiting for you (${wait.length})</h4><p class="muted sm" style="margin:0 0 6px">The bank's own label for a group of questions. The suggestion is the nearest topic: check it, change it if wrong, or leave the group out.</p>
    ${wait.length > 6 ? `<div class="row-f" style="margin:0 0 4px"><span class="muted sm">${labPage * 6 + 1} to ${Math.min(labPage * 6 + 6, wait.length)} of ${wait.length}, largest first</span><button class="small" data-pa-lpage="-1" ${labPage ? '' : 'disabled'}>← Earlier</button><button class="small" data-pa-lpage="1" ${(labPage + 1) * 6 < wait.length ? '' : 'disabled'}>Later →</button></div>` : ''}
    ${wait.slice(labPage * 6, labPage * 6 + 6).map((l, i) => row(l, labPage * 6 + i, 'w')).join('') || '<p class="muted sm">None.</p>'}
    <details class="how"><summary>Labels already filed (${done.length}): change one</summary><div style="max-height:220px;overflow-y:auto">${done.slice(0, 60).map((l, i) => row(l, i, 'd')).join('')}</div></details></div>`;
}

document.addEventListener('change', (ev) => {
  if (!A || !ev.target.closest('#pa-root')) return;
  const id = ev.target.id;
  if (id === 'pa-s1' || id === 'pa-s2') { pre[id === 'pa-s1' ? 's1' : 's2'] = ev.target.value; pre[id === 'pa-s1' ? 't1' : 't2'] = ''; draw(); }
  if (id === 'pa-t1') pre.t1 = ev.target.value; if (id === 'pa-t2') pre.t2 = ev.target.value;
  if (ev.target.dataset.paW != null) { const p = D.prereqs[+ev.target.dataset.paW]; A.api('/api/admin/path/weight', { json: { skill: p.skill, needs: p.needs, weight: Math.max(0, Math.min(100, +ev.target.value || 0)) / 100 } }).then(() => A.toast('Saved.')).catch((e) => A.toast(e.message, true)); }
});
document.addEventListener('click', async (ev) => {
  if (!A || !ev.target.closest('#pa-root')) return;
  const d = (k) => ev.target.closest(`[data-${k}]`); let b;
  try {
    if ((b = d('pa-open'))) { openSub = b.dataset.paOpen; labPage = 0; return draw(); }
    if ((b = d('pa-lpage'))) { labPage = Math.max(0, labPage + +b.dataset.paLpage); return draw(); }
    if (d('pa-build')) { await A.api('/api/admin/path/build?redo=true', { method: 'POST' }); A.toast('Sorting by label. Labels you set by hand are kept.'); return renderPathAdmin(A, true); }
    if ((b = d('pa-sort'))) { await A.api('/api/admin/path/sort', { json: { subjects: b.dataset.paSort ? [b.dataset.paSort] : [] } }); A.toast('Started. This runs in the background; you can leave the page.'); return renderPathAdmin(A, true); }
    if ((b = d('pa-lset'))) { const [list, i] = b.dataset.paLset.split(':'); const s = D.coverage.subjects.find((x) => x.subject === openSub); const l = s.labels.filter((x) => (list === 'w' ? !x.skill : x.skill))[+i];
      const sel = $(`[data-pa-lsel="${b.dataset.paLset}"]`).value; await A.api('/api/admin/path/label', { json: { subject: openSub, label: l.label, skill: sel } }); A.toast(sel ? 'Filed.' : 'Left out.'); return renderPathAdmin(A, true); }
    if (d('pa-preadd')) { const t1 = $('#pa-t1').value, t2 = $('#pa-t2').value; if (!t1 || !t2) return A.toast('Choose both topics.', true); await A.api('/api/admin/path/prereq', { json: { skill: t1, needs: t2, on: true } }); return renderPathAdmin(A, true); }
    if (d('pa-suggest')) { await A.api('/api/admin/path/links/suggest', { method: 'POST' }); A.toast('Measuring. This takes a minute or two.'); setTimeout(() => $('#pa-root') && renderPathAdmin(A, true), 5000); return renderPathAdmin(A, true); }
    if ((b = d('pa-accept'))) { const x = D.links.suggested[+b.dataset.paAccept]; await A.api('/api/admin/path/weight', { json: { skill: x.skill, needs: x.needs, weight: x.weight } }); A.toast('Link added.'); return renderPathAdmin(A, true); }
    if ((b = d('pa-predel'))) { const p = D.prereqs[+b.dataset.paPredel]; await A.api('/api/admin/path/prereq', { json: { skill: p.skill, needs: p.needs, on: false } }); return renderPathAdmin(A, true); }
    if (d('pa-rules')) { const v = {}; document.querySelectorAll('[data-pa-rule]').forEach((i) => (v[i.dataset.paRule] = +i.value)); await A.api('/api/admin/path/rules', { json: v }); A.toast('Rules saved.'); return renderPathAdmin(A, true); }
    if ((b = d('pa-forget'))) { if (!confirm('Remove this student\'s whole path (answers, levels, revision dates)? This cannot be undone.')) return; await A.api('/api/admin/path/forget?owner=' + encodeURIComponent(b.dataset.paForget), { method: 'POST' }); A.toast('Removed.'); return renderPathAdmin(A, true); }
    if ((b = d('pa-flag'))) { await A.api('/api/admin/path/flag', { json: { qid: +b.dataset.paFlag, on: b.dataset.on === '1' } }); return renderPathAdmin(A, true); }
  } catch (e) { A.toast(e.message, true); }
});
