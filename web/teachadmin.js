// Admin → Teaching engine. The pilot unit and what it still lacks, the teaching rules, question review and corrections,
// the trace of every teaching decision, essay marking lists, and the evaluation.
let A = null, D = null, IT = { only: 'todo', offset: 0, data: null, fix: null, preview: null, qid: 0 }, openTrace = 0, openRub = 0, timer = null;
import { stepify } from '/static/steps.js';
const $ = (s, r = document) => r.querySelector(s);
const onTab = (t) => !!document.querySelector(`nav.tabs [data-tab="${t}"].on`);      // a page that finishes loading late must not draw over the page the admin has moved to

let refresh = () => renderTeachAdmin(A, true), redraw = () => draw();
let BK = { subject: '', skill: '', q: '', state: '', offset: 0, sum: null, data: null };
const nm = (v, suffix = '') => (v == null ? '<span class="muted">not measured</span>' : v + suffix);
const pct = (r, n) => (n ? Math.round(100 * r / n) + '%' : null);

export async function renderTeachAdmin(helpers, quiet) {
  A = helpers; refresh = () => renderTeachAdmin(A, true); redraw = () => draw();
  if (!quiet) $('#main').innerHTML = '<div class="empty">Loading…</div>';
  try { D = await A.api('/api/admin/teach'); if (D.pilot.unit) IT.data = await A.api(`/api/admin/teach/items?skill=${encodeURIComponent(D.pilot.unit.key)}&offset=${IT.offset}&only=${IT.only}&qid=${IT.qid}`); } catch (e) { return A.toast(e.message, true); }
  if (!onTab('teach')) return;
  draw();
  clearTimeout(timer);
  if (D.eval.job.running) timer = setTimeout(() => { if ($('#ta-root')) renderTeachAdmin(A, true); }, 4000);
}

function draw() {
  const e = A.esc, p = D.pilot, u = p.unit, us = D.usage;
  const src = p.sources.map((s) => `<tr><td><b>${e(s.name)}</b></td><td>${e(s.subject)}</td><td>${A.num(s.chunks)} passages</td><td class="${s.verified ? 'okc' : 'warnc'}">${s.verified ? `Verified by ${e(s.verified_by)} · ${A.ago(s.verified_at)}` : 'Not verified: students get nothing from this file'}</td></tr>`).join('');
  const rules = D.rules.map((r, i) => `<tr><td>${i + 1}</td><td>${e(r.text)}</td><td>${r.fixed ? '<span class="muted sm">always on</span>' : `<button class="small ${r.on ? '' : 'primary'}" data-ta-rule="${r.id}" data-on="${r.on ? 0 : 1}">${r.on ? 'Switch off' : 'Switch on'}</button>`}</td><td class="${r.on ? 'okc' : 'warnc'}">${r.on ? 'On' : 'Off'}</td></tr>`).join('')
    + D.after.map((r) => `<tr><td>then</td><td>${e(r.text)}</td><td><span class="muted sm">always on</span></td><td class="okc">On</td></tr>`).join('');
  const rep = D.eval.last?.report?.kinds || {}, KN = { direct: 'Direct doubts', ambiguous: 'Ambiguous questions', wrong_answer: 'Wrong-answer explanations', unsupported: 'Questions the books cannot answer', image: 'Image tasks', delayed: 'Delayed follow-ups' };
  const cell = (c, key) => (c && c.n ? `${c[key]} of ${c.n}` : '<span class="muted">not measured</span>');
  const evalRows = Object.keys(KN).map((k) => { const v = rep[k]; if (!v) return `<tr><td>${KN[k]}</td><td colspan="7"><span class="muted">not measured: no ${D.eval.last?.report?.include_drafts ? '' : 'reviewed '}items of this kind</span></td></tr>`;
    return `<tr><td>${KN[k]}<br><small class="muted">${v.reviewed} reviewed${v.drafts ? `, ${v.drafts} unreviewed` : ''}</small></td><td>${cell(v.hybrid, 'found')}</td><td>${cell(v.graph, 'found')}</td><td>${k === 'unsupported' ? cell(v.hybrid, 'abstained') + ' declined' : cell(v.hybrid, 'supported')}</td><td>${k === 'unsupported' ? cell(v.graph, 'abstained') + ' declined' : cell(v.graph, 'supported')}</td>
      <td>${v.hybrid.median_ms ? (v.hybrid.median_ms / 1000).toFixed(1) + ' s / ' + (v.graph.median_ms / 1000).toFixed(1) + ' s' : '<span class="muted">not measured</span>'}</td><td>${v.action.n ? `${v.action.right} of ${v.action.n}` : '<span class="muted">not measured</span>'}</td><td>${v.better ? (v.better === 'graph' ? 'With graph' : 'Without graph') : '–'}${v.hybrid.failed + v.graph.failed ? `<br><small class="warnc">${v.hybrid.failed + v.graph.failed} failed</small>` : ''}</td></tr>`; }).join('');
  $('#main').innerHTML = `<div class="ov" id="ta-root">
    <section class="kpis k4">${A.kpi(u ? u.reviewed : 0, 'Reviewed questions', u ? 'in ' + u.topic : '')}${A.kpi(us.help.n, 'Explanations given', us.help.n ? `${us.help.insufficient} not in the books` : 'none yet')}${A.kpi(D.gaps.length, 'Unresolved doubts', 'the books could not answer')}${A.kpi(D.rubrics.filter((r) => r.status === 'draft').length, 'Essay lists to review', '')}</section>

    <section class="card"><div class="ch"><h3>1 · Pilot unit</h3><small class="muted">The first release is built around one unit. Chosen from what your sources and question bank actually hold.</small></div>
      <div class="row-f"><div><label>Unit</label><select id="ta-pilot">${p.candidates.map((c) => `<option value="${e(c.key)}" ${u && c.key === u.key ? 'selected' : ''}>${e(c.subject)}: ${e(c.topic)} (${c.passages} passages, ${c.questions} questions, ${c.figures} figures)</option>`).join('')}</select></div></div>
      ${u ? `<div class="pa-chips"><span class="pa-chip">Verified passages naming the topic <b>${u.passages}</b></span><span class="pa-chip">Verified figures <b>${u.figures}</b></span><span class="pa-chip">Questions filed <b>${A.num(u.questions)}</b></span><span class="pa-chip ${u.reviewed < 30 ? 'thin' : ''}">Reviewed questions <b>${u.reviewed}</b></span>
        <span class="pa-chip ${u.types.recall ? '' : 'thin'}">Recall <b>${u.types.recall || 0}</b></span><span class="pa-chip ${u.types.visual ? '' : 'thin'}">Visual <b>${u.types.visual || 0}</b></span><span class="pa-chip ${u.types.application ? '' : 'thin'}">Application <b>${u.types.application || 0}</b></span><span class="pa-chip ${u.prereqs ? '' : 'thin'}">Needs-first links <b>${u.prereqs}</b></span></div>` : ''}
      ${p.missing.length ? `<h4 style="margin:14px 0 4px">Still missing</h4><ul class="sm" style="margin:0;line-height:1.7">${p.missing.map((m) => `<li>${e(m)}</li>`).join('')}</ul>` : '<p class="okc sm">Nothing is missing for this unit.</p>'}
      <details class="how"><summary>Sources and their verification (${p.sources.length})</summary><table class="tb"><tbody>${src}</tbody></table><p class="sm muted">Verify or un-verify a file in Teach the tutor. Changing it makes every stored answer built on the old state be worked out again.</p></details></section>

    <section class="card"><div class="ch"><h3>2 · Teaching rules</h3><small class="muted">Tried in this order when a student asks for help. Code applies them; no AI model chooses the step.</small></div>
      <table class="tb"><tbody>${rules}</tbody></table></section>

    <section class="card"><div class="ch"><h3>3 · Review questions${u ? ' in ' + e(u.topic) : ''}</h3><small class="muted">A reviewed question is preferred for follow-ups. Tag what it tests so recall, visual and application are tracked apart.</small></div>
      <div class="row-f"><select id="ta-only"><option value="todo" ${IT.only === 'todo' ? 'selected' : ''}>Not reviewed yet</option><option value="reviewed" ${IT.only === 'reviewed' ? 'selected' : ''}>Reviewed</option><option value="" ${IT.only === '' ? 'selected' : ''}>All</option></select>
        ${IT.qid ? `<button class="small" data-ta-all>Showing question #${IT.qid} only: show the list</button>` : ''}<span class="muted sm">${IT.data && !IT.qid ? `${IT.offset + 1} to ${Math.min(IT.offset + 15, IT.data.total)} of ${A.num(IT.data.total)}` : ''}</span><button class="small" data-ta-page="-15" ${IT.offset ? '' : 'disabled'}>← Earlier</button><button class="small" data-ta-page="15" ${IT.data && IT.offset + 15 < IT.data.total ? '' : 'disabled'}>Later →</button></div>
      ${(IT.data?.items || []).map((q) => fold(q, q.exam ? 'real NEET PG paper' : '')).join('') || '<p class="muted sm">None.</p>'}</section>

    <section class="card"><div class="ch"><h3>4 · Why the engine did what it did</h3><small class="muted">Every time a student asked for help: the rule, the evidence, and what happened next.</small></div>
      ${D.trace.length ? `<table class="tb"><thead><tr><th>When</th><th>Student</th><th>Topic</th><th>Asked for</th><th>Step chosen</th><th>Result</th><th></th></tr></thead><tbody>${D.trace.map(traceRow).join('')}</tbody></table>` : '<p class="muted sm" style="margin:0">No student has asked for help yet.</p>'}</section>

    <section class="card"><div class="ch"><h3>5 · Doubts the books could not answer</h3><small class="muted">Most asked first. Add or verify a source that covers them, in Teach the tutor.</small></div>
      ${D.gaps.length ? `<table class="tb"><tbody>${D.gaps.map((g) => `<tr><td>${e(g.question)}</td><td>asked ${g.asked}×</td><td>${A.ago(g.last)}</td></tr>`).join('')}</tbody></table><button class="small" data-go="guide">Open Teach the tutor</button>` : '<p class="muted sm" style="margin:0">None open.</p>'}</section>

    <section class="card"><div class="ch"><h3>6 · Essay marking lists</h3><small class="muted">Built from your verified books when a student first writes on a question. Students are told a list is unreviewed until you review it.</small></div>
      ${D.rubrics.map(rubric).join('') || '<p class="muted sm" style="margin:0">None yet. A list appears here when a student starts an essay.</p>'}</section>

    <section class="card"><div class="ch"><h3>7 · Evaluation</h3><small class="muted">Numbers come only from reviewed items and real use. Anything else says “not measured”.</small></div>
      <h4 style="margin:0 0 6px">From real use</h4>
      <table class="tb"><tbody>
        <tr><td>Explanations given</td><td>${us.help.n || nm(null)}</td><td>Books could not support</td><td>${us.help.n ? us.help.insufficient : nm(null)}</td></tr>
        <tr><td>Model calls per explanation</td><td>${nm(us.help.calls_avg)}</td><td>Typical wait</td><td>${us.help.median_ms ? (us.help.median_ms / 1000).toFixed(1) + ' s' : nm(null)}</td></tr>
        <tr><td>Right on a fresh question after help</td><td>${us.after_help ? `${us.after_help.right} of ${us.after_help.n} (${pct(us.after_help.right, us.after_help.n)}), ${us.after_help.students} student${us.after_help.students === 1 ? '' : 's'}` : nm(null)}</td><td>Help given with no unseen question to follow</td><td>${us.transfer_not_assessed}</td></tr>
        <tr><td>Right on a fresh question after a delay</td><td>${us.delayed && us.delayed.n ? `${us.delayed.right} of ${us.delayed.n}, ${us.delayed.students} student${us.delayed.students === 1 ? '' : 's'}` : nm(null)}</td><td>Saved items now due (eligible)</td><td>${us.delayed ? `${us.delayed.eligible_items} items, ${us.delayed.eligible_students} student${us.delayed.eligible_students === 1 ? '' : 's'}` : 0}</td></tr>
        <tr><td>Learning gain against a standard explanation</td><td colspan="3">${nm(null)} <span class="muted sm">: needs a real student pilot with a comparison group</span></td></tr></tbody></table>
      <h4 style="margin:16px 0 6px">Replayable test set (${D.eval.items.filter((x) => x.status === 'reviewed').length} reviewed, ${D.eval.items.filter((x) => x.status !== 'reviewed').length} waiting for review)</h4>
      <div class="row-f"><button class="primary small" data-ta-run="0" ${D.eval.job.running ? 'disabled' : ''}>Run on reviewed items</button><button class="small" data-ta-run="1" ${D.eval.job.running ? 'disabled' : ''}>Run including unreviewed (software check only)</button>
        <span class="muted sm">${D.eval.job.running ? `Running: ${D.eval.job.done} of ${D.eval.job.total}…` : D.eval.last ? `Last run ${A.ago(D.eval.last.finished || D.eval.last.started)}${D.eval.last.report?.include_drafts ? ' · included unreviewed items, so these are not accuracy figures' : ''}` : 'Never run'}</span></div>
      ${D.eval.last?.error ? `<p class="warnc sm">${e(D.eval.last.error)}</p>` : ''}
      <table class="tb"><thead><tr><th>Kind</th><th>Expected passage found<br><small>without graph</small></th><th><small>with graph</small></th><th>Answer supported<br><small>without graph</small></th><th><small>with graph</small></th><th>Typical time</th><th>Right teaching step</th><th>Better</th></tr></thead><tbody>${evalRows}</tbody></table>
      <details class="how"><summary>Add a test doubt</summary><div class="row-f" style="gap:8px;margin-top:8px"><div><label>Kind</label><select id="ta-ek">${Object.entries(KN).map(([k, l]) => `<option value="${k}">${l}</option>`).join('')}</select></div><div style="flex:1;min-width:280px"><label>The doubt, as a student would ask it</label><input type="text" id="ta-ep"></div><div><label>Subject</label><input type="text" id="ta-es" value="Anatomy" style="width:120px"></div></div>
        <div class="row-f" style="gap:8px"><div><label>File that must be found (part of its name)</label><input type="text" id="ta-ed" placeholder="Clinical_Anatomy"></div><div><label>Page</label><input type="text" id="ta-el" placeholder="p.204" style="width:90px"></div><div><label>Right teaching step (optional)</label><select id="ta-ea"><option value="">–</option>${['answer', 'clarify', 'compare', 'prerequisite', 'image', 'check', 'explain'].map((x) => `<option>${x}</option>`).join('')}</select></div><button class="primary small" data-ta-eadd>Add, reviewed by me</button></div>
        <p class="sm muted">Leave file and page empty for a question the books should decline. Do not add doubts that are copies of questions used for training.</p></details>
      ${D.eval.items.length ? `<table class="tb"><tbody>${D.eval.items.map((x) => `<tr><td>${KN[x.kind]}</td><td>${e(x.prompt)}</td><td class="sm muted">${e(x.expect.doc || '')} ${e(x.expect.loc || '')} ${e(x.expect.action || '')}</td><td class="${x.status === 'reviewed' ? 'okc' : 'warnc'}">${x.status === 'reviewed' ? 'Reviewed by ' + e(x.reviewer) : 'Not reviewed'}</td><td>${x.status === 'reviewed' ? '' : `<button class="small" data-ta-erev="${x.id}">I reviewed it</button>`} <button class="small danger" data-ta-edel="${x.id}">Delete</button></td></tr>`).join('')}</tbody></table>` : ''}</section>

    <section class="card"><div class="ch"><h3>8 · Database changes</h3><small class="muted">Each change runs once, after a copy of the database is saved in memory/backups.</small></div>
      <table class="tb"><tbody>${D.migrations.map((m) => `<tr><td>${m.version}</td><td>${e(m.name)}</td><td>${m.applied ? 'applied ' + A.ago(m.applied) : 'pending'}</td><td class="sm muted">${e(m.rollback)}</td></tr>`).join('')}</tbody></table></section>
  </div>`;
  stepify($('#ta-root'), 'teach');
}

// ---- Question bank: every imported question, searchable, a few per screen
export async function renderBank(helpers, quiet) {
  A = helpers; refresh = () => renderBank(A, true); redraw = () => drawBank();
  if (!quiet) $('#main').innerHTML = '<div class="empty">Loading…</div>';
  try { if (!BK.sum) BK.sum = await A.api('/api/admin/teach/bank-summary');
    BK.data = await A.api(`/api/admin/teach/bank?subject=${encodeURIComponent(BK.subject)}&skill=${encodeURIComponent(BK.skill)}&q=${encodeURIComponent(BK.q)}&state=${BK.state}&offset=${BK.offset}`); } catch (e) { return A.toast(e.message, true); }
  if (!onTab('bank')) return;
  drawBank();
}
function drawBank() {
  const e = A.esc, s = BK.sum, d = BK.data, topics = s.subjects.find((x) => x.subject === BK.subject)?.topics || [];
  const STATES = [['', 'In use'], ['exam', 'From real NEET PG papers'], ['unfiled', 'Not filed under a topic'], ['reviewed', 'Reviewed by faculty'], ['corrected', 'Corrected'], ['flagged', 'Taken out of use'], ['excluded', 'Left out at import']];
  $('#main').innerHTML = `<div class="ov" id="ta-root">
    <section class="kpis">${A.kpi(s.imported, 'Imported', 'MedMCQA')}${A.kpi(s.usable, 'In use', 'after quality checks')}${A.kpi(s.exam, 'Real exam papers', 'NEET PG')}${A.kpi(s.filed, 'Filed under a topic', 'used by My path')}${A.kpi(s.reviewed, 'Reviewed by faculty', '')}${A.kpi(s.corrected, 'Corrected', '')}</section>
    <section class="card"><div class="row-f" style="gap:8px;margin-bottom:10px">
        <div><label>Subject</label><select id="bk-s"><option value="">All subjects</option>${s.subjects.map((x) => `<option ${x.subject === BK.subject ? 'selected' : ''}>${e(x.subject)}</option>`).join('')}</select></div>
        <div><label>Topic</label><select id="bk-t" ${topics.length ? '' : 'disabled'}><option value="">All topics</option>${topics.map((x) => `<option value="${e(x.key)}" ${x.key === BK.skill ? 'selected' : ''}>${e(x.topic)}</option>`).join('')}</select></div>
        <div><label>Show</label><select id="bk-st">${STATES.map(([k, l]) => `<option value="${k}" ${k === BK.state ? 'selected' : ''}>${l}</option>`).join('')}</select></div>
        <div style="flex:1;min-width:220px"><label>Search the wording</label><input type="text" id="bk-q" value="${e(BK.q)}" placeholder="brachial plexus"></div><button class="primary small" data-bk-go>Search</button></div>
      <div class="row-f" style="margin-bottom:6px"><b>${A.num(d.total)} question${d.total === 1 ? '' : 's'}</b><span class="muted sm">${d.total ? `showing ${d.offset + 1} to ${Math.min(d.offset + d.n, d.total)}` : ''}</span>
        <button class="small" data-bk-page="-1" ${d.offset ? '' : 'disabled'}>← Earlier</button><button class="small" data-bk-page="1" ${d.offset + d.n < d.total ? '' : 'disabled'}>Later →</button></div>
      ${BK.state === 'excluded' ? `<p class="sm muted">Left out when the bank was imported: ${s.left_out.map((x) => `${e(x.why)} ${A.num(x.n)}`).join(' · ')}. Students never see these.</p>` : ''}
      ${d.items.map((q) => fold(q, `${e(q.subject)}${q.filed ? ' → ' + e(q.filed) : ' → not filed under a topic'}${q.left_out ? ` · <span class="warnc">${e(q.left_out)}</span>` : ''}`)).join('') || '<p class="muted sm">No questions match.</p>'}</section></div>`;
}
// one line per question; it opens to the full question, its explanation and the review buttons
let openQ = 0;
function fold(q, meta) {
  const e = A.esc, state = q.review ? '<span class="okc">Reviewed</span>' : q.fixes?.some((f) => f.status === 'published') ? '<span class="okc">Corrected</span>' : '';
  return `<details class="bk-q" data-bk-q="${q.id}" ${openQ === q.id || IT.fix === q.id ? 'open' : ''}><summary><span class="bk-stem">${e(q.stem.slice(0, 150))}${q.stem.length > 150 ? '…' : ''}</span><small class="muted">${meta || ''} ${state}</small></summary>${item(q)}</details>`;
}
document.addEventListener('toggle', (ev) => { const d = ev.target.closest?.('[data-bk-q]'); if (d && d.open) openQ = +d.dataset.bkQ; }, true);

function item(q) {
  const e = A.esc, r = q.review, fx = q.fixes || [], draft = fx.find((f) => f.status === 'draft'), editing = IT.fix === q.id;
  return `<div class="pa-q"><p><small class="muted">#${q.id}${q.exam ? ' · real NEET PG paper' : ''}${q.stats ? ` · ${q.stats.right} of ${q.stats.n} students right` : ''}${q.answer !== q.bank_answer ? ' · key corrected' : ''}</small></p><p>${e(q.stem)}</p>
    <ol type="A">${q.options.map((o) => `<li class="${o[0] === q.answer ? 'okc' : ''}">${e(o[1])}${o[0] === q.answer ? ' (key)' : ''}</li>`).join('')}</ol>
    <p class="sm"><b>Explanation shown to students:</b> ${e(q.explanation || '(none)').slice(0, 700)}</p>
    <div class="row-f" style="gap:8px;margin:6px 0">${r ? `<span class="okc sm">Reviewed by ${e(r.reviewer)}${r.skilltype ? ' · tests ' + r.skilltype : ''}</span><button class="small" data-ta-unrev="${q.id}">Undo review</button>`
      : `<select data-ta-type="${q.id}"><option value="">What does it test?</option><option value="recall">Recall</option><option value="visual">Visual identification</option><option value="application">Application</option></select><button class="primary small" data-ta-rev="${q.id}">Key and explanation are right: mark reviewed</button>`}
      <button class="small" data-ta-fix="${q.id}">${editing ? 'Close' : 'Correct this question'}</button></div>
    ${editing ? `<div class="ta-fix"><div class="row-f" style="gap:8px"><div><label>Correct key</label><select id="ta-fa">${q.options.map((o) => `<option ${o[0] === q.answer ? 'selected' : ''}>${e(o[0])}</option>`).join('')}</select></div><div style="flex:1"><label>Why this change (for the record)</label><input type="text" id="ta-fn"></div></div>
        <label>Explanation students should see</label><textarea id="ta-fe" rows="4">${e(q.explanation || '')}</textarea>
        <div class="row-f" style="gap:8px;margin-top:8px"><button class="small" data-ta-fprev="${q.id}">Preview</button>${IT.preview?.qid === q.id ? `<button class="primary small" data-ta-fpub="${IT.preview.id}">Publish correction (version ${IT.preview.version})</button>` : ''}</div>
        ${IT.preview?.qid === q.id ? `<div class="ta-prev"><small class="muted">As a student will see it after answering:</small><p>${e(IT.preview.preview.stem)}</p><ol type="A">${IT.preview.preview.options.map((o) => `<li class="${o[0] === IT.preview.preview.answer ? 'okc' : ''}">${e(o[1])}${o[0] === IT.preview.preview.answer ? ' ✓' : ''}</li>`).join('')}</ol><p>${e(IT.preview.preview.explanation)}</p></div>` : ''}</div>` : ''}
    ${fx.filter((f) => f.status !== 'draft').length ? `<details class="how"><summary>Corrections (${fx.filter((f) => f.status !== 'draft').length})</summary>${fx.filter((f) => f.status !== 'draft').map((f) => `<p class="sm">Version ${f.version} · ${f.status} · ${e(f.reviewer)} · ${A.ago(f.published)}${f.answer ? ' · key ' + e(f.answer) : ''}${f.note ? ' · ' + e(f.note) : ''} ${f.status === 'published' ? `<button class="small danger" data-ta-fwd="${f.id}">Withdraw</button>` : ''}</p>`).join('')}</details>` : ''}${draft && !editing ? '<p class="warnc sm">A correction is drafted but not published.</p>' : ''}</div>`;
}

function traceRow(t) {
  const e = A.esc, fu = t.followup, open = openTrace === t.id;
  const res = t.status === 'insufficient' ? '<span class="warnc">Books could not support it</span>' : t.status === 'stale' ? '<span class="muted">Out of date: question corrected since</span>' : fu ? (fu.answered ? `<span class="${fu.ok ? 'okc' : 'warnc'}">Fresh question: ${fu.ok ? 'right' : 'wrong'}</span>` : 'Fresh question opened, not answered') : (t.followup_offer?.transfer ? '<span class="muted">No unseen question: transfer not assessed</span>' : 'No follow-up taken');
  return `<tr><td>${A.ago(t.when)}</td><td>${e(t.student)}</td><td>${e(t.topic)}</td><td>${e(t.request)}</td><td><b>${e(t.action)}</b></td><td>${res}</td><td><button class="small" data-ta-trace="${t.id}">${open ? 'Close' : 'Why?'}</button></td></tr>
    ${open ? `<tr><td colspan="7"><div class="ta-why"><p><b>Rule:</b> ${e(t.rule_text)}</p><p><b>Facts it saw:</b> ${Object.entries(t.facts).filter(([, v]) => v !== '' && v !== false && v !== 0).map(([k, v]) => `${e(k.replace(/_/g, ' '))}: ${e(String(v))}`).join(' · ') || 'none'}</p>
      ${t.first_attempt ? `<p><b>The student's first answer (kept as given):</b> chose ${e(t.first_attempt.pick)}, ${t.first_attempt.ok ? 'right' : 'wrong'}${t.first_attempt.guessed ? ', said it was a guess' : ''}</p>` : ''}
      ${t.asked_books ? `<p><b>Asked of the verified books:</b> ${e(t.asked_books)}</p>` : ''}
      <p><b>Evidence used:</b> ${t.evidence.map((x) => (x.figure ? `figure #${x.figure}` : `${e((x.doc || '').replace(/_/g, ' ').slice(0, 40))} ${e(x.loc || '')}`)).join(' · ') || 'none'} <small class="muted">· source state ${e(t.src_version)} · ${t.calls} model call${t.calls === 1 ? '' : 's'} · ${(t.ms / 1000).toFixed(1)} s</small></p>
      ${fu ? `<p><b>Follow-up:</b> question #${fu.qid} (${fu.reviewed ? 'reviewed' : 'not reviewed'}): ${fu.answered ? (fu.ok ? 'answered right' : 'answered wrong') : 'not answered'}</p>` : ''}
      ${t.now ? `<p><b>The student on this topic now:</b> ${t.now.pct}% · ${t.now.right} of ${t.now.answers} counted answers right · ${t.now.known ? 'known' : 'not yet known'}</p>` : ''}
      ${t.qid ? `<p><button class="small" data-ta-goto="${t.qid}">Correct question #${t.qid}</button></p>` : ''}</div></td></tr>` : ''}`;
}

function rubric(r) {
  const e = A.esc, open = openRub === r.id;
  return `<div class="pa-q"><div class="row-f" style="gap:8px;margin:0"><span style="flex:1"><b>${e(r.question)}</b><br><small class="${r.status === 'reviewed' ? 'okc' : 'warnc'}">${r.status === 'reviewed' ? 'Reviewed by ' + e(r.reviewer) : 'Not reviewed'} · ${r.n_points} points · ${r.marks} marks${r.uncovered?.length ? ' · no points for: ' + r.uncovered.map(e).join(', ') : ''}</small></span><button class="small" data-ta-rub="${r.id}">${open ? 'Close' : 'Open'}</button></div>
    ${open ? `<div class="ta-rub">${r.points.map((p, i) => `<div class="ta-rp"><input type="checkbox" checked data-rp-keep="${i}" title="Keep this point"><input type="text" value="${e(p.section)}" data-rp-sec="${i}" style="width:130px"><textarea rows="2" data-rp-text="${i}">${e(p.point)}</textarea><input type="number" min="0.5" max="5" step="0.5" value="${p.weight || 1}" data-rp-w="${i}" style="width:64px" title="Weight">
        <small class="muted" style="grid-column:2 / -1">${e((p.doc || '').replace(/_/g, ' ').slice(0, 50))} ${e(p.loc || '')}: “${e((p.quote || '').slice(0, 220))}…”</small></div>`).join('')}
      <div class="ta-rp"><span></span><input type="text" placeholder="Section" data-rp-sec="${r.points.length}" style="width:130px"><textarea rows="2" placeholder="Add a point of your own" data-rp-text="${r.points.length}"></textarea><input type="number" min="0.5" max="5" step="0.5" value="1" data-rp-w="${r.points.length}" style="width:64px"></div>
      <div class="row-f" style="gap:8px;margin-top:8px"><button class="small" data-ta-rsave="${r.id}">Save changes</button><button class="primary small" data-ta-rrev="${r.id}">${r.status === 'reviewed' ? 'Save and keep reviewed' : 'Save and mark reviewed'}</button><button class="small" data-ta-rbuild="${r.id}">Build again from the books</button></div></div>` : ''}</div>`;
}
const rubPoints = (n) => Array.from({ length: n + 1 }, (_, i) => ({ point: $(`[data-rp-text="${i}"]`)?.value || '', section: $(`[data-rp-sec="${i}"]`)?.value || '', weight: +($(`[data-rp-w="${i}"]`)?.value || 1), keep: $(`[data-rp-keep="${i}"]`) ? $(`[data-rp-keep="${i}"]`).checked : true }));

document.addEventListener('change', async (ev) => {
  if (!A || !ev.target.closest('#ta-root')) return;
  try {
    if (ev.target.id === 'bk-s') { BK.subject = ev.target.value; BK.skill = ''; BK.offset = 0; return refresh(); }
    if (ev.target.id === 'bk-t') { BK.skill = ev.target.value; BK.offset = 0; return refresh(); }
    if (ev.target.id === 'bk-st') { BK.state = ev.target.value; BK.offset = 0; return refresh(); }
    if (ev.target.id === 'ta-pilot') { await A.api('/api/admin/teach/pilot?skill=' + encodeURIComponent(ev.target.value), { method: 'POST' }); IT.offset = 0; A.toast('Pilot unit changed.'); return renderTeachAdmin(A, true); }
    if (ev.target.id === 'ta-only') { IT.only = ev.target.value; IT.offset = 0; return renderTeachAdmin(A, true); }
  } catch (e) { A.toast(e.message, true); }
});
document.addEventListener('click', async (ev) => {
  if (!A || !ev.target.closest('#ta-root')) return;
  const d = (k) => ev.target.closest(`[data-${k}]`); let b;
  const again = () => refresh(), draw = () => redraw();
  try {
    if (d('bk-go')) { BK.q = $('#bk-q').value.trim(); BK.offset = 0; return refresh(); }
    if ((b = d('bk-page'))) { BK.offset = Math.max(0, BK.offset + +b.dataset.bkPage * BK.data.n); return refresh(); }
    if ((b = d('ta-rule'))) { await A.api(`/api/admin/teach/rule?rid=${b.dataset.taRule}&on=${b.dataset.on === '1'}`, { method: 'POST' }); return again(); }
    if ((b = d('ta-page'))) { IT.offset = Math.max(0, IT.offset + +b.dataset.taPage); return again(); }
    if ((b = d('ta-rev'))) { const n = A.who(); if (!n) return; await A.api('/api/admin/teach/item', { json: { qid: +b.dataset.taRev, reviewer: n, skilltype: $(`[data-ta-type="${b.dataset.taRev}"]`).value, on: true } }); A.toast('Marked reviewed.'); return again(); }
    if ((b = d('ta-unrev'))) { await A.api('/api/admin/teach/item', { json: { qid: +b.dataset.taUnrev, reviewer: 'x', on: false } }); return again(); }
    if ((b = d('ta-fix'))) { IT.fix = IT.fix === +b.dataset.taFix ? null : +b.dataset.taFix; IT.preview = null; return draw(); }
    if ((b = d('ta-fprev'))) { const qid = +b.dataset.taFprev; const r = await A.api('/api/admin/teach/fix', { json: { qid, answer: $('#ta-fa').value, explanation: $('#ta-fe').value, note: $('#ta-fn').value } }); const keep = { a: $('#ta-fa').value, e: $('#ta-fe').value, n: $('#ta-fn').value }; IT.preview = { ...r, qid }; draw(); $('#ta-fa').value = keep.a; $('#ta-fe').value = keep.e; $('#ta-fn').value = keep.n; return; }
    if ((b = d('ta-fpub'))) { const n = A.who(); if (!n) return; const r = await A.api(`/api/admin/teach/fix/${b.dataset.taFpub}/publish?reviewer=${encodeURIComponent(n)}`, { method: 'POST' }); IT.fix = null; IT.preview = null; A.toast(`Published as version ${r.version}. ${r.stale_explanations} stored explanation${r.stale_explanations === 1 ? '' : 's'} marked out of date.`); return again(); }
    if ((b = d('ta-fwd'))) { if (!confirm('Withdraw this correction? Students will see the question as it was before it.')) return; await A.api(`/api/admin/teach/fix/${b.dataset.taFwd}/withdraw`, { method: 'POST' }); return again(); }
    if ((b = d('ta-trace'))) { openTrace = openTrace === +b.dataset.taTrace ? 0 : +b.dataset.taTrace; return draw(); }
    if ((b = d('ta-goto'))) { IT.qid = +b.dataset.taGoto; IT.fix = IT.qid; IT.preview = null; await again(); document.querySelector('.ta-fix')?.scrollIntoView({ block: 'center' }); return; }
    if (d('ta-all')) { IT.qid = 0; IT.fix = null; return again(); }
    if ((b = d('ta-rub'))) { openRub = openRub === +b.dataset.taRub ? 0 : +b.dataset.taRub; return draw(); }
    if ((b = d('ta-rsave')) || (b = d('ta-rrev'))) { const id = +(b.dataset.taRsave || b.dataset.taRrev), r = D.rubrics.find((x) => x.id === id); const body = { points: rubPoints(r.points.length) };
      if (b.dataset.taRrev) { const n = A.who(); if (!n) return; body.reviewer = n; } await A.api('/api/admin/teach/rubric/' + id, { json: body }); A.toast(b.dataset.taRrev ? 'Saved and marked reviewed.' : 'Saved. It needs a review again.'); return again(); }
    if ((b = d('ta-rbuild'))) { if (!confirm('Build this list again from the books? Your edits to it will be replaced.')) return; A.toast('Reading the books…'); await A.api(`/api/admin/teach/rubric/${b.dataset.taRbuild}/rebuild`, { method: 'POST' }); return again(); }
    if ((b = d('ta-run'))) { await A.api('/api/admin/teach/eval-run?include_drafts=' + (b.dataset.taRun === '1'), { method: 'POST' }); A.toast('Started.'); return again(); }
    if (d('ta-eadd')) { const n = A.who(); if (!n) return; await A.api('/api/admin/teach/eval', { json: { kind: $('#ta-ek').value, prompt: $('#ta-ep').value, subject: $('#ta-es').value, doc: $('#ta-ed').value, loc: $('#ta-el').value, action: $('#ta-ea').value, reviewer: n } }); A.toast('Added.'); return again(); }
    if ((b = d('ta-erev'))) { const n = A.who(); if (!n) return; await A.api(`/api/admin/teach/eval/${b.dataset.taErev}?reviewer=${encodeURIComponent(n)}`, { method: 'POST' }); return again(); }
    if ((b = d('ta-edel'))) { await A.api(`/api/admin/teach/eval/${b.dataset.taEdel}?delete=true`, { method: 'POST' }); return again(); }
  } catch (e) { A.toast(e.message, true); }
});

document.addEventListener('keydown', (ev) => { if (ev.key === 'Enter' && ev.target.id === 'bk-q') { BK.q = ev.target.value.trim(); BK.offset = 0; refresh(); } });
