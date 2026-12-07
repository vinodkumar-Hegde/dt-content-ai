// Admin → Home. The four jobs, each as a card with the live numbers and one button per action. Nothing here needs scrolling.
let A = null, timer = null;
const $ = (s, r = document) => r.querySelector(s);
const onTab = (t) => !!document.querySelector(`nav.tabs [data-tab="${t}"].on`);      // a page that finishes loading late must not draw over the page the admin has moved to


export async function renderHome(helpers, quiet) {
  A = helpers;
  if (!quiet) $('#main').innerHTML = '<div class="empty">Loading…</div>';
  const get = (p) => A.api(p).catch(() => null);
  const [src, teach, path, runs, bank] = await Promise.all([get('/api/admin/sources/tree'), get('/api/admin/teach'), get('/api/admin/path'), get('/api/admin/train/runs'), get('/api/admin/teach/bank-summary')]);
  if (!$('#main') || !onTab('home')) return;
  const e = A.esc, n = A.num;
  const files = src?.files || [], unver = files.filter((f) => f.status === 'ready' && !f.verified).length, reading = files.filter((f) => !['ready', 'failed'].includes(f.status)).length;
  const noSrc = (src?.subjects || []).filter((s) => !s.passages).length, subjN = (src?.subjects || []).length;
  const unit = teach?.pilot?.unit, drafts = (teach?.rubrics || []).filter((r) => r.status === 'draft').length, gaps = (teach?.gaps || []).length;
  const students = path?.students || [], hard = (path?.hardest || [])[0];
  const thin = (path?.coverage?.subjects || []).reduce((a, s) => a + s.thin, 0), topics = (path?.coverage?.subjects || []).reduce((a, s) => a + s.topics.length, 0);
  const rl = runs?.runs || [], live = rl.find((r) => r.status === 'running'), lastTrain = rl.find((r) => r.kind === 'train' && r.status === 'done');
  const evals = rl.filter((r) => r.kind === 'eval' && r.status === 'done');
  const tuned = lastTrain && evals.find((r) => r.parent === lastTrain.id), base = lastTrain && evals.find((r) => !r.parent && r.base === lastTrain.base);
  const row = (label, value, go, btn, tone, extra = '') => `<div class="hm-row"><span><b class="${tone || ''}">${value}</b> ${label}</span>${go ? `<button class="small ${tone === 'warnc' ? 'primary' : ''}" data-go="${go}" ${extra}>${btn}</button>` : ''}</div>`;
  $('#main').innerHTML = `<div class="hm" id="hm-root">
    <section class="card hm-card"><h3><i>1</i> Add material</h3><p class="muted sm">Books, notes, lectures, YouTube transcripts, pictures and questions the tutor learns from.</p>
      ${row('sources in the library' + (reading ? `, ${reading} being read now` : ''), n(files.length), 'sources', 'Open by subject and topic')}
      ${row(`of ${subjN} subjects have no source yet`, n(noSrc), 'sources', 'Add a source', noSrc ? 'warnc' : '', 'data-hm-view="add"')}
      ${row('exam questions in use', n(bank?.usable || 0), 'bank', 'Open the question bank')}
      ${row('', 'Lessons, pictures, cases', 'content', 'Open lessons')}</section>
    <section class="card hm-card"><h3><i>2</i> Check it</h3><p class="muted sm">Students only get what a person has checked.</p>
      ${row('sources waiting to be verified', n(unver), 'sources', 'Verify', unver ? 'warnc' : 'okc', 'data-hm-view="files"')}
      ${row(unit ? `questions reviewed in ${e(unit.topic)}` : 'questions reviewed', n(bank?.reviewed || 0), 'teach', 'Review questions', (bank?.reviewed || 0) ? 'okc' : 'warnc', 'data-hm-step="2"')}
      ${row('essay marking lists to review', n(drafts), 'teach', 'Review', drafts ? 'warnc' : 'okc', 'data-hm-step="5"')}
      ${row('doubts the books could not answer', n(gaps), 'teach', 'See them', gaps ? 'warnc' : 'okc', 'data-hm-step="4"')}</section>
    <section class="card hm-card"><h3><i>3</i> Students</h3><p class="muted sm">Who is learning, and where they struggle.</p>
      ${row('students on a learning path', n(students.length), 'path', 'See students', '', 'data-hm-pstep="4"')}
      ${row('answers this week', n(path?.totals?.week || 0), 'path', 'Learning engine')}
      ${row(hard ? `right on the hardest topic: ${e(hard.topic)}` : 'hardest topic: not enough answers yet', hard ? hard.right + '%' : '–', 'path', 'Questions to check', '', 'data-hm-pstep="5"')}
      ${row(`of ${topics} topics have enough questions to teach`, n(topics - thin), 'path', 'Sort questions', '', 'data-hm-pstep="1"')}</section>
    <section class="card hm-card"><h3><i>4</i> Our own model and settings</h3><p class="muted sm">Training, tuning and which model does which job.</p>
      ${live ? row(live.kind === 'train' ? `training now: ${e(live.step || 'starting')}` : `measuring now: ${e(live.step || '')}`, 'Running', 'lab', 'Watch', 'okc')
        : lastTrain ? row(tuned && base ? `tuned model on real exam questions (before training: ${base.result.accuracy}%)` : 'last training run finished', tuned ? tuned.result.accuracy + '%' : 'Done', 'lab', 'Open', tuned && base && tuned.result.accuracy > base.result.accuracy ? 'okc' : '') : row('no model of our own has been trained yet', '–', 'lab', 'Train one')}
      ${row('', 'Train our own model', 'lab', 'Open')}
      ${row('', 'Answer settings', 'tuning', 'Open')}
      ${row('', 'Models and speed', 'engine', 'Open')}</section></div>`;
  clearTimeout(timer);
  if (live || reading) timer = setTimeout(() => { if ($('#hm-root')) renderHome(A, true); }, 15000);
}
// a button can ask the page it opens to start on a particular view or step
document.addEventListener('click', (ev) => {
  const b = ev.target.closest('#hm-root [data-go]'); if (!b) return;
  try { if (b.dataset.hmView) localStorage.setItem('st-src-view', b.dataset.hmView); if (b.dataset.hmStep) localStorage.setItem('st-step-teach', b.dataset.hmStep); if (b.dataset.hmPstep) localStorage.setItem('st-step-path', b.dataset.hmPstep); } catch {}
}, true);
