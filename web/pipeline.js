// The admin as ONE cycle: Course map → Add sources → Processing → Organise → Check and verify → Train → Test → Students.
// This file holds what every stage shares (icons, the turning gear, the header with its "i" dialog) and the stages that are not the Sources pages:
// the overview of the whole cycle, the course map (Subject → Topic → Sub-topic), and the Check, Train and Test hubs.
const $ = (s, r = document) => r.querySelector(s);
const svg = (d, extra = '') => `<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" ${extra}>${d}</svg>`;
export const ICON = {
  home: svg('<path d="M4 11.500 12 5l8 6.500V20h-5v-5H9v5H4Z"/>'),
  map: svg('<circle cx="6" cy="6" r="2.200"/><circle cx="6" cy="18" r="2.200"/><circle cx="18" cy="12" r="2.200"/><path d="M8.200 6H12a3 3 0 0 1 3 3v.800M8.200 18H12a3 3 0 0 0 3-3v-.800"/>'),
  add: svg('<path d="M6 3.500h8l4 4V20.500H6Z"/><path d="M14 3.500v4h4M12 11v6M9 14h6"/>'),
  process: svg('<circle cx="12" cy="12" r="3.200"/><path d="M12 3v2.400M12 18.600V21M3 12h2.400M18.600 12H21M5.600 5.600l1.700 1.700M16.700 16.700l1.700 1.700M5.600 18.400l1.700-1.700M16.700 7.300l1.700-1.700"/>'),
  organise: svg('<rect x="3.500" y="4" width="7" height="5" rx="1"/><rect x="13.500" y="9.500" width="7" height="5" rx="1"/><rect x="13.500" y="16" width="7" height="4.500" rx="1"/><path d="M7 9v3.500a2 2 0 0 0 2 2h4.500M9.500 14.500V17a1.500 1.500 0 0 0 1.500 1.500h2.500"/>'),
  check: svg('<path d="M12 3.500 5 6v5.500c0 4.300 2.900 7.300 7 9 4.100-1.700 7-4.700 7-9V6Z"/><path d="m9 12 2.200 2.200L15.200 10"/>'),
  train: svg('<rect x="7" y="7" width="10" height="10" rx="2"/><path d="M10 3v4M14 3v4M10 17v4M14 17v4M3 10h4M3 14h4M17 10h4M17 14h4"/><circle cx="12" cy="12" r="1.600"/>'),
  test: svg('<path d="M9.500 3.500h5M10.500 3.500v5.200L5.300 18a1.700 1.700 0 0 0 1.500 2.500h10.400a1.700 1.700 0 0 0 1.500-2.500l-5.200-9.300V3.500"/><path d="M8 15h8"/>'),
  students: svg('<circle cx="9" cy="8.500" r="3"/><path d="M3.500 19.500c.4-3.300 2.600-5 5.500-5s5.100 1.700 5.500 5"/><circle cx="17" cy="9.500" r="2.300"/><path d="M16 14.600c2.500.2 4.100 1.700 4.500 4.400"/>'),
  info: svg('<circle cx="12" cy="12" r="8.500"/><path d="M12 11v5.500M12 7.700v.200"/>', 'width="16" height="16"'),
  edit: svg('<path d="M4 20h4L19 9l-4-4L4 16Z"/><path d="m13.500 6.500 4 4"/>', 'width="15" height="15"'),
  bin: svg('<path d="M5 7h14M10 7V4.500h4V7M7 7l.8 12.500h8.400L17 7M10 11v5M14 11v5"/>', 'width="15" height="15"'),
  plus: svg('<path d="M12 5v14M5 12h14"/>', 'width="15" height="15"'),
  ok: svg('<circle cx="12" cy="12" r="8.500"/><path d="m8.500 12.200 2.400 2.400 4.600-5"/>', 'width="18" height="18"'),
  warn: svg('<path d="M12 4 3.500 19h17Z"/><path d="M12 10v4.500M12 16.800v.200"/>', 'width="18" height="18"'),
  arrow: svg('<path d="M5 12h13M13 7l5 5-5 5"/>', 'width="18" height="18"'),
};
// the turning gear shown wherever the app is working on something by itself
export const gear = (label = '') => `<span class="pl-gear" role="status">${svg('<path d="M12 8.500a3.500 3.500 0 1 0 0 7 3.500 3.500 0 0 0 0-7Z"/><path d="M19.400 13.500a7.700 7.700 0 0 0 0-3l1.700-1.300-1.700-3-2 .800a7.500 7.500 0 0 0-2.600-1.500L14.500 3.500h-3.400l-.3 2a7.500 7.500 0 0 0-2.600 1.500l-2-.800-1.700 3 1.700 1.300a7.700 7.700 0 0 0 0 3L4.500 14.800l1.700 3 2-.800a7.500 7.500 0 0 0 2.600 1.500l.3 2h3.400l.3-2a7.500 7.500 0 0 0 2.600-1.500l2 .800 1.700-3Z"/>', 'class="spin"')}${label ? `<span>${label}</span>` : ''}</span>`;

export const STAGES = [
  ['map', 'Course map', 'Subjects, topics and sub-topics'],
  ['src-add', 'Add sources', 'Books, lectures, YouTube, transcripts'],
  ['src-process', 'Processing', 'What the app is reading, and its content'],
  ['src-organise', 'Organise', 'What sits under each topic'],
  ['check', 'Check and verify', 'A person confirms it is right'],
  ['train', 'Train', 'The tutor’s knowledge and our own model'],
  ['test', 'Test', 'Does it answer correctly?'],
  ['path', 'Students', 'Who is learning, and how'],
];
const ICON_OF = { map: 'map', 'src-add': 'add', 'src-process': 'process', 'src-organise': 'organise', check: 'check', train: 'train', test: 'test', path: 'students' };
export const iconOf = (tab) => ICON[ICON_OF[tab]] || ICON.home;
const INFO = {
  map: ['The course map', ['The course is a tree: <b>Subject → Topic → Sub-topic</b>. Everything else hangs on it: sources are added for a subject, their passages are filed under topics, exam questions are filed under topics, and students learn topic by topic.',
    'Open a subject to see its topics, and a topic to see its sub-topics. The line at the top shows where you are; press any part of it to go back. Add with the box on the right. Rename with the pencil, remove with the bin.',
    'Sub-topics are found for you: they are the things exam questions on that topic ask about most. You can add your own and remove ones you do not want.',
    'Renaming a topic keeps everything filed under it. A subject that already has questions or sources cannot be renamed here.']],
  'src-add': ['Add sources', ['A source is anything the tutor should learn from: a textbook or notes (PDF), a recorded lecture (video or audio), a YouTube lecture, a transcript, or pictures.',
    'Choose the subject first, then add the file or the YouTube address.',
    'You do not have to do anything else to “train” the tutor on it. The next stage, Processing, happens by itself and shows a turning gear while it works.',
    'Nothing you add reaches students until a person verifies it in stage 5.']],
  'src-process': ['Processing', ['Each source is read by the app: a book page by page, a recording by listening to it, a YouTube lecture from its captions. The turning gear shows a source that is still being read.',
    'The line under each source shows where it has got to: Added → Read → Filed under topics → Checked by a person → Students can learn from it.',
    'Open a source to see what the app understood. You can correct a passage, delete a passage, rename the source, move it to another subject, or remove it.']],
  'src-organise': ['Organise', ['This shows what the tutor has for every topic, arranged like the course map.',
    'A passage is placed under a topic only when it clearly belongs there. Passages that are not placed are still searched when a student asks.',
    'A topic with “no passages” needs a source: go back to stage 2 and add one for it.']],
  check: ['Check and verify', ['Students are answered only from material a named person has checked. This stage gathers everything that is waiting for that check.',
    '<b>Sources</b>: verify each one after reading some of it. <b>Questions</b>: confirm the key and explanation. <b>Essay marking lists</b>: approve the points an essay is marked against. <b>Picture labels</b>: correct labels the app misread. <b>Maps and tables</b>: approve the mind maps, flowcharts and tables students complete.',
    'Your name and the time are recorded with each check. A check can be undone.']],
  train: ['Train', ['There are two different things people call training. They are shown separately here.',
    '<b>1. Teaching the tutor your sources.</b> This is automatic. Once a source is read and verified, the tutor answers from it. The knowledge map (links between medical terms) is also built by itself, with a turning gear while it runs. There is nothing to press.',
    '<b>2. Training our own model.</b> This is optional. It adjusts the language model itself on your question bank, then measures it on real exam questions it has never seen, before and after. Use it only if the measured result is better than the model in use.',
    '“Tuning” means the answer settings: how strict the tutor is, and which model does which job. They are under Settings.']],
  test: ['Test', ['Before students rely on it, check that the tutor answers correctly from your sources.',
    '<b>Exam check</b> runs real exam questions through the tutor. <b>Test doubts</b> are questions a doctor has written with the page where the answer is. <b>Unanswered doubts</b> are what students asked that your sources could not answer: each one tells you what to add.']],
};

// ---- the "i" dialog
export function info(tab) {
  const [title, ps] = INFO[tab] || ['', []]; if (!title) return;
  let d = $('#pl-info'); if (!d) { d = document.createElement('dialog'); d.id = 'pl-info'; d.className = 'pl-dialog'; document.body.append(d); d.addEventListener('click', (e) => { if (e.target === d || e.target.closest('[data-pl-close]')) d.close(); }); }
  d.innerHTML = `<div class="pl-dbox"><div class="pl-dhead">${iconOf(tab)}<h3>${title}</h3></div>${ps.map((p) => `<p>${p}</p>`).join('')}<div class="pl-dfoot"><button class="primary" data-pl-close autofocus>Got it</button></div></div>`;
  d.showModal();
}
// ---- the header of a stage: its number, icon and name, the "i" button, and the way to the next stage
export function stageHead(tab, right = '') {
  const i = STAGES.findIndex((s) => s[0] === tab), s = STAGES[i], next = STAGES[i + 1], prev = STAGES[i - 1];
  return `<div class="pl-head"><span class="pl-ico">${iconOf(tab)}</span><div class="pl-ttl"><small>Stage ${i + 1} of ${STAGES.length}</small><h3>${s[1]}</h3></div>
    <button class="pl-ibtn" data-pl-info="${tab}" aria-label="What happens in this stage?">${ICON.info}<span>What is this?</span></button>${right}
    <span class="pl-nav">${prev ? `<button class="small" data-pl-go="${prev[0]}">← ${prev[1]}</button>` : ''}${next ? `<button class="small" data-pl-go="${next[0]}">Skip</button><button class="primary small" data-pl-go="${next[0]}">Next: ${next[1]} →</button>` : ''}</span></div>`;
}
export const goTab = (tab) => document.querySelector(`nav.tabs [data-tab="${tab}"]`)?.click();
const onTab = (t) => !!document.querySelector(`nav.tabs [data-tab="${t}"].on`);
document.addEventListener('click', (ev) => {
  const i = ev.target.closest('[data-pl-info]'); if (i) return info(i.dataset.plInfo);
  const g = ev.target.closest('[data-pl-go]'); if (g) { try { if (g.dataset.plStep) localStorage.setItem(g.dataset.plStepKey || 'st-step-teach', g.dataset.plStep); } catch {} return goTab(g.dataset.plGo); }
});

let A = null, timer = null;
const get = (p) => A.api(p).catch(() => null);

// ================================================================ overview: the whole cycle on one screen
export async function renderOverview(helpers, quiet) {
  A = helpers; if (!quiet) $('#main').innerHTML = '<div class="empty">Loading…</div>';
  const c = await get('/api/admin/structure/cycle'); if (!onTab('home')) return;
  if (!c) { const h = await import('/static/homeadmin.js'); return h.renderHome(helpers, true); }       // before the app has been restarted with the new course map: the earlier home page
  const n = A.num, s = c.sources, q = c.questions, t = c.train;
  const tile = (tab, big, line, state, note) => { const i = STAGES.findIndex((x) => x[0] === tab);
    return `<button class="pl-tile ${state}" data-pl-go="${tab}"><span class="pl-tn">${i + 1}</span><span class="pl-ico">${iconOf(tab)}</span><b>${STAGES[i][1]}</b><strong>${big}</strong><small>${line}</small>
      <em>${state === 'work' ? gear(note) : state === 'need' ? ICON.warn + '<span>' + note + '</span>' : ICON.ok + '<span>' + note + '</span>'}</em></button>`; };
  const tiles = [
    tile('map', n(c.map.topics), `topics in ${c.map.subjects} subjects`, 'ok', c.map.added_subtopics ? `${c.map.added_subtopics} sub-topics added by you` : 'ready'),
    tile('src-add', n(s.total), `source${s.total === 1 ? '' : 's'} added`, s.total ? 'ok' : 'need', s.total ? 'add more at any time' : 'add your first source'),
    tile('src-process', n(c.passages.total), 'passages read', s.processing ? 'work' : s.failed ? 'need' : 'ok', s.processing ? `${s.processing} being read` : s.failed ? `${s.failed} failed to read` : 'nothing waiting'),
    tile('src-organise', n(c.passages.filed), `passages under a topic · ${n(c.passages.figures)} figures`, 'ok', `${n(q.filed)} questions filed`),
    tile('check', n(s.waiting + c.check.essay_lists + (c.check.maps || 0) + (c.check.images || 0)), 'drafts waiting for a person', s.waiting || c.check.essay_lists || c.check.maps || c.check.images || !q.reviewed ? 'need' : 'ok', s.waiting ? `${s.waiting} source${s.waiting === 1 ? '' : 's'} to approve` : c.check.images || c.check.maps ? `${n(c.check.images || 0)} image questions, ${n(c.check.maps || 0)} maps` : c.check.essay_lists ? `${c.check.essay_lists} essay lists to review` : q.reviewed ? 'all checked' : 'no question reviewed yet'),
    tile('train', n(t.graph_links), 'links in the knowledge map', t.running ? 'work' : 'ok', t.running ? 'our own model: ' + (t.running.step || 'running') : t.tuned != null ? `own model ${t.tuned}% (before ${t.base ?? '–'}%)` : 'tutor taught automatically'),
    tile('test', n(c.check.gaps), 'doubts the sources could not answer', c.check.gaps || !c.test.reviewed_doubts ? 'need' : 'ok', c.test.reviewed_doubts ? `${c.test.reviewed_doubts} test doubts ready` : 'no test doubts written yet'),
    tile('path', n(c.students.n), `student${c.students.n === 1 ? '' : 's'} learning`, 'ok', `${n(c.students.week)} answers this week`),
  ];
  $('#main').innerHTML = `<div id="pl-root" class="pl-over"><p class="pl-lead">Sources go in on the left and come out as teaching on the right. Each stage shows what it holds and whether it needs you.</p>
    <div class="pl-flow">${tiles.map((x, i) => x + (i < tiles.length - 1 ? `<span class="pl-arrow">${ICON.arrow}</span>` : '')).join('')}</div>
    <div class="pl-key"><span class="ok">${ICON.ok} nothing needed</span><span class="need">${ICON.warn} needs a person</span><span class="work">${gear()} the app is working</span></div>
    ${c.engine ? `<div class="pl-eng"><div class="pl-enghead"><b>Everything in the engine</b><span>All that your sources have been turned into. Orange is how many a person has not checked yet. Click any to open it.</span>
        <span class="pl-engset"><button class="small" data-pl-go="engine">Models and speed</button><button class="small" data-pl-go="tuning">Answer settings</button></span></div>
      ${[...new Set(c.engine.map((x) => x.group))].map((grp) => `<div class="pl-engrow"><em>${grp}</em><div>${c.engine.filter((x) => x.group === grp).map((x) => `<button class="pl-engitem ${x.n ? '' : 'none'}" data-pl-go="${x.tab}" title="${x.name}: ${x.unit}"><strong>${n(x.n)}</strong><b>${x.name}</b>${x.wait ? `<i>${n(x.wait)} ${x.waitword}</i>` : `<small>${x.unit}</small>${x.n ? '<u>✓</u>' : ''}`}</button>`).join('')}</div></div>`).join('')}</div>` : ''}</div>`;
  clearTimeout(timer); if (s.processing || t.running) timer = setTimeout(() => { if ($('#pl-root.pl-over')) renderOverview(A, true); }, 8000);
}

// ================================================================ stage 1: the course map
let M = { data: null, subject: 0, skill: '', topic: null, open: false, page: 0 };
export async function renderMap(helpers, quiet) {
  A = helpers; if (!quiet) $('#main').innerHTML = '<div class="empty">Loading…</div>';
  const d = await get('/api/admin/structure'); if (!onTab('map')) return;
  if (!d) { $('#main').innerHTML = '<div class="empty">The course map is ready and will appear here when the app restarts (after tonight’s training run finishes).</div>'; return; }
  M.data = d; if (!d.subjects.some((s) => s.id === M.subject)) { M.subject = d.subjects[0]?.id || 0; M.skill = ''; M.topic = null; M.open = false; }
  if (M.skill) M.topic = await get('/api/admin/structure/topic?skill=' + encodeURIComponent(M.skill));
  if (!onTab('map')) return;
  drawMap();
}
const PER = 12;
function drawMap() {
  const e = A.esc, n = A.num, d = M.data, s = d.subjects.find((x) => x.id === M.subject) || d.subjects[0], tp = M.skill ? M.topic : null;
  const level = tp ? 'sub' : M.open ? 'topic' : 'subject';
  const cap = (x) => x.charAt(0).toUpperCase() + x.slice(1);
  const tools = (id, name, kind) => `<span class="pl-tools"><button class="pl-tool" data-pl-rename="${id}" data-name="${e(name)}" data-kind="${kind}" title="Rename" aria-label="Rename ${e(name)}">${ICON.edit}</button><button class="pl-tool danger" data-pl-del="${id}" data-name="${e(name)}" data-kind="${kind}" title="Remove" aria-label="Remove ${e(name)}">${ICON.bin}</button></span>`;
  const items = level === 'subject' ? d.subjects : level === 'topic' ? s.topics : tp.subtopics;
  const pages = Math.max(1, Math.ceil(items.length / PER)); M.page = Math.min(M.page || 0, pages - 1);
  const shown = items.slice(M.page * PER, M.page * PER + PER);
  const crumbs = `<button class="sr-crumb ${level === 'subject' ? 'here' : ''}" data-pl-lvl="subject">All subjects</button>`
    + (level !== 'subject' ? `<i>›</i><button class="sr-crumb ${level === 'topic' ? 'here' : ''}" data-pl-lvl="topic">${e(s.subject)}</button>` : '')
    + (level === 'sub' ? `<i>›</i><span class="sr-crumb here">${e(tp.topic)}</span>` : '');
  const what = level === 'subject' ? ['subject', 'New subject', 'Subjects', 'Open a subject to see its topics.']
    : level === 'topic' ? ['topic', 'New topic in ' + s.subject, 'Topics in ' + s.subject, 'Open a topic to see its sub-topics.']
    : ['sub', 'New sub-topic in ' + tp.topic, 'Sub-topics in ' + tp.topic, 'Found in what exam questions on this topic ask about most, plus any you add.'];
  const tile = (x) => level === 'subject'
    ? `<div class="pl-mtile"><button class="sr-tile" data-pl-subject="${x.id}"><b>${e(x.subject)}</b><small>${x.topics.length} topics · ${x.sources} source${x.sources === 1 ? '' : 's'}</small><small>${n(x.questions)} questions · ${n(x.passages)} passages</small></button>${tools(x.id, x.subject, 'subject')}</div>`
    : level === 'topic'
      ? `<div class="pl-mtile"><button class="sr-tile ${x.questions || x.passages ? '' : 'empty'}" data-pl-topic="${e(x.key)}"><b>${e(x.topic)}</b><small>${n(x.questions)} questions · ${n(x.passages)} passages</small><small>${x.added_subtopics ? `${x.added_subtopics} sub-topic${x.added_subtopics > 1 ? 's' : ''} added by you` : x.questions || x.passages ? '&nbsp;' : 'Nothing filed here yet'}</small></button>${tools(x.id, x.topic, 'topic')}</div>`
      : `<div class="pl-mtile"><div class="sr-tile flat"><b>${e(cap(x.name))}</b><small>${x.origin === 'admin' ? 'Added by you' : 'Found in exam questions'}</small><small>asked in ${x.asked} questions · ${x.passages} passages</small></div><span class="pl-tools"><button class="pl-tool danger" data-pl-subdel="${e(x.name)}" title="Remove" aria-label="Remove ${e(x.name)}">${ICON.bin}</button></span></div>`;
  const none = level === 'topic' ? 'No topics yet. Add the first one with the box above.' : level === 'sub' ? 'None yet. Sub-topics appear when this topic has exam questions and sources that mention the same things, or when you add one above.' : 'No subjects yet. Add the first one with the box above.';
  $('#main').innerHTML = `<div id="pl-root">${stageHead('map')}
    <section class="card pl-map">
      <div class="sr-crumbs">${crumbs}<span class="sr-pager">${pages > 1 ? `<button class="small" data-pl-page="-1" ${M.page ? '' : 'disabled'} aria-label="Previous page">←</button><span class="muted sm">${M.page + 1} of ${pages}</span><button class="small" data-pl-page="1" ${M.page < pages - 1 ? '' : 'disabled'} aria-label="Next page">→</button>` : ''}</span></div>
      <div class="pl-mhead"><div><h4>${e(what[2])} <small class="muted">${items.length}</small></h4><small class="muted">${what[3]}</small></div>
        <div class="pl-addbox"><input type="text" placeholder="${e(what[1])}" data-pl-new="${what[0]}" aria-label="${e(what[1])}"><button class="small primary" data-pl-add="${what[0]}">${ICON.plus}<span>Add</span></button></div></div>
      <div class="sr-grid g4">${shown.map(tile).join('') || `<p class="muted" style="grid-column:1/-1;padding:18px 4px">${none}</p>`}</div>
      ${level === 'sub' && tp.hidden.length ? `<p class="sm muted pl-gone">Removed by you: ${tp.hidden.map((h) => `${e(cap(h.name))} <button class="small" data-pl-subback="${h.id}">Put back</button>`).join(' · ')}</p>` : ''}
    </section></div>`;
}
document.addEventListener('click', async (ev) => {
  if (!A || !ev.target.closest('#pl-root .pl-map')) return;
  const d = (k) => ev.target.closest(`[data-${k}]`); let b;
  const post = (p, json, method = 'POST') => A.api(p, { json, method });
  try {
    if ((b = d('pl-lvl'))) { if (b.classList.contains('here')) return; M.page = 0; M.skill = ''; M.topic = null; M.open = b.dataset.plLvl === 'topic'; return drawMap(); }
    if ((b = d('pl-page'))) { M.page = (M.page || 0) + +b.dataset.plPage; return drawMap(); }
    if ((b = d('pl-subject'))) { M.subject = +b.dataset.plSubject; M.open = true; M.page = 0; M.skill = ''; M.topic = null; return drawMap(); }
    if ((b = d('pl-topic'))) { M.skill = b.dataset.plTopic; M.page = 0; b.classList.add('busy'); return renderMap(A, true); }
    if ((b = d('pl-add'))) { const kind = b.dataset.plAdd, inp = $(`[data-pl-new="${kind}"]`), name = inp.value.trim(); if (!name) return inp.focus();
      if (kind === 'subject') { const r = await post('/api/admin/structure/subject', { name }); M.subject = r.id; M.open = true; M.page = 0; M.skill = ''; M.topic = null; }
      else if (kind === 'topic') { const r = await post('/api/admin/structure/topic', { name, subject_id: M.subject }); M.skill = r.key; M.page = 0; }
      else await post('/api/admin/structure/sub', { name, skill: M.skill });
      A.toast('Added.'); return renderMap(A, true); }
    if ((b = d('pl-rename'))) { const name = prompt(`New name for this ${b.dataset.kind}:`, b.dataset.name); if (!name || name.trim() === b.dataset.name) return; await post('/api/admin/structure/node/' + b.dataset.plRename, { name: name.trim() }, 'PUT'); if (b.dataset.kind === 'topic') { M.skill = ''; M.topic = null; } A.toast('Renamed. Everything filed under it follows.'); return renderMap(A, true); }
    if ((b = d('pl-del'))) { if (!confirm(`Remove the ${b.dataset.kind} “${b.dataset.name}”? Questions and passages filed under it are kept and become unfiled.`)) return; await A.api('/api/admin/structure/node/' + b.dataset.plDel, { method: 'DELETE' }); if (b.dataset.kind === 'topic') { M.skill = ''; M.topic = null; } A.toast('Removed.'); return renderMap(A, true); }
    if ((b = d('pl-subdel'))) { await post('/api/admin/structure/sub/remove', { name: b.dataset.plSubdel, skill: M.skill }); A.toast('Removed from this topic.'); return renderMap(A, true); }
    if ((b = d('pl-subback'))) { await post(`/api/admin/structure/sub/${b.dataset.plSubback}/restore`, {}); return renderMap(A, true); }
  } catch (e) { A.toast(e.message, true); }
});
document.addEventListener('keydown', (ev) => { if (ev.key === 'Enter' && ev.target.dataset?.plNew) $(`[data-pl-add="${ev.target.dataset.plNew}"]`)?.click(); });

// ================================================================ stages 5, 6, 7: hubs that send the admin to the one thing to do
const card = (icon, title, big, line, state, btn) => `<div class="pl-card ${state}"><div class="pl-chead"><span class="pl-ico">${icon}</span><b>${title}</b>${state === 'work' ? gear() : state === 'need' ? ICON.warn : ICON.ok}</div><strong>${big}</strong><p>${line}</p>${btn}</div>`;
const btn = (label, tab, key = '', step = '', primary = true) => `<button class="${primary ? 'primary' : ''} small" data-pl-go="${tab}" ${key ? `data-pl-step-key="${key}" data-pl-step="${step}"` : ''}>${label}</button>`;

export async function renderHub(tab, helpers, quiet) {
  A = helpers; if (!quiet) $('#main').innerHTML = '<div class="empty">Loading…</div>';
  const c = await get('/api/admin/structure/cycle'); if (!onTab(tab)) return;
  if (!c) { $('#main').innerHTML = '<div class="empty">This stage is ready and will appear here when the app restarts (after tonight’s training run finishes).</div>'; return; }
  const n = A.num, s = c.sources, q = c.questions, t = c.train;
  let cards = '';
  if (tab === 'check') cards =
    card(ICON.add, 'Sources', n(s.waiting), s.waiting ? 'read and waiting for you to verify. Students get nothing from them until you do.' : `All ${s.verified} sources that have been read are verified.`, s.waiting ? 'need' : 'ok', btn(s.waiting ? 'Verify sources' : 'See verified sources', 'src-process', 'st-src-step', 'verify', !!s.waiting))
    + card(ICON.test, 'Exam questions', n(q.reviewed), `of ${n(q.filed)} filed questions have been reviewed by a person. Reviewed questions are preferred when a student is tested after an explanation.`, q.reviewed ? 'ok' : 'need', btn('Review questions', 'teach', 'st-step-teach', '2'))
    + card(ICON.edit, 'Essay marking lists', n(c.check.essay_lists), c.check.essay_lists ? 'waiting for review. Students are told the mark is only a guide until a list is approved.' : 'None waiting.', c.check.essay_lists ? 'need' : 'ok', btn('Review essay lists', 'teach', 'st-step-teach', '5', !!c.check.essay_lists))
    + card(ICON.map, 'Maps and tables', n(c.check.maps ?? 0), (c.check.maps ?? 0) ? `mind maps, flowcharts and tables are waiting for you to read and approve. ${c.check.maps_ok || 0} approved so far.` : (c.check.maps_ok ? `All ${c.check.maps_ok} are approved. Build more whenever you add a book.` : 'None built yet. The app makes them from your verified books; students complete them.'), (c.check.maps ?? 0) ? 'need' : 'ok', btn((c.check.maps ?? 0) ? 'Check maps and tables' : 'Open maps and tables', 'maps', '', '', !!c.check.maps))
    + card(ICON.organise, 'Image analysis', n(c.check.images ?? 0), (c.check.images ?? 0) ? `figures have been read by the image analyser and can be asked as “Read the image” questions. Check how each was read and approve. ${c.check.images_ok || 0} approved so far.` : 'The analyser reads every figure by itself after a book is added. Nothing is waiting.', (c.check.images ?? 0) ? 'need' : 'ok', btn('Check image analysis', 'imagelab', '', '', !!c.check.images))
    + card(ICON.organise, 'Picture labels', n(c.passages.figures), 'figures were found in your sources, with the labels printed on them. Correct any label the app misread; picture questions use them.', 'ok', btn('Open labelled pictures', 'figs', '', '', false));
  if (tab === 'train') cards =
    card(ICON.organise, 'The tutor’s knowledge', n(c.passages.total), `passages from ${s.verified} verified sources. The tutor answers from these directly. This is automatic: there is nothing to press.`, s.processing ? 'work' : 'ok', btn('See it by topic', 'src-organise', '', '', false))
    + card(ICON.map, 'Knowledge map', n(t.graph_links), `links between medical terms, read from ${n(t.graph_read)} passages. Built by itself in the background; it helps find the right passage.`, t.graph_running ? 'work' : 'ok', '<span class="muted sm">Automatic</span>')
    + card(ICON.test, 'Exam questions sorted', `${q.topics_ready} of ${q.topics}`, `topics have enough questions to teach from. ${n(q.filed)} of ${n(q.usable)} questions are filed under a topic.`, q.topics_ready < q.topics ? 'need' : 'ok', btn('Sort questions into topics', 'path', 'st-step-path', '1'))
    + card(ICON.train, 'Our own model (optional)', t.running ? 'Running' : t.tuned != null ? `${t.tuned}%` : 'Not trained', t.running ? (t.running.step || 'Working') + '. Leave the app running until it finishes.' : t.tuned != null ? `right on real exam questions after training, against ${t.base ?? '–'}% before. Put it to work only if it beats the model in use.` : 'Adjusts the language model itself on your question bank and measures it on real exam questions, before and after.', t.running ? 'work' : 'ok', btn(t.running ? 'Watch it' : 'Open training', 'lab', '', '', !t.running && t.tuned == null));
  if (tab === 'test') cards =
    card(ICON.test, 'Exam check', n(c.test.exam_runs), 'runs so far. Real exam questions are put to the tutor and scored, so you can see how it does on your sources.', 'ok', btn('Run an exam check', 'guide'))
    + card(ICON.check, 'Test doubts', n(c.test.reviewed_doubts), c.test.reviewed_doubts ? 'doubts written and checked by a doctor, each with the page where the answer is. Run them after every big change.' : 'None written yet. A doctor writes a doubt and the page that answers it; the app then checks the tutor finds that page.', c.test.reviewed_doubts ? 'ok' : 'need', btn('Write and run test doubts', 'teach', 'st-step-teach', '6'))
    + card(ICON.warn, 'Unanswered doubts', n(c.check.gaps), c.check.gaps ? 'questions students asked that your sources could not answer. Each tells you what to add.' : 'Nothing students asked has gone unanswered.', c.check.gaps ? 'need' : 'ok', btn('See them', 'teach', 'st-step-teach', '4', !!c.check.gaps))
    + card(ICON.students, 'Try it as a student', '', 'Open the student app and ask the tutor a doubt, take a lesson, or write an essay yourself.', 'ok', '<a class="btn" href="/" target="_blank"><button class="small">Open the student app</button></a>');
  $('#main').innerHTML = `<div id="pl-root">${stageHead(tab)}<div class="pl-cards ${tab === 'check' ? 'three' : ''}">${cards}</div></div>`;
  clearTimeout(timer); if (s.processing || t.running) timer = setTimeout(() => { if ($('#pl-root') && onTab(tab)) renderHub(tab, A, true); }, 8000);
}
