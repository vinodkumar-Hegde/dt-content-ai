// Admin → Sources, as four steps in order: 1 Add, 2 Read and correct, 3 Verify, 4 See what the tutor has.
// Every step fits a screen, says in plain words what is going on ("Info and tips"), and ends with Next (or Skip).
// A source can be opened at any time: its progress line, and its content, which can be edited, deleted or moved.
import { stageHead, gear, goTab } from '/static/pipeline.js';
let A = null, D = null, timer = null;
let embed = '';               // when shown as a stage of the cycle ('src-add', 'src-process', 'src-organise'): that stage's tab; '' for the old stand-alone page
const STEP_OF = { 'src-add': 'add', 'src-process': 'check', 'src-organise': 'tree' };
let step = localStorage.getItem('st-src-step') || 'add';
let T = { level: 'subjects', subject: '', skill: '', topic: null, sub: null, tab: 'subs', pg: { topics: 0, passages: 0, subp: 0 } }, L = { page: 0 }, AD = { subject: '', msg: '', err: false, busy: false };
let SY = null;                // the body-system diagrams: how many the picture library has, and the import if one is running
let S = null;                 // the source that is open: { id, data, offset, q, edit }
const $ = (s, r = document) => r.querySelector(s);
const onTab = (t) => !!document.querySelector(`nav.tabs [data-tab="${t}"].on`);      // a page that finishes loading late must not draw over the page the admin has moved to

const KIND = { pdf: 'Book or PDF', video: 'Lecture recording', transcript: 'Lecture transcript', image: 'Picture', album: 'Pictures', text: 'Notes' };
const STEPS = [['add', 'Add a source'], ['check', 'Read and correct'], ['verify', 'Verify'], ['tree', 'What the tutor has']];
const TIPS = {
  add: ['A source is anything the tutor should learn from: a textbook or notes (PDF), a recorded lecture (video or audio), a YouTube lecture, a transcript, or pictures.',
    'After you add one, the app does the rest by itself: it reads the source, cuts it into short passages, and files each passage under a topic of the course. That is what “training the tutor” means here. There is no train button to press.',
    'A book takes some minutes to read; a long recording takes longer because it is listened to on this computer. You can leave the page: it carries on.',
    'Nothing you add reaches students until a person verifies it in step 3.'],
  check: ['Open a source to see where it has got to and to read what the app understood from it.',
    'Correct words it got wrong (this happens most in recordings and scanned pages), and delete rubbish such as contents pages, an index or adverts. Your changes are used the next time a student asks.',
    'You can rename a source, move it to another subject, or remove it completely.',
    'For a clean typed PDF you can skip this step.'],
  verify: ['Verifying means a named person confirms the source is correct. Your name and the time are recorded.',
    'Students are answered only from verified sources. An unverified source is stored and searchable by you, but students get nothing from it.',
    'You can undo a verification at any time; the source then stops being used for students straight away.'],
  tree: ['This is what the tutor can teach from, arranged like the course: subject, then topic, then sub-topic.',
    'A topic that says “no passages” has no source yet: add one for it in step 1. Only passages that clearly belong to a topic are shown under it; the rest are still searched when a student asks.',
    '“Our own model” and “tuning” are separate and optional. They live under Settings. The tutor does not need them to use your sources.'],
};

let turn = 0;                 // only the newest request may draw: a slower, older one must not overwrite what the admin just opened
export async function renderSources(helpers, quiet, tab = '') {
  A = helpers; const mine = ++turn; clearTimeout(timer);
  if (!quiet) { if (tab !== embed) S = null; embed = tab; if (embed) { const want = localStorage.getItem('st-src-step'); step = embed === 'src-process' && want === 'verify' ? 'verify' : STEP_OF[embed]; localStorage.removeItem('st-src-step'); } }
  if (!quiet) { const v = localStorage.getItem('st-src-view'); if (v) { step = { add: 'add', files: 'verify', tree: 'tree' }[v] || step; localStorage.removeItem('st-src-view'); } $('#main').innerHTML = '<div class="empty">Loading…</div>'; }
  try { const tree = await A.api('/api/admin/sources/tree'); const open = S; const data = open ? await docData(open, tree) : null;
    const sy = step === 'add' ? await A.api('/api/admin/library/systems').catch(() => null) : SY;
    if (mine !== turn || !onTab(embed || 'sources')) return; D = tree; SY = sy; if (open && S === open) S.data = data; }
  catch (e) { if (mine !== turn) return; if (S) { S = null; A.toast(e.message, true); return renderSources(A, true); } return A.toast(e.message, true); }
  if (!T.subject) T.subject = (D.subjects.find((s) => s.passages) || D.subjects[0])?.subject || '';
  if (!AD.subject) AD.subject = T.subject;
  draw();
  clearTimeout(timer);
  if (D.job.running || (step === 'add' && SY?.job.running) || D.files.some((f) => !['ready', 'failed'].includes(f.status)) || D.files.some((f) => (f.stages || []).some((x) => x.name === 'Pictures' && x.state === 'now')) || (D.auto || []).some((x) => x.state === 'now')) timer = setTimeout(() => { if ($('#sr-root') && !$('#sr-root textarea:focus, #sr-root input:focus')) renderSources(A, true); }, D.files.some((f) => !['ready', 'failed'].includes(f.status)) || D.job.running ? 4000 : 15000);
}

// The full content page of a source (edit, delete, find) is served by the app once it has been restarted with it.
// Until then a source still opens: with a sample of its passages, read-only.
async function docData(open, tree) {
  try { return await A.api(`/api/admin/sources/doc/${open.id}?offset=${open.offset}&q=${encodeURIComponent(open.q)}`); }
  catch (e) {
    const f = tree.files.find((x) => x.id === open.id); if (!f) throw e;
    const sm = await A.api(`/api/admin/kb/docs/${open.id}/sample?n=8`);
    const ready = f.status === 'ready', failed = f.status === 'failed';
    const stages = f.stages || [{ name: 'Added', state: 'done', note: 'The file or address was received.' }, { name: 'Read', state: failed ? 'failed' : ready ? 'done' : 'now', note: failed ? f.error : ready ? `${f.chunks} passages` : `${f.step || f.status}` },
      { name: 'Filed under topics', state: ready ? 'done' : 'todo', note: ready ? `${f.filed} passages in ${f.topics} topics` : 'Happens by itself after reading' },
      { name: 'Checked by a person', state: !ready ? 'todo' : f.verified ? 'done' : 'now', note: f.verified ? `Verified by ${f.verified_by}` : 'Waiting for you' }, { name: 'Students can learn from it', state: ready && f.verified ? 'done' : 'todo', note: ready && f.verified ? 'The tutor answers from it' : 'Only after it is verified' }];
    return { doc: f, stages, passages: (sm.passages || []).map((x, i) => ({ id: 0, loc: x.loc, text: x.text, topic: '', edited: false })), total: f.chunks, offset: 0, n: 8, figures: 0, subjects: tree.subjects.map((x) => x.subject), sample: true };
  }
}
const reading = () => D.files.filter((f) => !['ready', 'failed'].includes(f.status)).length;
const waiting = () => D.files.filter((f) => f.status === 'ready' && !f.verified).length;
function go(s) { step = s; S = null; if (!embed) localStorage.setItem('st-src-step', s); draw(); }

function draw() {
  const e = A.esc, i = STEPS.findIndex((x) => x[0] === step), hide = localStorage.getItem('st-src-tips-' + step) === '0';
  const badge = { add: '', check: reading() ? `${reading()} being read` : `${D.files.length} source${D.files.length === 1 ? '' : 's'}`, verify: waiting() ? `${waiting()} waiting` : 'none waiting', tree: `${A.num(D.totals.filed)} passages filed` };
  $('#main').innerHTML = `<div class="ov" id="sr-root" data-stage="${embed}">
    ${embed ? stageHead(embed, embed === 'src-process' && !S ? `<span class="pl-seg"><button class="small ${step === 'check' ? 'on' : ''}" data-sr-step="check">All sources</button><button class="small ${step === 'verify' ? 'on' : ''}" data-sr-step="verify">Waiting to be verified (${waiting()})</button></span>` : '') : `<nav class="sr-steps">${STEPS.map(([k, l], n) => `<button class="${k === step ? 'on' : ''} ${n < i ? 'past' : ''}" data-sr-step="${k}"><i>${n + 1}</i><span><b>${l}</b><small>${badge[k] || '&nbsp;'}</small></span></button>`).join('<em></em>')}</nav>
    ${hide ? `<button class="sr-showtips small" data-sr-tips="1">Show info and tips</button>` : `<aside class="sr-tips"><div><b>Info and tips</b><button class="small" data-sr-tips="0">Hide</button></div><ul>${TIPS[step].map((t) => `<li>${e(t)}</li>`).join('')}</ul></aside>`}`}
    ${D.job.running ? `<p class="sm">${gear(e(D.job.step || 'Filing passages under topics') + '…')}</p>` : ''}${D.job.error ? `<p class="warnc sm">${e(D.job.error)}</p>` : ''}
    ${S && S.data ? source() : step === 'add' ? add() : step === 'check' ? check() : step === 'verify' ? verify() : tree()}
    ${(S && S.data) || embed ? '' : `<div class="sr-next">${i > 0 ? `<button class="small" data-sr-step="${STEPS[i - 1][0]}">← ${STEPS[i - 1][1]}</button>` : '<span></span>'}${i < STEPS.length - 1 ? `<span><button class="small" data-sr-step="${STEPS[i + 1][0]}">Skip</button> <button class="primary" data-sr-step="${STEPS[i + 1][0]}">Next: ${STEPS[i + 1][1]} →</button></span>` : ''}</div>`}</div>`;
}

// the progress line of one source
const line = (stages, big) => `<div class="sr-line ${big ? 'big' : ''}" style="grid-template-columns:repeat(${stages.length || 5},1fr)">${stages.map((s) => `<span class="${s.state}" title="${A.esc(s.note)}"><i>${s.state === 'done' ? '✓' : s.state === 'failed' ? '!' : ''}</i><b>${A.esc(s.name)}</b>${big ? `<small>${A.esc(s.note)}</small>` : ''}</span>`).join('')}</div>`;

// ---- step 1
function add() {
  const e = A.esc, subs = D.subjects.map((s) => s.subject);
  return `<section class="card"><div class="row-f"><div><label>Which subject is it for?</label><select id="sr-as">${subs.map((s) => `<option ${s === AD.subject ? 'selected' : ''}>${e(s)}</option>`).join('')}</select></div></div>
    <div class="sr-add"><div><h4>A file from this computer</h4><p class="sm muted">Book or notes (PDF, text) · lecture recording (video, audio) · transcript (.srt, .vtt, or text with times) · pictures.</p>
        <button class="primary" id="sr-pick" ${AD.busy ? 'disabled' : ''}>Choose files…</button><input type="file" id="sr-file" hidden multiple accept=".pdf,.txt,.md,.html,.htm,.srt,.vtt,.mp4,.mov,.m4v,.mkv,.webm,.mp3,.wav,.m4a,.png,.jpg,.jpeg,.webp,.zip"></div>
      <div><h4>A YouTube lecture</h4><p class="sm muted">${D.youtube.direct ? 'Paste the address. The app fetches the lecture’s captions, or its sound if it has none.' : 'Paste the address, then the transcript: on YouTube choose “…”, “Show transcript”, select all, copy.'} Add only lectures you have the right to use.</p>
        <input type="text" id="sr-url" placeholder="https://www.youtube.com/watch?v=…"><input type="text" id="sr-title" placeholder="Name of the lecture" style="margin-top:6px">
        <textarea id="sr-tr" rows="3" placeholder="${D.youtube.direct ? 'Transcript (optional)' : 'Paste the transcript here'}" style="margin-top:6px"></textarea>
        <button class="primary" data-sr-url ${AD.busy ? 'disabled' : ''} style="margin-top:6px">Add this lecture</button></div>
      ${SY ? `<div><h4>Diagrams of the body systems</h4><p class="sm muted">2-D labelled diagrams for all ${SY.systems.length} body systems, from Wikimedia Commons, only under licences that allow reuse. Each arrives as “not reviewed”: a doctor approves or rejects it in the Diagram library before students see it.</p>
        ${SY.job.running ? `<p class="sm">${gear(`${e(SY.job.system || 'Starting')}: system ${Math.min(SY.job.done + 1, SY.job.total)} of ${SY.job.total} · ${SY.job.added} added`)}</p>` : `<button class="primary" data-sr-sysimg>${SY.systems.some((x) => x.pictures) ? 'Look for more diagrams' : 'Import the diagrams'}</button>`}
        ${SY.job.error ? `<p class="sm warnc">${e(SY.job.error)}</p>` : ''}
        <p class="sm" style="margin:8px 0 4px"><b>${SY.systems.reduce((a, x) => a + x.pictures, 0)}</b> system diagrams in the library · <b class="${SY.library.waiting ? 'warnc' : 'okc'}">${SY.library.waiting}</b> pictures waiting for review</p>
        <div class="sr-sys">${SY.systems.map((x) => `<span class="${x.pictures ? '' : 'none'}">${e(x.system)} <b>${x.pictures}</b></span>`).join('')}</div>
        <button class="small" data-pl-go="library" style="margin-top:8px">Review them in the Diagram library</button></div>` : ''}</div>
    ${AD.msg ? `<p class="sm ${AD.err ? 'warnc' : 'okc'}" style="margin:10px 0 0">${e(AD.msg)}</p>` : ''}</section>`;
}

// ---- step 2: every source with its progress line
function check() {
  const e = A.esc, per = 3, list = D.files, page = Math.min(L.page, Math.max(0, Math.ceil(list.length / per) - 1));
  if (!list.length) return '<section class="card"><p class="muted">No sources yet. Add one in step 1.</p></section>';
  const auto = (D.auto || []).length ? `<section class="card sr-auto"><div class="row-f"><b>Done for you, automatically</b><span class="muted sm">After you add a source the app does all of this by itself, and carries on after a restart. You only verify.</span></div>
    <div class="sr-autogrid">${D.auto.map((x) => `<div class="${x.state}"><span>${x.state === 'now' ? gear() : x.state === 'failed' ? '<i class="bad">!</i>' : '<i>✓</i>'}<b>${e(x.name)}</b></span><small>${e(x.note)}</small></div>`).join('')}</div></section>` : '';
  return `${auto}<section class="card"><div class="row-f"><b>${list.length} source${list.length === 1 ? '' : 's'}</b><span class="muted sm">newest first</span><button class="small" data-sr-lpage="-1" ${page ? '' : 'disabled'}>← Earlier</button><button class="small" data-sr-lpage="1" ${(page + 1) * per < list.length ? '' : 'disabled'}>Later →</button></div>
    ${list.slice(page * per, page * per + per).map((f) => `<div class="sr-src"><div class="sr-srchead"><span><b>${e((f.title || f.name).replace(/_/g, ' ').slice(0, 70))}</b><small class="muted">${e(f.subject)} · ${KIND[f.kind] || e(f.kind)}${f.url ? ' · YouTube' : ''}</small>${['ready', 'failed'].includes(f.status) ? '' : gear(e(f.step || 'Being read') + ' ' + Math.round((f.progress || 0) * 100) + '%')}</span>
        <span><button class="small primary" data-sr-open="${f.id}">${f.status === 'ready' && !f.verified ? 'Review and approve' : 'Open the review'}</button> <button class="small danger" data-sr-remove="${f.id}">Remove</button></span></div>${line(f.stages || [])}</div>`).join('')}</section>`;
}

// ---- one source opened
function source() {
  const e = A.esc, d = S.data.doc, ps = S.data.passages;
  return `<section class="card sr-doc">
    <div class="sr-dochead"><button class="small" data-sr-close>← All sources</button>
      ${S.data.sample ? `<b class="sr-docname">${e((d.title || d.name).replace(/_/g, ' '))}</b><span class="muted sm">${e(d.subject)}</span>` : `<input type="text" id="sr-name" value="${e(d.title || d.name)}" aria-label="Name of the source"><select id="sr-subj" aria-label="Subject">${S.data.subjects.map((s) => `<option ${s === d.subject ? 'selected' : ''}>${e(s)}</option>`).join('')}</select>
      <button class="small" data-sr-save>Save name and subject</button>`}<button class="small danger" data-sr-remove="${d.id}">Remove this source</button></div>
    ${S.data.sample ? '<p class="sm warnc" style="margin:0">Showing a sample of this source. Editing, deleting passages, finding words and paging through all of it become available when the app restarts after tonight’s training run.</p>' : ''}
    ${d.url ? `<p class="sm" style="margin:0"><a href="${e(d.url)}" target="_blank" rel="noopener">${e(d.url)}</a></p>` : ''}
    ${S.data.review ? `<div class="sr-rev"><div class="row-f"><b>What the app made from this source</b><span class="muted sm">In the order it happened. Look each over, then approve at the end.</span></div>
      <div class="sr-revgrid" style="grid-template-columns:repeat(${S.data.review.length},1fr)">${S.data.review.map((r, i) => `<div class="${r.state} ${r.key}"><span><i>${r.state === 'done' ? '✓' : r.state === 'failed' ? '!' : r.state === 'now' && r.key !== 'approve' ? '' : i + 1}</i>${r.state === 'now' && r.key !== 'approve' ? gear() : ''}<b>${e(r.name)}</b></span>
        <strong>${e(r.big)}</strong><em>${e(r.unit)}</em><small>${e(r.note)}</small>
        ${r.key === 'approve' ? (d.verified ? `<button class="small" data-sr-verify="${d.id}" data-on="0">Withdraw approval</button>` : d.status === 'ready' ? `<button class="small primary" data-sr-verify="${d.id}" data-on="1">Approve this source</button>` : '') : r.go ? `<button class="small" data-pl-go="${r.go}">See them</button>` : r.key === 'text' ? '<button class="small" data-sr-scroll>Read below</button>' : ''}</div>`).join('')}</div></div>` : line(S.data.stages, true)}
    ${d.status === 'failed' ? `<p class="warnc sm">Reading failed: ${e(d.error)} <button class="small" data-sr-retry>Read it again</button></p>` : ''}
    ${d.status === 'ready' ? `<div class="row-f" style="margin:6px 0"><b>${A.num(S.data.total)} passage${S.data.total === 1 ? '' : 's'}${S.q ? ' containing “' + e(S.q) + '”' : ''}</b>${S.data.figures ? `<span class="muted sm">${S.data.figures} figures (see Labelled pictures)</span>` : ''}
        ${S.data.sample ? `<span class="muted sm">${ps.length} shown as a sample</span>` : `<input type="text" id="sr-q" placeholder="Find words in this source" value="${e(S.q)}" style="max-width:240px"><button class="small" data-sr-find>Find</button>
        <span class="muted sm">${S.data.total ? `${S.offset + 1} to ${Math.min(S.offset + S.data.n, S.data.total)}` : ''}</span><button class="small" data-sr-ppage="-1" ${S.offset ? '' : 'disabled'}>← Earlier</button><button class="small" data-sr-ppage="1" ${S.offset + S.data.n < S.data.total ? '' : 'disabled'}>Later →</button>`}
        ${S.data.review ? '' : d.verified ? `<span class="okc sm">✓ Verified by ${e(d.verified_by)}</span>` : `<button class="small primary" data-sr-verify="${d.id}" data-on="1">I checked it: verify</button>`}</div>
      <div class="sr-passes">${ps.map((p) => S.edit === p.id
        ? `<div class="sr-pass editing"><small class="muted">${e(p.loc)}${p.topic ? ' · ' + e(p.topic) : ''}</small><textarea id="sr-edit" rows="6">${e(p.text)}</textarea><div class="row-f" style="margin:6px 0 0"><button class="small primary" data-sr-psave="${p.id}">Save the correction</button><button class="small" data-sr-pcancel>Cancel</button></div></div>`
        : `<div class="sr-pass"><small class="muted">${e(p.loc)}${p.topic ? ' · filed under ' + e(p.topic) : ' · not filed under a topic'}${p.edited ? ' · <span class="okc">corrected</span>' : ''}</small><p>${e(p.text)}</p>${p.id ? `<span class="sr-pbtn"><button class="small" data-sr-pedit="${p.id}">Edit</button><button class="small danger" data-sr-pdel="${p.id}">Delete</button></span>` : ''}</div>`).join('') || '<p class="muted sm">No passages match.</p>'}</div>` : ''}</section>`;
}

// ---- step 3
function verify() {
  const e = A.esc, wait = D.files.filter((f) => f.status === 'ready' && !f.verified), done = D.files.filter((f) => f.verified);
  const row = (f) => `<tr><td><b>${e((f.title || f.name).replace(/_/g, ' ').slice(0, 64))}</b><br><small class="muted">${e(f.subject)} · ${KIND[f.kind] || e(f.kind)} · ${A.num(f.chunks)} passages</small></td>
    <td class="${f.verified ? 'okc' : 'warnc'}">${f.verified ? `✓ ${e(f.verified_by)} · ${A.ago(f.verified_at)}` : 'Not verified: students get nothing from it'}</td>
    <td><button class="small" data-sr-open="${f.id}">Open to read</button> <button class="small ${f.verified ? '' : 'primary'}" data-sr-verify="${f.id}" data-on="${f.verified ? 0 : 1}">${f.verified ? 'Undo' : 'I checked it: verify'}</button></td></tr>`;
  return `<section class="card"><h4 style="margin:0 0 6px">Waiting for you (${wait.length})</h4>${wait.length ? `<table class="tb"><tbody>${wait.slice(0, 6).map(row).join('')}</tbody></table>${wait.length > 6 ? `<p class="muted sm">${wait.length - 6} more after these.</p>` : ''}` : '<p class="okc sm" style="margin:0">Nothing is waiting. Every source that has been read is verified.</p>'}
    <details class="how" ${wait.length ? '' : 'open'}><summary>Already verified (${done.length})</summary><table class="tb"><tbody>${done.slice(0, 8).map(row).join('')}</tbody></table></details></section>`;
}

// ---- Organise: Subject → Topic → Sub-topic, one level per screen
const cap = (x) => x.charAt(0).toUpperCase() + x.slice(1);
const pager = (key, page, per, total) => (total > per ? `<span class="sr-pager"><button class="small" data-sr-pg="${key}:-1" ${page ? '' : 'disabled'}>←</button><small class="muted">${page * per + 1} to ${Math.min(total, page * per + per)} of ${total}</small><button class="small" data-sr-pg="${key}:1" ${(page + 1) * per < total ? '' : 'disabled'}>→</button></span>` : '');
function crumbs() {
  const e = A.esc, c = ['<button class="sr-crumb" data-sr-lvl="subjects">All subjects</button>'];
  if (T.level !== 'subjects') c.push(`<button class="sr-crumb" data-sr-lvl="topics">${e(T.subject)}</button>`);
  if ((T.level === 'topic' || T.level === 'sub') && T.topic) c.push(`<button class="sr-crumb" data-sr-lvl="topic">${e(T.topic.topic)}</button>`);
  if (T.level === 'sub' && T.sub) c.push(`<span class="sr-crumb here">${e(cap(T.sub.name))}</span>`);
  return `<nav class="sr-crumbs" aria-label="Where you are">${c.join('<i>›</i>')}</nav>`;
}
function tree() {
  const e = A.esc, n = A.num;
  T.level = T.level || 'subjects'; T.pg = T.pg || { topics: 0, passages: 0, subp: 0 };
  if (T.level === 'subjects') {
    const max = Math.max(1, ...D.subjects.map((x) => x.passages));
    return `<section class="card">${crumbs()}<div class="sr-grid g5">${D.subjects.map((x) => `<button class="sr-tile ${x.passages ? '' : 'empty'}" data-sr-subject="${e(x.subject)}"><b>${e(x.subject)}</b><span class="sr-bar"><i style="width:${Math.round(100 * x.passages / max)}%"></i></span>
      <small>${x.passages ? `${n(x.passages)} passages · ${n(x.figures)} figures` : 'no sources yet'}</small><small>${x.with_material} of ${x.n} topics have material · ${n(x.questions)} questions</small></button>`).join('')}</div></section>`;
  }
  const s = D.subjects.find((x) => x.subject === T.subject) || D.subjects[0];
  if (T.level === 'topics') {
    const per = 12, page = Math.min(T.pg.topics, Math.max(0, Math.ceil(s.topics.length / per) - 1)), max = Math.max(1, ...s.topics.map((x) => x.passages));
    return `<section class="card">${crumbs()}<div class="row-f" style="margin:0 0 10px"><b>${s.topics.length} topics in ${e(s.subject)}</b>${pager('topics', page, per, s.topics.length)}</div>
      <div class="sr-grid g3">${s.topics.slice(page * per, page * per + per).map((x) => `<button class="sr-tile ${x.passages ? '' : 'empty'}" data-sr-topic="${e(x.key)}"><b>${e(x.topic)}</b><span class="sr-bar"><i style="width:${Math.round(100 * x.passages / max)}%"></i></span>
        <small>${x.passages ? `${n(x.passages)} passages${x.verified < x.passages ? ` (${n(x.verified)} verified)` : ''} · ${x.figures} figures` : 'no passages yet'}</small><small>${n(x.questions)} exam questions</small></button>`).join('')}</div></section>`;
  }
  const d = T.topic;
  if (!d) return `<section class="card">${crumbs()}<p class="muted">Loading…</p></section>`;
  if (T.level === 'sub' && T.sub) { const b = T.sub;
    return `<section class="card">${crumbs()}<div class="sr-two"><div><h4>What your sources say <small class="muted">${b.passages.length} passages</small></h4>${b.passages.slice(0, 3).map((p) => `<p class="sr-p"><small class="${p.verified ? 'okc' : 'warnc'}">${e(p.doc.replace(/_/g, ' ').slice(0, 44))}, ${e(p.loc)}${p.verified ? '' : ' · not verified'}</small><br>${e(p.text.slice(0, 300))}…</p>`).join('') || '<p class="muted sm">No passage is tied to this yet.</p>'}</div>
      <div><h4>Exam questions that ask about it <small class="muted">${b.asked}</small></h4>${b.questions.slice(0, 5).map((q) => `<p class="sr-p">${e(q.stem)}</p>`).join('') || '<p class="muted sm">None.</p>'}</div></div></section>`; }
  const tab = T.tab || 'subs', per = 3, pp = Math.min(T.pg.passages, Math.max(0, Math.ceil(d.passages.length / per) - 1));
  return `<section class="card">${crumbs()}
    <div class="row-f" style="margin:0 0 12px"><span class="pl-seg">${[['subs', `Sub-topics (${d.subtopics.length})`], ['sources', `Sources (${d.sources.length})`], ['says', 'What they say']].map(([k, l]) => `<button class="small ${tab === k ? 'on' : ''}" data-sr-tab="${k}">${l}</button>`).join('')}</span><span class="muted sm">${n(d.questions)} exam questions on this topic</span></div>
    ${tab === 'subs' ? `<p class="muted sm" style="margin:0 0 8px">What exam questions on this topic ask about most. Open one to see what your sources say about it. Add or remove sub-topics in stage 1, Course map.</p>
        <div class="sr-grid g4">${d.subtopics.map((m) => `<button class="sr-tile" data-sr-sub="${e(m.name)}"><b>${e(cap(m.name))}</b><small>asked in ${m.asked} questions</small><small>${m.passages} passages</small></button>`).join('') || '<p class="muted sm">None yet: this needs questions filed under the topic and sources that mention the same things.</p>'}</div>`
      : tab === 'sources' ? (d.sources.map((x) => `<div class="sr-src"><div class="sr-srchead"><span><b>${e(x.name.replace(/_/g, ' ').slice(0, 70))}</b><small class="${x.verified ? 'okc' : 'warnc'}">${x.verified ? 'verified by ' + e(x.verified_by) : 'not verified: students get nothing from it'} · ${n(x.passages)} passages and ${x.figures} figures on this topic</small></span><button class="small primary" data-sr-open="${x.id}">Open the source</button></div></div>`).join('') || '<p class="muted sm">No source has passages on this topic. Add a book, notes or a lecture for it in stage 2.</p>')
      : `<div class="row-f" style="margin:0 0 6px"><span class="muted sm">The passages closest to this topic</span>${pager('passages', pp, per, d.passages.length)}</div>${d.passages.slice(pp * per, pp * per + per).map((p) => `<p class="sr-p"><small class="muted">${e(p.doc.replace(/_/g, ' ').slice(0, 44))}, ${e(p.loc)}</small><br>${e(p.text)}…</p>`).join('') || '<p class="muted sm">None.</p>'}`}</section>`;
}

async function open(id) { S = { id: +id, data: null, offset: 0, q: '', edit: 0 }; if (step === 'add') step = 'check'; await renderSources(A, true); }

document.addEventListener('change', async (ev) => {
  if (!A || !ev.target.closest('#sr-root')) return;
  if (ev.target.id === 'sr-as') AD.subject = ev.target.value;
  if (ev.target.id === 'sr-file' && ev.target.files.length) {
    const fd = new FormData(); [...ev.target.files].forEach((f) => fd.append('files', f)); fd.append('subject', AD.subject);
    AD.busy = true; AD.msg = 'Uploading…'; AD.err = false; draw();
    try { const res = await fetch('/api/admin/kb/upload', { method: 'POST', body: fd }); const j = await res.json(); if (!res.ok) throw new Error(j.detail || 'The upload failed.');
      const bad = j.filter((x) => x.error); AD.msg = `${j.length - bad.length} added. ` + (bad.length ? 'Not added: ' + bad.map((x) => `${x.name} (${x.error})`).join('; ') : 'They are being read now: Processing shows how far each has got.'); AD.err = bad.length > 0 && bad.length === j.length; if (!AD.err) step = 'check'; }
    catch (e) { AD.msg = e.message; AD.err = true; }
    AD.busy = false; if (embed && !AD.err) { A.toast(AD.msg); AD.msg = ''; return goTab('src-process'); } renderSources(A, true);
  }
});
document.addEventListener('click', async (ev) => {
  if (!A || !ev.target.closest('#sr-root')) return;
  const d = (k) => ev.target.closest(`[data-${k}]`); let b;
  const again = () => renderSources(A, true);
  try {
    if ((b = d('sr-step'))) return go(b.dataset.srStep);
    if ((b = d('sr-tips'))) { localStorage.setItem('st-src-tips-' + step, b.dataset.srTips); return draw(); }
    if ((b = d('sr-open'))) return open(b.dataset.srOpen);
    if (d('sr-close')) { S = null; return again(); }
    if ((b = d('sr-lpage'))) { L.page = Math.max(0, L.page + +b.dataset.srLpage); return draw(); }
    if ((b = d('sr-remove'))) { const f = D.files.find((x) => x.id === +b.dataset.srRemove); if (!confirm(`Remove “${(f?.title || f?.name || 'this source').slice(0, 60)}” completely? Its passages and figures go with it. This cannot be undone.`)) return; await A.api('/api/admin/kb/docs/' + b.dataset.srRemove, { method: 'DELETE' }); S = null; A.toast('Removed.'); return again(); }
    if (ev.target.closest('[data-sr-scroll]')) return document.querySelector('.sr-passes')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    if ((b = d('sr-verify'))) { const on = b.dataset.on === '1'; const n = on ? A.who() : 'x'; if (!n) return; await A.api('/api/admin/kb/verify', { json: { ids: [+b.dataset.srVerify], on, reviewer: n } }); A.toast(on ? 'Approved. Students can now learn from it.' : 'Approval withdrawn. Students no longer get anything from it.'); return again(); }
    if (d('sr-save')) { await A.api('/api/admin/sources/doc/' + S.id, { json: { name: $('#sr-name').value, subject: $('#sr-subj').value } }); A.toast('Saved.'); return again(); }
    if (d('sr-retry')) { await A.api(`/api/admin/sources/doc/${S.id}/retry`, { method: 'POST' }); A.toast('Reading it again.'); return again(); }
    if (d('sr-find')) { S.q = $('#sr-q').value.trim(); S.offset = 0; return again(); }
    if ((b = d('sr-ppage'))) { S.offset = Math.max(0, S.offset + +b.dataset.srPpage * S.data.n); S.edit = 0; return again(); }
    if ((b = d('sr-pedit'))) { S.edit = +b.dataset.srPedit; draw(); return $('#sr-edit')?.focus(); }
    if (d('sr-pcancel')) { S.edit = 0; return draw(); }
    if ((b = d('sr-psave'))) { b.disabled = true; await A.api('/api/admin/sources/passage/' + b.dataset.srPsave, { json: { text: $('#sr-edit').value } }); S.edit = 0; A.toast('Correction saved. The tutor uses the new wording from now on.'); return again(); }
    if ((b = d('sr-pdel'))) { if (!confirm('Delete this passage? The tutor will no longer use it.')) return; await A.api('/api/admin/sources/passage/' + b.dataset.srPdel, { method: 'DELETE' }); A.toast('Deleted.'); return again(); }
    if ((b = d('sr-subject'))) { T = { level: 'topics', subject: b.dataset.srSubject, skill: '', topic: null, sub: null, pg: { topics: 0, passages: 0, subp: 0 } }; return draw(); }
    if ((b = d('sr-lvl'))) { T.level = b.dataset.srLvl; if (T.level !== 'sub') T.sub = null; return draw(); }
    if ((b = d('sr-tab'))) { T.tab = b.dataset.srTab; return draw(); }
    if ((b = d('sr-pg'))) { const [k, dir] = b.dataset.srPg.split(':'); T.pg[k] = Math.max(0, (T.pg[k] || 0) + +dir); return draw(); }
    if ((b = d('sr-topic'))) { T.skill = b.dataset.srTopic; T.sub = null; T.level = 'topic'; T.tab = 'subs'; T.pg.passages = 0; T.topic = null; draw(); T.topic = await A.api('/api/admin/sources/topic?skill=' + encodeURIComponent(T.skill)); return draw(); }
    if ((b = d('sr-sub'))) { T.sub = await A.api(`/api/admin/sources/subtopic?skill=${encodeURIComponent(T.skill)}&name=${encodeURIComponent(b.dataset.srSub)}`); T.level = 'sub'; return draw(); }
    if (d('sr-sysimg')) { await A.api('/api/admin/library/systems/import', { method: 'POST' }); A.toast('Looking for diagrams. This takes a few minutes; you can leave the page.'); return again(); }
    if (ev.target.id === 'sr-pick') return $('#sr-file').click();
    if (d('sr-url')) { AD.busy = true; AD.err = false; AD.msg = 'Adding…'; const body = { url: $('#sr-url').value, subject: AD.subject, title: $('#sr-title').value, transcript: $('#sr-tr').value }; draw();
      try { const r = await A.api('/api/admin/sources/url', { json: body }); AD.msg = ''; AD.busy = false; A.toast('Added. It is being read now: this page shows how far it has got.'); if (embed) { S = { id: +r.id, data: null, offset: 0, q: '', edit: 0 }; embed = 'src-process'; step = 'check'; goTab('src-process'); return; } return open(r.id); } catch (e) { AD.msg = e.message; AD.err = true; }
      AD.busy = false; return again(); }
  } catch (e) { A.toast(e.message, true); }
});
document.addEventListener('keydown', (ev) => { if (ev.key === 'Enter' && ev.target.id === 'sr-q' && S) { S.q = ev.target.value.trim(); S.offset = 0; renderSources(A, true); } });
