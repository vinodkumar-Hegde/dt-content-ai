import { BrainViz, REGIONS } from '/static/viz.js';
import { Avatar } from '/static/eye.js';               // the tutor's eye and the thinking scene (avatar_video.js plays real footage instead, if ever installed)
import { Board } from '/static/board.js';
import { renderDiagram, nodeCount } from '/static/diagram.js';
import { initMnemonics } from '/static/mnstudy.js';
import { ModelView } from '/static/model3d.js';

const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const css = (c) => `rgb(${c[0]},${c[1]},${c[2]})`;
const regionColor = (r) => css((REGIONS[r] || REGIONS.hippocampus).color.map((v) => Math.round(v * 0.6)));   // darkened for a light background
const when = (ts) => new Date(ts * 1000).toLocaleString([], { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' });
const num = (v) => (Math.abs(v) >= 1000 ? v.toLocaleString(undefined, { maximumFractionDigits: 0 }) : Number(v.toPrecision(4)).toString());
const bytes = (b) => (b > 1e9 ? (b / 1e9).toFixed(2) + ' GB' : b > 1e6 ? (b / 1e6).toFixed(1) + ' MB' : Math.max(1, Math.round(b / 1e3)) + ' KB');

function toast(msg, err = false) {
  const t = document.createElement('div');
  t.className = 'toast' + (err ? ' err' : '');
  t.textContent = msg;
  $('#toasts').append(t);
  setTimeout(() => t.remove(), err ? 7000 : 3500);
}

async function api(path, opts = {}) {
  if (opts.json !== undefined) {
    opts = { ...opts, method: opts.method || 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(opts.json) };
  }
  let r;
  try { r = await fetch(path, opts); } catch { throw new Error('The brain server is not reachable. Is it still running?'); }
  if (!r.ok) {
    let detail = r.statusText;
    try { const j = await r.json(); detail = typeof j.detail === 'string' ? j.detail : JSON.stringify(j.detail); } catch {}
    throw new Error(detail);
  }
  return r;
}
const getJSON = async (path, opts) => (await api(path, opts)).json();

async function busy(btn, label, fn) {
  const old = btn.textContent;
  btn.disabled = true; btn.textContent = label;
  try { return await fn(); } catch (e) { toast(e.message, true); } finally { btn.disabled = false; btn.textContent = old; }
}

// Minimal, safe Markdown: everything is escaped first.
function md(src) {
  const blocks = [];
  let s = esc(src).replace(/```[^\n]*\n?([\s\S]*?)```/g, (_, code) => { blocks.push(`<pre><code>${code}</code></pre>`); return `\u0000${blocks.length - 1}\u0000`; });
  s = s.replace(/`([^`\n]+)`/g, '<code>$1</code>')
    .replace(/\*\*([^*\n]+)\*\*/g, '<strong>$1</strong>')
    .replace(/(^|[\s(])\*([^*\n]+)\*(?=[\s).,;:!?]|$)/g, '$1<em>$2</em>')
    .replace(/\[#(\d+)\]/g, '<button class="cite" data-mem="$1" title="Open memory #$1">#$1</button>');
  const out = [];
  let list = null;
  const close = () => { if (list) { out.push(`</${list}>`); list = null; } };
  for (const line of s.split('\n')) {
    let m;
    if ((m = line.match(/^\s*[-*•]\s+(.*)/))) { if (list !== 'ul') { close(); out.push('<ul>'); list = 'ul'; } out.push(`<li>${m[1]}</li>`); }
    else if ((m = line.match(/^\s*\d+[.)]\s+(.*)/))) { if (list !== 'ol') { close(); out.push('<ol>'); list = 'ol'; } out.push(`<li>${m[1]}</li>`); }
    else if ((m = line.match(/^#{1,4}\s+(.*)/))) { close(); out.push(`<h4>${m[1]}</h4>`); }
    else if (!line.trim()) close();
    else { close(); out.push(`<p>${line}</p>`); }
  }
  close();
  return out.join('').replace(/\u0000(\d+)\u0000/g, (_, i) => blocks[+i]);
}

const memRow = (m, extra = '') => `
  <button class="mem" data-mem="${m.id}" style="--c:${regionColor(m.region)}">
    <span class="top"><span>#${m.id} · ${esc(m.kind)} ${esc(m.modality)}${m.source ? ' · ' + esc(m.source) : ''}</span><span>${extra || when(m.created)}</span></span>
    <span class="txt">${esc(m.gist || m.content)}</span>
  </button>`;

// ---------------------------------------------------------------- brain view
const tooltip = $('#tooltip');
const being = $('#being');
const viz = new BrainViz($('#brain'), {
  onHover(n, e) {
    if (!n) { tooltip.hidden = true; return; }
    const R = REGIONS[n.region];
    tooltip.innerHTML = `<small style="color:${regionColor(n.region)}">#${n.id} · ${esc(R.label)}</small>${esc(n.label)}`;
    tooltip.hidden = false;
    const box = being.getBoundingClientRect();
    tooltip.style.left = Math.min(box.width - 310, Math.max(8, e.clientX - box.left + 14)) + 'px';
    tooltip.style.top = Math.max(8, e.clientY - box.top + 14) + 'px';
  },
  onClick: (n) => openMemory(n.id),
});

let graphTimer = null;
function refreshGraph(delay = 400) {
  clearTimeout(graphTimer);
  graphTimer = setTimeout(async () => { try { viz.setGraph(await getJSON('/api/graph')); } catch {} }, delay);
}

let state = null;
async function refreshState() {
  try { state = await getJSON('/api/state'); } catch (e) {
    $('#pulse').className = 'pulse bad'; $('#status').textContent = 'server unreachable'; return;
  }
  const s = state.stats;
  $('#stats').innerHTML = [['memories', s.memories], ['synapses', s.synapses], ['concepts', s.concepts]]
    .map(([k, v]) => `<span class="stat"><b>${v.toLocaleString()}</b> ${k}</span>`).join('')
    + (s.pending ? `<span class="stat"><b>${s.pending}</b> integrating</span>` : '');
  const pulse = $('#pulse'), banner = $('#banner');
  let warn = '';
  if (!state.ollama.ok) warn = 'Ollama is not running. Start it with <code>ollama serve</code>; the brain cannot think without it.';
  else if (state.ollama.missing.length) warn = 'Missing Ollama models: ' + state.ollama.missing.map((m) => `<code>ollama pull ${esc(m)}</code>`).join(' ');
  else if (state.reindex_needed) warn = 'The embedding model changed. Existing memories must be re-encoded. <button id="reindex" class="small">Re-encode now</button>';
  banner.hidden = !warn; banner.innerHTML = warn;
  pulse.className = 'pulse ' + (warn && !state.reindex_needed ? 'bad' : s.pending ? 'busy' : 'ok');
  $('#status').textContent = warn && !state.reindex_needed ? 'offline' : s.pending ? `studying ${s.pending} new note${s.pending === 1 ? '' : 's'}` : 'online';
  for (const [id, n] of [['#b-detect', s.detections], ['#b-suggest', s.suggestions]]) { $(id).hidden = !n; $(id).textContent = n; }
  $('#mem-path').textContent = s.path;
  $('#mem-size').textContent = `${bytes(s.bytes)} · ${s.memories} memories${s.archived ? `, ${s.archived} faded` : ''} · ${s.relations} facts`;
  $('#mem-models').textContent = `${state.models.answer_model} (answers) · ${state.models.reason_model} (deep reasoning) · ${state.models.fast_model} (background) · ${state.models.vision_model} (sight) · ${state.models.embed_model} (encoding)`;
  $('#sleep-info').textContent = (state.last_sleep ? `Last slept ${when(state.last_sleep)}. ` : 'Has not slept yet. ') + `${s.unconsolidated} episodes not yet consolidated.`;
  renderLegend(s.by_region);
  const L = state.learning, k = L.by_kind;
  $('#train-info').textContent = `${L.pairs} training experiences (${k.synthetic || 0} practice questions, ${(k.cited || 0) + (k.helpful || 0)} real questions, ${k.helpful || 0} marked helpful). `
    + (L.active ? 'A trained network is in use.' : 'No trained network in use yet.')
    + (L.memories_without_questions ? ` ${L.memories_without_questions} memories still need practice questions.` : '');
  if (L.last && !$('#train-out').innerHTML) $('#train-out').innerHTML = renderTraining(L.last);
}
const pct = (v) => Math.round(v * 100) + '%';
function renderTraining(r) {
  if (!r.before) return `<div class="label">Last training session · ${when(r.ts)}</div><div>${esc(r.reason)}</div>`;
  const mx = Math.max(...r.losses, 1e-6);
  const row = (name, key) => `<tr><td>${name}</td><td class="num">${pct(r.before[key])}</td><td class="num"><strong>${pct(r.after[key])}</strong></td></tr>`;
  return `<div class="label">Last training session · ${when(r.ts)}</div>
    <div><span class="pill ${r.adopted ? 'good' : 'warn'}">${r.adopted ? 'network adopted' : 'not adopted'}</span> ${esc(r.reason)}</div>
    <div class="grid2" style="margin-top:10px">
      <div><div class="label">Loss over ${r.epochs} epochs</div><div class="spark">${r.losses.map((l) => `<i style="height:${(l / mx) * 100}%" title="${l}"></i>`).join('')}</div></div>
      <div><div class="label">On ${r.held_out} unseen questions</div><table><tr><th></th><th>Before</th><th>After</th></tr>
        ${row('Right memory ranked 1st', 'top1')}${row('In the top 5', 'top5')}${row('Mean reciprocal rank', 'mrr')}</table></div>
    </div>
    <div class="muted small" style="margin-top:6px">Trained on ${r.train_pairs} experiences across ${r.memories} memories${r.questions_written ? `; wrote ${r.questions_written} new practice questions first` : ''}.</div>`;
}
$('#train-btn').addEventListener('click', (e) => busy(e.target, 'Training…', async () => {
  $('#train-out').innerHTML = '<div class="muted small">Writing practice questions for new memories, then training. Watch the cerebellum.</div>';
  const r = await getJSON('/api/train', { method: 'POST' });
  $('#train-out').innerHTML = renderTraining(r);
  refreshState();
}));

let filterRegion = '';
function renderLegend(counts) {
  $('#legend').innerHTML = Object.entries(REGIONS).filter(([, R]) => R.memory).map(([k, R]) =>
    `<button data-region="${k}" class="${filterRegion === k ? 'on' : ''}" title="${esc(R.role)}"><i style="background:${css(R.color)}"></i>${esc(R.label)} <b>${counts[k] || 0}</b></button>`).join('');
}
$('#legend').addEventListener('click', (e) => {
  const b = e.target.closest('[data-region]');
  if (!b) return;
  filterRegion = filterRegion === b.dataset.region ? '' : b.dataset.region;
  viz.setFilter(filterRegion || null);
  $('#mem-region').value = filterRegion;
  renderLegend(state?.stats.by_region || {});
  $('#app').classList.add('open');
  showTab('memory');
});

// Live activity stream.
const ticker = $('#ticker');
const STRUCTURAL = new Set(['encode', 'consolidate', 'forget', 'integrate', 'salience', 'conflict', 'insight', 'reinforce', 'wake']);
let stateTimer = null;
function onEvent(ev) {
  viz.fire(ev);
  noticed(ev);
  if (ev.type !== 'progress' || !ticker.firstChild || !ticker.firstChild.dataset.progress) {
    const R = REGIONS[ev.region];
    const t = document.createElement('div');
    t.className = 'tick';
    if (ev.type === 'progress') t.dataset.progress = '1';
    t.style.setProperty('--c', R ? regionColor(ev.region) : '#5a6780');
    t.innerHTML = `<b>${esc(R ? R.label : ev.region)}</b>${esc(ev.detail)}`;
    ticker.prepend(t);
    [...ticker.children].forEach((c, i) => { if (i > 0) c.remove(); });
    clearTimeout(ticker._t); ticker.classList.add('show'); ticker._t = setTimeout(() => ticker.classList.remove('show'), 6000);
  } else ticker.firstChild.lastChild.textContent = ev.detail;
  if (STRUCTURAL.has(ev.type)) {
    refreshGraph(ev.type === 'integrate' ? 1500 : 300);
    clearTimeout(stateTimer); stateTimer = setTimeout(refreshState, 600);
  }
}
function connectEvents() {
  const es = new EventSource('/api/events');
  es.onmessage = (m) => { try { onEvent(JSON.parse(m.data)); } catch {} };
  es.onerror = () => { $('#pulse').className = 'pulse bad'; };
  es.onopen = () => refreshState();
}

// ---------------------------------------------------------------------- tabs
function showTab(name) {
  $$('#tabs button').forEach((b) => b.classList.toggle('on', b.dataset.tab === name));
  $$('.view').forEach((v) => v.classList.toggle('on', v.id === 'v-' + name));
  $$('#rail [data-nav]').forEach((b) => b.classList.toggle('on', b.dataset.nav === name));
  ({ test: loadTest, topics: loadTopics, syllabus: loadSyllabus, cases: loadCases, atlas: loadAtlas, formulas: loadFormulas, mnemonics: loadMnemonics, library: loadLibrary, motion: loadMotion, path: loadPath, exam: loadExam, teach: loadSources, chats: loadChats, detect: loadDetections, suggest: loadSuggestions, memory: loadMemories, decide: loadDecisions })[name]?.();
}
$('#tabs').addEventListener('click', (e) => { const b = e.target.closest('button'); if (b) showTab(b.dataset.tab); });
document.addEventListener('click', (e) => {
  const m = e.target.closest('[data-mem]');
  if (m) { e.preventDefault(); openMemory(+m.dataset.mem); }
  if (e.target.id === 'reindex') busy(e.target, 'Re-encoding…', async () => { await api('/api/reindex', { method: 'POST' }); await refreshState(); refreshGraph(0); });
});

// ---------------------------------------------------------------------- conversation with the avatar
const POKES = { en: ['Yes? Tell me what you would like to study.', 'I am listening. Ask me anything.', 'Hello! Shall we solve a question?'], hi: ['जी, बताइए। क्या पढ़ना है?', 'मैं सुन रहा हूँ। पूछिए।'] };
let lastPoke = 0;
const avatar = new Avatar($('#avatar'), $('#brain'), { onReveal() { const s = $('#stage'); s.classList.remove('revealed'); void s.offsetWidth; s.classList.add('revealed'); }, onPoke() {
  if (!awake || Date.now() - lastPoke < 12000 || speaker.busy) return;
  lastPoke = Date.now();
  const set = POKES[lang() === 'hi' ? 'hi' : 'en'];
  stopRecorder(false); speaker.written = false; $('.speech').classList.remove('answering'); $('#said').textContent = ''; speaker.say(set[Math.floor(Math.random() * set.length)]);
} });
window.__avatar = avatar;
const chat = $('#chat');
const session = Math.random().toString(36).slice(2);
const prefs = { get: (k) => { try { return localStorage.getItem(k); } catch { return null; } }, set: (k, v) => { try { localStorage.setItem(k, v); } catch {} } };
$('#voice').checked = prefs.get('voice') !== '0';
$('#voice').addEventListener('change', (e) => { prefs.set('voice', e.target.checked ? '1' : '0'); if (!e.target.checked) speaker.hush(); });
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
const lang = () => $('#lang').value;
$('#lang').value = prefs.get('lang') || 'en';
$('#lang').addEventListener('change', (e) => { prefs.set('lang', e.target.value); input.placeholder = e.target.value === 'hi' ? 'कुछ भी समझाने या चित्र बनाने को कहें…' : 'Ask me to explain or draw something…'; });
const plain = (s) => s.replace(/\[[^\]\n]{0,14}\]/g, '').replace(/[*_`#>]/g, '').replace(/\s+([.,!?])/g, '$1').replace(/\s+/g, ' ').trim();

let awake = false, phase = 'asleep', handsFree = false, turn = 0, abortCtl = null;
const PHASE = { asleep: 'asleep', idle: 'ready', listening: 'listening', hearing: 'understanding you', thinking: 'thinking', speaking: 'speaking' };
let stageSet = false;
const stage = (text) => { stageSet = phase !== 'thinking'; avatar.setStage(text);
  const ol = $('#chat .msg.pending .steps'), last = ol?.lastElementChild;
  if (!ol || last?.dataset.t === text) return;
  if (last) { last.classList.add('done'); $('i', last).textContent = ((performance.now() - +last.dataset.at) / 1000).toFixed(1) + ' s'; }
  ol.insertAdjacentHTML('beforeend', `<li data-t="${esc(text)}" data-at="${performance.now()}"><span></span>${esc(text)}<i></i></li>`);
  chat.scrollTop = chat.scrollHeight;
};
function setPhase(p) {
  phase = p;
  if (p === 'thinking' && !stageSet) avatar.setStage('Thinking it through');
  stageSet = false;
  if (p !== 'thinking') {                     // anything still waiting in the thread is settled now
    userShown = false;
    const pend = $('#chat .msg.pending');
    if (pend && pend !== activeBubble) { pend.className = 'msg brain note2'; pend.innerHTML = stopped ? 'Stopped.' : 'Shown in the middle.'; pendingMsg = null; }
  }
  avatar.setState(p);
  const ph = $('#phase'); if (ph) { ph.textContent = handsFree || p !== 'idle' ? PHASE[p] : 'ready'; ph.dataset.phase = p; }
  if (p === 'idle' && handsFree) setTimeout(() => { if (phase === 'idle' && handsFree) beginListening(); }, 300);
}

// ---- voice out: sentences are synthesised as they arrive and played in order, lips follow the audio
let actx = null, outAn = null, outGain = null;
function audio() {
  if (!actx || actx.state === 'closed') {
    actx = new (window.AudioContext || window.webkitAudioContext)();
    outAn = actx.createAnalyser(); outAn.fftSize = 512; outGain = actx.createGain(); outGain.gain.value = +(prefs.get('vol') || 1); outAn.connect(outGain); outGain.connect(actx.destination);
    avatar.setVoiceAnalyser(outAn);
  }
  if (actx.state === 'suspended') actx.resume();
}
async function fetchSpeech(text, signal) {
  const r = await fetch('/api/speak', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ text, lang: lang(), gender: $('#gender').value }), signal });
  if (!r.ok) throw new Error('voice failed');
  return actx.decodeAudioData(await r.arrayBuffer());
}
const speaker = {
  q: [], busy: false, gen: 0, src: null, streaming: false,
  say(text) {
    text = plain(text);
    if (!text) return;
    const p = $('#voice').checked && actx ? fetchSpeech(text).catch(() => null) : null;
    this.q.push({ text, p, gen: this.gen });
    this.pump();
  },
  async pump() {
    if (this.busy) return;
    this.busy = true;
    while (this.q.length) {
      const it = this.q.shift();
      if (it.gen !== this.gen) continue;
      const buf = it.p ? await it.p : null;
      if (it.gen !== this.gen) continue;
      if (phase !== 'speaking' && !this.hold) setPhase('speaking');
      const said = $('#said');
      if (!this.written) { said.textContent = (said.textContent + ' ' + it.text).trim(); said.scrollTop = said.scrollHeight; }
      if (buf && $('#voice').checked) await this.play(buf); else await wait(120);
    }
    this.busy = false;
    if (!this.streaming) this.finish();
  },
  play(buf) {
    return new Promise((res) => {
      // Never wait on audio forever: if the device fails, move on when the clip should have ended.
      const timer = setTimeout(res, (buf.duration + 1.2) * 1000);
      try {
        const s = actx.createBufferSource();
        s.buffer = buf; s.connect(outAn); s.onended = () => { clearTimeout(timer); res(); }; this.src = s; s.start();
      } catch { clearTimeout(timer); setTimeout(res, 300); }
    });
  },
  finish() { if (phase === 'speaking' || phase === 'thinking') setPhase('idle'); },
  hush() { try { this.src?.stop(); } catch {} },
  stop() { this.gen++; this.q = []; this.hush(); },
};
function interrupt() { turn++; speaker.hold = false; speaker.written = false; $('.speech').classList.remove('answering'); speaker.stop(); speaker.streaming = false; abortCtl?.abort(); abortCtl = null; }

let pendingMsg = null, activeBubble = null, userShown = false, stopped = false;
function dockAW() { const aw = $('#avatar-wrap'); if (aw && aw.closest('#chat-empty')) $('#chat-head').append(aw); }
function addMsg(cls, html) {
  dockAW(); $('#chat-empty')?.remove();
  if (cls === 'user' && userShown) { userShown = false; return null; }             // ask() already put the question in the thread
  if (cls === 'brain' && pendingMsg?.isConnected) {                                 // the reply fills the bubble that was waiting for it
    const p = pendingMsg; pendingMsg = null; p.className = 'msg brain'; p.innerHTML = html; chat.scrollTop = chat.scrollHeight; return p;
  }
  const d = document.createElement('div');
  d.className = 'msg ' + cls;
  d.innerHTML = html;
  chat.append(d);
  chat.scrollTop = chat.scrollHeight;
  return d;
}


// Where did the medicine in this answer come from? Shown under every answer so nothing unverified passes as fact.
function basisChip(done) {
  const b = done.basis;
  if (!b) return '';
  if (b === 'sources' && done.kb) {
    // a short, readable line per book: its title, the subject, and the pages used, once each
    const title = (d) => String(d || '').replace(/\.(pdf|txt|md|html?)$/i, '').replace(/[_]+/g, ' ').replace(/\s+/g, ' ').trim().slice(0, 48);
    const byBook = new Map();
    for (const c of done.kb.cites) { const k = `${c.subject}|${c.doc}`; const e = byBook.get(k) || { subject: c.subject, doc: c.doc, kind: c.kind, locs: [] }; if (!e.locs.includes(c.loc)) e.locs.push(c.loc); byBook.set(k, e); }
    const where = [...byBook.values()].map((e) => `${title(e.doc)} · ${e.subject} · ${e.kind === 'video' ? 'min ' : 'p. '}${e.locs.map((l) => String(l).replace(/^p\.?\s*/i, '')).join(', ')}`);
    const relBooks = new Map();
    for (const r of done.kb.related || []) if (!relBooks.has(r.subject)) relBooks.set(r.subject, r);
    const rel = [...relBooks.values()].map((r) => `${r.subject}`);
    const figs = (done.kb.figures || []).map((f) => { kbFigStore[f.id] = f; return `<button class="kbfig-b" data-kbfig="${f.id}" title="Open the labelled figure"><img class="kbfig" src="${esc(f.image)}" alt="Figure, ${esc(f.loc)}"><small>${esc((f.caption || 'Figure').slice(0, 90))}</small></button>`; }).join('');
    return `<span class="basis ok">From your sources: ${where.map(esc).join(' · ')}</span>` + (figs ? `<span class="kbfigs">${figs}</span>` : '') + ((done.kb.atlas || []).length ? `<span class="kbfigs">${done.kb.atlas.map((a) => `<button class="m3chip" data-x3="${esc(a.model)}" data-x3part="${esc(a.node || '')}">See it in 3-D: ${esc(a.label)}</button>`).join('')}</span>` : '')  + '' + (rel.length ? `<span class="basis">Also covered in: ${rel.map(esc).join('; ')}</span>` : '');
  }
  const [cls, text] = b === 'key' || b === 'bank' ? ['ok', 'Answer key and explanation from the question bank']
    : b === 'references' ? ['warn', `Not in the bank: the model's answer, checked against ${done.refs} related solved question${done.refs === 1 ? '' : 's'}. Verify it`]
    : b === 'unverified' ? ['warn', 'Not in the verified material yet: sent to the faculty']
    : b === 'screen' ? ['ok', 'From the reviewed material you have open'] : b === 'validated' ? ['ok', 'Validated content, approved by faculty'] : b === 'document' ? ['ok', 'From your selected document'] : b === 'memory' ? ['ok', 'From your notes']
    : ['warn', 'No reference found: this is the model\'s own recall, verify it'];
  return `<span class="basis ${cls}">${text}</span>`;
}

// What the student has open in the middle. A follow-up question is answered from it, in the chat, without replacing it.
function screenContext() {
  const L = (h, a) => (a?.length ? `${h}: ${a.join('; ')}` : '');
  if (!$('#topic-view').hidden && $('#topic-view').dataset.mode === 'module' && modNow?.sub) return { label: `the module “${modNow.sub.name}”`, text: [`MODULE: ${modNow.topic} - ${modNow.sub.name}`, ...modNow.sub.blocks.map((b) => b.kind === 'text' ? `${b.title}: ${b.body}` : b.kind === 'image' ? `Figure: ${b.caption}. Labelled: ${(b.annotations || []).map((p) => p.label).join(', ')}` : '')].filter(Boolean).join('\n').slice(0, 4800) };
  if (!$('#topic-view').hidden && topicNow) {
    const c = topicNow.content;
    if (caseNow === topicNow) {
      const seen = caseSteps.slice(0, caseAt + 1), dx = seen.some((s) => s.key === 'diagnosis');
      return { label: 'the case you have open', text: [`CLINICAL CASE: ${topicNow.title}`, dx ? `Diagnosis: ${topicNow.disease}` : 'The student has not revealed the diagnosis yet: do not name it, help them reason towards it.',
        `Patient: ${c.patient || ''}`, dx ? c.abstract : '', ...seen.map((s) => L(s.label, s.items))].filter(Boolean).join('\n') };
    }
    return { topicId: topicNow.id, label: `the topic “${topicNow.title}”`, text: [`TOPIC: ${topicNow.title}`, c.definition, c.simple, ...(c.steps || []).map((s) => `${s.title}: ${s.text}`),
      L('High-yield points', c.high_yield), ...TV_SECTIONS.map(([k, l]) => L(l, c[k])), c.mnemonic ? 'Mnemonic: ' + c.mnemonic : ''].filter(Boolean).join('\n') };
  }
  if (!$('#img-view').hidden && gallery[galleryAt]) { const im = gallery[galleryAt]; return { label: 'the image you have open', text: `IMAGE: ${im.topic}\nDescription from its source: ${im.caption}` }; }
  return null;
}
const offers = new Map();
let offerSeq = 0;
function offer(kind, data, label) { const id = ++offerSeq; offers.set(id, { kind, data }); return `<button class="chip offer" data-offer="${id}">${esc(label)}</button>`; }
chat.addEventListener('click', (e) => {
  const o = offers.get(+e.target.closest('[data-offer]')?.dataset.offer);
  if (!o) return;
  if (o.kind === 'topic') openTopic(o.data.id);
  if (o.kind === 'module') openModule(o.data.subject, o.data.topic, o.data.id);
  if (o.kind === 'formula') showFormula(o.data);
  if (o.kind === 'image') showLibraryImage(o.data[0], o.data);
});
const PENDING = '<canvas class="mini-neuro"></canvas><ol class="steps" aria-label="What the tutor is doing"></ol>';

async function ask(message) {
  message = message.trim();
  if (!message) return;
  $('#starters').hidden = true;
  if (!awake) await wake(false);
  interrupt(); stopRecorder();
  $('#heard').textContent = message; $('#said').textContent = ''; $('#cites').innerHTML = '';
  // The question goes into the thread at once, with the tutor's reply taking shape under it.
  stopped = false; userShown = false; pendingMsg?.remove();
  addMsg('user', esc(message)); userShown = true;
  pendingMsg = addMsg('brain pending', PENDING);
  const reading = $('#stage').classList.contains('board') && !$('#app').classList.contains('open');   // content is open in the middle
  const busy = reading || $('#app').classList.contains('open');
  pendingMsg.classList.toggle('big', !busy);              // the scene plays large over the empty lesson area, else small in the chat
  avatar.useMini(busy ? $('canvas', pendingMsg) : null);
  stage('Reading your question'); setPhase('thinking');
  const seen = avatar.settle(), mine = turn;
  const mcq = LOOKS_MCQ.test(message) ? parseMcq(message) : null;
  if (mcq) { try { pendingMsg?.remove(); } catch {} setPhase('idle'); return askMcq(mcq); }     // the student answers first; the board only when asked
  if (WANTS_IMAGE.test(message) && !/\b3 ?d\b/i.test(message) && await tryLibrary(message, seen)) return;
  const QUIZ_WANT = /\b(quiz me|test me|give me (\d+ )?(mcqs?|questions?)|(\d+) (mcqs?|questions?)|practice (mcqs?|questions?)|mcqs? (on|about|for))\b/i;
  if (QUIZ_WANT.test(message)) { const n = +(message.match(/\b(\d{1,2})\s*(mcqs?|questions?)/i)?.[1] || 5), topic = message.replace(/\b(quiz me|test me|give me|me|please|\d+|mcqs?|questions?|practice|on|about|for|some|a|an|the|set of|of)\b/gi, ' ').replace(/\s+/g, ' ').trim() || 'high-yield medicine'; try { pendingMsg?.remove(); } catch {} addMsg('brain', '<div class="answer"><p>Preparing your questions on the board.</p></div>'); setPhase('idle'); return startQuizBoard(topic, n); }
  if (WANTS_ESSAY.test(message)) { try { pendingMsg?.remove(); } catch {} addMsg('brain', '<div class="answer"><p>Writing the model answer on the board. Watch it appear.</p></div>'); setPhase('idle'); return startEssayBoard(message.replace(WANTS_ESSAY, '').trim() || message); }
  const wantsBoardNow = $('#draw').checked && /\b(explain|teach|draw\w*|on the board|blackboard|whiteboard)\b/i.test(message);          // "explain X by drawing" goes to the board, not to a picture search
  if (!wantsBoardNow && /\b(diagram|sketch|picture|label|anatomy of|structure of|parts of)\b/i.test(message) && !/flow ?chart|algorithm|mind ?map|table|tabulate|graph|compare|difference|versus|\bvs\b|classif/i.test(message)) {
    stage('Looking for a diagram in the image library');
    const q = message.replace(/\b(please|draw|me|a|an|the|diagram|sketch|picture|label(led)?|of|and|explain|show|neat|with|labels?|parts|structure|anatomy)\b/gi, ' ').replace(/\s+/g, ' ').trim();
    let hits = [];
    try { hits = await getJSON('/api/library/find?q=' + encodeURIComponent(q || message)); } catch {}
    if (mine !== turn) return;
    if (hits.length) {
      hits.sort((x, y) => (y.kind === 'diagram') - (x.kind === 'diagram'));
      stage('Diagram found'); await seen;
      hideOverlays(); await showGallery(hits);
      return chatAnswer(q ? `Explain ${q}: its main parts and what each does, briefly.` : message);
    }
  }
  if ($('#draw').checked && WANTS_BOARD.test(message)) return startViz(vizKind(message), message);
  let look = null;
  try { look = await getJSON('/api/lookup?q=' + encodeURIComponent(message) + '&course=' + encodeURIComponent(prefs.get('course') || ''), { signal: AbortSignal.timeout(4000) }); } catch {}
  if (mine !== turn) return;
  let context = reading ? screenContext() : null;
  const chips = [];
  if (look?.topic && look.topic.id !== context?.topicId) {
    const strip = (x) => x.toLowerCase().replace(/[^a-z0-9 ]/g, ' ').split(/\s+/).filter((w) => w.length > 2 && !/^(the|and|for|what|explain|describe|tell|about|define|show|give|how|why|are|does|with)$/.test(w));
    const title = new Set(strip(look.topic.title)), extra = strip(message).filter((w) => !title.has(w) && !title.has(w.replace(/s$/, '')));
    if (!reading || !extra.length) {
      // Nothing is open, or the student typed just another topic's name: open that reviewed topic in the middle.
      stage('Validated topic found'); await seen;
      const shown = await openTopic(look.topic.id, { speak: !extra.length, asked: message });
      if (shown && !extra.length) return;
      if (shown) context = screenContext();
    } else { chips.push(offer('topic', look.topic, 'Open topic: ' + look.topic.title)); context = null; }      // a question about another topic: answer it, offer the page
  }
  if (look?.module && !reading) { stage('Study module found'); await seen; if (await openModule(look.module.subject, look.module.topic, look.module.id)) { addMsg('brain', `<div class="answer"><p>Opened the module <strong>${esc(look.module.name)}</strong> (${esc(look.module.subject)} › ${esc(look.module.topic)}). Ask me anything about it here.</p></div>`); setPhase('idle'); return; } }
  if (look?.module && reading) chips.push(offer('module', look.module, 'Open module: ' + look.module.name));
  if (look?.formula && (/formula|equation|calculat|\brule\b|\blaw\b|how (do|to)/i.test(message) || message.split(/\s+/).length <= 4)) {
    if (!reading) { stage('Formula found'); await seen; return showFormula(look.formula, message); }
    chips.push(offer('formula', look.formula, 'Open formula: ' + look.formula.name));
  }
  if (look?.images?.length && !context) {
    if (!reading) { hideOverlays(); showGallery(look.images); }
    else chips.push(offer('image', look.images, 'Show image: ' + look.images[0].topic));
  }
  return chatAnswer(message, { context, chips });
}

// The written answer, streamed into the thread like any chat. Whatever is open in the middle stays there.
async function chatAnswer(message, { context = null, chips = [] } = {}) {
  const my = turn;
  speaker.streaming = true; speaker.written = true;
  abortCtl = new AbortController();
  let bubble = pendingMsg; pendingMsg = null;
  if (!bubble || !bubble.isConnected) { bubble = addMsg('brain pending', PENDING); avatar.useMini($('canvas', bubble)); }
  activeBubble = bubble;
  stage(context ? `Answering from ${context.label}` : 'Recalling from the question bank and notes');
  let text = '', spoken = 0, mems = [], done = null, started = false;
  const speakReady = (final) => {
    for (;;) {
      const rest = text.slice(spoken);
      const re = /[.!?।]+["')\]]*(?:\s*\[#\d+\])*\s+/g;
      let m, end = -1;
      while ((m = re.exec(rest))) { if (m.index + m[0].length >= 18) { end = m.index + m[0].length; break; } }
      if (end < 0) { if (final && rest.trim()) { spoken = text.length; speaker.say(rest); } return; }
      spoken += end;
      speaker.say(rest.slice(0, end));
      if (!$('#img-view').hidden) addNote(rest.slice(0, end), $('#img-view .notes ul').dataset.tutor ? '' : ($('#img-view .notes ul').dataset.tutor = '1', "Explanation"));
    }
  };
  try {
    const r = await api('/api/think', { json: { message, session, deep: $('#deep').checked, lang: lang(), source: pinned(), context: context?.text || '' }, signal: abortCtl.signal });
    const reader = r.body.getReader(), dec = new TextDecoder();
    let buf = '';
    for (;;) {
      const { value, done: end } = await reader.read();
      if (end || my !== turn) break;
      buf += dec.decode(value, { stream: true });
      let i;
      while ((i = buf.indexOf('\n')) >= 0) {
        const line = buf.slice(0, i); buf = buf.slice(i + 1);
        if (!line.trim()) continue;
        const ev = JSON.parse(line);
        if (ev.type === 'memories') mems = ev.items;
        else if (ev.type === 'stage') stage({ Understanding: 'Understanding the follow-up', Remembering: 'Searching notes and the question bank', Thinking: 'Writing the answer' }[ev.text] || ev.text);
        else if (ev.type === 'token') {
          text += ev.text;
          if (!started) { started = true; bubble.className = 'msg brain'; bubble.innerHTML = '<div class="answer live"></div>'; }
          $('.answer', bubble).textContent = text.replace(/\[#\d+\]/g, ''); chat.scrollTop = chat.scrollHeight;
          speakReady(false);
        } else if (ev.type === 'done') done = ev;
        else if (ev.type === 'error') throw new Error(ev.text);
      }
    }
    if (my !== turn) { if (!started) bubble.remove(); return; }
    if (!done) throw new Error('The answer was cut off.');
    speakReady(true);
    const used = mems.filter((m) => done.cited.includes(m.id));
    viz.select(done.cited);
    bubble.className = 'msg brain'; bubble.dataset.q = message; bubble.dataset.a = done.answer;
    bubble.innerHTML = `<div class="answer">${md(done.answer)}</div>${done.basis === 'unverified' ? '' : `<div class="showas"><span>Show as</span>${['board', 'mind', 'flow', 'table', 'pics'].map((k) => `<button class="small" data-viz="${k}">${({ board: 'Board', mind: 'Mind map', flow: 'Flowchart', table: 'Table', pics: 'Pictures' })[k]}</button>`).join('')}</div>`}<div class="foot2">${basisChip(done)}${chips.join('')}${used.map((m) => `<button class="chip" data-mem="${m.id}" style="--c:${regionColor(m.region)}" title="Open the note this came from">${esc((m.gist || m.content).slice(0, 44))}</button>`).join('')}</div>`;
    if (used.length) {
      const foot = document.createElement('div');
      foot.className = 'foot';
      foot.innerHTML = '<button data-act="good">Helpful</button><button data-act="bad">Not helpful</button>';
      bubble.append(foot);
      foot.addEventListener('click', async (e) => {
        const act = e.target.dataset.act;
        if (!act) return;
        await api('/api/feedback', { json: { memory_ids: done.cited, good: act === 'good' } });
        $$('[data-act]', foot).forEach((b) => { b.disabled = true; b.classList.toggle('on', b === e.target); });
      });
    }
    chat.scrollTop = chat.scrollHeight;
  } catch (e) {
    if (my !== turn || e.name === 'AbortError') { if (!started) bubble.remove(); return; }
    bubble.className = 'msg brain'; bubble.innerHTML = `<span class="pill bad">error</span> ${esc(e.message)}`;
    speaker.stop();
  } finally {
    activeBubble = null;
    if (my === turn) { speaker.streaming = false; if (!speaker.busy) speaker.finish(); if (phase === 'thinking') setPhase('idle'); refreshState(); }
  }
}

// ---- whiteboard lessons: the avatar draws each step while it explains it
const board = new Board($('#board'), { onPen: (x, y) => avatar.lookAt(x, y) });
// The board is either the 2D drawing canvas or a rotating 3D anatomy model.
let modelView = null, boardIsModel = false;
for (const fn of ['start', 'load']) { const orig = board[fn].bind(board); board[fn] = (...a) => { $('#model3d').hidden = true; boardIsModel = false; return orig(...a); }; }
async function openPage(header) {
  if (header.kind !== 'model') return board.start(header);
  try {
    modelView ||= new ModelView($('#model3d'));
    $('#model3d').hidden = false; boardIsModel = true;
    await modelView.load(header.figure, header.title);
  } catch (e) { console.warn('3D model unavailable', e); board.start({ ...header, kind: 'flow' }); }
}
const finishBoard = () => (boardIsModel ? modelView.done() : board.finish());
async function showFinishedPage(page) {
  if (page.header.kind !== 'model') return board.load(page.header, page.steps.map((s) => s.fields).filter(Boolean));
  await openPage(page.header);
  for (const s of page.steps) if (s.fields) await modelView.focus(s.fields[0], s.fields[1], { instant: true });
  modelView.done();
}
// Only an explicit request for a drawing starts a (slower) whiteboard lesson; everything else is answered at once.
const WANTS_BOARD = /\b(draw\w*|diagram|sketch|whiteboard|blackboard|on the board|explain with a drawing|flow ?chart|algorithm|mind ?map|table|tabulate|graph|compare|difference between|differences between|differentiate|versus|vs\.?|classif\w*)\b|चित्र|फ्लो ?चार्ट|माइंड ?मैप|टेबल|तुलना|अंतर|वर्गीकरण/i;
let lastLesson = null;
function showBoard(on) { if (on) { $('#starters').hidden = true; $('#modes').hidden = true; $('#subjects').hidden = true; $('#app').classList.remove('open'); $$('#rail [data-nav]').forEach((b) => b.classList.toggle('on', b.dataset.nav === 'learn')); } else { $('#modes').hidden = false; $('#subjects').hidden = false; } $('#stage').classList.toggle('board', on); $('#board-wrap').hidden = !on; avatar.setTeaching(on); }
function boardImage() {
  if (boardIsModel) return modelView.snapshot();
  const src = $('#board'), c = document.createElement('canvas');
  c.width = src.width; c.height = src.height;
  const x = c.getContext('2d'); x.fillStyle = '#fff'; x.fillRect(0, 0, c.width, c.height); x.drawImage(src, 0, 0);
  return c.toDataURL('image/png');
}
// Plays steps from a queue that may still be filling. Each step: draw + speak together, then move on.
async function runLesson(my, feed) {
  for (;;) {
    while (!feed.queue.length && !feed.ended) await new Promise((r) => { feed.wake = r; });
    while (speaker.busy) await wait(80);            // let the spoken lead-in finish
    if (my !== turn) return false;
    const step = feed.queue.shift();
    if (!step) return true;
    if (step.page) {                                 // next page of the lesson: keep a picture of this one, then turn over
      await wait(900);
      if (my !== turn) return false;
      feed.onPage?.(step.page);
      await openPage(step.page);
      continue;
    }
    if (phase !== 'speaking') setPhase('speaking');
    const words = plain(step.say);
    $('#said').textContent = words;
    const dur = Math.max(1300, Math.min(4200, words.length * 36));
    const drawn = step.fields ? (boardIsModel ? modelView.focus(step.fields[0], step.fields[1]) : board.add(step.fields, dur)) : Promise.resolve();
    const gaze = boardIsModel && setInterval(() => { const r = $('#model3d').getBoundingClientRect(); avatar.lookAt(r.left + r.width * 0.4, r.top + r.height * 0.45); }, 250);      // the doctor looks at the model while explaining it
    drawn.finally?.(() => clearInterval(gaze));
    const buf = step.audio ? await step.audio : null;
    if (my !== turn) return false;
    const spoke = buf && $('#voice').checked ? speaker.play(buf) : wait(Math.min(6500, 700 + words.length * 55));
    await Promise.all([drawn, spoke]);
    if (my !== turn) return false;
    await wait(220);
  }
}
const voiced = (say) => ($('#voice').checked && actx ? fetchSpeech(plain(say)).catch(() => null) : null);

async function teach(message, opt = {}) {
  interrupt(); stopRecorder(); hideOverlays();
  const my = turn;
  $('#heard').textContent = opt.show || message; $('#said').textContent = ''; $('#cites').innerHTML = '';
  setPhase('thinking');
  speaker.streaming = true;                       // keeps the phase from dropping to idle between steps
  abortCtl = new AbortController();
  addMsg('user', esc(opt.show || message));
  const solving = opt.endpoint === '/api/solve';
  speaker.hold = true;                            // the opening line is spoken while the neurons are still working
  if (!solving) stage('Planning the whiteboard lesson');
  if (solving) speaker.say(lang() === 'hi' ? 'चलिए इस क्वेश्चन को बोर्ड पर सॉल्व करते हैं।' : 'Let us solve this one on the board.');
  else speaker.say(lang() === 'hi' ? ['ज़रूर। मैं इसे बोर्ड पर बनाकर समझाता हूँ।', 'अच्छा सवाल है। बोर्ड पर देखिए।'][Math.floor(Math.random() * 2)] : ['Sure. Let me draw that for you.', 'Good question. Let me put it on the board.', 'Okay, watch the board.'][Math.floor(Math.random() * 3)]);
  const record = { pages: [], images: [], takeaway: '' };
  let shown = 0;
  const feed = { queue: [], ended: false, wake: null, onPage: () => { record.images.push(boardImage()); shown++; renderPages(record.pages, shown); } };
  const push = (step) => { step.audio = voiced(step.say); feed.queue.push(step); feed.wake?.(); };
  let mems = [], done = null, runner = null;
  try {
    const r = await api(opt.endpoint || '/api/lesson', { json: { message, session, lang: lang(), source: pinned(), ...(opt.body || {}) }, signal: abortCtl.signal });
    const reader = r.body.getReader(), dec = new TextDecoder();
    let buf = '';
    for (;;) {
      const { value, done: end } = await reader.read();
      if (end || my !== turn) break;
      buf += dec.decode(value, { stream: true });
      let i;
      while ((i = buf.indexOf('\n')) >= 0) {
        const line = buf.slice(0, i); buf = buf.slice(i + 1);
        if (!line.trim()) continue;
        const ev = JSON.parse(line);
        if (ev.type === 'memories') mems = ev.items;
        else if (ev.type === 'header') {
          record.pages.push({ header: ev, steps: [] });
          if (!runner) { showBoard(true); renderPages(record.pages, 0); runner = openPage(ev).then(() => runLesson(my, feed)); }
          else { feed.queue.push({ page: ev }); feed.wake?.(); }
        }
        else if (ev.type === 'step') { record.pages[record.pages.length - 1]?.steps.push({ fields: ev.fields, say: ev.say }); push({ fields: ev.fields, say: ev.say }); }
        else if (ev.type === 'done') { done = ev; record.takeaway = ev.takeaway; if (ev.takeaway) push({ say: ev.takeaway }); }
        else if (ev.type === 'error') throw new Error(ev.text);
      }
    }
    if (my !== turn) return;
    if (!done || !runner) throw new Error('The lesson was cut off.');
    feed.ended = true; feed.wake?.();
    if (!(await runner)) return;
    finishBoard();
    lastLesson = record;
    if (done.answer) {
      const verdict = opt.picked ? (opt.picked === done.answer ? ' You chose ' + opt.picked + ': correct.' : ' You chose ' + opt.picked + '.') : '';
      $('#said').textContent = `Answer: ${done.answer}.${verdict}`;
    }
    const used = mems.filter((m) => done.cited.includes(m.id));
    $('#cites').innerHTML = basisChip(done) + used.map((m) => `<button class="chip" data-mem="${m.id}" style="--c:${regionColor(m.region)}">${esc((m.gist || m.content).slice(0, 60))}</button>`).join('');
    await wait(1000);                                // let the last strokes land before the snapshot
    record.images.push(boardImage());
    renderPages(record.pages, record.pages.length - 1);
    const allSteps = record.pages.flatMap((p) => p.steps);
    addMsg('brain', record.images.map((src) => `<img class="drawn" src="${src}" alt="Whiteboard">`).join('') + `<div class="answer"><p><strong>${esc(record.pages.map((p) => p.header.title).join(' · '))}</strong></p><ol>${allSteps.map((s) => `<li>${md(s.say).replace(/^<p>|<\/p>$/g, '')}</li>`).join('')}</ol>${done.takeaway ? `<p><strong>Take-home:</strong> ${esc(plain(done.takeaway))}</p>` : ''}</div>`);
  } catch (e) {
    if (my !== turn || e.name === 'AbortError') return;
    feed.ended = true; feed.queue.length = 0; feed.wake?.();
    $('#said').textContent = 'Something went wrong: ' + e.message;
    addMsg('brain', `<span class="pill bad">error</span> ${esc(e.message)}`);
  } finally {
    if (my === turn) { speaker.streaming = false; setPhase('idle'); refreshState(); }
  }
}

$('#board-close').addEventListener('click', () => { hideOverlays(); showBoard(false); });
document.addEventListener('click', (e) => { if (!e.target.closest('[data-ivback]')) return; const to = boardFrom; boardFrom = ''; interrupt(); speaker.stop(); hideOverlays(); showBoard(false); if (to) navTo(to); else goHome(); });
$('#board-save').addEventListener('click', () => { const a = document.createElement('a'); a.href = boardImage(); a.download = ((lastLesson && pagesOf(lastLesson)[0].header.title) || 'whiteboard').replace(/[^\w]+/g, '-') + '.png'; a.click(); });
// A lesson is one or more pages; older single-board lessons are treated as one page.
const pagesOf = (L) => L.pages || [{ header: L.header, steps: L.steps }];
function renderPages(pages, current) {
  const el = $('#pages');
  $('#board-wrap').classList.toggle('paged', pages.length > 1);
  el.innerHTML = pages.length > 1 ? pages.map((p, i) => `<button data-page="${i}" class="${i === current ? 'on' : ''}" title="${esc(p.header.title)}">${i + 1}. ${esc(p.header.title)}</button>`).join('') : '';
}
$('#pages').addEventListener('click', (e) => {
  const b = e.target.closest('[data-page]');
  if (!b || !lastLesson || phase === 'speaking' || phase === 'thinking') return;
  const pages = pagesOf(lastLesson), i = +b.dataset.page;
  showFinishedPage(pages[i]);
  renderPages(pages, i);
});
$('#board-replay').addEventListener('click', async () => {
  if (!lastLesson) return;
  if (!awake) await wake(false);
  interrupt(); stopRecorder(); hideOverlays();
  const my = turn, L = lastLesson, pages = pagesOf(L);
  speaker.streaming = true;
  await openPage(pages[0].header);
  let shown = 0;
  renderPages(pages, 0);
  const feed = { queue: [], ended: true, wake: null, onPage: () => { shown++; renderPages(pages, shown); } };
  pages.forEach((p, i) => {
    if (i) feed.queue.push({ page: p.header });
    for (const s of p.steps) feed.queue.push({ ...s, audio: voiced(s.say) });
  });
  if (L.takeaway) feed.queue.push({ say: L.takeaway, audio: voiced(L.takeaway) });
  const ok = await runLesson(my, feed);
  if (ok) finishBoard();
  if (my === turn) { speaker.streaming = false; setPhase('idle'); }
});

// ---- voice in: hands-free listening with end-of-speech detection
let micStream = null, micAn = null, rec = null, recChunks = [], recSend = false, segStart = 0, speechStart = 0, lastLoud = 0, heardSpeech = false, loud = 0, floor = 0.01;
const micBuf = new Uint8Array(512);
async function ensureMic() {
  if (micStream) return;
  micStream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
  micAn = actx.createAnalyser(); micAn.fftSize = 512;
  actx.createMediaStreamSource(micStream).connect(micAn);
  avatar.setMicAnalyser(micAn);
}
function micLevel() {
  micAn.getByteTimeDomainData(micBuf);
  let s = 0;
  for (let i = 0; i < micBuf.length; i++) { const v = (micBuf[i] - 128) / 128; s += v * v; }
  return Math.sqrt(s / micBuf.length);
}
function beginListening() {
  if (!micStream || rec) return;
  recChunks = []; recSend = false; heardSpeech = false; loud = 0; segStart = performance.now();
  rec = new MediaRecorder(micStream);
  const mine = rec;
  rec.ondataavailable = (e) => recChunks.push(e.data);
  rec.onstop = async () => {
    const type = mine.mimeType || 'audio/webm', chunks = recChunks, send = recSend;
    if (rec === mine) rec = null;
    if (!send) { if ((phase === 'listening' || phase === 'idle') && handsFree) beginListening(); return; }
    setPhase('hearing');
    const fd = new FormData();
    fd.append('file', new Blob(chunks, { type }), type.includes('mp4') ? 'speech.mp4' : 'speech.webm');
    fd.append('lang', lang());
    try {
      const heard = await getJSON('/api/hear', { method: 'POST', body: fd });
      const said = (heard.text || '').trim();
      if (said.length > 1 && !/^(you|thank you\.?|thanks for watching[.!]?|\.+)$/i.test(said)) ask(said);
      else setPhase('idle');
    } catch (e) { toast(e.message, true); setPhase('idle'); }
  };
  rec.start();
  setPhase('listening');
}
function stopRecorder(send = false) { if (rec && rec.state !== 'inactive') { recSend = send; rec.stop(); } }
setInterval(() => {
  if (phase !== 'listening' || !rec || !micAn) return;
  const now = performance.now(), level = micLevel();
  const thr = Math.max(0.018, floor * 3);
  if (level > thr) {
    if (++loud >= 3) { if (!heardSpeech) { heardSpeech = true; speechStart = now; } lastLoud = now; }
  } else { loud = 0; if (!heardSpeech) floor = floor * 0.95 + level * 0.05; }
  if (heardSpeech && now - lastLoud > 1100) {
    if (lastLoud - speechStart > 200) stopRecorder(true); else heardSpeech = false;
  } else if (heardSpeech && now - speechStart > 45000) stopRecorder(true);
  else if (!heardSpeech && now - segStart > 15000) stopRecorder(false);     // nothing said: start a fresh clip
}, 50);

async function setHandsFree(on) {
  if (on) {
    audio();
    try { await ensureMic(); } catch { toast('I could not use the microphone. Allow it in the browser, or just type to me.', true); on = false; }
  }
  handsFree = on;
  $('#mic').classList.toggle('live', on);
  $('#mic').setAttribute('aria-pressed', on);
  if (on && phase === 'idle') beginListening();
  if (!on) { stopRecorder(false); if (phase === 'listening') setPhase('idle'); else setPhase(phase); }
}
$('#mic').addEventListener('click', async () => { if (!awake) { await wake(true); return; } setHandsFree(!handsFree); });

async function wake(greet = true) {
  if (awake) return;
  awake = true;
  audio();
  $('#wake')?.remove();
  avatar.cheer();
  setPhase('idle');
  if (!greet) return;
  setHandsFree(true);                       // asks for the microphone; typing still works if refused
  try {
    const g = await getJSON('/api/greet?lang=' + lang());
    if (phase === 'idle' || phase === 'listening') { setPhase('speaking'); stopRecorder(false); $('#said').textContent = ''; speaker.say(g.text); }
  } catch {}
}
$('#wake').addEventListener('click', () => wake(true));
$('#avatar-wrap').addEventListener('click', (e) => {      // delegated: the canvas is replaced if 3D falls back to 2D
  if (!e.target.closest('#avatar')) return;
  if (!awake) return wake(true);
  if (phase === 'speaking' || phase === 'thinking') { interrupt(); setPhase('idle'); }
});
document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && (phase === 'speaking' || phase === 'thinking')) { stopped = true; interrupt(); setPhase('idle'); } });

const input = $('#ask-input');
$('#starters').addEventListener('click', (e) => { const q = e.target.dataset.ask; if (q) ask(q); });
input.addEventListener('input', () => avatar.attend(4000));      // the doctor looks up while you type
$('#ask').addEventListener('submit', (e) => { e.preventDefault(); const v = input.value; if (!v.trim()) return; input.value = ''; ask(v).catch((err) => { console.error(err); }); });
$('#new-chat').addEventListener('click', async () => {
  await api('/api/session/reset?session=' + session, { method: 'POST' });
  interrupt(); if (phase !== 'asleep') setPhase('idle'); dockAW(), chat.innerHTML = '';
  addMsg('note', 'New conversation. Long-term memory is kept; only the short-term thread was cleared.');
});

// The avatar speaks up by itself when it notices a contradiction while integrating memories.
let lastNotice = 0;
function noticed(ev) {
  if (ev.type !== 'conflict' || !awake || (phase !== 'idle' && phase !== 'listening') || Date.now() - lastNotice < 90000) return;
  lastNotice = Date.now();
  setPhase('speaking');
  stopRecorder(false);
  $('#heard').textContent = ''; $('#said').textContent = ''; $('#cites').innerHTML = '';
  speaker.say('I just noticed something that does not add up. ' + ev.detail);
}

// ---- exam practice: MCQ solving, essays, image explanations
const LOOKS_MCQ = /(?:^|\s)\(?[Aa][\).:]\s+\S[\s\S]*?\s\(?[Bb][\).:]\s+\S[\s\S]*?\s\(?[Cc][\).:]\s+\S/;
const WANTS_ESSAY = /^\s*essay\s*[:\-]\s*|\b(write (an |a )?(essay|model answer|long answer|short note)|model answer (for|to|on)|short note on)\b/i;
const quiz = $('#quiz'), paper = $('#paper');
let fullSaved = null;
function fullPage(on) {                         // the board uses the whole page, as a teacher uses the whole board; the menu and chat come back afterwards
  const app = $('#app');
  if (on) { if (!fullSaved) fullSaved = { rail: app.classList.contains('rail-off'), chat: app.classList.contains('chat-off') }; app.classList.add('rail-off', 'chat-off', 'full'); }
  else if (fullSaved) { app.classList.toggle('rail-off', fullSaved.rail); app.classList.toggle('chat-off', fullSaved.chat); app.classList.remove('full'); fullSaved = null; }
  $('#rail-toggle')?.setAttribute('aria-pressed', String(!app.classList.contains('rail-off'))); $('#chat-toggle')?.setAttribute('aria-pressed', String(!app.classList.contains('chat-off')));
}
function hideOverlays() { fullPage(false); quiz.hidden = true; paper.hidden = true; $('#img-caption').hidden = true; $('#img-view').hidden = true; $('#topic-view').hidden = true; $('#stage').classList.remove('reading'); gallery = []; }

// ---- a pasted MCQ: the question stays in the chat, the student picks, and only then is it explained
function parseMcq(text) {
  const t = String(text).replace(/\r/g, '');
  const re = /(?:^|\s)\(?([A-Ea-e])[).:]\s+/g, marks = [];
  let m;
  while ((m = re.exec(t))) marks.push({ letter: m[1].toUpperCase(), start: m.index, at: m.index + m[0].length });
  const seq = [];
  let want = 'A';
  for (const x of marks) if (x.letter === want) { seq.push(x); want = String.fromCharCode(want.charCodeAt(0) + 1); }
  if (seq.length < 3 || seq[0].letter !== 'A') return null;
  const stem = t.slice(0, seq[0].start).trim();
  if (stem.length < 15) return null;
  return { stem, opts: seq.map((x, i) => [x.letter, t.slice(x.at, i + 1 < seq.length ? seq[i + 1].start : t.length).trim()]) };
}
let mcqState = null;
function askMcq(mq) {
  mcqState = { ...mq, pick: '', key: 'mcq' + Date.now().toString(36) + Math.random().toString(36).slice(2, 8), busy: false };
  const st = mcqState;
  addMsg('brain', `<div class="answer mcq-card" data-mcq="${st.key}">
    <p class="mcq-stem">${esc(st.stem)}</p>
    <div class="mcq-opts">${st.opts.map(([l, t]) => `<button class="mcq-opt" data-mcq-pick="${esc(l)}"><b>${esc(l)}</b> ${esc(t)}</button>`).join('')}</div>
    <div class="mcq-act"><button class="primary small" data-mcq-check disabled>Check my answer</button>
      <button class="small" data-mcq-board>Explain on the board instead</button></div>
    <div class="mcq-out"></div></div>`);
}
document.addEventListener('click', async (ev) => {
  const st = mcqState; if (!st) return;
  const card = ev.target.closest(`[data-mcq="${st.key}"]`); if (!card) return;
  const pick = ev.target.closest('[data-mcq-pick]');
  if (pick && !st.busy) {
    st.pick = pick.dataset.mcqPick;
    card.querySelectorAll('[data-mcq-pick]').forEach((b) => b.classList.toggle('on', b === pick));
    card.querySelector('[data-mcq-check]').disabled = false;
    return;
  }
  if (ev.target.closest('[data-mcq-board]')) return startMcqBoard({ text: `${st.stem}\n${st.opts.map(([l, t]) => `${l}. ${t}`).join('\n')}`, stem: st.stem });
  if (!ev.target.closest('[data-mcq-check]') || st.busy || !st.pick) return;
  st.busy = true;
  const out = card.querySelector('.mcq-out'), btn = card.querySelector('[data-mcq-check]');
  btn.disabled = true;
  out.innerHTML = '<p class="muted small">Working it out. The calculation shows first; reasoning from your books follows.</p>';
  const text = `${st.stem}\n${st.opts.map(([l, t]) => `${l}. ${t}`).join('\n')}`;
  try {
    const w = await (await api('/api/mcq/worked', { json: { text } })).json().catch(() => null);
    if (w && w.worked && w.worked.steps?.length) out.innerHTML = `<div class="mcq-calc tu-text">${esc(w.worked.text.split('\n').slice(0, 14).join('\n'))}</div><p class="muted small">Reasoning from your books…</p>`;
    const r = await (await api('/api/teach/help', { json: { owner: sid, key: st.key, request: 'direct', text, subject: '' } })).json();
    const rs = r.reasoned || {};
    const right = rs.decided ? rs.answer : (w && w.worked && w.worked.answer) || '';
    const verdict = !right ? `<p class="mcq-verdict warn">No single answer could be given from your books, so there is nothing to mark your pick against.</p>`
      : st.pick === right ? `<p class="mcq-verdict ok">Right: ${esc(right)}.</p>`
      : `<p class="mcq-verdict no">Not right. You chose ${esc(st.pick)}; the answer is ${esc(right)}.</p>`;
    out.innerHTML = verdict + `<div class="tu-text">${esc(r.text || '')}</div>` + (r.note ? `<p class="muted small">${esc(r.note)}</p>` : '');
    if (r.cites?.length) out.innerHTML += `<p class="muted small">${r.cites.map((c) => `${esc(c.doc.replace(/_/g, ' ').slice(0, 50))}, ${esc(c.loc)}`).join(' · ')}</p>`;
  } catch (e) {
    out.innerHTML = `<p class="warnc small">${esc(e.message)}</p>`;
    btn.disabled = false;
  }
  st.busy = false;
});

// A bank question is shown first so the student can commit to an answer, then solved on the board.
function openQuiz(q) {
  if (q.kind === 'essay') return startEssayBoard(q.stem);
  if (q.kind === 'mcq') return startMcqBoard({ id: q.id, stem: q.stem });
  interrupt(); stopRecorder(); hideOverlays();
  showBoard(true);
  board.start({ kind: 'mcq', title: [q.exam, q.subject, q.year].filter(Boolean).join(' · ') || 'MCQ', question: q.stem, options: q.options });
  renderPages([], 0);
  $('#heard').textContent = ''; $('#cites').innerHTML = '';
  $('#said').textContent = lang() === 'hi' ? 'अपना जवाब चुनिए, फिर मैं इसे बोर्ड पर सॉल्व करूँगा।' : 'Pick your answer, then I will solve it on the board.';
  let picked = '';
  quiz.innerHTML = `<span class="muted small">Your answer:</span>` + q.options.map((o) => `<button class="pick" data-pick="${esc(o[0])}">${esc(o[0])}</button>`).join('') + `<button class="primary" id="quiz-solve">Solve on board</button>`;
  quiz.hidden = false;
  quiz.onclick = (e) => {
    if (e.target.dataset.pick) { picked = e.target.dataset.pick; $$('.pick', quiz).forEach((b) => b.classList.toggle('on', b === e.target)); }
    if (e.target.id === 'quiz-solve') { quiz.hidden = true; teach(q.stem, { endpoint: '/api/solve', body: { question_id: q.id }, picked }); }
  };
  if (window.innerWidth < 920) $('#app').classList.remove('open');
}

async function writeEssay(question) {
  question = question.replace(/^\s*essay\s*[:\-]\s*/i, '').trim();
  if (!awake) await wake(false);
  interrupt(); stopRecorder(); hideOverlays();
  const my = turn;
  showBoard(true);
  paper.hidden = false;
  $('#paper-q').textContent = question; $('#paper-body').innerHTML = ''; $('#paper-explain').disabled = true;
  $('#heard').textContent = question; $('#cites').innerHTML = ''; $('#said').textContent = '';
  setPhase('thinking');
  speaker.streaming = true;
  speaker.say(lang() === 'hi' ? 'मैं इसका मॉडल आंसर लिख रहा हूँ।' : 'Let me write a model answer for this.');
  abortCtl = new AbortController();
  addMsg('user', esc('Essay: ' + question));
  let text = '';
  try {
    const r = await api('/api/essay', { json: { question }, signal: abortCtl.signal });
    const reader = r.body.getReader(), dec = new TextDecoder();
    let buf = '';
    for (;;) {
      const { value, done: end } = await reader.read();
      if (end || my !== turn) break;
      buf += dec.decode(value, { stream: true });
      let i;
      while ((i = buf.indexOf('\n')) >= 0) {
        const line = buf.slice(0, i); buf = buf.slice(i + 1);
        if (!line.trim()) continue;
        const ev = JSON.parse(line);
        if (ev.type === 'token') { text += ev.text; const b = $('#paper-body'); b.innerHTML = md(text); b.scrollTop = b.scrollHeight; }
        else if (ev.type === 'error') throw new Error(ev.text);
      }
    }
    if (my !== turn) return;
    $('#paper-explain').disabled = false;
    $('#paper-explain').onclick = () => { paper.hidden = true; teach('Explain this answer: ' + question, { body: { context: text }, show: question }); };
    addMsg('brain', `<div class="answer"><p><strong>Model answer</strong></p>${md(text)}</div>`);
    speaker.say(lang() === 'hi' ? 'आंसर तैयार है। एक्सप्लेन बटन दबाइए, मैं इसे बोर्ड पर समझा दूँगा।' : 'The answer is ready. Press explain, and I will teach it on the board.');
  } catch (e) {
    if (my !== turn || e.name === 'AbortError') return;
    $('#said').textContent = 'Something went wrong: ' + e.message;
  } finally {
    if (my === turn) { speaker.streaming = false; if (!speaker.busy) speaker.finish(); }
  }
}
$('#paper-close').addEventListener('click', () => { paper.hidden = true; });

// Sight: the image goes on the board and the findings are pointed out one by one.
async function showImage(blob, name, note) {
  if (!awake) await wake(false);
  interrupt(); stopRecorder(); hideOverlays();
  const my = turn, url = URL.createObjectURL(blob);
  $('#heard').textContent = note || 'Explain this image.'; $('#said').textContent = ''; $('#cites').innerHTML = '';
  setPhase('thinking');
  speaker.streaming = true;
  speaker.say(lang() === 'hi' ? 'मैं इस इमेज को देख रहा हूँ।' : 'Let me take a look at this.');
  addMsg('user', `<img class="seen" src="${url}" alt="">${esc(note || 'Explain this image.')}`);
  const fd = new FormData();
  fd.append('file', blob, name); fd.append('question', note || ''); fd.append('lang', lang());
  try {
    const r = await getJSON('/api/explain-image', { method: 'POST', body: fd });
    if (my !== turn) return;
    if (r.is_exam_question && LOOKS_MCQ.test(r.question_text || '')) {       // a photographed question: solve it
      speaker.streaming = false;
      return teach(r.question_text, { endpoint: '/api/solve', body: { text: r.question_text } });
    }
    const img = new Image();
    await new Promise((res) => { img.onload = res; img.onerror = res; img.src = url; });
    showBoard(true);
    board.start({ kind: 'image', title: r.title || 'Image', image: img });
    const steps = r.findings.map((f) => ({ fields: [f.label, f.region], say: f.say }));
    const take = r.takeaway_say || r.takeaway;
    lastLesson = { header: { kind: 'image', title: r.title || 'Image', image: img }, steps, takeaway: take }; renderPages([], 0);
    const feed = { queue: steps.map((s) => ({ ...s, audio: voiced(s.say) })), ended: true, wake: null };
    if (take) feed.queue.push({ say: take, audio: voiced(take) });
    if (!(await runLesson(my, feed))) return;
    board.finish();
    if (r.memory) $('#cites').innerHTML = `<button class="chip" data-mem="${r.memory}" style="--c:${regionColor('visual')}">saved to memory</button>`;
    await wait(900);
    addMsg('brain', `<img class="drawn" src="${boardImage()}" alt=""><div class="answer"><p><strong>${esc(r.title || '')}</strong> <span class="muted small">(${esc(r.image_type || 'image')})</span></p><ol>${r.findings.map((f) => `<li><strong>${esc(f.label)}:</strong> ${esc(f.say)}</li>`).join('')}</ol><p>${esc(take || '')}</p></div>`);
  } catch (e) {
    if (my === turn) $('#said').textContent = 'I could not explain that image: ' + e.message;
  } finally {
    if (my === turn) { speaker.streaming = false; setPhase('idle'); }
  }
}

// ---- the Exam tab
let examMeta = null;
async function loadExam() {
  try {
    if (!examMeta) {
      examMeta = await getJSON('/api/exam/meta');
      $('#ex-exam').innerHTML = examMeta.exams.map((e) => `<option>${esc(e)}</option>`).join('');
      $('#ex-subject').innerHTML = '<option value="">All subjects</option>' + examMeta.subjects.map((s) => `<option>${esc(s)}</option>`).join('');
    }
    const ex = $('#ex-exam').value, kind = $('#ex-kind').value;
    const rows = await getJSON(`/api/questions?exam_name=${encodeURIComponent(ex === 'MBBS' || kind === 'essay' ? ex : '')}&subject=${encodeURIComponent($('#ex-subject').value)}&kind=${kind}&q=${encodeURIComponent($('#ex-topic').value)}`);
    const B = examMeta.bank || {};
    $('#bank-count').textContent = B.total ? `${B.total.toLocaleString()} questions · ${B.exam.toLocaleString()} from NEET PG papers · ${B.explained.toLocaleString()} explained` : 'the bank is empty until you import questions.';
    $('#ex-list').innerHTML = rows.length ? rows.map((q) => `<div class="qrow"><button class="mem" data-q="${q.id}" style="--c:${q.kind === 'essay' ? '#7c3aed' : '#0d9488'}">
        <span class="top"><span>${q.subject ? `<span class="tag">${esc(q.subject)}</span>` : ''}${q.year ? `<span class="tag">${esc(q.year)}</span>` : ''}${/^NEET PG exam/.test(q.source) ? '<span class="tag exam">NEET PG exam</span>' : /test series/.test(q.source) ? '<span class="tag">test series</span>' : q.source === 'generated' ? '<span class="tag gen">generated</span>' : '<span class="tag exam">your import</span>'}${q.topic ? `<span class="tag">${esc(q.topic)}</span>` : ''}${q.answer ? '<span class="tag">has key</span>' : ''}</span><span>${q.kind === 'essay' ? 'essay' : q.options.length + ' options'}</span></span>
        <span class="txt">${esc(q.stem)}</span></button>${/MedMCQA/.test(q.source) ? '' : `<button class="ghost small danger" data-qdel="${q.id}" title="Remove my imported question">✕</button>`}</div>`).join('')
      : `<div class="muted">No ${kind === 'essay' ? 'essay questions' : 'MCQs'} here yet for ${esc(ex)}. Import your papers below, or ask for a practice question.</div>`;
    $('#ex-list')._rows = rows;
  } catch (e) { toast(e.message, true); }
}
// Each subject can have its own tutor (set under "tutors" in brain.config.json): choosing the subject brings that tutor in.
function useTutor(subject) {
  const t = examMeta?.tutors?.[subject];
  if (!t) return;
  if (t.gender && $('#gender').value !== t.gender) { $('#gender').value = t.gender; $('#gender').dispatchEvent(new Event('change')); }
  $('#status').textContent = (t.name ? t.name + ' · ' : '') + subject;
}
for (const id of ['#ex-exam', '#ex-subject', '#ex-kind']) $(id).addEventListener('change', () => { if (id === '#ex-subject') useTutor($('#ex-subject').value); if (id === '#ex-exam' && $('#ex-exam').value === 'MBBS') $('#ex-kind').value = 'essay'; loadExam(); });
$('#ex-list').addEventListener('click', async (e) => {
  const del = e.target.closest('[data-qdel]'), open = e.target.closest('[data-q]');
  if (del) { await api('/api/questions/' + del.dataset.qdel, { method: 'DELETE' }); return loadExam(); }
  if (open) { const q = $('#ex-list')._rows.find((r) => r.id === +open.dataset.q); if (!awake) await wake(false); openQuiz(q); }
});
let exTimer = null;
$('#ex-topic').addEventListener('input', () => { clearTimeout(exTimer); exTimer = setTimeout(loadExam, 350); });
$('#ex-generate').addEventListener('click', (e) => busy(e.target, 'Writing…', async () => {
  const q = await getJSON('/api/questions/generate', { json: { exam: $('#ex-exam').value, subject: $('#ex-subject').value || 'Medicine', topic: $('#ex-topic').value, kind: $('#ex-kind').value } });
  await loadExam();
  if (!awake) await wake(false);
  openQuiz(q);
}));
$('#ex-import').addEventListener('click', (e) => busy(e.target, 'Importing…', async () => {
  const meta = { exam: $('#ex-exam').value, subject: $('#ex-subject').value, year: $('#ex-year').value, kind: $('#ex-kind').value };
  const f = $('#ex-file').files[0];
  let r;
  if (f) {
    const fd = new FormData();
    fd.append('file', f); fd.append('exam_name', meta.exam); fd.append('subject', meta.subject); fd.append('year', meta.year); fd.append('kind', meta.kind);
    r = await getJSON('/api/questions/import-file', { method: 'POST', body: fd });
    $('#ex-file').value = '';
  } else {
    if ($('#ex-text').value.trim().length < 15) throw new Error('Paste questions or choose a file first.');
    r = await getJSON('/api/questions/import', { json: { ...meta, text: $('#ex-text').value } });
    $('#ex-text').value = '';
  }
  toast(`Imported ${r.added} question${r.added === 1 ? '' : 's'}` + (r.skipped ? `; ${r.skipped} block(s) had no recognisable options and were skipped` : ''));
  loadExam();
}));
$('#exam-btn').addEventListener('click', () => navTo('exam'));

// ---- study from a source: upload or select a document; it is read, evaluated, then explained
const sourceSel = $('#source');
const pinned = () => sourceSel.value;
async function loadSourceOptions(select) {
  try {
    const rows = (await getJSON('/api/sources')).filter((s) => ['document', 'audio'].includes(s.modality));
    const keep = select ?? sourceSel.value;
    sourceSel.innerHTML = '<option value="">Everything I know</option>' + rows.map((s) => `<option value="${esc(s.source)}">${esc(s.source)} (${s.n})</option>`).join('');
    sourceSel.value = rows.some((s) => s.source === keep) ? keep : '';
    $('#source-study').disabled = !sourceSel.value;
  } catch {}
}
sourceSel.addEventListener('change', () => {
  $('#source-study').disabled = !sourceSel.value;
  $('#said').textContent = sourceSel.value
    ? `I will answer and teach only from "${sourceSel.value}". Ask me anything in it, or press "Explain this document".`
    : 'I will use everything I know again.';
});
$('#source-study').addEventListener('click', () => { if (pinned()) studySource(pinned()); });

async function studySource(source) {
  if (!awake) await wake(false);
  interrupt(); stopRecorder(); hideOverlays();
  const my = turn;
  $('#heard').textContent = source; $('#said').textContent = ''; $('#cites').innerHTML = '';
  setPhase('thinking');
  speaker.streaming = true;
  speaker.say(lang() === 'hi' ? 'मैं यह डॉक्यूमेंट पढ़कर इवैल्यूएट कर रहा हूँ। एक मिनट दीजिए।' : 'I am reading this document and evaluating it. Give me a moment.');
  addMsg('user', esc('Explain this document: ' + source));
  try {
    const r = await getJSON('/api/source/study', { json: { source, lang: lang() } });
    if (my !== turn) return;
    showBoard(true);
    const header = { kind: 'tree', title: r.title, count: r.topics.length };
    board.start(header);
    const steps = r.topics.map((t) => ({ fields: [t.name, t.points.join('; ')], say: t.say }));
    lastLesson = { header, steps, takeaway: r.evaluation_say }; renderPages([], 0);
    const feed = { queue: steps.map((s) => ({ ...s, audio: voiced(s.say) })), ended: true, wake: null };
    feed.queue.push({ say: r.evaluation_say, audio: voiced(r.evaluation_say) });
    if (!(await runLesson(my, feed))) return;
    board.finish();
    // Each topic becomes a button: a full lesson on it, taught from this document only.
    $('#cites').innerHTML = r.topics.map((t) => `<button class="chip" data-topic="${esc(t.name)}" data-source="${esc(source)}" title="Teach this topic from the document">Explain: ${esc(t.name)}</button>`).join('');
    await wait(900);
    addMsg('brain', `<img class="drawn" src="${boardImage()}" alt=""><div class="answer eval">
      <p><strong>${esc(r.title)}</strong> <span class="muted small">${r.passages} passages${r.sampled ? ', sampled across the document' : ''} · ${esc(r.level)}</span></p>
      <p>${esc(r.summary)}</p>
      <h4>Evaluation</h4><p>${esc(r.verdict)}</p>
      ${r.doubtful.length ? `<h4>Double-check against a textbook (I may be wrong about these)</h4><ul>${r.doubtful.map((d) => `<li><strong>${esc(d.statement)}</strong> — ${esc(d.why)}</li>`).join('')}</ul>` : ''}
      ${r.missing.length ? `<h4>Not covered</h4><ul>${r.missing.map((m) => `<li>${esc(m)}</li>`).join('')}</ul>` : ''}</div>`);
  } catch (e) {
    if (my === turn) { $('#said').textContent = 'I could not study that document: ' + e.message; speaker.stop(); }
  } finally {
    if (my === turn) { speaker.streaming = false; setPhase('idle'); }
  }
}
$('#cites').addEventListener('click', (e) => {
  const t = e.target.closest('[data-topic]');
  if (t) teach('Explain ' + t.dataset.topic, { body: { source: t.dataset.source } });
});

$('#doc-file').addEventListener('change', async (e) => {
  const f = e.target.files[0];
  e.target.value = '';
  if (!f) return;
  if (!awake) await wake(false);
  if (/^image\//.test(f.type)) return showImage(f, f.name, '');
  interrupt(); stopRecorder(); hideOverlays();
  const my = turn;
  $('#heard').textContent = f.name; $('#said').textContent = ''; $('#cites').innerHTML = '';
  setPhase('thinking');
  speaker.streaming = true;
  speaker.say(lang() === 'hi' ? 'मैं यह डॉक्यूमेंट पढ़ रहा हूँ।' : 'Let me read this document.');
  const fd = new FormData();
  fd.append('file', f);
  try {
    const r = await getJSON('/api/teach/file', { method: 'POST', body: fd });
    if (my !== turn) return;
    await loadSourceOptions(f.name);
    refreshState();
    speaker.streaming = false;
    if (!pinned()) throw new Error('nothing readable was found in it.');
    return studySource(f.name);
  } catch (err) {
    if (my === turn) { $('#said').textContent = 'I could not read that file: ' + err.message; speaker.stop(); speaker.streaming = false; setPhase('idle'); }
  }
});
loadSourceOptions();

// ---- 3D atlas browser: open any model and light up its structures by name (no AI involved)
let atlasData = null;
const pretty = (s) => s.replace(/^(right|left) /, (m) => m).replace(/\b[a-z]/, (c) => c.toUpperCase());
async function loadAtlas() {
  try {
    atlasData ||= await getJSON('/api/atlas');
    $('#atlas-list').innerHTML = Object.entries(atlasData).map(([k, m]) => `<button class="tile" data-model="${k}"><b>${esc(m.title)}</b><span>${m.parts.length} structures</span></button>`).join('');
    const n = Object.values(atlasData).reduce((a, m) => a + m.parts.length, 0);
    $('#atlas-note').textContent = `${Object.keys(atlasData).length} models, ${n} named structures. Source: BodyParts3D (CC BY 4.0). Not included in this atlas: female reproductive organs, limb nerves, ear, skin.`;
  } catch (e) { toast(e.message, true); }
}
async function openModel(key) {
  const m = atlasData[key];
  if (!awake) await wake(false);
  interrupt(); stopRecorder(); hideOverlays();
  showBoard(true); renderPages([], 0);
  await openPage({ kind: 'model', figure: key, title: m.title });
  lastLesson = null;
  $('#heard').textContent = ''; $('#said').textContent = m.title + ': tap a structure below to find it on the model. Drag to turn, scroll to zoom.';
  $('#cites').innerHTML = m.parts.map((p) => `<button class="chip part" data-part="${esc(p)}">${esc(pretty(p))}</button>`).join('');
  if (window.innerWidth < 920) $('#app').classList.remove('open');
}
$('#atlas-list').addEventListener('click', (e) => { const b = e.target.closest('[data-model]'); if (b) explore3d(b.dataset.model); });
$('#cites').addEventListener('click', (e) => {
  const b = e.target.closest('[data-part]');
  if (!b || !boardIsModel) return;
  modelView.focus(b.dataset.part, pretty(b.dataset.part));
  $$('#cites .part').forEach((x) => x.classList.toggle('on', x === b));
  $('#said').textContent = pretty(b.dataset.part);
});

// ---- image library: browse, show on the board with its source caption, review
const KIND = { diagram: 'Diagram', micro: 'Microbiology', histology: 'Histology', gross: 'Gross specimen', blood: 'Blood film', clinical: 'Clinical sign', radiology: 'Radiology' };
let libTimer = null, libRows = [];
async function loadLibrary() {
  loadBookFigs(); loadModels3d();
  try {
    const r = await getJSON(`/api/library?limit=3000&q=${encodeURIComponent($('#lib-q').value)}&kind=${$('#lib-kind').value}&status=${$('#lib-status').value}&subject=${encodeURIComponent($('#lib-subject').value)}`);
    libRows = r.images;
    const s = r.summary, by = s.by_status;
    $('#lib-summary').textContent = `${s.total.toLocaleString()} images on ${s.topics.toLocaleString()} topics${by.approved ? ` · ${by.approved} reviewed by faculty` : ''}. Open one to study it on the board.`;
    // Subject > Topic > Subtopic, each folded until opened; a search or filter opens everything that matches
    const tree = {}; for (const im of libRows) ((tree[im.subject || 'Unfiled'] ||= {})[im.section || 'General'] ||= {})[im.topic || 'General'] = ((tree[im.subject || 'Unfiled'][im.section || 'General'] || {})[im.topic || 'General'] || []).concat(im);
    const filtered = $('#lib-q').value.trim() || $('#lib-kind').value || $('#lib-status').value || $('#lib-subject').value;
    const fig = (im) => `<figure class="imcard ${im.status}" data-img="${im.id}"><img loading="lazy" src="/library/${esc(im.file)}" alt="${esc(im.topic)}"><figcaption><b>${esc(im.title || im.topic)}</b><span class="muted small">${KIND[im.kind] || im.kind}</span></figcaption>${im.status === 'approved' ? '<span class="imok" title="Reviewed by faculty">✓</span>' : ''}</figure>`;
    $('#lib-grid').innerHTML = libRows.length ? Object.entries(tree).sort((x, y) => (x[0] === 'Unfiled') - (y[0] === 'Unfiled') || x[0].localeCompare(y[0])).map(([sub, tops]) => { const n = Object.values(tops).reduce((a, t) => a + Object.values(t).reduce((b, l) => b + l.length, 0), 0);
      return `<details class="lt-sub" ${filtered ? 'open' : ''}><summary><b>${esc(sub)}</b><small>${Object.keys(tops).length} topic${Object.keys(tops).length === 1 ? '' : 's'} · ${n} image${n === 1 ? '' : 's'}</small></summary>${Object.entries(tops).map(([top, sts]) => `<details class="lt-top" ${filtered ? 'open' : ''}><summary>${esc(top)}<small>${Object.keys(sts).length}</small></summary>${Object.entries(sts).map(([st, ims]) => `<div class="lt-st"><h5>${esc(st)}</h5><div class="lt-row">${ims.map(fig).join('')}</div></div>`).join('')}</details>`).join('')}</details>`; }).join('')
      : '<div class="muted">No images match. The library grows as more topics are fetched.</div>';
    const c = await getJSON('/api/coverage');
    $('#coverage').innerHTML = `<table><tr><th>Subject</th><th>Images</th><th>Approved</th><th>Formulas</th><th>Exam MCQs with key</th></tr>${c.subjects.map((x) => `<tr><td>${esc(x.subject)}</td><td class="num">${x.images}</td><td class="num">${x.approved}</td><td class="num">${x.formulas}</td><td class="num">${x.mcqs.toLocaleString()}</td></tr>`).join('')}</table>
      <p class="muted small">A subject with 0 images has no picture coverage yet.</p>`;
  } catch (e) { toast(e.message, true); }
}
for (const id of ['#lib-kind', '#lib-status']) $(id).addEventListener('change', loadLibrary);
$('#lib-q').addEventListener('input', () => { clearTimeout(libTimer); libTimer = setTimeout(loadLibrary, 300); });
$('#lib-grid').addEventListener('click', async (e) => {
  const card = e.target.closest('[data-img]');
  if (!card) return;
  const im = libRows.find((x) => x.id === +card.dataset.img);
  if (e.target.dataset.rev) {
    await api('/api/library/' + im.id, { json: { status: e.target.dataset.rev } });
    return loadLibrary();
  }
  showLibraryImage(im, libRows.filter((x) => x.topic === im.topic));
});
// ---- instant, model-free material: formulas, image galleries, spotter quiz, subject browsing
async function showFormula(f, asked) {
  if (!awake) await wake(false);
  interrupt(); stopRecorder(); hideOverlays();
  const my = turn;
  if (asked) addMsg('user', esc(asked));
  $('#heard').textContent = asked || ''; $('#said').textContent = ''; $('#cites').innerHTML = '<span class="basis ok">From the formula library</span>';
  showBoard(true); renderPages([], 0);
  const header = { kind: 'formula', title: f.name, formula: f };
  board.start(header);
  const steps = [];
  if (f.where.length) steps.push({ fields: ['where'], say: f.say });
  steps.push({ fields: ['example'], say: f.where.length ? '' : f.say });
  if (f.normal) steps.push({ fields: ['normal'], say: '' });
  if (f.note) steps.push({ fields: ['note'], say: f.note });
  lastLesson = { header, steps, takeaway: '' };
  speaker.streaming = true; setPhase('speaking');
  const ok = await runLesson(my, { queue: steps.map((s) => ({ ...s, audio: s.say ? voiced(s.say) : null })), ended: true, wake: null });
  if (ok) board.finish();
  if (my === turn) { $('#said').textContent = f.say; speaker.streaming = false; setPhase('idle'); }
  addMsg('brain', `<div class="answer"><p><strong>${esc(f.name)}</strong></p><pre>${esc(f.formula)}</pre><p>${esc(f.example)}</p></div>`);
}

let gallery = [], galleryAt = 0;
function captionHTML(im, hideName) {
  const cap = im.caption.length > 300 ? im.caption.slice(0, 300).replace(/\s\S*$/, '') + '…' : im.caption;
  return `${hideName ? '' : `<b>${esc(im.topic)}</b> · `}${hideName ? '' : esc(cap)} <span class="basis ${im.status === 'approved' ? 'ok' : 'warn'}">${im.status === 'approved' ? 'Reviewed by faculty' : 'Not yet reviewed by faculty'}</span> <a href="${esc(im.source_url)}" target="_blank" rel="noopener">${esc((im.author || 'Source').slice(0, 40))} · ${esc(im.licence)}</a>`;
}
async function showGalleryImage(i, { hideName = false } = {}) {
  const im = gallery[i]; galleryAt = i;
  const img = new Image();
  await new Promise((res) => { img.onload = res; img.onerror = res; img.src = '/library/' + im.file; });
  showBoard(true);
  board.start({ kind: 'image', title: hideName ? 'What is this?' : im.topic, image: img });
  board.finish(); lastLesson = null;
  $('#img-caption').hidden = false; $('#img-caption').innerHTML = captionHTML(im, hideName);
  renderImageView(im, hideName);
  $('#pages').innerHTML = gallery.length > 1 && !hideName ? gallery.map((g, k) => `<button class="thumb ${k === i ? 'on' : ''}" data-gal="${k}" title="${esc(g.topic)}"><img src="/library/${esc(g.file)}" alt=""></button>`).join('') : '';
  $('#board-wrap').classList.toggle('paged', gallery.length > 1 && !hideName);
}
function showGallery(images) { gallery = images; return showGalleryImage(0); }
$('#pages').addEventListener('click', (e) => { const b = e.target.closest('[data-gal]'); if (b) showGalleryImage(+b.dataset.gal); });
$('#board').addEventListener('click', () => {
  const im = gallery[galleryAt];
  if (!im || $('#img-caption').hidden) return;
  $('#lightbox img').src = '/library/' + im.file; $('#lightbox p').innerHTML = captionHTML(im, !$('#quiz').hidden && quiz.dataset.hidden === '1');
  $('#lightbox').showModal();
});
$('#lightbox-close').addEventListener('click', () => $('#lightbox').close());

async function showLibraryImage(im, others = []) {
  const from = $('#app').classList.contains('open') ? lastTab : '';
  if (!awake) await wake(false);
  interrupt(); stopRecorder(); hideOverlays();
  const my = turn;
  boardFrom = from;
  await showGallery([im, ...others.filter((o) => o.id !== im.id)]);
  if (from) $$('#rail [data-nav]').forEach((b) => b.classList.toggle('on', b.dataset.nav === from));
  $('#heard').textContent = ''; $('#cites').innerHTML = '';
  if (window.innerWidth < 920) $('#app').classList.remove('open');
  const cap = im.caption.length > 260 ? im.caption.slice(0, 260).replace(/\s\S*$/, '') : im.caption;
  setPhase('speaking'); speaker.streaming = true; $('#said').textContent = '';
  speaker.say(`${im.topic}. ${cap}`);
  speaker.streaming = false;
  if (my === turn && !speaker.busy) speaker.finish();
}

// Spotter quiz: identify the image, then reveal the answer from the library.
async function spotter() {
  if (!awake) await wake(false);
  interrupt(); stopRecorder(); hideOverlays();
  let im;
  try { im = await getJSON(`/api/spotter?subject=${encodeURIComponent($('#lib-subject').value)}&kind=${$('#lib-kind').value}`); } catch (e) { return toast(e.message, true); }
  gallery = [im];
  await showGalleryImage(0, { hideName: true });
  if (window.innerWidth < 920 || true) $('#app').classList.remove('open');
  $('#heard').textContent = ''; $('#cites').innerHTML = ''; $('#said').textContent = 'What is this? Decide, then reveal.';
  quiz.dataset.hidden = '1';
  quiz.innerHTML = `<span class="muted small">${esc(im.subject)} · ${esc(KIND[im.kind] || im.kind)}</span><button class="primary" id="spot-reveal">Reveal</button><button id="spot-next">Next image</button>`;
  quiz.hidden = false;
  quiz.onclick = async (e) => {
    if (e.target.id === 'spot-next') return spotter();
    if (e.target.id === 'spot-reveal') {
      quiz.dataset.hidden = '0'; e.target.remove();
      await showGalleryImage(0); quiz.hidden = false;
      $('#said').textContent = ''; speaker.say(im.topic);
    }
  };
}
$('#spot-btn').addEventListener('click', spotter);

// Formulas tab
let fxTimer = null, fxRows = [];
async function loadFormulas() {
  try {
    fxRows = await getJSON(`/api/formulas?subject=${encodeURIComponent($('#fx-subject').value)}&q=${encodeURIComponent($('#fx-q').value)}`);
    $('#fx-list').innerHTML = fxRows.length ? fxRows.map((f) => `<div class="item fxrow" data-fx="${f.id}"><div class="row between" style="margin:0"><strong>${esc(f.name)}</strong><span class="tag">${esc(f.subject)}</span></div><code>${esc(f.formula.split('\n')[0])}${f.formula.includes('\n') ? ' …' : ''}</code></div>`).join('') : '<div class="muted">No formula matches.</div>';
  } catch (e) { toast(e.message, true); }
}
$('#fx-q').addEventListener('input', () => { clearTimeout(fxTimer); fxTimer = setTimeout(loadFormulas, 250); });
$('#fx-subject').addEventListener('change', loadFormulas);
$('#fx-list').addEventListener('click', (e) => { const c = e.target.closest('[data-fx]'); if (!c) return; $('#app').classList.remove('open'); showFormula(fxRows.find((f) => f.id === +c.dataset.fx)); });

// ---- mnemonics: interactive study (web/mnstudy.js)
const loadMnemonics = initMnemonics({ getJSON, toast });

// Subjects on the home screen: every MBBS subject with what exists for it
async function loadSubjects() {
  try {
    const c = await getJSON('/api/coverage');
    $('#subjects').innerHTML = c.subjects.map((s) => `<button data-subject="${esc(s.subject)}" title="${s.images} images, ${s.formulas} formulas, ${s.mcqs.toLocaleString()} exam MCQs">${esc(s.subject)}<small>${s.images}</small></button>`).join('');
    const opts = '<option value="">All subjects</option>' + c.subjects.map((s) => `<option>${esc(s.subject)}</option>`).join('');
    for (const id of ['#lib-subject', '#fx-subject']) { const keep = $(id).value; $(id).innerHTML = opts; $(id).value = keep; }
  } catch {}
}
$('#subjects').addEventListener('click', (e) => {
  const b = e.target.closest('[data-subject]');
  if (!b) return;
  $('#lib-subject').value = b.dataset.subject; $('#lib-q').value = '';
  navTo('library');
});
$('#lib-subject').addEventListener('change', () => loadLibrary());
loadSubjects();

const WANTS_IMAGE = /\b(show|see|display)\b.*\b(image|picture|photo|slide|histology|histopathology|specimen|x-?ray|radiograph|smear|film)\b|^\s*(image|picture|photo|slide|histology|x-?ray) of\b/i;
async function tryLibrary(message, seen) {
  try { const hits = await getJSON('/api/library/find?q=' + encodeURIComponent(message)); if (hits.length) { stage('Image found'); await seen; addMsg('user', esc(message)); showLibraryImage(hits[0], hits); return true; } } catch {}
  return false;
}
$('#modes').addEventListener('click', (e) => {
  const m = e.target.closest('[data-mode]')?.dataset.mode;
  if (!m) return;
  if (m === 'upload') return navTo('teach');
  if (m === 'spotter') return spotter();
  navTo(m);
});

// ---- app shell: left rail navigation. "Learn" is the tutor and board; every other item is a full page.
let lastTab = '', boardFrom = '';
const TAB_NAME = { path: 'My learning', motion: 'Anatomy in motion', library: 'Images', cases: 'Solve case', syllabus: 'Syllabus', formulas: 'Formulas', test: 'Test', teach: 'My notes', chats: 'Chats', topics: 'Topics' };
function navTo(name) {
  if (name !== 'learn') lastTab = name;
  $$('#rail [data-nav]').forEach((b) => b.classList.toggle('on', b.dataset.nav === name));
  if (name === 'learn') { if (!$('#app').classList.contains('open') && phase !== 'speaking' && phase !== 'thinking') { $('.speech').classList.remove('answering'); $('#said').textContent = ''; $('#heard').textContent = ''; $('#cites').innerHTML = ''; } return $('#app').classList.remove('open'); }
  $('#app').classList.add('open');
  showTab(name);
}
function goHome() {
  vz?.ctl?.abort(); vz = null; speaker.stop();     // the drawing carries on in the background on the server
  hideOverlays(); showBoard(false); renderPages([], 0);
  $('#app').classList.remove('open'); $$('#rail [data-nav]').forEach((b) => b.classList.toggle('on', b.dataset.nav === 'learn'));
  $('.speech')?.classList.remove('answering'); bgJobs();
}
$('#rail').addEventListener('click', (e) => { const b = e.target.closest('[data-nav]'); if (!b) return; if (b.dataset.nav === 'learn') return goHome(); navTo(b.dataset.nav); });
document.addEventListener('click', (e) => { if (e.target.closest('.rail-logo, .appbar .logo, .brandbar .product')) goHome(); });
// ---- background drawings: finished ones are kept and open instantly
let bgTimer = 0, bgSeen = null;
async function bgJobs() {
  clearTimeout(bgTimer);
  let r; try { r = await getJSON('/api/viz/jobs'); } catch { return; }
  const kinds = { board: 'board', mind: 'mind map', flow: 'flowchart', table: 'table' };
  const key = (j) => j.key;
  const own = (() => { try { return JSON.parse(sessionStorage.getItem('my-jobs') || '[]'); } catch { return []; } })();
  const mine = (r.jobs || []).filter((j) => own.includes(`${j.kind}|${j.module_id}|${j.topic}`));      // only what this student asked for, not other students' drawings
  if (bgSeen === null) bgSeen = new Set(mine.filter((j) => j.done || j.failed).map(key));       // finished before this page opened: no announcement
  for (const j of mine) {
    if ((j.done || j.failed) && !bgSeen.has(key(j))) {
      bgSeen.add(key(j));
      const here = vz && vz.title && j.topic.toLowerCase().includes(vz.title.toLowerCase().slice(0, 12)) && !$('#topic-view').hidden;
      if (here) continue;                                   // the student is looking at it already
      addMsg('brain', j.none ? `<div class="answer"><p>I could not make the ${kinds[j.kind] || j.kind} of <strong>${esc(j.topic)}</strong>: it is not in the verified material yet. I have noted it for the faculty.</p></div>`
        : j.failed ? `<div class="answer"><p>The ${kinds[j.kind] || j.kind} of <strong>${esc(j.topic)}</strong> did not finish. Please ask again.</p></div>`
          : `<div class="answer"><p>Your ${kinds[j.kind] || j.kind} of <strong>${esc(j.topic)}</strong> is ready. <button class="small primary" data-bg="${esc(j.kind)}|${j.module_id}|${esc(j.topic)}">Open it</button></p></div>`);
      toast(j.none ? `${j.topic}: not in the verified material yet.` : `${j.topic}: your ${kinds[j.kind] || j.kind} is ready.`);
    }
  }
  let el = $('#bg-jobs');
  if (!el) { $('#being .hero')?.insertAdjacentHTML('beforeend', '<div id="bg-jobs" class="bg-jobs" hidden></div>'); el = $('#bg-jobs'); }
  const shown = mine.filter((j) => !j.failed && !j.none);
  el.hidden = !shown.length;
  el.innerHTML = shown.length ? `<b>Working in the background</b>${shown.map((j) => `<button data-bg="${esc(j.kind)}|${j.module_id}|${esc(j.topic)}"><span class="${j.done ? 'tick' : 'dot'}"></span>${esc(j.topic)} · ${kinds[j.kind] || j.kind} <small>${j.done ? 'ready · open' : j.lines + ' lines · ' + j.seconds + ' s'}</small></button>`).join('')}` : '';
  if (mine.some((j) => !j.done && !j.failed)) bgTimer = setTimeout(bgJobs, 2500);
}
document.addEventListener('click', (e) => { const b = e.target.closest('[data-bg]'); if (!b) return; const [kind, mod, ...t] = b.dataset.bg.split('|'); openViz(kind, { title: t.join('|'), context: '', moduleId: +mod, back: null }); });
// The source selector belongs with the student's own notes, not in the top bar.
{
  const row = document.createElement('div');
  row.className = 'study-from'; row.innerHTML = '<label>Study only from one document</label><div class="row" id="source-row" style="margin-top:4px"></div>';
  $('#source-row', row).append($('#source'), $('#source-study'));
  $('#v-teach .mine').insertBefore(row, $('#sources'));
  $$('.appbar-right .field').forEach((f) => { if (!f.querySelector('select')) f.remove(); });
}

// ---- validated topics: reviewed content shown as an infographic page
const TV_SECTIONS = [['causes', 'Causes', '#d97706'], ['clinical_features', 'Clinical features', '#2563eb'], ['investigations', 'Investigations', '#7c3aed'], ['treatment', 'Treatment', '#059669'], ['complications', 'Complications', '#dc2626']];
let topicNow = null;
async function openTopic(id, { speak = true, asked = '' } = {}) {
  let t;
  try { t = await getJSON('/api/topics/' + id); } catch (e) { toast(e.message, true); return false; }
  if (!awake) await wake(false);
  interrupt(); stopRecorder(); hideOverlays();
  topicNow = t; caseNow = null; modNow = null; $('#topic-view').dataset.mode = '';
  const c = t.content, my = turn;
  navTo('learn'); showBoard(true); renderPages([], 0);
  if (asked) addMsg('user', esc(asked));
  $('#topic-view').hidden = false; $('#stage').classList.add('reading');
  $('#topic-view').innerHTML = `
    <div class="tv-head"><div><div class="tv-sub">${esc(t.subject)}${t.chapter ? ' › ' + esc(t.chapter) : ''}</div><h2>${esc(t.title)}</h2>
      <span class="tv-badge">✓ Validated</span></div></div>
    ${c.simple ? `<div class="tv-simple"><small>In simple words</small>${esc(c.simple)}</div>` : ''}
    <p class="tv-def">${esc(c.definition || '')}</p>
    <div class="tv-actions"><button class="primary" data-tv="listen">Listen to the summary</button><button data-tv="practice">Practice MCQs on this</button><button data-tv="ask">Ask a question about it</button></div>${showAsBar()}
    ${c.steps?.length ? `<p class="tv-h">Learn it in ${c.steps.length} small steps</p><ol class="tv-steps">${c.steps.map((s, i) => `<li><span class="n">${i + 1}</span><div>${s.title ? `<b>${esc(s.title)}</b>` : ''}<p>${esc(s.text)}</p></div></li>`).join('')}</ol>` : ''}
    ${c.high_yield?.length ? `<div class="tv-hy"><h3>High-yield points</h3><ol>${c.high_yield.map((x) => `<li>${esc(x)}</li>`).join('')}</ol></div>` : ''}
    ${t.image_rows.length ? `<p class="tv-h">Clinical images</p><div class="tv-imgs">${t.image_rows.map((im, i) => `<figure data-tvimg="${i}"><img src="/library/${esc(im.file)}" alt="${esc(im.topic)}"><figcaption>${esc(im.topic)}${im.status === 'approved' ? '' : ' · image not yet reviewed'}</figcaption></figure>`).join('')}</div>` : ''}
    <div class="tv-grid">${TV_SECTIONS.filter(([k]) => c[k]?.length).map(([k, label, col]) => `<div class="tv-card" style="--c:${col}"><h3>${label}</h3><ul>${c[k].map((x) => `<li>${esc(x)}</li>`).join('')}</ul></div>`).join('')}</div>
    ${c.mnemonic ? `<div class="tv-mn"><strong>Mnemonic:</strong> ${esc(c.mnemonic)}</div>` : ''}
    ${c.flashcards?.length ? `<p class="tv-h">Flashcards · tap to reveal</p><div class="tv-fc">${c.flashcards.map((f) => `<button><small>Question</small>${esc(f.q)}<span class="a">${esc(f.a)}</span></button>`).join('')}</div>` : ''}
    ${t.mcq_rows?.length ? `<p class="tv-h">Check yourself · real exam questions, marked against the answer key</p><div class="tv-mcqs">${t.mcq_rows.map((q, i) => `<div class="tv-mcq" data-q="${i}"><p><span class="n">Q${i + 1}</span>${esc(q.stem)}</p><div class="opts2">${q.options.map(([k, v]) => `<button data-opt="${esc(k)}"><b>${esc(k)}</b>${esc(v)}</button>`).join('')}</div><div class="why" hidden></div></div>`).join('')}</div>` : ''}
    ${t.related.length ? `<p class="tv-h">Study next</p><div class="cloud">${t.related.map((r) => `<button class="chip" data-tvopen="${r.id}">${esc(r.title)}</button>`).join('')}</div>` : ''}`;
  $('#topic-view').scrollTop = 0;
  $('#heard').textContent = asked; $('#said').textContent = ''; $('#cites').innerHTML = '';
  addMsg('brain', `<div class="answer"><p><strong>${esc(t.title)}</strong> <span class="pill good">validated</span></p><p>${esc(c.definition || '')}</p></div>`);
  if (speak && my === turn) speakTopic(t);
  return true;
}
function speakTopic(t) {
  const c = t.content;
  setPhase('speaking'); speaker.streaming = true;
  speaker.say(`${t.title}. ${c.definition || ''}`);
  (c.high_yield || []).slice(0, 4).forEach((x) => speaker.say(x));
  speaker.streaming = false;
  if (!speaker.busy) speaker.finish();
}
$('#topic-view').addEventListener('click', (e) => {
  const fc = e.target.closest('.tv-fc button'); if (fc) return fc.classList.toggle('open');
  const opt = e.target.closest('[data-opt]');
  if (opt && topicNow) {                      // marked instantly against the bank's answer key; nothing is generated
    const box = opt.closest('.tv-mcq'), q = topicNow.mcq_rows[+box.dataset.q];
    if (box.classList.contains('done')) return;
    box.classList.add('done');
    $$('[data-opt]', box).forEach((b) => { b.disabled = true; if (b.dataset.opt === q.answer) b.classList.add('right'); else if (b === opt) b.classList.add('wrong'); });
    const why = $('.why', box); why.hidden = false;
    why.innerHTML = `<strong>${opt.dataset.opt === q.answer ? 'Correct.' : 'Not quite. The answer is ' + esc(q.answer) + '.'}</strong> ${esc((q.explanation || '').replace(/\s+/g, ' ').slice(0, 520))}${(q.explanation || '').length > 520 ? '…' : ''}`;
    if (opt.dataset.opt === q.answer) avatar.cheer();
    return;
  }
  const open = e.target.closest('[data-tvopen]'); if (open) return openTopic(+open.dataset.tvopen);
  const fig = e.target.closest('[data-tvimg]');
  if (fig && topicNow) { const im = topicNow.image_rows[+fig.dataset.tvimg]; $('#lightbox img').src = '/library/' + im.file; $('#lightbox p').innerHTML = captionHTML(im); return $('#lightbox').showModal(); }
  const act = e.target.dataset.tv;
  if (act === 'listen') { interrupt(); speakTopic(topicNow); }
  if (act === 'ask') { input.value = `About ${topicNow.title}: `; input.focus(); }
  if (act === 'practice') { $('#ex-topic').value = topicNow.title; $('#ex-kind').value = 'mcq'; navTo('exam'); }
});
async function loadTopics() {
  try {
    const rows = await getJSON('/api/topics?subject=' + encodeURIComponent($('#tp-subject').value));
    if ($('#tp-subject').options.length < 2 && examMetaSubjects.length) $('#tp-subject').innerHTML = '<option value="">All subjects</option>' + examMetaSubjects.map((s) => `<option>${esc(s)}</option>`).join('');
    const groups = new Map();
    for (const t of rows) { const g = `${t.subject || 'General'} › ${t.chapter || 'General'}`; if (!groups.has(g)) groups.set(g, []); groups.get(g).push(t); }
    $('#tp-list').className = '';
    $('#tp-list').innerHTML = rows.length ? [...groups].map(([g, ts]) => `<h3 class="tp-group">${esc(g)} <small>${ts.length} topic${ts.length === 1 ? '' : 's'}</small></h3><div class="tiles">${ts.map((t) => `<button class="tile topic" data-topic="${t.id}"><b>${esc(t.title)}</b><span>${esc(t.content.simple || t.content.definition || '')}</span><em>${(t.content.steps || []).length} steps · ${t.mcqs.length} questions</em></button>`).join('')}</div>`).join('')
      : '<div class="muted">No validated topics here yet. Faculty add them through the Admin portal.</div>';
  } catch (e) { toast(e.message, true); }
}
let examMetaSubjects = [];
getJSON('/api/exam/meta').then((m) => { examMetaSubjects = m.subjects; }).catch(() => {});
$('#tp-subject').addEventListener('change', loadTopics);
$('#tp-list').addEventListener('click', (e) => { const b = e.target.closest('[data-topic]'); if (b) openTopic(+b.dataset.topic); });

// ---- tutor and lecture mode
$('#gender').value = prefs.get('gender') || 'female';
avatar.setGender($('#gender').value);
$('#gender').addEventListener('change', (e) => { prefs.set('gender', e.target.value); avatar.setGender(e.target.value); });
$('#focus-btn').addEventListener('click', () => {
  const on = $('#stage').classList.toggle('focus');
  if (on) $('#app').classList.remove('open');
  $('#focus-btn').textContent = on ? 'Show controls' : 'Lecture mode';
  $('#focus-btn').setAttribute('aria-pressed', on);
});

$('#img-file').addEventListener('change', (e) => { const f = e.target.files[0]; if (f) showImage(f, f.name, ''); e.target.value = ''; });
const camDlg = $('#camera');
let camStream = null;
const stopCam = () => { camStream?.getTracks().forEach((t) => t.stop()); camStream = null; };
$('#cam').addEventListener('click', async () => {
  try { camStream = await navigator.mediaDevices.getUserMedia({ video: { width: 1280 } }); }
  catch { toast('Camera access was denied. You can still attach an image file.', true); return; }
  $('#cam-video').srcObject = camStream; $('#cam-note').value = '';
  camDlg.showModal();
});
camDlg.addEventListener('close', stopCam);
$('#cam-cancel').addEventListener('click', () => camDlg.close());
$('#cam-snap').addEventListener('click', () => {
  const v = $('#cam-video'), c = document.createElement('canvas');
  c.width = v.videoWidth; c.height = v.videoHeight;
  c.getContext('2d').drawImage(v, 0, 0);
  const note = $('#cam-note').value.trim();
  c.toBlob((b) => { camDlg.close(); if (b) showImage(b, `camera-${Date.now()}.jpg`, note); }, 'image/jpeg', 0.9);
});

// The Mind panel (memory tools) slides in beside the avatar.
$('#mind-btn').addEventListener('click', () => { const open = $('#app').classList.toggle('open'); $('#mind-btn').setAttribute('aria-expanded', open); });
$('#panel-close').addEventListener('click', () => $('#app').classList.remove('open'));

// --------------------------------------------------------------------- teach
$('#teach-btn').addEventListener('click', (e) => busy(e.target, 'Learning…', async () => {
  const text = $('#teach-text').value;
  if (text.trim().length < 3) throw new Error('Write or paste something to learn first.');
  const r = await getJSON('/api/teach', { json: { text, source: $('#teach-source').value, importance: +$('#teach-imp').value } });
  toast(r.new.length ? `Learned ${r.new.length} new memor${r.new.length === 1 ? 'y' : 'ies'}` + (r.reinforced.length ? `, recognised ${r.reinforced.length}` : '') : 'I already knew that. The existing memory was strengthened.');
  $('#teach-text').value = '';
  loadSources();
}));

const drop = $('#drop');
drop.addEventListener('click', () => $('#files').click());
drop.addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); $('#files').click(); } });
drop.addEventListener('dragover', (e) => { e.preventDefault(); drop.classList.add('over'); });
drop.addEventListener('dragleave', () => drop.classList.remove('over'));
drop.addEventListener('drop', (e) => { e.preventDefault(); drop.classList.remove('over'); uploadFiles([...e.dataTransfer.files]); });
$('#files').addEventListener('change', (e) => { uploadFiles([...e.target.files]); e.target.value = ''; });
async function uploadFiles(files) {
  for (const f of files) {
    const row = document.createElement('div');
    row.className = 'item';
    row.innerHTML = `<div class="row between" style="margin:0"><span>${esc(f.name)}</span><span class="pill">reading…</span></div>`;
    $('#uploads').prepend(row);
    const fd = new FormData();
    fd.append('file', f);
    try {
      const r = await getJSON('/api/teach/file', { method: 'POST', body: fd });
      const what = r.kind === 'image' ? esc(r.seen.description) : r.kind === 'audio' ? `Heard (${esc(r.heard.language)}, ${r.heard.duration}s): ${esc(r.heard.text.slice(0, 220))}` : `${r.chunks} passages read`;
      $('.pill', row).className = 'pill good';
      $('.pill', row).textContent = r.new.length ? `${r.new.length} new memor${r.new.length === 1 ? 'y' : 'ies'}` : 'already known';
      row.insertAdjacentHTML('beforeend', `<div class="muted small">${what}</div>`);
    } catch (e) {
      $('.pill', row).className = 'pill bad'; $('.pill', row).textContent = 'failed';
      row.insertAdjacentHTML('beforeend', `<div class="small" style="color:var(--bad)">${esc(e.message)}</div>`);
    }
  }
  loadSources();
}

$('#folder-btn').addEventListener('click', (e) => busy(e.target, 'Reading…', async () => {
  const path = $('#folder').value.trim();
  if (!path) throw new Error('Enter the full path of a folder.');
  let job = await getJSON('/api/teach/folder', { json: { path } });
  const out = $('#folder-status');
  if (!job.total) { out.textContent = 'No readable files were found in that folder.'; return; }
  while (!job.finished) {
    out.textContent = `Reading ${job.done} of ${job.total} files…`;
    await new Promise((r) => setTimeout(r, 1200));
    job = await getJSON('/api/teach/folder/' + job.id);
  }
  out.textContent = `Read ${job.total} files, formed ${job.learned} new memories.` + (job.errors.length ? ` ${job.errors.length} could not be read: ${job.errors.slice(0, 3).join('; ')}` : '');
  loadSources();
}));

const INTERNAL = /^(consolidation|validated:|module:|source:|self|reflection|lesson:|summary)/i;
async function loadSources() {
  try {
    const rows = (await getJSON('/api/sources')).filter((s) => !INTERNAL.test(s.source));
    $('#sources').innerHTML = rows.length ? rows.map((s) => `
      <div class="doc"><div class="doc-t"><strong>${esc(s.source)}</strong><span class="muted small">${s.n} passage${s.n === 1 ? '' : 's'} · ${when(s.last)}</span></div>
      <div class="doc-a"><button class="small" data-study="${esc(s.source)}">Study from this</button><button class="ghost small danger" data-forget="${esc(s.source)}">Forget</button></div></div>`).join('')
      : '<div class="cs-none"><strong>Nothing here yet.</strong><span>Write a note or upload a file on the left. It will appear here.</span></div>';
  } catch (e) { toast(e.message, true); }
}
document.addEventListener('click', (e) => {
  const t = e.target.closest('[data-add]'); if (t) { $$('#add-tabs button').forEach((b) => b.classList.toggle('on', b === t)); $$('.add-pane').forEach((p) => { p.hidden = p.dataset.pane !== t.dataset.add; }); }
  const st = e.target.closest('[data-study]'); if (st) { const sel = $('#source'); if (![...sel.options].some((o) => o.value === st.dataset.study)) sel.insertAdjacentHTML('beforeend', `<option>${esc(st.dataset.study)}</option>`); sel.value = st.dataset.study; sel.dispatchEvent(new Event('change')); toast(`Now studying only from "${st.dataset.study}". Ask in the chat.`); }
});
$('#sources-refresh').addEventListener('click', loadSources);
$('#sources').addEventListener('click', async (e) => {
  const src = e.target.dataset.forget;
  if (!src || !confirm(`Forget everything learned from "${src}"? This cannot be undone.`)) return;
  try { const r = await getJSON('/api/sources?source=' + encodeURIComponent(src), { method: 'DELETE' }); toast(`Forgot ${r.forgotten} memories.`); loadSources(); refreshGraph(0); refreshState(); }
  catch (err) { toast(err.message, true); }
});

// -------------------------------------------------------------------- decide
function scoreStyle(v) {
  const hue = Math.round(v * 13);   // 0 red → 130 green
  return `background:hsl(${hue} 70% 90%);color:hsl(${hue} 75% 26%)`;
}
function renderDecision(d, id, outcome) {
  const v = d.verdict, best = Math.max(...d.ranking.map((r) => r.final), 0.1);
  const confLabel = d.confidence >= 0.7 ? 'high' : d.confidence >= 0.5 ? 'medium' : 'low';
  return `
  <div class="card verdict">
    <div class="row between" style="margin:0"><span class="label" style="margin:0">Recommendation</span><span class="pill ${confLabel}">confidence ${Math.round(d.confidence * 100)}%</span></div>
    <div class="rec">${md(v.recommendation)}</div>
    <div class="answer">${md(v.reasoning)}</div>
    <div class="label">Ranking (weighted score minus risk)</div>
    ${d.ranking.map((r) => `<div class="rank"><span>${esc(r.name)}</span><span class="bar"><i style="width:${Math.max(3, (r.final / Math.max(best, 10)) * 100)}%"></i></span><b title="score ${r.utility}, risk penalty ${r.risk_penalty}">${r.final.toFixed(1)}</b></div>`).join('')}
    <div class="label">Strongest argument against</div><div class="answer">${md(v.strongest_counterargument)}</div>
    <div class="label">What would change my mind</div><div class="answer">${md(v.would_change_my_mind)}</div>
    <div class="label">Next steps</div><ul class="tight">${v.next_steps.map((s) => `<li>${md(s).replace(/^<p>|<\/p>$/g, '')}</li>`).join('')}</ul>
  </div>
  <div class="card">
    <div class="label">How each option scored</div>
    <div class="tbl-wrap"><table>
      <tr><th>Criterion</th><th>Weight</th>${d.options.map((o) => `<th>${esc(o.name)}</th>`).join('')}</tr>
      ${d.criteria.map((c) => `<tr><td>${esc(c.name)}<span class="why">${esc(c.why)}</span></td><td class="num">${Math.round(c.weight * 100)}%</td>
        ${d.options.map((o) => { const s = d.table[o.name]?.[c.name]; return s ? `<td><span class="score" style="${scoreStyle(s.score)}">${num(s.score)}</span><span class="why">${md(s.reason).replace(/^<p>|<\/p>$/g, '')}</span></td>` : '<td class="muted">–</td>'; }).join('')}</tr>`).join('')}
    </table></div>
    <div class="label">Risks</div>
    <ul class="tight">${d.options.flatMap((o) => (d.risks[o.name] || []).map((r) => `<li><strong>${esc(o.name)}:</strong> ${esc(r.risk)} <span class="pill ${r.severity >= 4 ? 'bad' : r.severity >= 3 ? 'warn' : ''}">severity ${r.severity}/5</span></li>`)).join('') || '<li class="muted">None identified.</li>'}</ul>
    ${d.missing_information.length ? `<div class="label">What I do not know</div><ul class="tight">${d.missing_information.map((m) => `<li>${esc(m)}</li>`).join('')}</ul>` : ''}
    ${d.evidence.length ? `<div class="label">Evidence from memory</div><div class="list">${d.evidence.map((m) => memRow(m)).join('')}</div>` : '<div class="label">Evidence from memory</div><div class="muted">No relevant memories; this rests on general reasoning only.</div>'}
    <div class="label">What actually happened?</div>
    ${outcome ? `<div>${esc(outcome)}</div>` : `<div class="row" style="margin-top:4px"><input placeholder="Record the outcome later so I learn from it" data-outcome="${id}"><button data-save-outcome="${id}">Save outcome</button></div>`}
  </div>`;
}
$('#dec-btn').addEventListener('click', (e) => busy(e.target, 'Deliberating…', async () => {
  const question = $('#dec-q').value.trim();
  if (question.length < 5) throw new Error('Describe the decision first.');
  $('#dec-out').innerHTML = '<div class="card muted">Gathering evidence, scoring options, then arguing against the result. This takes a minute.</div>';
  try {
    const d = await getJSON('/api/decide', { json: { question, options: $('#dec-o').value.split('\n') } });
    $('#dec-out').innerHTML = renderDecision(d, d.id, '');
    viz.select(d.evidence.map((m) => m.id));
    loadDecisions();
  } catch (err) { $('#dec-out').innerHTML = ''; throw err; }
}));
let pastDecisions = [];
async function loadDecisions() {
  try {
    pastDecisions = await getJSON('/api/decisions');
    $('#dec-past').innerHTML = pastDecisions.length ? '<h3>Past decisions</h3><div class="list">' + pastDecisions.map((d) => `
      <div class="item"><div class="row between" style="margin:0"><strong>${esc(d.question)}</strong><button class="ghost small" data-open-dec="${d.id}">Open</button></div>
      <div class="muted small">${when(d.ts)} · ${esc(d.recommendation)}</div>${d.outcome ? `<div class="small">Outcome: ${esc(d.outcome)}</div>` : ''}</div>`).join('') + '</div>' : '';
  } catch {}
}
$('#v-decide').addEventListener('click', async (e) => {
  const open = e.target.dataset.openDec, save = e.target.dataset.saveOutcome;
  if (open) { const d = pastDecisions.find((x) => x.id === +open); $('#dec-out').innerHTML = renderDecision(d.result, d.id, d.outcome); $('#v-decide .scroll').scrollTop = 0; }
  if (save) {
    const inp = $(`[data-outcome="${save}"]`);
    if (!inp.value.trim()) return toast('Describe what happened first.');
    await busy(e.target, 'Saving…', async () => { await api(`/api/decisions/${save}/outcome`, { json: { outcome: inp.value.trim() } }); inp.parentElement.outerHTML = `<div>${esc(inp.value.trim())}</div>`; toast('Outcome remembered.'); loadDecisions(); });
  }
});

// ------------------------------------------------------------------- analyze
const bullets = (arr) => (arr?.length ? `<ul class="tight">${arr.map((x) => `<li>${md(x).replace(/^<p>|<\/p>$/g, '')}</li>`).join('')}</ul>` : '<div class="muted">None.</div>');
$('#an-mem').addEventListener('click', (e) => busy(e.target, 'Analyzing…', async () => {
  const a = await getJSON('/api/analyze/memory');
  const maxT = Math.max(...a.themes.map((t) => t.size), 1), maxD = Math.max(...a.timeline.map((t) => t.c), 1);
  $('#an-mem-out').innerHTML = `<div class="card">
    <div class="rec" style="font-size:15px;font-weight:650">${esc(a.headline)}</div>
    ${a.themes.length ? `<div class="label">Themes</div>${a.themes.map((t) => `<div class="item" style="margin-top:6px"><div class="rank" style="padding:0"><strong>${esc(t.name)}</strong><span class="bar"><i style="width:${(t.size / maxT) * 100}%;background:var(--info)"></i></span><b>${t.size}</b></div><div class="muted small">${esc(t.summary)}</div>
      <div class="row"><button class="ghost small" data-theme='${JSON.stringify(t.ids.slice(0, 200))}'>Show in brain</button></div></div>`).join('')}
    <div class="label">Patterns</div>${bullets(a.patterns)}<div class="label">Gaps worth filling</div>${bullets(a.gaps)}` : ''}
    <div class="label">Most frequent concepts</div><div class="cloud">${a.concepts.map((c) => `<span style="font-size:${11 + Math.min(6, c.mentions)}px">${esc(c.name)}</span>`).join('') || '<span class="muted">None yet (still integrating).</span>'}</div>
    <div class="grid2" style="margin-top:12px">
      <div><div class="label">Memories formed per day</div><div class="spark">${a.timeline.map((t) => `<i style="height:${(t.c / maxD) * 100}%" title="${t.d}: ${t.c}"></i>`).join('')}</div></div>
      <div><div class="label">By sense</div>${a.modalities.map((m) => `<div class="kv"><span>${esc(m.modality)}</span><b>${m.c}</b></div>`).join('')}
      <div class="kv"><span>Average mood</span><b>${a.mood > 0.15 ? 'positive' : a.mood < -0.15 ? 'negative' : 'neutral'} (${a.mood.toFixed(2)})</b></div></div>
    </div></div>`;
}));
$('#an-mem-out').addEventListener('click', (e) => { if (e.target.dataset.theme) viz.select(JSON.parse(e.target.dataset.theme)); });

$('#an-data').addEventListener('click', (e) => busy(e.target, 'Analyzing…', async () => {
  const f = $('#an-file').files[0];
  if (!f) throw new Error('Choose a CSV file first.');
  const fd = new FormData();
  fd.append('file', f); fd.append('question', $('#an-q').value);
  const a = await getJSON('/api/analyze/data', { method: 'POST', body: fd });
  const numeric = a.columns.filter((c) => c.type === 'number');
  $('#an-data-out').innerHTML = `<div class="card">
    <div class="label">${esc(a.filename)} · ${a.rows.toLocaleString()} rows · ${a.columns.length} columns</div>
    <div class="answer">${md(a.summary)}</div>
    <div class="label">Findings</div>${bullets(a.findings)}
    ${a.anomalies.length ? `<div class="label">Outliers detected (${a.anomalies.length})</div>${bullets(a.anomaly_notes)}
      <div class="tbl-wrap"><table><tr><th>Row</th><th>Column</th><th>Value</th><th>Typical</th><th>Deviation</th></tr>
      ${a.anomalies.slice(0, 12).map((x) => `<tr><td>${x.row}${x.label ? ` <span class="muted">${esc(x.label)}</span>` : ''}</td><td>${esc(x.column)}</td><td class="num">${num(x.value)}</td><td class="num">${num(x.median)}</td><td class="num"><span class="pill ${Math.abs(x.z) > 6 ? 'bad' : 'warn'}">${x.z > 0 ? '+' : ''}${x.z}σ</span></td></tr>`).join('')}</table></div>` : '<div class="label">Outliers</div><div class="muted">None detected.</div>'}
    ${a.correlations.length ? `<div class="label">Relationships</div>${a.correlations.map((c) => `<div class="rank"><span>${esc(c.a)} ↔ ${esc(c.b)}</span><span class="bar"><i style="width:${Math.abs(c.r) * 100}%;background:${c.r > 0 ? 'var(--accent)' : 'var(--bad)'}"></i></span><b>${c.r > 0 ? '+' : ''}${c.r.toFixed(2)}</b></div>`).join('')}` : ''}
    <div class="label">Suggested next steps</div>${bullets(a.suggestions)}
    ${numeric.length ? `<div class="label">Distributions</div><div class="grid2">${numeric.map((c) => { const mx = Math.max(...c.hist, 1); return `<div class="item"><strong>${esc(c.name)}</strong>
      <div class="spark">${c.hist.map((h) => `<i style="height:${(h / mx) * 100}%" title="${h} rows"></i>`).join('')}</div>
      <div class="row between muted small" style="margin:2px 0 0"><span>${num(c.lo)}</span><span>median ${num(c.median)}</span><span>${num(c.hi)}</span></div>
      ${Math.abs(c.trend) >= 0.4 ? `<span class="pill ${c.trend > 0 ? 'good' : 'warn'}">${c.trend > 0 ? 'rising' : 'falling'} over rows</span>` : ''}</div>`; }).join('')}</div>` : ''}
  </div>`;
  refreshState();
}));

// -------------------------------------------------------------------- detect
const VERDICTS = { already_known: ['Already known', 'good'], consistent_and_new: ['New and consistent', 'good'], contradicts_memory: ['Conflicts with memory', 'bad'], unrelated_new: ['Entirely new', 'warn'] };
$('#chk-btn').addEventListener('click', (e) => busy(e.target, 'Checking…', async () => {
  const text = $('#chk-text').value.trim();
  if (text.length < 5) throw new Error('Enter a statement to check.');
  const r = await getJSON('/api/check', { json: { text } });
  const [label, cls] = VERDICTS[r.verdict] || [r.verdict, ''];
  $('#chk-out').innerHTML = `<div class="row"><span class="pill ${cls}">${label}</span><span class="muted small">familiarity ${Math.round(r.familiarity * 100)}%</span></div>
    <div class="answer" style="margin-top:8px">${md(r.explanation)}</div>
    ${r.matches.length ? `<div class="label">Closest memories</div><div class="list">${r.matches.map((m) => memRow(m, `${r.conflicting_memory_ids.includes(m.id) ? 'CONFLICT · ' : ''}similarity ${Math.round(m.similarity * 100)}%`)).join('')}</div>` : ''}
    ${r.verdict !== 'already_known' ? `<div class="row end"><button id="chk-learn">Remember this statement</button></div>` : ''}`;
  viz.select(r.matches.map((m) => m.id));
  $('#chk-learn')?.addEventListener('click', (ev) => busy(ev.target, 'Learning…', async () => { await api('/api/teach', { json: { text, importance: 0.6 } }); ev.target.replaceWith(Object.assign(document.createElement('span'), { className: 'pill good', textContent: 'remembered' })); }));
}));
async function loadDetections() {
  try {
    const rows = await getJSON('/api/detections');
    $('#detections').innerHTML = rows.length ? rows.map((d) => `<div class="item">
      <div class="row between" style="margin:0"><span><span class="pill ${d.type === 'contradiction' ? 'bad' : 'warn'}">${esc(d.type)}</span> <strong>${esc(d.title)}</strong></span><span class="muted small">${when(d.ts)}</span></div>
      <div style="margin-top:6px">${esc(d.detail)}</div>
      <div class="list">${d.memories.map((m) => memRow(m)).join('')}</div>
      <div class="row end"><button class="ghost small" data-resolve="${d.id}">Mark resolved</button></div></div>`).join('') : '<div class="muted">Nothing detected. No conflicts or anomalies are open.</div>';
  } catch (e) { toast(e.message, true); }
}
$('#det-refresh').addEventListener('click', loadDetections);
$('#detections').addEventListener('click', async (e) => {
  if (!e.target.dataset.resolve) return;
  await api(`/api/detections/${e.target.dataset.resolve}/resolve`, { method: 'POST' });
  loadDetections(); refreshState();
});

// ------------------------------------------------------------------- suggest
async function loadSuggestions() {
  try {
    const rows = await getJSON('/api/suggestions');
    $('#suggestions').innerHTML = rows.length ? rows.map((s) => `<div class="item">
      <div class="row between" style="margin:0"><strong>${esc(s.title)}</strong><span class="pill ${s.priority >= 0.7 ? 'bad' : s.priority >= 0.45 ? 'warn' : ''}">${s.priority >= 0.7 ? 'high' : s.priority >= 0.45 ? 'medium' : 'low'} priority</span></div>
      <div class="muted" style="margin-top:4px">${esc(s.why)}</div>
      <div style="margin-top:4px"><strong>First step:</strong> ${esc(s.action)}</div>
      <div class="row between"><span>${s.based_on.map((i) => `<button class="cite" data-mem="${i}">#${i}</button>`).join(' ')}</span>
      <span><button class="ghost small" data-sug="${s.id}" data-status="dismissed">Dismiss</button> <button class="small" data-sug="${s.id}" data-status="done">Done</button></span></div></div>`).join('')
      : '<div class="muted">No open suggestions. Generate some, or let the brain sleep: it suggests things when it wakes.</div>';
  } catch (e) { toast(e.message, true); }
}
$('#sug-btn').addEventListener('click', (e) => busy(e.target, 'Thinking…', async () => {
  const r = await getJSON('/api/suggest', { json: { focus: $('#sug-focus').value } });
  if (!r.length) toast('I need some memories before I can suggest anything. Teach me first.');
  await loadSuggestions(); refreshState();
}));
$('#suggestions').addEventListener('click', async (e) => {
  const id = e.target.dataset.sug;
  if (!id) return;
  await api('/api/suggestions/' + id, { json: { status: e.target.dataset.status } });
  loadSuggestions(); refreshState();
});

// -------------------------------------------------------------------- memory
let memTimer = null;
async function loadMemories() {
  try {
    const q = $('#mem-q').value.trim(), region = $('#mem-region').value;
    const rows = await getJSON(`/api/memories?q=${encodeURIComponent(q)}&region=${region}&limit=60`);
    $('#memories').innerHTML = rows.length ? rows.map((m) => memRow(m, q ? `match ${Math.round(m.relevance * 100)}%` : '')).join('') : `<div class="muted">${q ? 'No memory matches that.' : 'No memories here yet.'}</div>`;
    if (q) viz.select(rows.map((m) => m.id));
    const acts = await getJSON('/api/activity?limit=40');
    $('#activity').innerHTML = acts.map((a) => `<div>${when(a.ts)} · <span style="color:${regionColor(a.region)}">${esc(REGIONS[a.region]?.label || a.region)}</span> · <span>${esc(a.detail)}</span></div>`).join('');
  } catch (e) { toast(e.message, true); }
}
$('#mem-q').addEventListener('input', () => { clearTimeout(memTimer); memTimer = setTimeout(loadMemories, 350); });
$('#mem-region').addEventListener('change', () => { filterRegion = $('#mem-region').value; viz.setFilter(filterRegion || null); renderLegend(state?.stats.by_region || {}); loadMemories(); });

$('#sleep-btn').addEventListener('click', (e) => busy(e.target, 'Sleeping…', async () => {
  const r = await getJSON('/api/sleep', { method: 'POST' });
  $('#sleep-out').innerHTML = `<div class="label">While asleep</div><ul class="tight">
    <li>Consolidated ${r.consolidated} episodes into ${r.abstractions.length} piece(s) of knowledge.</li>
    ${r.abstractions.map((a) => `<li><button class="cite" data-mem="${a.id}">#${a.id}</button> ${esc(a.text)}</li>`).join('')}
    <li>${r.faded} unused memories faded slightly, ${r.archived} forgotten, ${r.pruned} weak synapses pruned.</li>
    ${r.dream ? `<li><strong>Dream insight:</strong> ${esc(r.dream.insight)}</li>` : '<li>No new connection found while dreaming.</li>'}
    ${r.training ? `<li><strong>Training:</strong> ${esc(r.training.reason)}</li>` : ''}
    ${r.suggestions?.length ? `<li>Woke up with ${r.suggestions.length} suggestion(s). See the Suggest tab.</li>` : ''}</ul>`;
  refreshState(); refreshGraph(0); loadMemories();
}));

const drawer = $('#drawer');
async function openMemory(id) {
  let m;
  try { m = await getJSON('/api/memories/' + id); } catch { toast(`Memory #${id} no longer exists.`, true); return; }
  viz.select([id, ...m.links.map((l) => l.id)]);
  const R = REGIONS[m.region];
  drawer.hidden = false;
  drawer.innerHTML = `
    <div class="row between" style="margin:0 0 10px"><span class="pill" style="color:${regionColor(m.region)}"><i style="background:${css(R.color)}"></i>${esc(R.label)}</span><button class="ghost small" id="drawer-close">Close</button></div>
    <h2>Memory #${m.id}</h2>
    <p class="muted small">${esc(m.kind)} · ${esc(m.modality)}${m.source ? ' · ' + esc(m.source) : ''} · formed ${when(m.created)}</p>
    ${m.meta.image ? `<img src="/media/${encodeURIComponent(m.meta.image)}" alt="">` : ''}
    ${m.gist ? `<p><strong>${esc(m.gist)}</strong></p>` : ''}
    <div class="content">${esc(m.content)}</div>
    <div class="card">
      <div class="kv"><span>Importance</span><span class="bar" style="max-width:140px"><i style="width:${m.importance * 100}%"></i></span></div>
      <div class="kv"><span>Strength</span><span class="bar" style="max-width:140px"><i style="width:${Math.min(100, m.strength * 20)}%;background:var(--info)"></i></span></div>
      <div class="kv"><span>Recalled</span><span>${m.access_count} time${m.access_count === 1 ? '' : 's'}</span></div>
      <div class="kv"><span>Emotional tone</span><span>${m.valence > 0.2 ? 'positive' : m.valence < -0.2 ? 'negative' : 'neutral'}</span></div>
      <div class="kv"><span>Novelty when learned</span><span>${Math.round(m.novelty * 100)}%</span></div>
      <div class="kv"><span>State</span><span>${m.enriched ? 'integrated' : 'waiting to be integrated'}${m.consolidated ? ', consolidated' : ''}</span></div>
    </div>
    ${m.concepts.length ? `<div class="label">Concepts</div><div class="cloud">${m.concepts.map((c) => `<span>${esc(c)}</span>`).join('')}</div>` : ''}
    ${m.relations.length ? `<div class="label">Facts extracted</div><ul class="tight">${m.relations.map((r) => `<li>${esc(r.src)} <span class="muted">${esc(r.rel)}</span> ${esc(r.dst)}</li>`).join('')}</ul>` : ''}
    ${m.links.length ? `<div class="label">Connected memories</div><div class="list">${m.links.map((l) => `<button class="mem" data-mem="${l.id}"><span class="top"><span>#${l.id} · ${esc(l.kind)}</span><span>weight ${l.weight.toFixed(2)}</span></span><span class="txt">${esc(l.gist)}</span></button>`).join('')}</div>` : ''}
    <div class="row end" style="margin-top:16px"><button class="danger" id="drawer-forget">Forget this memory</button></div>`;
  drawer.scrollTop = 0;
  $('#drawer-close').onclick = () => { drawer.hidden = true; viz.select([]); };
  $('#drawer-forget').onclick = async () => {
    if (!confirm(`Forget memory #${m.id} permanently?`)) return;
    try { await api('/api/memories/' + m.id, { method: 'DELETE' }); drawer.hidden = true; toast('Forgotten.'); refreshGraph(0); refreshState(); if ($('#v-memory').classList.contains('on')) loadMemories(); }
    catch (e) { toast(e.message, true); }
  };
}
document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && !drawer.hidden) { drawer.hidden = true; viz.select([]); } });

// ---------------------------------------------------------------------- boot
refreshState();
refreshGraph(0);
connectEvents();
setInterval(refreshState, 20000);

// ---- an image with handwritten notes beside it: the description is written out and the key words are highlighted
const HL = ['hl-y', 'hl-g', 'hl-p'];
let noteTerms = [], noteCount = 0;
function inkHTML(text) {
  const terms = noteTerms.map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('|');
  const re = new RegExp(`\\*\\*(.+?)\\*\\*${terms ? `|\\b(?:${terms})\\w*` : ''}|\\b\\d[\\d.,]*\\s?(?:%|mm ?Hg|mg\\/dL|mEq\\/L|g\\/dL|mL|cm|mm|years?|weeks?|days?|hours?)`, 'gi');
  let n = noteCount;
  return esc(text.replace(/\[#?\d+\]/g, '')).replace(re, (m, bold) => `<mark class="${HL[n++ % 3]}">${bold || m}</mark>`).replace(/\*\*/g, '');
}
function addNote(text, tag = '') {
  const ul = $('#img-view .notes ul');
  if (!ul || !text.trim() || ul.children.length >= 7) return;
  if (/^(alright|okay|ok|sure|great|well|so)[,.! ]/i.test(text.trim()) || /animation in the reference/i.test(text)) return;      // filler is not worth writing down
  const li = document.createElement('li');
  li.innerHTML = (tag ? `<small>${esc(tag)}</small>` : '') + inkHTML(text.trim());
  li.style.setProperty('--tilt', ((noteCount % 3) - 1) * 0.35 + 'deg');
  noteCount++;
  ul.append(li);
  li.scrollIntoView({ block: 'nearest' });
}
function renderImageView(im, hideName) {
  const v = $('#img-view');
  noteCount = 0;
  noteTerms = hideName ? [] : im.topic.toLowerCase().split(/[^a-z]+/).filter((w) => w.length > 3 && !/^(with|from|sign|signs|view|image|showing)$/.test(w));
  v.hidden = false;
  v.innerHTML = `<button type="button" class="iv-back" data-ivback>← ${boardFrom && TAB_NAME[boardFrom] ? 'Back to ' + TAB_NAME[boardFrom] : 'Back to home'}</button><figure title="Click to enlarge"><img src="/library/${esc(im.file)}" alt="${hideName ? 'Image to identify' : esc(im.topic)}"></figure>
    <div class="notes"><h3>${hideName ? 'What is this?' : esc(im.topic)}</h3><ul></ul></div>`;
  if (hideName) return addNote('Look at the image, decide what it shows, then reveal.');
  const sentences = (im.caption || '').replace(/\s+/g, ' ').match(/[^.!?]+[.!?]+|[^.!?]+$/g) || [];
  sentences.map((s) => s.trim()).filter((s) => s.length > 12).slice(0, 3).forEach((s, i) => addNote(s, i ? '' : 'What the image shows'));
}
$('#img-view').addEventListener('click', (e) => {
  const im = gallery[galleryAt];
  if (!im || !e.target.closest('figure') || e.target.closest('a')) return;
  $('#lightbox img').src = '/library/' + im.file; $('#lightbox p').innerHTML = captionHTML(im, !$('#quiz').hidden && quiz.dataset.hidden === '1');
  $('#lightbox').showModal();
});

// ---- clinical cases: real cases from faculty, worked through stage by stage
let caseMeta = null, caseSpec = '';
const SPEC_GROUPS = [
  ['Medical super-specialities', /cardiology|neurology|nephrology|gastro.*hepat|endocrin|pulmon|haemat|hemat|medical oncology|rheumat|infectious/i],
  ['Surgical super-specialities', /surgery|\burology|neurosurg/i],
  ['Children and emergency', /paed|pedia|neonat|emergency/i]];
const SPEC_TONES = ['#c2255c', '#3b5bdb', '#2a9d8f', '#d9730d', '#7c3aed', '#2b8fb3', '#2f9e44', '#b4532a'];
const specTone = (s) => SPEC_TONES[[...s].reduce((n, ch) => n + ch.charCodeAt(0), 0) % SPEC_TONES.length];
async function loadCases() {
  { const w = $('#v-cases .cs-wrap'); let root = $('#sim-root');       // the patient simulator replaces the old list; the old markup stays hidden
    if (!root) { w.style.display = 'none'; w.insertAdjacentHTML('afterend', '<div id="sim-root"></div>'); root = $('#sim-root'); }
    import('/static/sim.js').then((m) => m.mountSim(root, { readCase: (id) => openCase(id) })); return; }
  try {
    const r = await getJSON('/api/cases');
    caseMeta = r;
    const count = {};
    for (const c of r.cases) count[c.speciality || 'General'] = (count[c.speciality || 'General'] || 0) + 1;
    const specs = [...new Set([...Object.keys(count), ...r.specialities])];
    if (!caseSpec || (caseSpec !== '*' && !specs.includes(caseSpec))) caseSpec = '*';
    const q = ($('#cs-q').value || '').trim().toLowerCase();
    const groups = SPEC_GROUPS.map(([name, re]) => [name, specs.filter((s) => re.test(s))]);
    const other = specs.filter((s) => !groups.some(([, l]) => l.includes(s)));
    if (other.length) groups.push(['Other', other]);
    const btn = (s) => `<button class="${!q && caseSpec === s ? 'on' : ''} ${count[s] ? '' : 'empty'}" data-spec="${esc(s)}" style="--sc:${specTone(s)}"><i class="sd"></i><span>${esc(s)}</span><small>${count[s] || '–'}</small></button>`;
    const withCases = groups.map(([name, l]) => [name, l.filter((s) => count[s])]).filter(([, l]) => l.length), without = specs.filter((s) => !count[s]);
    $('#cs-specs').innerHTML = `<button class="${!q && caseSpec === '*' ? 'on' : ''}" data-spec="*"><span>All cases</span><small>${r.cases.length}</small></button>` + withCases.map(([name, l]) => `<div class="cs-grp"><h4>${esc(name)}</h4>${l.map(btn).join('')}</div>`).join('')
      + (without.length ? `<details class="cs-more"><summary>${without.length} more being written</summary>${without.map((s) => `<div class="cs-soon">${esc(s)}</div>`).join('')}</details>` : '');
    const rows = q ? r.cases.filter((c) => (c.title + ' ' + (c.disease || '') + ' ' + (c.speciality || '') + ' ' + (c.content.patient || '')).toLowerCase().includes(q)) : (caseSpec === '*' ? r.cases : r.cases.filter((c) => (c.speciality || 'General') === caseSpec));
    $('#cs-title').textContent = q ? `Search: ${q}` : caseSpec === '*' ? 'All cases' : caseSpec;
    $('#cs-sub').textContent = `${rows.length} case${rows.length === 1 ? '' : 's'}${q ? ' found' : ''}`;
    $('#cs-list').innerHTML = rows.length ? rows.map((c) => `<button class="casecard" data-case="${c.id}"><span class="cc-top"><span class="cc-spec" style="--sc:${specTone(c.speciality || 'General')}">${esc(c.speciality || 'General')}</span><em>${r.stages.filter(([k]) => (c.content[k] || []).length).length + 1} stages</em></span><b>${esc(c.title)}</b><span class="pt">${esc(c.content.patient || '')}</span><span class="cc-foot"><span class="dots">${r.stages.map(([k]) => `<i class="${(c.content[k] || []).length ? 'on' : ''}"></i>`).join('')}</span><span class="go">Open case<i aria-hidden="true">→</i></span></span></button>`).join('')
      : `<div class="cs-none"><strong>${q ? 'Nothing matches that search.' : 'No cases here yet.'}</strong><span>${q ? 'Try another word.' : 'Faculty add cases in the Admin portal.'}</span></div>`;
  } catch (e) { toast(e.message, true); }
}
$('#cs-specs').addEventListener('click', (e) => { const b = e.target.closest('[data-spec]'); if (b) { caseSpec = b.dataset.spec; $('#cs-q').value = ''; loadCases(); } });
$('#cs-q').addEventListener('input', () => loadCases());
$('#cs-list').addEventListener('click', (e) => { const b = e.target.closest('[data-case]'); if (b) openCase(+b.dataset.case); });

let caseNow = null, caseAt = 0, caseSteps = [];
const toNum = (s) => parseFloat(String(s).replace(/,/g, ''));
function vitalTiles(items) {
  const text = items.join(' · '), tiles = [];
  const add = (label, val, unit, flag, icon) => tiles.push({ label, val, unit, flag, icon });
  let m;
  if ((m = text.match(/(?:pulse|heart rate)\D{0,14}(\d{2,3})/i))) add('Pulse', m[1], '/min', +m[1] < 60 ? 'low' : +m[1] > 100 ? 'high' : 'ok', 'M3 12h4l2-5 4 10 2-5h6');
  if ((m = text.match(/(?:blood pressure|\bBP\b)\D{0,30}?(\d{2,3})\s*\/\s*(\d{2,3})/i))) add('Blood pressure', `${m[1]}/${m[2]}`, 'mmHg', +m[1] < 90 ? 'low' : +m[1] >= 140 || +m[2] >= 90 ? 'high' : 'ok', 'M12 4v9m0 0a3.5 3.5 0 1 0 0 7 3.5 3.5 0 0 0 0-7ZM8 6h8');
  if ((m = text.match(/(?:saturation|SpO2)\D{0,14}(\d{2,3})\s*%/i))) add('SpO₂', m[1], '%', +m[1] < 94 ? 'low' : 'ok', 'M12 4c3 4 5 6.5 5 9.5a5 5 0 0 1-10 0C7 10.5 9 8 12 4Z');
  if ((m = text.match(/temperature\D{0,14}(\d{2,3}(?:\.\d)?)/i))) add('Temperature', m[1], +m[1] > 45 ? '°F' : '°C', (+m[1] > 45 ? +m[1] >= 100.4 : +m[1] >= 38) ? 'high' : 'ok', 'M12 4v10m0 0a3 3 0 1 0 0 6 3 3 0 0 0 0-6Z');
  if ((m = text.match(/respiratory rate\D{0,14}(\d{1,2})/i))) add('Resp. rate', m[1], '/min', +m[1] > 20 ? 'high' : +m[1] < 12 ? 'low' : 'ok', 'M5 8c3-3 4 3 7 0s4 3 7 0M5 14c3-3 4 3 7 0s4 3 7 0');
  const vital = /^(?:pulse|heart rate|blood pressure|bp|oxygen saturation|spo2|temperature|respiratory rate)\b/i;
  return { tiles, rest: items.filter((x) => !(vital.test(x.trim()) && x.length < 48)) };
}
function labRow(line) {
  const i = line.search(/\d/);
  if (i < 3) return { name: line, plain: true };
  const name = line.slice(0, i).replace(/\s+(was|were|is|of|showed|at|level)?\s*[:\-]?\s*$/i, '').replace(/[:\-]\s*$/, '').trim();
  const m = line.slice(i).match(/^([\d,]+(?:\.\d+)?(?:\s*\/\s*\d+)?)\s*([^\s(,;]+(?:\s(?:per|cells)[^(,;]*)?)?/);
  if (!m || !name) return { name: line, plain: true };
  const v = toNum(m[1]), row = { name, val: m[1], unit: (m[2] || '').replace(/\.$/, ''), flag: '', ref: '', pos: null, note: line.slice(i + m[0].length).replace(/^\s*[,;.]?\s*/, '') };
  let r;
  if ((r = line.match(/normal\s+(below|less than|<|up to|under)\s*([\d.,]+)/i))) { const lim = toNum(r[2]); row.flag = v > lim ? 'high' : 'ok'; row.ref = `normal < ${r[2]}`; row.pos = Math.min(1, v / (lim * 2)); row.zone = [0, 0.5]; }
  else if ((r = line.match(/normal\s+(above|more than|>|over)\s*([\d.,]+)/i))) { const lim = toNum(r[2]); row.flag = v < lim ? 'low' : 'ok'; row.ref = `normal > ${r[2]}`; row.pos = Math.min(1, v / (lim * 2)); row.zone = [0.5, 1]; }
  else if ((r = line.match(/normal\s+(?:range\s+)?([\d.]+)\s*(?:-|–|to)\s*([\d.]+)/i))) { const a = +r[1], b = +r[2], w = b - a || 1; row.flag = v < a ? 'low' : v > b ? 'high' : 'ok'; row.ref = `normal ${r[1]}–${r[2]}`; row.pos = Math.max(0, Math.min(1, (v - (a - w)) / (3 * w))); row.zone = [1 / 3, 2 / 3]; }
  row.note = row.note.replace(/\(?normal[^)]*\)?/i, '').replace(/^[\s(]+|[\s).]+$/g, '');
  return row;
}
const LAB_GROUPS = [['Urine', /urine|urinary/i, '#d97706'], ['CSF', /cerebrospinal|\bCSF\b/i, '#0891b2'], ['Microbiology', /culture|smear|stain|PCR/i, '#7c3aed'], ['Bedside tests', /forced vital|spirometry|peak flow|single breath/i, '#475569'], ['Blood', /./, '#dc2626']];
function reportsHTML(items) {
  const groups = new Map();
  for (const line of items) { const g = LAB_GROUPS.find(([, re]) => re.test(line)); if (!groups.has(g[0])) groups.set(g[0], { col: g[2], rows: [] }); groups.get(g[0]).rows.push(labRow(line)); }
  return `<div class="slips">${[...groups].map(([g, { col, rows }]) => `<div class="slip" style="--c:${col}"><h4><svg viewBox="0 0 24 24"><path d="M12 3c3.5 4.5 6 7.6 6 11a6 6 0 0 1-12 0c0-3.4 2.5-6.5 6-11Z"/></svg>${g} report</h4>
    ${rows.map((r) => r.plain ? `<div class="lab plain">${esc(r.name)}</div>` : `<div class="lab ${r.flag}"><span class="t">${esc(r.name)}${r.note ? `<small>${esc(r.note)}</small>` : ''}</span><span class="v"><b>${esc(r.val)}</b> ${esc(r.unit)}</span>
      <span class="r">${r.flag === 'high' ? '<em>▲ High</em>' : r.flag === 'low' ? '<em>▼ Low</em>' : r.flag === 'ok' ? '<em>Normal</em>' : ''}${r.pos != null ? `<span class="rbar"><i style="left:${r.zone[0] * 100}%;width:${(r.zone[1] - r.zone[0]) * 100}%"></i><u style="left:${r.pos * 100}%"></u></span><small>${esc(r.ref)}</small>` : ''}</span></div>`).join('')}</div>`).join('')}</div>`;
}
const MODALITY = [[/^ECG|electrocardio|right-sided leads/i, 'ECG', '#dc2626'], [/echo/i, 'ECHO', '#db2777'], [/x-?ray|radiograph/i, 'X-RAY', '#475569'], [/angiogra/i, 'ANGIO', '#b91c1c'], [/\bMRI\b|magnetic/i, 'MRI', '#7c3aed'], [/\bCT\b|tomograph/i, 'CT', '#2563eb'],
  [/ultraso|\bUSG\b/i, 'USG', '#0891b2'], [/nerve conduction|electromyo/i, 'NCS', '#d97706'], [/endoscop/i, 'SCOPE', '#059669'], [/biops|histolog/i, 'BIOPSY', '#9333ea']];
function imagingHTML(items, imgs) {
  return `<div class="scans">${items.map((x) => { const m = MODALITY.find(([re]) => re.test(x)) || [0, 'SCAN', '#475569'];
    return `<div class="scan" style="--c:${m[2]}"><span class="mod">${m[1]}${m[1] === 'ECG' ? '<svg viewBox="0 0 60 20"><path d="M0 12h14l3-3 3 3h4l2 4 4-15 4 14 2-3h6l4-4 4 4h10"/></svg>' : ''}</span><p>${esc(x.replace(/^[A-Za-z -]{2,28}:\s*/, ''))}</p></div>`; }).join('')}</div>${imgs}`;
}
const WHEN = /(day \d+|\d+\s*(?:minutes?|hours?|days?|weeks?|months?)|next morning|at discharge)/i;
function stageHTML(s, imgs) {
  if (s.key === 'outcome') return `<div class="outcome"><svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="m8 12.5 2.8 2.8L16.5 9.5"/></svg><p>${esc(s.items[0])}</p></div>`;
  if (s.key === 'examination') { const v = vitalTiles(s.items); return `${v.tiles.length ? `<div class="vitals">${v.tiles.map((t) => `<div class="vital ${t.flag}"><svg viewBox="0 0 24 24"><path d="${t.icon}"/></svg><span>${t.label}</span><b>${esc(t.val)}<small>${t.unit}</small></b><em>${t.flag === 'ok' ? 'normal' : t.flag}</em></div>`).join('')}</div>` : ''}<div class="findings">${v.rest.map((x) => `<span>${esc(x)}</span>`).join('')}</div>`; }
  if (s.key === 'reports') return reportsHTML(s.items);
  if (s.key === 'imaging') return imagingHTML(s.items, imgs);
  if (s.key === 'treatment') return `<ol class="cs-flow">${s.items.map((x, i) => `<li><span>${i + 1}</span>${esc(x)}</li>`).join('')}</ol>`;
  if (s.key === 'recovery') return `<ol class="cs-time">${s.items.map((x) => { const m = x.match(WHEN); return `<li><b>${m ? esc(m[1]) : '•'}</b><span>${esc(x)}</span></li>`; }).join('')}</ol>`;
  if (s.key === 'learning_points') return `<div class="stickies">${s.items.map((x, i) => `<div style="--r:${((i % 3) - 1) * 0.6}deg">${esc(x)}</div>`).join('')}</div>`;
  if (s.key === 'diagnosis') return `<div class="dxbox"><b>${esc(s.items[0] || '')}</b>${s.items.slice(1).map((x) => `<p>${esc(x)}</p>`).join('')}</div>`;
  return `<div class="hx">${s.items.map((x, i) => `<div><span>${i + 1}</span>${esc(x)}</div>`).join('')}</div>`;
}
async function openCase(id) {
  let c;
  try { c = await getJSON('/api/cases/' + id); } catch (e) { toast(e.message, true); return; }
  if (!awake) await wake(false);
  interrupt(); stopRecorder(); hideOverlays();
  modNow = null; caseNow = c; topicNow = c;                       // the shared handlers (image zoom, check-yourself marking) read topicNow
  const k = c.content, stages = (caseMeta?.stages || []).filter(([key]) => (k[key] || []).length);
  caseSteps = [...stages.map(([key, label]) => ({ key, label: key === 'reports' ? 'Reports' : label, items: k[key] })), ...(k.outcome ? [{ key: 'outcome', label: 'Outcome', items: [k.outcome] }] : [])];
  caseAt = 0;
  navTo('learn'); showBoard(true); renderPages([], 0);
  $$('#rail [data-nav]').forEach((b) => b.classList.toggle('on', b.dataset.nav === 'cases'));
  $('#topic-view').hidden = false; $('#stage').classList.add('reading');
  const imgs = c.image_rows.length ? `<div class="tv-imgs">${c.image_rows.map((im, i) => `<figure data-tvimg="${i}"><img src="/library/${esc(im.file)}" alt="${esc(im.topic)}"><figcaption>${esc(im.topic)} · teaching image</figcaption></figure>`).join('')}</div>` : '';
  const who = (k.patient || '').match(/(\d{1,3})[- ]year[- ]old\s+(\w+)/i);
  $('#topic-view').innerHTML = `
    <div class="tv-head"><div><div class="tv-sub"><a href="#" data-casesback>Solve case</a> › ${esc(c.speciality || 'General')}</div><h2>${esc(c.title)}</h2></div></div>
    <div class="cs-layout"><div class="cs-main">
      <div class="cs-modes"><div class="seg"><button data-cs="all">Full case</button><button data-cs="step">Step by step</button></div><button class="small" data-cs="listen">Listen to the summary</button></div>
      <div class="cs-stages">${caseSteps.map((s, i) => `<section class="cs-stage k-${s.key}" data-i="${i}"><h3><span>${i + 1}</span>${esc(s.label)}</h3>${stageHTML(s, imgs)}</section>`).join('')}</div>
      <div class="cs-next"><span id="cs-think" class="muted"></span><button class="primary" data-cs="next"></button></div>
      <section class="cs-extra" id="cs-glance"><h3>At a glance</h3><p class="muted">Preparing a summary of this case…</p></section>
      <section class="cs-extra" id="cs-more" hidden><h3>More pictures</h3><div class="cs-pics" id="cs-pics"></div></section>
    </div>
    <aside class="cs-file"><div class="cs-pt"><div class="cs-who">${who ? `<b>${who[1]}<small>y</small></b><span>${esc(who[2])}</span>` : '<span>Patient</span>'}</div><p class="pt">${esc(k.patient || '')}</p></div>
      <p class="dx" id="cs-dx">Diagnosis: <b>${esc(c.disease || '')}</b></p><p class="abs" id="cs-abs">${esc(k.abstract || '')}</p>
      <ol class="cs-track">${caseSteps.map((s, i) => `<li data-cs-go="${i}"><span>${i + 1}</span>${esc(s.label)}</li>`).join('')}</ol></aside></div>
    ${c.mcq_rows?.length ? `<div class="cs-after"><p class="tv-h">Check yourself · exam questions on ${esc(c.disease)}</p><div class="tv-mcqs">${c.mcq_rows.map((q, i) => `<div class="tv-mcq" data-q="${i}"><p><span class="n">Q${i + 1}</span>${esc(q.stem)}</p><div class="opts2">${q.options.map(([o, v]) => `<button data-opt="${esc(o)}"><b>${esc(o)}</b>${esc(v)}</button>`).join('')}</div><div class="why" hidden></div></div>`).join('')}</div></div>` : ''}`;
  $('#topic-view').scrollTop = 0;
  $('#heard').textContent = ''; $('#said').textContent = ''; $('#cites').innerHTML = '';
  caseMode('all');          // the whole analysis is shown; step-by-step is a choice, not the default
  glance(c.id);
}
const THINK = { history: 'Before you go on: what would you look for on examination?', examination: 'Which tests would you order first?', reports: 'What imaging would settle it?', imaging: 'Commit to a diagnosis, then reveal it.',
  diagnosis: 'How would you treat this patient? Decide the first three steps.', treatment: 'What course do you expect?', recovery: 'How did the patient do?' };
function caseMode(mode, at = 0) {
  const v = $('#topic-view');
  v.dataset.mode = mode; caseAt = mode === 'all' ? caseSteps.length - 1 : at;
  const dxAt = caseSteps.findIndex((s) => s.key === 'diagnosis');
  $$('.cs-stage', v).forEach((s) => s.classList.toggle('locked', +s.dataset.i > caseAt));
  $$('.cs-track li', v).forEach((s, i) => { s.classList.toggle('done', i < caseAt); s.classList.toggle('on', i === caseAt); });
  { const veil = mode === 'step' && dxAt >= 0 && caseAt < dxAt; $('#cs-dx').classList.toggle('veiled', veil); $('#cs-abs').hidden = veil; }
  $$('.cs-modes .seg button', v).forEach((b) => b.classList.toggle('on', b.dataset.cs === mode));
  const last = caseAt >= caseSteps.length - 1, cur = caseSteps[caseAt];
  $('.cs-next', v).hidden = last;
  $('.cs-after', v)?.toggleAttribute('hidden', !last);
  if (!last) { $('#cs-think').textContent = THINK[cur.key] || ''; $('[data-cs="next"]', v).textContent = `Reveal ${caseSteps[caseAt + 1].label.toLowerCase()} →`; }
  if (mode === 'step' && at > 0) $(`.cs-stage[data-i="${caseAt}"]`, v)?.scrollIntoView({ behavior: 'smooth', block: 'center' });
}
$('#topic-view').addEventListener('click', (e) => {
  if (!caseNow || topicNow !== caseNow) return;
  const go = e.target.closest('[data-cs-go]'); if (go && +go.dataset.csGo <= caseAt) return $(`.cs-stage[data-i="${go.dataset.csGo}"]`).scrollIntoView({ behavior: 'smooth', block: 'center' });
  const act = e.target.closest('[data-cs]')?.dataset.cs;
  if (act === 'step') caseMode('step', 0);
  if (act === 'all') caseMode('all');
  if (act === 'next') { caseMode('step', caseAt + 1); if (caseSteps[caseAt].key === 'diagnosis') avatar.cheer(); }
  if (act === 'listen') { interrupt(); setPhase('speaking'); speaker.streaming = true; speaker.say(`${caseNow.title}. ${caseNow.content.patient || ''}. ${caseNow.content.abstract || ''}`); speaker.streaming = false; if (!speaker.busy) speaker.finish(); }
});

// ---- three columns: collapsible rail | content | continuous chat. Built once from the existing pieces.
{
  const col = document.createElement('aside');
  col.id = 'chatcol'; col.setAttribute('aria-label', 'Chat with the tutor');
  col.innerHTML = `<header id="chat-head"><div class="who"><strong>Ask your tutor</strong><span>One continuous conversation. Follow-up questions stay on what you have open.</span></div></header><div id="chat-foot"></div>`;
  $('#app').append(col);
  $('#chat-head').append($('#avatar-wrap'));
  $('.who', col).after($('#new-chat'));
  $('#new-chat').textContent = 'New chat';
  col.insertBefore(chat, $('#chat-foot'));
  $('#chat-foot').append($('#starters'), $('#ask'), $('.opts'));
  $('#rail [data-nav="chat"]')?.remove();
  chat.innerHTML = '<div class="empty" id="chat-empty"><img class="home-logo home-only" src="/static/doctutorials-logo.png" alt="DocTutorials"><div class="home-avatar home-only"></div><p class="dock-only"><strong>Ask anything.</strong></p><p class="dock-only">Open a topic, case or image in the middle and ask follow-up questions here. They are answered from what you have open.</p></div>';
  $('#being').insertAdjacentHTML('afterbegin', '<div class="hero"><h1>What shall we study today, doctor?</h1><p>Pick a section below, or ask in the chat on the right.</p></div>');
  const ICON = { rail: '<svg viewBox="0 0 24 24"><rect x="3.5" y="4.5" width="17" height="15" rx="3"/><path d="M9.5 4.5v15"/></svg>', chat: '<svg viewBox="0 0 24 24"><rect x="3.5" y="4.5" width="17" height="15" rx="3"/><path d="M14.5 4.5v15"/></svg>' };
  const side = (id, cls, key, title, icon, host, label) => {
    const b = document.createElement('button');
    b.id = id; b.type = 'button'; b.className = 'panel-btn'; b.title = title; b.setAttribute('aria-label', title);
    b.innerHTML = ICON[icon] + `<span>${label}</span>`;
    const set = (off) => { $('#app').classList.toggle(cls, off); b.setAttribute('aria-pressed', String(!off)); prefs.set(key, off ? '1' : '0'); };
    b.addEventListener('click', () => set(!$('#app').classList.contains(cls)));
    host(b);
    set(prefs.get(key) === '1');
  };
  side('rail-toggle', 'rail-off', 'rail-off', 'Show or hide the menu on the left', 'rail', (b) => $('.appbar').prepend(b), 'Menu');
  side('chat-toggle', 'chat-off', 'chat-off', 'Show or hide the chat on the right', 'chat', (b) => $('.appbar-right').append(b), 'Chat');
  input.placeholder = 'Ask a question…';
}

// ---- processing status: every real step is listed in the waiting bubble with the time it took
setInterval(() => { const li = $('#chat .msg.pending .steps li:last-child:not(.done)'); if (li) $('i', li).textContent = Math.round((performance.now() - +li.dataset.at) / 1000) + ' s'; }, 500);

// ---- the MBBS syllabus: year > subject > topic, with what exists for each
let sylData = null, sylPhase = '';
async function loadSyllabus() {
  try { sylData = await getJSON('/api/syllabus?course=' + encodeURIComponent(prefs.get('course') || 'mbbs')); } catch (e) { return toast(e.message, true); }
  if (!sylData.phases.some((p) => p.id === sylPhase)) sylPhase = prefs.get('year') || sylData.phases[0]?.id || '';
  $('#v-syllabus h2').textContent = (sylData.course?.name || '') + ' syllabus';
  renderSyllabus();
}
function renderSyllabus() {
  const ph = sylData.phases.find((p) => p.id === sylPhase) || sylData.phases[0];
  if (!ph) return;
  $('#syl-years').innerHTML = sylData.phases.map((p) => `<button class="${p.id === ph.id ? 'on' : ''}" data-phase="${p.id}"><b>${esc(p.year)}</b><small>${esc(p.name)} · ${p.subjects.map((s) => esc(s.name)).slice(0, 3).join(', ')}${p.subjects.length > 3 ? '…' : ''}</small></button>`).join('');
  $('#syl-body').innerHTML = ph.subjects.map((s) => `<details class="syl-sub" ${ph.subjects.length <= 4 ? 'open' : ''}><summary><b>${esc(s.name)}</b><span class="prog"><i style="width:${Math.round((s.covered / Math.max(1, s.topics.length)) * 100)}%"></i></span><small>${s.covered} of ${s.topics.length} topics have content</small></summary>
    <div class="syl-topics">${s.topics.map((t) => `${((pub) => `<button data-syl="${esc(t.name)}" data-subject="${esc(s.name)}" ${pub.length ? 'data-mods="1"' : ''} ${t.validated.length ? `data-id="${t.validated[0].id}"` : ''} class="${t.validated.length || pub.length ? 'has' : ''}"><span class="st-h"><span class="dot"></span><b>${esc(t.name)}</b></span>
      <em>${pub.length ? `${pub.filter((x) => modDone(x.id)).length} of ${pub.length} modules done` : t.validated.length ? `${t.validated.length} validated note${t.validated.length === 1 ? '' : 's'}` : t.subtopics.length ? `${t.subtopics.length} subtopics planned` : 'notes awaited'}${t.images ? ` · ${t.images} image${t.images === 1 ? '' : 's'}` : ''}</em></button>`)(t.subtopics.filter((x) => x.status === 'published'))}`).join('')}</div></details>`).join('');
  // topics with nothing yet go behind one quiet line, so the page shows what a student can study today
  for (const box of $$('#syl-body .syl-topics')) {
    const empty = [...box.children].filter((b) => !b.classList.contains('has'));
    if (!empty.length) continue;
    const more = document.createElement('details'); more.className = 'syl-more';
    more.innerHTML = `<summary>${empty.length} topic${empty.length === 1 ? '' : 's'} coming soon</summary><div class="syl-topics"></div>`;
    empty.forEach((b) => $('.syl-topics', more).append(b)); box.after(more);
  }
}
$('#syl-years').addEventListener('click', (e) => { const b = e.target.closest('[data-phase]'); if (b) { sylPhase = b.dataset.phase; renderSyllabus(); } });
$('#syl-body').addEventListener('click', (e) => {
  const b = e.target.closest('[data-syl]');
  if (!b) return;
  if (b.dataset.mods) return openModule(b.dataset.subject, b.dataset.syl);
  if (b.dataset.id) return openTopic(+b.dataset.id);
  navTo('learn'); ask(b.dataset.syl);
});

// ---- course: chosen before anything else, and it decides what the home screen leads with
const COURSES = {
  mbbs: { label: 'MBBS', hero: 'Your MBBS syllabus, one topic at a time.', sub: 'Open your year in the syllabus, or ask in the chat on the right.', order: ['syllabus', 'library', 'formulas', 'cases', 'exam', 'upload', 'spotter'] },
  neetpg: { label: 'NEET PG', hero: 'High-yield revision and real exam questions.', sub: 'Practise questions solved to the answer key, or ask in the chat on the right.', order: ['exam', 'spotter', 'formulas', 'library', 'syllabus', 'cases', 'upload'] },
  residency: { label: 'Residency', hero: 'Solve case, speciality by speciality.', sub: 'Work through real cases, or ask in the chat on the right.', order: ['cases', 'library', 'upload', 'formulas', 'exam', 'syllabus', 'spotter'] },
};
const PREVIEW = +new URLSearchParams(location.search).get('preview') || 0;          // an admin previewing a draft module
let courseList = [];
const GENERIC_ORDER = ['syllabus', 'library', 'formulas', 'exam', 'cases', 'upload', 'spotter'];
function conf(slug) {
  const c = courseList.find((x) => x.slug === slug);
  if (!c) return null;
  const base = COURSES[slug] || {};
  return { label: c.name, hero: base.hero || `Your ${c.name} course, one topic at a time.`, sub: base.sub || (c.blurb ? c.blurb + ' Ask in the chat on the right.' : 'Open the syllabus, or ask in the chat on the right.'), order: base.order || GENERIC_ORDER, years: c.years };
}
function buildCourseDialog() {
  const cap = '<svg viewBox="0 0 24 24"><path d="M3 8.5 12 4l9 4.5-9 4.5Z"/><path d="M7 11v5c1.5 1.4 3.2 2 5 2s3.5-.6 5-2v-5"/></svg>';
  $('#course .course-grid').innerHTML = courseList.map((c, i) => c.years.length > 1
    ? `<div class="course-card c${(i % 3) + 1}">${cap}<b>${esc(c.name)}</b><span>${esc(c.blurb || '')}</span><div class="years">${c.years.map((y) => `<button data-course="${c.slug}" data-year="${y.id}">${esc(y.year)}</button>`).join('')}</div></div>`
    : `<button class="course-card c${(i % 3) + 1}" data-course="${c.slug}" data-year="${c.years[0]?.id || ''}">${cap}<b>${esc(c.name)}</b><span>${esc(c.blurb || '')}</span></button>`).join('');
}
function applyCourse() {
  const c = conf(prefs.get('course'));
  if (!c) { if (!PREVIEW && courseList.length && !$('#course').open) $('#course').showModal(); return; }
  document.body.dataset.course = prefs.get('course');
  $('.hero h1').textContent = 'What would you like to learn today?'; $('.hero p').textContent = 'Ask anything in the chat, or ask the tutor to draw and explain a topic on the board.';
  $$('#modes [data-mode]').forEach((b) => { const i = c.order.indexOf(b.dataset.mode); b.style.order = i; b.hidden = i > 5; });
  const yr = c.years.length > 1 ? c.years.find((y) => y.id === prefs.get('year'))?.year : '';
  $('#course-chip').textContent = c.label + (yr ? ' · ' + yr : '');
  $('#modes [data-mode="syllabus"] b').textContent = c.label + ' syllabus';
  sylPhase = prefs.get('year') || '';
}
$('#course').addEventListener('click', (e) => {
  const b = e.target.closest('[data-course]');
  if (!b) return;
  prefs.set('course', b.dataset.course);
  prefs.set('year', b.dataset.year || '');
  $('#course').close(); applyCourse();
  navTo('path');          // after choosing a course the student lands on their learning dashboard, not on the chat
});
$('#course').addEventListener('cancel', (e) => { if (!conf(prefs.get('course'))) e.preventDefault(); });
$('#course-chip').addEventListener('click', () => $('#course').showModal());
getJSON('/api/courses').then((l) => { courseList = l; buildCourseDialog(); applyCourse(); }).catch((e) => console.error('course chooser', e));
document.fonts?.load('20px "Patrick Hand"');

// ---- study modules: a topic's subtopics, studied one after the next; images carry numbered annotation pins
let modNow = null;                              // { subject, topic, list, at, sub }
const modDone = (id) => prefs.get('mod-' + id) === '1';
async function openModule(subject, topic, startId = 0, preview = false, courseSlug = '') {
  let list;
  const q = `course=${encodeURIComponent(courseSlug || prefs.get('course') || '')}&subject=${encodeURIComponent(subject)}&topic=${encodeURIComponent(topic)}`;
  try { list = preview ? (await getJSON('/api/admin/modules?' + q)).filter((s) => s.n > 0) : await getJSON('/api/modules?' + q); } catch (e) { return toast(e.message, true); }
  if (!list.length) return false;
  if (!awake) await wake(false);
  interrupt(); stopRecorder(); hideOverlays();
  topicNow = null; caseNow = null;
  let at = list.findIndex((s) => s.id === startId);
  if (at < 0) at = Math.max(0, list.findIndex((s) => !modDone(s.id)));           // resume at the first module not yet completed
  modNow = { subject, topic, list, at, sub: null, preview };
  navTo('learn'); showBoard(true); renderPages([], 0);
  $('#topic-view').hidden = false; $('#stage').classList.add('reading'); $('#topic-view').dataset.mode = 'module';
  $('#heard').textContent = ''; $('#said').textContent = ''; $('#cites').innerHTML = '';
  await showModule(at);
  return true;
}
// ---- visuals: pictures, flowcharts, mind maps and clips are gathered into one section; open one, or compare several side by side
const VTYPE = { image: 'Picture', diagram: 'Flowchart', video: 'Video' };
const vtype = (b) => (b.kind === 'diagram' ? (b.type === 'mind' ? 'Mind map' : 'Flowchart') : VTYPE[b.kind]);
const vtitle = (b) => noSrc(b.title || b.caption) || vtype(b);
const short = (s, n) => (s.length > n ? s.slice(0, n).replace(/\s+\S*$/, '') + '…' : s);
function visCard(b, i) {
  const thumb = b.kind === 'image' ? `<img src="/media/${esc(b.file)}" alt="" loading="lazy">` : b.kind === 'video' ? `<video src="/media/${esc(b.file)}#t=0.5" preload="metadata" muted></video>` : renderDiagram(b);
  return `<div class="vcard" data-v="${i}"><label class="vsel" title="Select to compare"><input type="checkbox" data-vsel="${i}" aria-label="Select ${esc(vtitle(b))}"></label><button class="vthumb" data-vopen="${i}" aria-label="Open ${esc(vtitle(b))}">${thumb}</button>
    <div class="vcap"><span class="vtype">${vtype(b)}${b.kind === 'image' && (b.annotations || []).length ? ` · ${b.annotations.length} parts` : ''}</span><b>${esc(short(vtitle(b), 62))}</b></div></div>`;
}
function visSection(list) {
  if (!list.length) return '';
  const n = (f) => list.filter(f).length, bits = [n((x) => x.b.kind === 'image') && `${n((x) => x.b.kind === 'image')} picture${n((x) => x.b.kind === 'image') === 1 ? '' : 's'}`, n((x) => x.b.kind === 'diagram') && `${n((x) => x.b.kind === 'diagram')} flowchart/mind map${n((x) => x.b.kind === 'diagram') === 1 ? '' : 's'}`, n((x) => x.b.kind === 'video') && `${n((x) => x.b.kind === 'video')} video`].filter(Boolean);
  return `<section class="vis"><div class="vis-head"><h3>Visuals <small>${bits.join(' · ')}</small></h3><span class="vtools">${list.length > 1 ? `<label class="vall"><input type="checkbox" data-vall> Select all</label><button class="small primary" data-vcmp disabled>View side by side</button>` : ''}</span></div><div class="vgrid">${list.map((x) => visCard(x.b, x.i)).join('')}</div></section>`;
}
function vdlg() {
  let d = $('#vdlg');
  if (!d) {
    document.body.insertAdjacentHTML('beforeend', '<dialog id="vdlg" class="vdlg"><div class="vd-head"><b id="vd-title"></b><span id="vd-sub"></span><button id="vd-close" class="small">Close</button></div><div id="vd-body"></div></dialog>');
    d = $('#vdlg');
    $('#vd-close').addEventListener('click', () => d.close());
    d.addEventListener('click', (e) => { if (e.target === d) d.close(); });
    $('#vd-body').addEventListener('click', (e) => {          // pins and the "test yourself" mode inside the viewer
      const fig = e.target.closest('.mod-fig'); if (!fig) return;
      const test = e.target.closest('[data-test]'), pin = e.target.closest('[data-pin]');
      if (test) { const on = fig.classList.toggle('testing'); test.textContent = on ? 'Show all names' : 'Test yourself'; $$('li', fig).forEach((li) => li.classList.remove('shown', 'hot')); return; }
      if (pin) { const k = pin.dataset.pin; $$('[data-pin]', fig).forEach((x) => x.classList.toggle('hot', x.dataset.pin === k)); const li = $(`li[data-pin="${k}"]`, fig); li.classList.add('shown'); li.scrollIntoView({ block: 'nearest', behavior: 'smooth' }); }
    });
  }
  return d;
}
function visBody(b, i) { return b.kind === 'image' ? pinFigure(b, i, false) : b.kind === 'diagram' ? `<div class="dg">${renderDiagram(b)}</div>` : `<video controls preload="metadata" src="/media/${esc(b.file)}"></video>`; }
function openVisuals(ids) {
  const d = vdlg(), blocks = modNow.sub.blocks;
  $('#vd-title').textContent = ids.length === 1 ? vtitle(blocks[ids[0]]) : `Comparing ${ids.length} visuals`;
  $('#vd-sub').textContent = ids.length === 1 ? vtype(blocks[ids[0]]) : 'side by side';
  $('#vd-body').className = ids.length === 1 ? 'single' : 'compare';
  $('#vd-body').innerHTML = ids.length === 1 ? visBody(blocks[ids[0]], ids[0])
    : ids.map((i) => `<div class="cpanel"><div class="cph"><span class="vtype">${vtype(blocks[i])}</span><b>${esc(short(vtitle(blocks[i]), 90))}</b></div><div class="cbody">${visBody(blocks[i], i)}</div></div>`).join('');
  if (!d.open) d.showModal();
}
const SRC_RE = /\s*\(([^()]*(?:fig\.|Gray|Wikimedia|Commons|CC BY|licen[cs]e|\u00a9|Wellcome)[^()]*)\)\.?\s*$/i;
const noSrc = (s) => String(s || '').replace(SRC_RE, '').trim();
const srcOf = (b) => [(String(b.caption || '').match(SRC_RE) || [])[1], b.credit].filter(Boolean).join(' · ');
function pinFigure(b, i, zoom = true) {
  const pins = b.annotations || [];
  return `<div class="mod-fig ${pins.length ? '' : 'plain'}" data-fig="${i}"><div class="pic"><img src="/media/${esc(b.file)}" alt="${esc(b.caption)}" ${zoom ? `data-zoom="${i}"` : ''}>${pins.map((p, k) => `<button class="apin" data-pin="${k}" style="left:${p.x}%;top:${p.y}%" aria-label="${k + 1}: ${esc(p.label)}">${k + 1}</button>`).join('')}</div>
    <div class="legend">${zoom && b.caption ? `<p class="cap">${esc(noSrc(b.caption))}</p>` : ''}${pins.length ? `<div class="lg-head"><b>${pins.length} structures</b><button class="small" data-test="${i}">Test yourself</button></div><ol>${pins.map((p, k) => `<li data-pin="${k}"><span>${k + 1}</span><div><b>${esc(p.label)}</b>${p.note ? `<small>${esc(p.note)}</small>` : ''}</div></li>`).join('')}</ol>` : ''}${!zoom && (srcOf(b) || b.source_url) ? `<details class="src"><summary>Source</summary><p>${esc(srcOf(b))}${b.source_url ? ` <a href="${esc(b.source_url)}" target="_blank" rel="noopener">link</a>` : ''}</p></details>` : ''}</div></div>`;
}
async function showModule(at) {
  const m = modNow, v = $('#topic-view');
  let sub;
  try { sub = await getJSON('/api/modules/' + m.list[at].id + (m.preview ? '?preview=1' : '')); } catch (e) { return toast(e.message, true); }
  m.at = at; m.sub = sub;
  const done = m.list.filter((s) => modDone(s.id)).length, next = m.list[at + 1];
  let qn = 0;
  v.innerHTML = `
    <div class="tv-head"><div><div class="tv-sub">${esc(m.subject)} › ${esc(m.topic)}</div><h2>${esc(sub.name)}</h2></div></div>
    ${showAsBar()}
    ${m.preview ? `<p class="pv-banner"><b>Preview.</b> This is exactly what a student sees. ${sub.status === 'published' ? 'It is published.' : 'It is a draft: students cannot see it until you publish it.'}</p>` : ''}
    <ol class="mod-track">${m.list.map((s, i) => `<li class="${i === at ? 'on' : ''} ${modDone(s.id) ? 'done' : ''}" data-mod-go="${i}" title="${esc(s.name)}"><span>${modDone(s.id) ? '✓' : i + 1}</span>${esc(s.name)}</li>`).join('')}</ol>
    <div class="mod-prog"><i style="width:${Math.round((done / m.list.length) * 100)}%"></i></div><p class="mod-count">Module ${at + 1} of ${m.list.length} · ${done} completed</p>
    <div class="mod-body">${(() => { const parts = sub.blocks.map((b, i) => {
      if (b.kind === 'text') return /simple words/i.test(b.title) ? `<div class="tv-simple"><small>${esc(b.title)}</small>${esc(b.body)}</div>` : `<section class="mod-text ${/high.?yield/i.test(b.title) ? 'hy' : /clinical/i.test(b.title) ? 'clin' : ''}">${b.title ? `<h3>${esc(b.title)}</h3>` : ''}<div class="answer">${md(b.body)}</div></section>`;
      if (['image', 'diagram', 'video'].includes(b.kind)) return '';           // shown together in the Visuals section
      qn++;
      return b.type === 'mcq' ? `<div class="tv-mcq" data-mq="${i}"><p><span class="n">Q${qn}</span>${esc(b.q)}</p><div class="opts2">${b.options.map((o, k) => `<button data-mopt="${k}"><b>${'ABCDEF'[k]}</b>${esc(o)}</button>`).join('')}</div><div class="why" hidden></div></div>`
        : `<div class="tv-mcq short" data-mq="${i}"><p><span class="n">Q${qn}</span>${esc(b.q)}</p><button class="small" data-reveal="${i}">Show the answer</button><div class="why" hidden>${esc(b.a)}</div></div>`;
    }); const vis = visSection(sub.blocks.map((b, i) => ({ b, i })).filter((x) => ['image', 'diagram', 'video'].includes(x.b.kind))), at0 = sub.blocks.findIndex((b) => b.kind === 'text' && /simple words/i.test(b.title)); parts.splice(at0 + 1, 0, vis); return parts.join(''); })()}</div>
    <div class="cs-next"><span>${modDone(sub.id) ? 'You have completed this module.' : 'Finished reading and answered the questions?'}</span>
      <span class="mod-nav">${at ? '<button data-mod="prev">← Previous</button>' : ''}<button class="primary" data-mod="done">${next ? `Complete and go to: ${esc(next.name)} →` : 'Complete the topic ✓'}</button></span></div>`;
  v.scrollTop = 0;
}
$('#topic-view').addEventListener('change', (e) => {
  if (!modNow || $('#topic-view').dataset.mode !== 'module') return;
  const v = $('#topic-view');
  if (e.target.matches('[data-vall]')) $$('[data-vsel]', v).forEach((c) => (c.checked = e.target.checked));
  const ticked = $$('[data-vsel]', v).filter((c) => c.checked);
  $$('.vcard', v).forEach((c) => c.classList.toggle('picked', $('[data-vsel]', c).checked));
  const btn = $('[data-vcmp]', v); if (btn) { btn.disabled = ticked.length < 2; btn.textContent = ticked.length > 1 ? `View ${ticked.length} side by side` : 'View side by side'; }
});
$('#topic-view').addEventListener('click', (e) => {
  if (!modNow || $('#topic-view').dataset.mode !== 'module') return;
  const vo = e.target.closest('[data-vopen]'); if (vo) return openVisuals([+vo.dataset.vopen]);
  if (e.target.closest('[data-vcmp]')) { const ids = $$('[data-vsel]', $('#topic-view')).filter((c) => c.checked).map((c) => +c.dataset.vsel); if (ids.length > 1) openVisuals(ids); return; }
  const t = e.target, m = modNow;
  const go = t.closest('[data-mod-go]'); if (go) return showModule(+go.dataset.modGo);
  const fig = t.closest('.mod-fig');
  if (fig) {
    const b = m.sub.blocks[+fig.dataset.fig], pin = t.closest('[data-pin]');
    if (t.dataset.test !== undefined) { const on = fig.classList.toggle('testing'); t.textContent = on ? 'Show all names' : 'Test yourself'; $$('li', fig).forEach((li) => li.classList.remove('shown', 'hot')); return; }
    if (pin) { const k = pin.dataset.pin; $$('[data-pin]', fig).forEach((x) => x.classList.toggle('hot', x.dataset.pin === k)); const li = $(`li[data-pin="${k}"]`, fig); li.classList.add('shown'); li.scrollIntoView({ block: 'nearest', behavior: 'smooth' }); return; }
    if (t.dataset.zoom !== undefined) { $('#lightbox img').src = '/media/' + b.file; $('#lightbox p').textContent = noSrc(b.caption); return $('#lightbox').showModal(); }
    return;
  }
  const box = t.closest('[data-mq]');
  if (box) {
    const b = m.sub.blocks[+box.dataset.mq], opt = t.closest('[data-mopt]');
    if (t.dataset.reveal !== undefined) { $('.why', box).hidden = false; t.remove(); return; }
    if (opt && !box.classList.contains('done')) {
      box.classList.add('done');
      $$('[data-mopt]', box).forEach((x) => { x.disabled = true; if (+x.dataset.mopt === b.answer) x.classList.add('right'); else if (x === opt) x.classList.add('wrong'); });
      const ok = +opt.dataset.mopt === b.answer, why = $('.why', box);
      why.hidden = false; why.innerHTML = `<strong>${ok ? 'Correct.' : 'Not quite. The answer is ' + 'ABCDEF'[b.answer] + '.'}</strong> ${esc(b.explain || '')}`;
      if (ok) avatar.cheer();
    }
    return;
  }
  const act = t.closest('[data-mod]')?.dataset.mod;
  if (act === 'prev') return showModule(m.at - 1);
  if (act === 'done') {
    prefs.set('mod-' + m.sub.id, '1'); avatar.cheer();
    if (m.list[m.at + 1]) return showModule(m.at + 1);
    toast(`${m.topic} completed. Well done.`); navTo('syllabus');
  }
});

// ---- the chat always starts open; if it is closed, a clear button brings it back
{
  if ($('#app').classList.contains('chat-off')) $('#chat-toggle').click();
  const fab = document.createElement('button');
  fab.id = 'chat-fab'; fab.type = 'button';
  fab.innerHTML = '<svg viewBox="0 0 24 24"><path d="M5 6h14v10H10l-4 3v-3H5Z"/></svg>Ask your tutor';
  fab.addEventListener('click', () => { $('#chat-toggle').click(); input.focus(); });
  $('#app').append(fab);
}

// ---- an admin opens /?preview=ID to see a draft module as students will
if (PREVIEW) getJSON('/api/modules/' + PREVIEW + '?preview=1').then((s) => openModule(s.subject, s.topic, PREVIEW, true, s.course)).catch((e) => toast(e.message, true));

// ---- transform information: the same content as a mind map, flowchart, table or pictures, drawn live as it is written
const VIZ = { board: 'Board', mind: 'Mind map', flow: 'Flowchart', table: 'Table', pics: 'Pictures' };
const vizKind = (m) => (/mind ?map|concept map|माइंड/i.test(m) ? 'mind' : /compar|differen|versus|\bvs\b|table|tabulat|तुलना|अंतर/i.test(m) ? 'table' : /flow ?chart|algorithm|pathway|फ्लो/i.test(m) ? 'flow' : 'board');
function vizTopic(m) {
  const between = m.match(/(?:between|compare)\s+(.+)/i);
  const t = (between ? between[1] : m.replace(/\b(please|make|draw|create|show|give|me|us|a|an|the|of|for|on|about|mind ?maps?|concept maps?|flow ?charts?|algorithm|table|tabulate|diagram|sketch|comparison|explain|classification|classify|on the board|the board|board|blackboard|whiteboard|with a drawing|draw\w*|by|can|could|would|you|tell|teach|explain it)\b/gi, ' ')).replace(/[?.!]/g, ' ').replace(/\s+/g, ' ').trim();
  return t.length > 2 ? t : m;
}
let vz = null;
function currentBack() {
  const v = $('#topic-view'); if (v.hidden) return null;
  if (v.dataset.mode === 'viz') return vz?.back || null;
  if (v.dataset.mode === 'module' && modNow) { const at = modNow.at; return () => { v.dataset.mode = 'module'; v.hidden = false; showModule(at); }; }
  if (caseNow && topicNow === caseNow) { const id = caseNow.id; return () => openCase(id); }
  if (topicNow) { const id = topicNow.id; return () => openTopic(id, { speak: false }); }
  return null;
}
function tableHTML(lines, fresh = Infinity) {
  const rows = lines.map((l) => l.split('|').map((c) => c.trim())).filter((r) => r.length > 1 && !r.every((c) => /^[-: ]*$/.test(c)));
  if (!rows.length) return '';
  const [head, ...all] = rows, body = all.filter((r) => !r.every((c, k) => c.toLowerCase() === (head[k] || '').toLowerCase()));      // the model sometimes repeats the heading as a row
  return `<table class="viz-table"><thead><tr>${head.map((h) => `<th>${esc(h)}</th>`).join('')}</tr></thead><tbody>${body.map((r, i) => `<tr class="${i >= fresh ? 'fresh' : ''}">${head.map((_, k) => `<td>${esc(r[k] ?? '')}</td>`).join('')}</tr>`).join('')}</tbody></table>`;
}
function drawViz(kind, lines, fresh, st = $('#viz-stage'), sketch = false) {
  if (!st) return 0;
  const n = kind === 'table' ? Math.max(0, lines.filter((l) => l.includes('|')).length - 1) : nodeCount(lines.join('\n'), kind);
  st.innerHTML = kind === 'table' ? tableHTML(lines, fresh) : renderDiagram({ type: kind, text: lines.join('\n') }, { fresh, sketch, interactive: true, topic: vz?.title });
  return n;
}
async function openViz(kind, { title, context = '', back, moduleId: forModule, mode = null } = {}) {
    const prev = back === undefined ? currentBack() : back;
  if (!awake) await wake(false);
  vz?.ctl?.abort();
  const moduleId = forModule ?? ($('#topic-view').dataset.mode === 'module' && modNow?.sub ? modNow.sub.id : 0);
  vz = { title, context, kind, cache: {}, back: prev, ctl: null, moduleId, state: {}, mode };
  try { const own = JSON.parse(sessionStorage.getItem('my-jobs') || '[]'), k = (x) => `${x}|${moduleId}|${title}`; for (const x of ['board', 'mind', 'flow', 'table']) if (!own.includes(k(x))) own.push(k(x)); sessionStorage.setItem('my-jobs', JSON.stringify(own.slice(-60))); } catch {}
  fullPage(['board', 'mind', 'flow'].includes(kind)); pollStates();
  navTo('learn'); showBoard(true); renderPages([], 0);
  const v = $('#topic-view'); v.hidden = false; v.dataset.mode = 'viz'; $('#stage').classList.add('reading');
  v.innerHTML = `<div class="tv-head"><div><div class="tv-sub">Show as</div><h2>${esc(title.charAt(0).toUpperCase() + title.slice(1))}</h2></div></div>
    <div class="viz-bar"><div class="seg">${Object.entries(VIZ).map(([k, l]) => `<button data-vk="${k}" class="${k === kind ? 'on' : ''}">${l}<i class="vd" data-s=""></i></button>`).join('')}</div><span class="live" id="viz-live"></span><span class="vlegend"><i class="vd" data-s="running"></i>in progress <i class="vd" data-s="done"></i>done <i class="vd" data-s="stopped"></i>stopped</span><button class="small" data-vback>${prev ? '← Back' : 'Close'}</button></div>
    <div class="viz-stage" id="viz-stage"></div>
    <p class="ai-note" id="ai-note" hidden></p>`;
  if (mode?.kind === 'mcq' || mode?.kind === 'quiz') { $$('[data-vk]', v).forEach((b) => { if (b.dataset.vk !== 'board') b.remove(); }); const s = $('.tv-sub', v); if (s) s.textContent = mode.kind === 'quiz' ? 'Practice' : 'MCQ explained'; }
  else if (mode?.kind === 'essay') { const s = $('.tv-sub', v); if (s) s.textContent = 'Model answer'; }
  v.scrollTop = 0;
  bgJobs(); setTimeout(bgJobs, 1500);
  await runViz(kind);
}
async function runViz(kind) {
  const live = $('#viz-live'); if (!live || !vz) return;
  vz.kind = kind; fullPage(['board', 'mind', 'flow'].includes(kind)); $$('[data-vk]').forEach((b) => b.classList.toggle('on', b.dataset.vk === kind));
  vz.ctl?.abort();
  if (kind === 'board') return runBoard();
  if (kind === 'pics') { live.textContent = ''; vstate('pics', 'done'); return showPics(); }
  const count = (n) => `${n} ${kind === 'table' ? 'row' : 'box'}${n === 1 ? '' : kind === 'table' ? 's' : 'es'}`;
  if (vz.cache[kind]) { live.innerHTML = `${count(drawViz(kind, vz.cache[kind]))} · drawn`; vstate(kind, 'done'); return; }
  if (kind === 'table') { try { const m = await (await fetch('/api/diagrams/match?topic=' + encodeURIComponent(vz.title))).json(); if (m.match && vz.kind === 'table') { const rows = ['Part | What to know', ...m.parts.map((p) => `${p.name} | ${p.note || '-'}`)]; vz.cache.table = rows; live.innerHTML = `${count(drawViz('table', rows))} · from the diagram library`; vstate('table', 'done'); return; } } catch {} }
  vstate(kind, 'running');
  const ctl = vz.ctl = new AbortController(), lines = [], t0 = performance.now(), mine = vz;
  $('#viz-stage').innerHTML = '<div class="bd-load bd-load-pad" aria-live="polite"><div class="bd-load-top"><svg class="bd-ecg" viewBox="0 0 220 44" aria-hidden="true"><path d="M2 22h52l8-17 10 34 9-25 6 8h131" pathLength="1"/></svg><div class="bd-msgs"><span>Getting it ready…</span><span>Connecting the ideas…</span><span>Drawing it for you…</span></div></div><div class="bd-sk"><div><i></i><i></i><i></i></div><div><i></i><i></i><i></i></div><div><i></i><i></i><i></i></div></div></div>';
  live.innerHTML = '<span class="dot"></span>LIVE';
  let n = 0, finished = false, saved = false;
  const clock = setInterval(() => { if (!finished && $('#viz-live') === live) live.innerHTML = `<span class="dot"></span>LIVE · drawing · ${count(n)} · ${Math.round((performance.now() - t0) / 1000)} s`; }, 400);
  try {
    const r = await api('/api/visualize', { json: { kind, topic: vz.title, context: vz.context, course: prefs.get('course') || '', module_id: vz.moduleId || 0 }, signal: ctl.signal });
    const reader = r.body.getReader(), dec = new TextDecoder(); let buf = '';
    for (;;) {
      const { value, done } = await reader.read(); if (done) break;
      buf += dec.decode(value, { stream: true });
      let i;
      while ((i = buf.indexOf('\n')) >= 0) {
        const ev = JSON.parse(buf.slice(0, i) || '{}'); buf = buf.slice(i + 1);
        if (ev.type === 'cached') { saved = true; continue; }
        if (ev.type === 'start') aiNote(ev);
        if (ev.type === 'none') { $('#viz-stage').innerHTML = `<p class="viz-wait">${esc(ev.text)}</p>`; live.textContent = ''; finished = true; vstate(kind, 'stopped'); return; }
        if (ev.type === 'error') throw new Error(ev.text);
        if (ev.type === 'line') { lines.push(ev.text); const before = n; n = drawViz(kind, lines, before); if (n === before && kind !== 'table') n = before; }
      }
    }
    finished = true; mine.cache[kind] = lines; if (mine === vz) vstate(kind, lines.length < 3 ? 'stopped' : 'done');
    if (lines.length < 3) $('#viz-stage').innerHTML = '<p class="viz-wait">The tutor could not make a usable drawing from this. Try another format.</p>';
    live.innerHTML = saved ? `${count(n)} · saved copy, instant` : `${count(n)} · drawn in ${Math.round((performance.now() - t0) / 1000)} s`;
  } catch (e) { if (e.name !== 'AbortError') { $('#viz-stage').innerHTML = `<p class="viz-wait">${esc(e.message)}</p>`; live.textContent = ''; vstate(kind, 'stopped'); } finished = true; }
  finally { clearInterval(clock); }
}
async function showPics() {
  const st = $('#viz-stage'), q = vz.title; st.innerHTML = '<p class="viz-wait">Looking for pictures…</p>';
  let look = null; try { look = await getJSON('/api/lookup?q=' + encodeURIComponent(q) + '&course=' + encodeURIComponent(prefs.get('course') || '')); } catch {}
  let mod = null; if (look?.module) { try { mod = await getJSON('/api/modules/' + look.module.id); } catch {} }
  const own = (mod?.blocks || []).filter((b) => b.kind === 'image'), lib = look?.images || [];
  if (!$('#viz-stage') || vz.kind !== 'pics') return;
  st.innerHTML = own.length || lib.length ? `<div class="pgrid">${own.map((b, i) => `<button class="pcard" data-pown="${i}"><img src="/media/${esc(b.file)}" alt=""><span><b>${esc(b.caption || mod.name)}</b><small>${(b.annotations || []).length} labelled parts · open in the module</small></span></button>`).join('')}${lib.map((im, i) => `<button class="pcard" data-plib="${i}"><img src="/library/${esc(im.file)}" alt=""><span><b>${esc(im.topic)}</b><small>Image library</small></span></button>`).join('')}</div>` : '<p class="viz-wait">No verified pictures for this yet. The faculty have been told.</p>';
  vz.pics = { own, lib, mod };
}
function picLightbox(url, title, extra = '') { const d = vdlg(); $('#vd-title').textContent = title; $('#vd-sub').textContent = ''; $('#vd-body').className = 'single'; $('#vd-body').innerHTML = `<div class="plb"><img src="${esc(url)}" alt="${esc(title)}">${extra}</div>`; if (!d.open) d.showModal(); }
document.addEventListener('click', (e) => {
  const vk = e.target.closest('[data-vk]'); if (vk && vz) return runViz(vk.dataset.vk);
  if (e.target.closest('[data-vback]')) { vz?.ctl?.abort(); const b = vz?.back; vz = null; bgJobs(); if (b) return b(); hideOverlays(); return showBoard(false); }
  const po = e.target.closest('[data-pown]'); if (po && vz?.pics?.mod) { const b = vz.pics.own[+po.dataset.pown], m = vz.pics.mod; return picLightbox('/media/' + b.file, b.caption || m.name, (b.annotations || []).length ? `<p class="plb-parts"><b>Labelled parts:</b> ${(b.annotations || []).map((p) => esc(p.label)).join(' · ')}</p>` : ''); }
  const pl = e.target.closest('[data-plib]'); if (pl && vz?.pics) { const im = vz.pics.lib[+pl.dataset.plib]; return picLightbox('/library/' + im.file, im.topic, ''); }
  const br = e.target.closest('[data-bref]'); if (br && vz?.refs) { const im = vz.refs[+br.dataset.bref]; return picLightbox('/library/' + im.file, im.topic, ''); }
  const t = e.target.closest('[data-viz]'); if (!t) return;
  const bubble = t.closest('#chat .msg');
  if (bubble) return openViz(t.dataset.viz, { title: bubble.dataset.q || 'This answer', context: bubble.dataset.a || '' });
  const sc = screenContext(); if (!sc) return;
  const title = modNow?.sub?.name && $('#topic-view').dataset.mode === 'module' ? modNow.sub.name : topicNow?.title || 'This page';
  openViz(t.dataset.viz, { title, context: sc.text });
});
async function startViz(kind, message) {
    const topic = vizTopic(message), reading = !$('#topic-view').hidden && !$('#app').classList.contains('open');
  const context = reading ? screenContext()?.text || '' : '';
  addMsg('brain', `<div class="answer"><p>${kind === 'board' ? 'Explaining' : 'Drawing a ' + VIZ[kind].toLowerCase() + ' of'} <strong>${esc(topic)}</strong> ${kind === 'board' ? 'on the board' : 'in the middle'}. Watch it appear.</p></div>`);
  setPhase('idle');
  await openViz(kind, { title: topic, context });
}
const showAsBar = () => `<div class="showas"><span>Show this as</span>${['board', 'mind', 'flow', 'table', 'pics'].map((k) => `<button class="small" data-viz="${k}">${VIZ[k]}</button>`).join('')}</div>`;

// ---- handwriting for all content, on request
{
  const btn = $('#hand-btn');
  const set = (on) => { document.body.classList.toggle('hand', on); btn?.setAttribute('aria-pressed', String(on)); if (btn) btn.textContent = on ? 'Handwriting: on' : 'Handwriting'; prefs.set('hand', on ? '1' : '0'); };
  btn?.addEventListener('click', () => set(!document.body.classList.contains('hand')));
  set(prefs.get('hand') === '1');
}

// ---- the board: the tutor writes an answer sheet in handwriting and draws on the picture while explaining
function jitter(html) {
  let k = 0;
  const ch = (c) => { k++; const r = Math.sin(k * 12.9898) * 43758.5453, f = r - Math.floor(r), g = Math.sin(k * 78.233) * 12345.678, h = g - Math.floor(g);
    return `<i class="ch" style="--r:${((f - .5) * 3.4).toFixed(2)}deg;--y:${((h - .5) * 2.6).toFixed(2)}px;--s:${(0.97 + f * .07).toFixed(3)}">${c}</i>`; };
  return html.replace(/(<[^>]+>)|([^<]+)/g, (m, tag, text) => tag ? tag : text.replace(/\S+/g, (w) => `<span class="w">${w.replace(/&[a-z#0-9]+;|[\s\S]/gi, ch)}</span>`));
}
let narr = { buf: [], head: '' };
function narrate(t, flush) {                       // the tutor explains aloud what is being written: heading, then its first points
  const clean = t.replace(/\*\*/g, '').replace(/^[-*•>]\s+/, '').trim();
  if (t.startsWith('# ')) return;
  if (t.startsWith('## ') || flush) { if (narr.buf.length && $('#voice').checked && awake) speaker.say(narr.head + '. ' + narr.buf.slice(0, 3).join('. ')); narr = { buf: [], head: clean.replace(/^#+\s*/, '') }; if (flush) return; }
  else if (clean) narr.buf.push(clean);
}
function aiNote(ev) {
  const n = $('#ai-note'); if (!n) return; const c = (ev && ev.caution) || (ev && ev.basis === 'ai' && ev.caution === undefined ? "Not yet reviewed by our faculty. A solid first look: confirm key facts, doses and numbers with your textbook before the exam." : ''); n.hidden = !c; n.innerHTML = c ? `<b>Heads-up.</b> ${esc(c)}` : ''; n.classList.toggle('strong', !!c); return;
  n.innerHTML = '<b>Generated by highly trained AI models.</b> Please verify with the source.' + (basis === 'ai' ? ' <span>No reviewed material was available for this topic, so this is drawn from standard textbook knowledge and has not been checked by faculty.</span>' : '');
  n.classList.toggle('strong', basis === 'ai');
}
// a teaching diagram: each part is drawn stroke by stroke, then pointed to and named, on the same page as the notes
const PEN_SVG = '<svg viewBox="0 0 40 40" width="34" height="34"><path d="M6 34 L9 24 L28 5 Q31 3 34 6 Q37 9 35 12 L16 31 Z" fill="#fff" stroke="#1b2559" stroke-width="2" stroke-linejoin="round"/><path d="M9 24 L16 31 L6 34 Z" fill="#d42a2a" stroke="#1b2559" stroke-width="2" stroke-linejoin="round"/><path d="M26 7 L33 14" stroke="#1b2559" stroke-width="2"/></svg>';
const TEACHER_SVG = '<svg class="tch" viewBox="-16 0 112 100" width="104" height="92" role="img" aria-label="Your faculty"><g class="arm"><path d="M26 64 L6 44" stroke="#1b2559" stroke-width="7" stroke-linecap="round" fill="none"/><path d="M26 64 L6 44" stroke="#fff" stroke-width="4" stroke-linecap="round" fill="none"/><path d="M6 44 L-12 14" stroke="#c9902b" stroke-width="2.5" stroke-linecap="round"/><circle cx="6" cy="44" r="3.6" fill="#f2cfb3" stroke="#1b2559" stroke-width="1.5"/></g><path d="M20 100 L24 62 Q46 52 68 62 L72 100 Z" fill="#fff" stroke="#1b2559" stroke-width="2.2" stroke-linejoin="round"/><path d="M39 56 L46 76 L53 56" fill="#2b6cd9" stroke="#1b2559" stroke-width="1.6" stroke-linejoin="round"/><path d="M34 60 Q28 80 42 82" fill="none" stroke="#0f9d8f" stroke-width="2.2" stroke-linecap="round"/><circle cx="42" cy="82" r="3.4" fill="#fff" stroke="#0f9d8f" stroke-width="2"/><path d="M68 66 Q80 74 74 92" fill="none" stroke="#1b2559" stroke-width="2" stroke-linecap="round"/><circle cx="46" cy="36" r="14" fill="#f2cfb3" stroke="#1b2559" stroke-width="2"/><path d="M31 34 Q33 17 47 18 Q60 18 61 34 Q54 26 46 27 Q37 27 31 34 Z" fill="#2a2a3c" stroke="#1b2559" stroke-width="1.5" stroke-linejoin="round"/><circle cx="40.5" cy="36" r="1.6" fill="#1b2559"/><circle cx="52" cy="36" r="1.6" fill="#1b2559"/><path class="mouth" d="M41 43 Q46 47 51 43" fill="none" stroke="#1b2559" stroke-width="1.8" stroke-linecap="round"/></svg>';
function drawImages(items) {
  const host = $('#drawing'); if (!host) return;
  const show = (i) => { const it = items[i]; $('#bd-main-wrap').innerHTML = `<img id="bd-main" src="${esc(it.url)}" alt="${esc(it.topic)}" data-url="${esc(it.url)}" data-t="${esc(it.topic)}">`; $('#bd-cap').innerHTML = `<b>${esc(it.topic)}</b>${it.caption ? ' · ' + esc(it.caption) : ''}`; $$('#bd-thumbs button').forEach((b, k) => b.classList.toggle('on', k === i)); };
  host.innerHTML = `<div class="bd-main-wrap" id="bd-main-wrap"></div>${items.length > 1 ? `<div class="bd-thumbs" id="bd-thumbs">${items.map((it, i) => `<button data-bimg="${i}" title="${esc(it.topic)}"><img src="${esc(it.url)}" alt=""></button>`).join('')}</div>` : ''}<figcaption class="dcap" id="bd-cap"></figcaption>`;
  host.onclick = (e) => { const b = e.target.closest('[data-bimg]'); if (b) return show(+b.dataset.bimg); const m = e.target.closest('#bd-main'); if (m) picLightbox(m.dataset.url, m.dataset.t); };
  show(0); bdSync(); bdPen(host); bdTeach('Look at the picture: ' + items[0].topic);
}
// the board's ink follows the topic: charcoal writing, one natural accent colour for headings, bullets and key terms
const BD_THEMES = [
  [/heart|cardi|coronar|myocard|angina|aort|valv|arrhythm|ecg|hypertens|shock|vascul|arter|vein|circulat|blood pressure|infarct|heart failure/i, ['#8a3b3b', '#5e2323']],
  [/lung|respir|bronch|pleur|asthma|copd|pneumo|trachea|airway|ventilat|tubercul|oxygen/i, ['#1f7a74', '#0e4f4a']],
  [/brain|neuro|nerve|spinal|cereb|stroke|epilep|seizure|meningi|parkinson|cranial|plexus|psych|dementia/i, ['#6a5a9a', '#443a6e']],
  [/kidney|renal|nephr|urin|bladder|ureter|dialysis|glomerul|electrolyte|sodium|potassium|acid.?base/i, ['#8a5a2e', '#5c3a1a']],
  [/liver|hepat|gastr|stomach|bowel|intestin|colon|oesoph|esoph|pancrea|bile|gall|digest|diarrh|jaundice|cirrho|ulcer|fluid/i, ['#8c7021', '#5e4a10']],
  [/endocrin|thyroid|diabet|insulin|hormon|pituitar|adrenal|cushing|parathyroid|glucose|ketoacid/i, ['#b0651f', '#7a410f']],
  [/bone|skelet|fractur|joint|ortho|muscle|spine|arthrit|skull|vertebr|limb|tendon|ligament/i, ['#6d5d4c', '#463a2d']],
  [/infect|bacter|virus|viral|fung|parasit|microb|immun|sepsis|antibio|vaccin|malaria|hiv|covid|pathogen/i, ['#3f7d3a', '#285326']],
  [/skin|derma|eye|ocular|ophthal|retina|ear\b|hearing|nose|throat|ent\b/i, ['#a04f73', '#6e3150']],
  [/drug|pharm|dose|adverse|antidote|poison|toxic|analges|anaesth|anesth/i, ['#2f6f80', '#1b4552']],
  [/pregnan|obstet|gynae|gynec|uter|ovar|labour|labor|fetal|foetal|neonat|paediat|pediat|breast|menstru/i, ['#9a5a6a', '#6a3342']],
  [/cancer|tumou?r|carcinoma|neoplas|malignan|lymphoma|leuk|oncolog|sarcoma/i, ['#7b4a8c', '#512d5e']],
];
function bdTheme(title) { const p = $('#bd-paper'); if (!p) return; const th = (BD_THEMES.find(([re]) => re.test(title || '')) || [null, ['#2f6b4f', '#1d4533']])[1]; p.style.setProperty('--bd-hd', th[0]); p.style.setProperty('--bd-kw', th[1]); }
function bdTeach(text, talking = true) { const b = $('#bd-say'); if (b && text) { b.textContent = text; b.classList.add('show'); clearTimeout(bdTeach.t); bdTeach.t = setTimeout(() => b.classList.remove('show'), 5200); } $('#bd-teacher')?.classList.toggle('talk', talking); }
function bdPen(at) {
  const pen = $('#bd-pen'), p = $('#bd-paper'); if (!pen || !p) return;
  let x, y; const pr = p.getBoundingClientRect();
  if (at) { const r = at.getBoundingClientRect(); x = r.left + r.width * 0.5 - pr.left; y = r.top + r.height * 0.45 - pr.top; }
  else { const last = [...$$('#lines .wr')].pop(); if (!last) return; const rg = document.createRange(); rg.selectNodeContents(last); const rs = rg.getClientRects(), rc = rs[rs.length - 1]; if (!rc) return; x = rc.right - pr.left + 2; y = rc.bottom - pr.top - 4; }
  pen.style.transform = `translate(${Math.round(x)}px, ${Math.round(y - 30)}px)`; pen.classList.add('on'); clearTimeout(bdPen.t); bdPen.t = setTimeout(() => pen.classList.remove('on'), 1600);
}
async function bdRefs() {
  const mine = vz; let look = null; try { look = await getJSON('/api/library/find?n=4&q=' + encodeURIComponent(vz.title)).then((r) => ({ images: r })); } catch {}
  const box = $('#bd-refs'), ims = (look?.images || []).slice(0, 4); if (!box || vz !== mine) return;
  mine.refs = ims; box.innerHTML = ims.length ? `<span class="bd-refh">From the image library</span><div class="bd-row">` + ims.map((im, i) => `<button data-bref="${i}" title="${esc(im.topic)}"><img src="/library/${esc(im.file)}" alt="${esc(im.topic)}"><small>${esc(im.topic)}</small></button>`).join('') + '</div>' : '';
}
const TONES = [[/aort|arter|carotid|coronar|afferent|efferent|pulmonary trunk/i, '#c2255c'], [/vein|vena|jugular/i, '#3b5bdb'], [/nerve|plexus|cord|trunk|root|division|axon|vagus|dendrit|hillock|terminal/i, '#d9730d'],
  [/bone|clavic|mandib|hyoid|manubr|cartilage|vertebr|rib/i, '#7a6a58'], [/lung|heart wall|myocard|atri|ventric|gland|capsule|glomer|soma|nucle|cell body/i, '#c2185b'], [/trache|bronch|carina|tubule|duct|limb|esoph|loop/i, '#1f3a7a'], [/muscle|sternocleido|diaphragm|myelin|sheath/i, '#b4532a']];
const PAL = ['#2a9d8f', '#d9730d', '#3b5bdb', '#7c3aed', '#c2185b', '#2b8fb3', '#2f9e44'];
const toneOf = (name, i) => (TONES.find(([re]) => re.test(name)) || [null, PAL[i % PAL.length]])[1];
const wrapName = (s, n = 15) => { const out = []; let cur = ''; for (const w of s.split(' ')) { if ((cur + ' ' + w).trim().length > n && cur) { out.push(cur); cur = w; } else cur = (cur + ' ' + w).trim(); } if (cur) out.push(cur); return out; };
function drawTemplate(t) {
  const host = $('#drawing'); if (!host) return;
  host.querySelector('.dwait')?.remove();
  const [vx, vy, vw, vh] = t.viewBox, f = (n) => n.toFixed(1), mid = vx + vw / 2, R = 15;
  const parts = t.parts.map((p, i) => ({ ...p, col: toneOf(p.name, i), lines: wrapName(p.name) })), left = [], right = [];
  parts.slice().sort((p, q) => p.ay - q.ay).forEach((g) => (g.ax < mid ? left : right).push(g));
  let bottom = vy + vh;
  const place = (arr) => { let last = vy - 20; arr.forEach((g) => { g.h = g.lines.length * 25 + 14; g.ty = Math.max(g.ay, last + g.h / 2 + 2); last = g.ty + g.h / 2; }); bottom = Math.max(bottom, last); };
  place(left); place(right);
  const shapes = parts.filter((p) => p.d).map((p, i) => `<g data-part="${esc(p.name)}" data-note="${esc(p.note || '')}" style="--c:${p.col}"><title>${esc(p.name + (p.note ? ': ' + p.note : ''))}</title><path class="sh dr ${(p.d.match(/M/g) || []).length === (p.d.match(/Z/g) || []).length ? 'cl' : ''}" pathLength="1" d="${p.d}" style="animation-delay:${(i * 0.3).toFixed(2)}s"/></g>`).join('');
  const t1 = parts.filter((p) => p.d).length * 0.3;
  const details = (t.details || []).map((d, i) => `<path class="sh2 dr" pathLength="1" d="${d}" style="animation-delay:${(t1 + i * 0.2).toFixed(2)}s"/>`).join('');
  const t0 = t1 + 0.4, lx = vx - 16, rx = vx + vw + 16;
  const lab = (arr, side) => arr.map((g, i) => {
    const ex = side < 0 ? lx : rx, k = t0 + (side < 0 ? i : left.length + i) * 0.35, dir = ex > g.ax ? 1 : -1, sx = g.ax + dir * R * 1.1, sy = g.ay, c1 = sx + (ex - sx) * 0.45, c2 = sx + (ex - sx) * 0.6;
    const text = g.lines.map((ln, n) => `<tspan x="${f(ex + side * 8)}" dy="${n === 0 ? 0 : 25}">${esc(ln)}</tspan>`).join('');
    return `<g data-part="${esc(g.name)}" data-note="${esc(g.note || '')}" style="--c:${g.col}"><path class="rg fd" d="${roughRing(g.ax, g.ay, R, g.ax + g.ay)}" style="animation-delay:${k}s"/><path class="ld fd" d="M${f(sx)} ${f(sy)} C${f(c1)} ${f(sy)} ${f(c2)} ${f(g.ty)} ${f(ex)} ${f(g.ty)}" style="animation-delay:${(k + 0.25).toFixed(2)}s"/><text class="wt" x="${f(ex + side * 8)}" y="${f(g.ty - (g.lines.length - 1) * 12.5 + 8)}" text-anchor="${side < 0 ? 'end' : 'start'}" style="animation-delay:${(k + 0.5).toFixed(2)}s">${text}</text></g>`;
  }).join('');
  const side = Math.max(130, Math.max(...parts.flatMap((p) => p.lines.map((l) => l.length))) * 13.5 + 40);
  host.innerHTML = `<svg class="schem" viewBox="${f(vx - side)} ${f(vy - 24)} ${f(vw + 2 * side)} ${f(bottom - vy + 56)}" role="img" aria-label="${esc(t.title)}">${shapes}${details}${lab(left, -1)}${lab(right, 1)}</svg><figcaption class="dcap">${esc(t.title)}. Schematic, not to scale. Tap a part to mark it.</figcaption>`;
  bdSync(); bdPen($('#drawing svg')); bdTeach('Look at the diagram: ' + t.title);
}
// "Save image": the diagram as a picture (the handwriting is embedded so it looks the same)
async function bdSave() {
  const svg = $('#drawing svg'); const pic = $('#bd-main'); if (!svg && pic) { const l = document.createElement('a'); l.href = pic.dataset.url; l.download = (pic.dataset.t || 'picture').replace(/[^\w ]+/g, '') + '.jpg'; l.click(); return; }
  if (!svg) return toast('There is no picture to save yet.', true);
  const clone = svg.cloneNode(true), src = svg.querySelectorAll('*'), dst = clone.querySelectorAll('*');
  src.forEach((el, i) => { const cs = getComputedStyle(el); const d = dst[i]; d.removeAttribute('class'); d.setAttribute('style', ['fill', 'fill-opacity', 'stroke', 'stroke-width', 'stroke-linecap', 'stroke-linejoin', 'opacity', 'font-size', 'font-weight', 'font-family'].map((k) => `${k}:${cs.getPropertyValue(k)}`).join(';') + (el.matches('path.dr') ? ';stroke-dasharray:none' : '')); });
  let face = ''; try { const buf = await (await fetch('/static/vendor/fonts/EduSAHand/EduSAHand-Bold.ttf')).arrayBuffer(); let bin = ''; new Uint8Array(buf).forEach((b) => { bin += String.fromCharCode(b); }); face = `<style>@font-face{font-family:"Edu SA Hand";font-weight:700;src:url(data:font/ttf;base64,${btoa(bin)})}</style>`; } catch {}
  const vb = svg.viewBox.baseVal, W = 1600, H = Math.round(W * vb.height / vb.width);
  clone.setAttribute('xmlns', 'http://www.w3.org/2000/svg'); clone.setAttribute('width', W); clone.setAttribute('height', H);
  clone.insertAdjacentHTML('afterbegin', `${face}<rect x="${vb.x}" y="${vb.y}" width="${vb.width}" height="${vb.height}" fill="#fff"/>`);
  const url = URL.createObjectURL(new Blob([new XMLSerializer().serializeToString(clone)], { type: 'image/svg+xml' }));
  const img = new Image(); img.onload = () => { const c = document.createElement('canvas'); c.width = W; c.height = H; c.getContext('2d').drawImage(img, 0, 0); URL.revokeObjectURL(url); c.toBlob((b) => { const u = URL.createObjectURL(b), l = document.createElement('a'); l.href = u; l.download = (vz?.title || 'board').replace(/[^\w ]+/g, '') + '.png'; l.click(); setTimeout(() => URL.revokeObjectURL(u), 2000); }); }; img.onerror = () => toast('Could not make the picture.', true); img.src = url;
}
document.addEventListener('click', (e) => { if (e.target.id === 'bd-replay') { vz && runViz('board'); } if (e.target.id === 'bd-save') bdSave(); });
const BD_ICONS = {
  book: '<path d="M5 4h10a3 3 0 0 1 3 3v13H8a3 3 0 0 1-3-3Z"/><path d="M5 17a3 3 0 0 1 3-3h10"/>', flask: '<path d="M9 3h6M10 3v6l-5 9a2 2 0 0 0 2 3h10a2 2 0 0 0 2-3l-5-9V3"/><path d="M8 15h8"/>',
  pill: '<rect x="3" y="8.5" width="18" height="7" rx="3.5" transform="rotate(-35 12 12)"/><path d="m9.2 8.4 5.6 7.2"/>', warn: '<path d="M12 4 3 20h18Z"/><path d="M12 10v4M12 17v.5"/>',
  pulse: '<path d="M3 12h4l2-6 4 12 2-6h6"/>', gear: '<circle cx="12" cy="12" r="3"/><path d="M12 3v3M12 18v3M3 12h3M18 12h3M5.6 5.6l2.1 2.1M16.3 16.3l2.1 2.1M18.4 5.6l-2.1 2.1M7.7 16.3l-2.1 2.1"/>',
  star: '<path d="m12 3 2.7 5.6 6.1.9-4.4 4.3 1 6.1L12 17l-5.4 2.9 1-6.1L3.2 9.5l6.1-.9Z"/>', bulb: '<path d="M9 18h6M10 21h4M12 3a6 6 0 0 0-3.5 10.9c.5.4.5 1 .5 1.6h6c0-.6 0-1.2.5-1.6A6 6 0 0 0 12 3Z"/>',
  check: '<circle cx="12" cy="12" r="9"/><path d="m8 12 3 3 5-6"/>', cross: '<circle cx="12" cy="12" r="9"/><path d="m9 9 6 6M15 9l-6 6"/>', chart: '<path d="M4 20V4M4 20h16M8 16l4-5 3 3 5-7"/>',
  bone: '<path d="M7 5a2.2 2.2 0 1 1 3 2.6l4.8 8.8A2.2 2.2 0 1 1 17 19a2.2 2.2 0 0 1-3-2.6L9.2 7.6A2.2 2.2 0 0 1 7 5Z"/>', drop: '<path d="M12 3s6 6.5 6 11a6 6 0 0 1-12 0c0-4.5 6-11 6-11Z"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>', ring: '<circle cx="12" cy="12" r="4"/>', q: '<circle cx="12" cy="12" r="9"/><path d="M9.5 9.5a2.5 2.5 0 1 1 3.5 2.3c-.7.4-1 .9-1 1.7M12 17v.3"/>',
};
const BD_SECTION = [[/^answer/i, 'check', '#3f7d3a'], [/why .*(wrong|others)|wrong/i, 'cross', '#a4532e'], [/why .*correct|correct/i, 'check', '#3f7d3a'], [/question/i, 'q', null], [/high.?yield|pearl|mnemonic/i, 'star', '#b07d1a'], [/revise|recap|summary/i, 'clock', '#b07d1a'], [/key concept|concept|idea/i, 'bulb', null],
  [/defin|introduc|overview/i, 'book', null], [/aetiolog|etiolog|cause|risk|epidemi/i, 'drop', null], [/pathogen|patho|mechanism|physiolog|function|regulat/i, 'gear', null], [/clinical|feature|sign|symptom|present/i, 'pulse', null],
  [/investig|diagnos|test|lab|imaging|examination/i, 'flask', '#2f6f80'], [/manage|treat|therap|drug|medic|step/i, 'pill', '#3f7d3a'], [/complic|danger|warning|differential/i, 'warn', '#a4532e'], [/prognos|outcome|follow/i, 'chart', null], [/anatom|structure|relation|supply|gross|bone/i, 'bone', null]];
const bdSec = (title) => BD_SECTION.find(([re]) => re.test(title)) || [null, 'ring', null];
const bdIcon = (name) => `<svg viewBox="0 0 24 24" aria-hidden="true">${BD_ICONS[name] || BD_ICONS.ring}</svg>`;
function sheetLine(raw, host = $('#lines')) {
  if (!host) return;
  const ind = raw.length - raw.trimStart().length, t = raw.trim().replace(/_/g, ' '), inline = (s) => esc(s).replace(/\*\*(.+?)\*\*/g, '<b>$1</b>');
  let html;
  if (t.startsWith('## ')) html = `<h2>${inline(t.slice(3))}</h2>`;
  else if (t.startsWith('# ')) html = `<h1>${inline(t.slice(2))}</h1>`;
  else if (t.startsWith('> ')) html = `<div class="hook">${inline(t.slice(2))}</div>`;
  else if (/^[-*•]\s+/.test(t)) html = `<div class="b ${ind >= 2 ? 'sub' : ''}">${inline(t.replace(/^[-*•]\s+/, ''))}</div>`;
  else html = `<p>${inline(t)}</p>`;
  const p = $('#bd-paper');
  if (host.id === 'lines') {
    if (t.startsWith('# ')) host.insertAdjacentHTML('beforeend', `<div class="wr bd-title">${html}</div>`);
    else if (t.startsWith('## ')) { const title = t.slice(3).replace(/\*\*/g, ''), [, ic, col] = bdSec(title); host.insertAdjacentHTML('beforeend', `<section class="bd-card${/^answer/i.test(title) ? ' bd-answer' : ''}"${col ? ` style="--cc:${col}"` : ''}><div class="wr bd-ch"><i class="bd-ic">${bdIcon(ic)}</i>${html}</div><div class="bd-cb"></div></section>`); }
    else { let card = host.lastElementChild; if (!card || !card.classList.contains('bd-card')) { host.insertAdjacentHTML('beforeend', '<section class="bd-card bd-intro"><div class="bd-cb"></div></section>'); card = host.lastElementChild; } $('.bd-cb', card).insertAdjacentHTML('beforeend', `<div class="wr">${html}</div>`); }
  } else host.insertAdjacentHTML('beforeend', `<div class="wr">${html}</div>`);
  bdSync(); bdPen(); if (t.startsWith('## ')) bdTeach('Now: ' + t.slice(3).replace(/\*\*/g, ''));
}
function roughRing(cx, cy, r, seed) {
  const pts = [], n = 16;
  for (let i = 0; i <= n + 2; i++) { const a = (i / n) * Math.PI * 2 - 0.5, j = 1 + 0.09 * Math.sin(i * 1.7 + seed) + 0.05 * Math.cos(i * 2.9 + seed * 2); pts.push([cx + Math.cos(a) * r * j * 1.12, cy + Math.sin(a) * r * j * 0.9]); }
  return 'M' + pts.map((p) => p.map((v) => v.toFixed(1)).join(' ')).join(' L');
}
// the picture appears, then each labelled part is circled, pointed to and named by hand, one after the other
function drawOnImage(v) {
  const box = $('#drawing'); if (!box) return;
  $('.dwait', box)?.remove();
  box.innerHTML = `<div class="dimg"><img src="${esc(v.url)}" alt=""><svg class="ink"></svg></div><p class="dcap">${esc(v.caption || '')}</p><div class="dleg" id="dleg"></div><div id="bmap"></div>`;
  const img = $('img', box), svg = $('.ink', box);
  const paint = () => {
    const w = img.clientWidth, h = img.clientHeight; if (!w || !h) return;
    svg.setAttribute('viewBox', `0 0 ${w} ${h}`); svg.style.width = w + 'px'; svg.style.height = h + 'px';
    const fs = Math.max(13, Math.min(24, w / 20)), r = Math.max(9, Math.min(w, h) * 0.035); let out = '';
    (v.pins || []).forEach((p, k) => {                                   // each part: circled by hand, numbered, then named in the list below
      const x = p.x / 100 * w, y = p.y / 100 * h, t0 = 0.5 + k * 1.8, dir = x < w / 2 ? 1 : -1;
      out += `<path class="dr" pathLength="1" d="${roughRing(x, y, r, k)}" style="animation-delay:${t0}s"/>
        <text class="wt" x="${Math.max(6, Math.min(w - 6, x + dir * (r + 4)))}" y="${Math.max(fs, y - r * 0.5)}" text-anchor="${dir > 0 ? 'start' : 'end'}" style="font-size:${fs}px;stroke-width:${fs / 4}px;animation-delay:${t0 + 0.55}s">${k + 1}</text>`;
    });
    $('#dleg').innerHTML = (v.pins || []).map((p, k) => `<div class="wr li" style="animation-delay:${0.5 + k * 1.8 + 0.6}s"><span class="n">${k + 1}</span>${esc(p.label)}${p.note ? `<small> · ${esc(p.note)}</small>` : ''}</div>`).join('');
    svg.innerHTML = out;
  };
  img.addEventListener('load', paint); if (img.complete) paint();
}
const bdState = { tool: 'select', marks: new Map(), busy: false };
let bdQ = 0;
try { document.fonts.ready.then(() => bdSync()); } catch {}
function bdFit() {}
function bdSync() { if (bdQ) return; bdQ = requestAnimationFrame(() => { bdQ = 0; bdFit(); const p = $('#bd-paper'), k = $('#bd-ink'); if (!p || !k) return; const sh = $('#sheet'), w = p.clientWidth, h = Math.max(p.clientHeight, (sh ? sh.offsetTop + sh.offsetHeight : 0) + 30); if (k.dataset.w == w && k.dataset.h == h) return; k.dataset.w = w; k.dataset.h = h; k.setAttribute('width', w); k.setAttribute('height', h); k.style.width = w + 'px'; k.style.height = h + 'px'; }); }
function bdCount() { const b = $('#bd-explain'); if (!b) return; const n = bdState.marks.size; b.disabled = bdState.busy; b.textContent = bdState.busy ? 'The teacher is explaining…' : n ? `Explain what I marked (${n})` : 'Explain the board again'; $('#bd-hint').textContent = n ? 'Marked in red. Press Explain, or type a question and press Ask.' : 'Click a line, or draw round a part of the picture with the Pen, then ask.'; }
function bdMark(el, text) { if (bdState.marks.has(el)) { bdState.marks.delete(el); el.classList.remove('mk'); } else { bdState.marks.set(el, text); el.classList.add('mk'); } bdCount(); }
const bdText = (el) => el.matches('[data-part]') ? el.dataset.part + ' (in the diagram' + (el.dataset.note ? ': ' + el.dataset.note : '') + ')' : el.innerText.replace(/\s+/g, ' ').trim();
function bdFromStroke(box) {                     // whatever the student's pen went over or round is marked
  const near = (r) => r.right > box.left - 6 && r.left < box.right + 6 && r.bottom > box.top - 6 && r.top < box.bottom + 6;
  $$('#lines .wr').forEach((el) => { const r = el.getBoundingClientRect(), ov = Math.min(r.bottom, box.bottom) - Math.max(r.top, box.top); if (near(r) && ov > r.height * 0.4 && !bdState.marks.has(el)) bdMark(el, bdText(el)); });
  const seen = new Set();
  $$('#drawing g[data-part]').filter((el) => el.querySelector('path.sh')).forEach((el) => {      // a part is marked when most of it lies inside what the pen went round
    const r = el.getBoundingClientRect(), ix = Math.min(r.right, box.right) - Math.max(r.left, box.left), iy = Math.min(r.bottom, box.bottom) - Math.max(r.top, box.top);
    if (ix > 0 && iy > 0 && (ix * iy) / Math.max(1, r.width * r.height) >= 0.55 && !seen.has(el.dataset.part)) { seen.add(el.dataset.part); if (![...bdState.marks.keys()].some((m) => m.dataset?.part === el.dataset.part)) bdMark(el, bdText(el)); }
  });
}
function bdPointer() {
  const ink = $('#bd-ink'), paper = $('#bd-paper'); let cur = null, pts = [];
  const pos = (e) => { const r = paper.getBoundingClientRect(); return [e.clientX - r.left + paper.scrollLeft, e.clientY - r.top + paper.scrollTop]; };
  ink.addEventListener('pointerdown', (e) => {
    if (bdState.tool === 'erase') { e.target.closest?.('path.ms')?.remove(); return; }
    if (bdState.tool !== 'pen' && bdState.tool !== 'hl') return;
    ink.setPointerCapture(e.pointerId); pts = [pos(e)];
    cur = document.createElementNS('http://www.w3.org/2000/svg', 'path'); cur.setAttribute('class', 'ms ' + bdState.tool); ink.append(cur);
  });
  ink.addEventListener('pointermove', (e) => { if (!cur) return; pts.push(pos(e)); cur.setAttribute('d', 'M' + pts.map((p) => p.map((v) => v.toFixed(1)).join(' ')).join(' L')); });
  const end = () => { if (!cur) return; const s = cur; cur = null; if (pts.length < 4) return s.remove(); bdFromStroke(s.getBoundingClientRect()); };
  ink.addEventListener('pointerup', end); ink.addEventListener('pointercancel', end);
  new ResizeObserver(bdSync).observe($('#sheet')); window.addEventListener('resize', bdSync);
}
function bdTool(t) {
  bdState.tool = t; $$('[data-bt]').forEach((b) => b.classList.toggle('on', b.dataset.bt === t));
  const ink = $('#bd-ink'); if (ink) { ink.classList.toggle('on', t === 'pen' || t === 'hl' || t === 'erase'); ink.dataset.t = t; }
}
async function bdExplain(question) {
  if (bdState.busy || !vz) return;
  bdState.busy = true; bdCount();
  const keys = [...bdState.marks.keys()], marked = [...bdState.marks.values()];
  const inLines = keys.filter((e) => e.closest('#lines')).sort((x, y) => (x.compareDocumentPosition(y) & 4 ? -1 : 1));
  const board = $$('#lines .wr').map((e) => e.innerText.replace(/\s+/g, ' ').trim()).join('\n') + '\nParts of the diagram: ' + [...new Set($$('#drawing [data-part]').map((e) => e.dataset.part))].join(', ');
  const note = document.createElement('div'); note.className = 'bd-note';
  note.innerHTML = `<div class="bd-nh">${question ? 'You asked: ' + esc(question) : marked.length ? 'You marked: ' + esc(marked.join(' · ').slice(0, 160)) : 'Explaining again'}</div><div class="bd-nb"></div>`;
  const lastIn = inLines.length ? inLines[inLines.length - 1] : null, anchor = lastIn ? (lastIn.closest('.bd-note') || lastIn.closest('.wr')) : null;
  if (anchor) anchor.after(note); else $('#lines').append(note);
  bdSync();
  const host = $('.bd-nb', note); host.innerHTML = '<p class="viz-wait"><span class="dot"></span> The teacher is thinking…</p>';
  narr = { buf: [], head: '' }; try { audio(); } catch {}
  let n = 0;
  try {
    const r = await api('/api/board/explain', { json: { topic: vz.title, board, marked, question } });
    const reader = r.body.getReader(), dec = new TextDecoder(); let buf = '';
    for (;;) {
      const { value, done } = await reader.read(); if (done) break;
      buf += dec.decode(value, { stream: true });
      let i;
      while ((i = buf.indexOf('\n')) >= 0) {
        const ev = JSON.parse(buf.slice(0, i) || '{}'); buf = buf.slice(i + 1);
        if (ev.type === 'error') throw new Error(ev.text);
        if (ev.type === 'line') { if (!n) host.innerHTML = ''; sheetLine(ev.text, host); narrate(ev.text); n++; note.scrollIntoView({ behavior: 'smooth', block: 'nearest' }); }
      }
    }
    narrate('', true);
    if (!n) host.innerHTML = '<p class="viz-wait">The teacher had nothing to add. Try asking in another way.</p>';
  } catch (e) { host.innerHTML = `<p class="viz-wait">${esc(e.message)}</p>`; }
  keys.forEach((k) => k.classList.remove('mk')); bdState.marks.clear(); bdState.busy = false; bdCount(); bdSync();
}
document.addEventListener('click', (e) => {
  const bt = e.target.closest('[data-bt]');
  if (bt) { if (bt.dataset.bt === 'clear') { $$('#bd-ink .ms').forEach((p) => p.remove()); [...bdState.marks.keys()].forEach((k) => k.classList.remove('mk')); bdState.marks.clear(); bdCount(); return; } return bdTool(bt.dataset.bt); }
  if (e.target.id === 'bd-explain') return bdExplain('');
  if (bdState.tool === 'select' && e.target.closest('#bd-paper') && !e.target.closest('.bd-note')) {
    const el = e.target.closest('[data-part]') || e.target.closest('#lines .wr'); if (el) bdMark(el, bdText(el));
  }
});
const examMode = () => prefs.get('exam-mode') || 'neetpg';
const MODE_HINT = { ask: 'Ask the teacher: about what you marked, or anything on the board', mcq: 'Paste the MCQ with its options A, B, C, D', essay: 'Type the essay question or topic, e.g. Describe the management of DKA' };
function bdModeUi() { const m = $('#bd-mode')?.value || 'ask'; const st = $('#bd-style'); if (st) st.hidden = m !== 'essay'; const q = $('#bd-q'); if (q) q.placeholder = MODE_HINT[m]; }
document.addEventListener('change', (e) => { if (e.target.id === 'bd-mode') bdModeUi(); if (e.target.id === 'bd-exam') prefs.set('exam-mode', e.target.value); });
document.addEventListener('input', (e) => { if (e.target.id === 'bd-q') { e.target.style.height = 'auto'; e.target.style.height = Math.min(e.target.scrollHeight, 110) + 'px'; } });
document.addEventListener('keydown', (e) => { if (e.target.id === 'bd-q' && e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); $('#bd-ask').requestSubmit(); } });
function startQuizBoard(topic, n = 5) { const t = topic.replace(/^(MCQ|Quiz) · /, '').replace(/\s+/g, ' ').trim().slice(0, 120); return openViz('board', { title: 'Quiz · ' + t, context: '', mode: { kind: 'quiz', topic: t, n: Math.max(1, Math.min(n, 8)) } }); }
function startMcqBoard(arg) { const stem = (arg.stem || arg.text || '').replace(/\s+/g, ' ').trim(); return openViz('board', { title: 'MCQ · ' + stem.slice(0, 64), context: '', mode: { kind: 'mcq', text: arg.text || '', id: arg.id || 0 } }); }
function startEssayBoard(question, style = 'long10') { return openViz('board', { title: question.replace(/\s+/g, ' ').trim().slice(0, 140), context: '', mode: { kind: 'essay', style } }); }
document.addEventListener('submit', (e) => {
  if (e.target.id !== 'bd-ask') return; e.preventDefault();
  const q = $('#bd-q').value.trim(), mode = $('#bd-mode').value;
  if (mode === 'mcq') { if (!LOOKS_MCQ.test(q)) return toast('Paste the question together with its options: A) … B) … C) … D) …', true); $('#bd-q').value = ''; return startMcqBoard({ text: q, stem: q }); }
  if (mode === 'essay') { if (q.length < 4) return toast('Type the essay question or topic first.', true); const st = $('#bd-style').value; $('#bd-q').value = ''; return startEssayBoard(q, st); }
  if (!q && !bdState.marks.size) return; $('#bd-q').value = ''; bdExplain(q);
});
document.addEventListener('click', (e) => { if (e.target.closest('#bd-sim') && vz) startQuizBoard(vz.mode?.kind === 'quiz' ? vz.mode.topic : vz.title, 5); });
document.addEventListener('click', (e) => {
  const z = vz?.quiz; if (!z) return; const box = e.target.closest('.qz-card');
  const o = e.target.closest('[data-qo]'); if (o && !o.disabled) return z.pick(+o.dataset.qo, box);
  if (e.target.closest('[data-qnext]')) return z.next(); if (e.target.closest('[data-qmore]')) return z.more(box);
  if (e.target.closest('[data-qagain]')) return z.again(); if (e.target.closest('[data-qboard]')) return z.board();
});
document.addEventListener('click', (e) => {
  const o = e.target.closest('[data-sopt]'); if (!o || !vz?.sim) return;
  const box = o.closest('[data-sq]'), q = vz.sim[+box.dataset.sq]; if (box.dataset.done) return; box.dataset.done = '1';
  const k = +o.dataset.sopt, right = 'ABCD'.indexOf(q.answer);
  $$('[data-sopt]', box).forEach((x) => { const n = +x.dataset.sopt; x.classList.toggle('ok', n === right); x.classList.toggle('bad', n === k && k !== right); x.disabled = true; });
  const w = $('.why', box); w.hidden = false; w.innerHTML = `<b>${k === right ? 'Correct.' : 'Not quite.'}</b> The answer is <b>${q.answer}</b>. ${esc(q.why)}`;
});
// topics with no anatomy diagram: the teacher draws the pathway or sequence as a flow diagram on the same page
async function boardFlow(ctl) {
  const host = $('#drawing'); if (!host) return 0;
  host.innerHTML = '<div id="bmap"></div><figcaption class="dcap">Pathway, drawn by the teacher. Tap a box to mark it.</figcaption>';
  const box = $('#bmap'), lines = []; let n = 0;
  const r = await api('/api/visualize', { json: { kind: 'flow', topic: vz.title, context: vz.context, course: prefs.get('course') || '', module_id: vz.moduleId || 0 }, signal: ctl.signal });
  const reader = r.body.getReader(), dec = new TextDecoder(); let buf = '';
  for (;;) {
    const { value, done } = await reader.read(); if (done) break;
    buf += dec.decode(value, { stream: true });
    let i;
    while ((i = buf.indexOf('\n')) >= 0) {
      const ev = JSON.parse(buf.slice(0, i) || '{}'); buf = buf.slice(i + 1);
      if (ev.type === 'line') { lines.push(ev.text); n = drawViz('flow', lines, n, box, true); bdSync(); }
    }
  }
  return lines.length >= 3 ? 1 : 0;
}
const QZ_Q = { A: 0, B: 1, C: 2, D: 3 };
async function runQuiz(live, st, ctl) {
  const md = vz.mode, mine = vz; vstate('board', 'running'); aiNote(null);
  live.innerHTML = '<span class="dot"></span>Preparing your questions';
  st.innerHTML = `<div class="qz"><div class="qz-wait"><div class="qz-pulse"></div><b>Preparing your ${md.n} questions on ${esc(md.topic)}</b><span>${({ mbbs: 'MBBS', neetpg: 'NEET PG', fmge: 'FMGE' })[examMode()]} style, with the reason behind every option.</span></div></div>`;
  let j; try { j = await (await api('/api/board/similar', { json: { about: md.topic, exam: examMode(), n: md.n }, signal: ctl.signal })).json(); } catch (e) { if (e.name === 'AbortError' || vz !== mine) return; st.innerHTML = `<div class="qz"><div class="qz-wait"><b>Could not prepare the questions</b><span>${esc(e.message)}</span><button class="small" onclick="document.querySelector('#bd-sim, [data-vk=board]')?.click()">Try again</button></div></div>`; vstate('board', 'stopped'); live.textContent = ''; return; }
  if (vz !== mine) return;
  const qs = j.questions, got = []; let at = 0; aiNote({ caution: j.caution }); live.textContent = `${qs.length} questions`;
  const dots = () => qs.map((_, i) => `<i class="${i < at ? (got[i] ? 'ok' : 'bad') : i === at ? 'now' : ''}"></i>`).join('');
  const ask = () => {
    const q = qs[at];
    st.innerHTML = `<div class="qz"><div class="qz-top"><div class="qz-dots">${dots()}</div><span>Question ${at + 1} of ${qs.length} · ${({ mbbs: 'MBBS', neetpg: 'NEET PG', fmge: 'FMGE' })[examMode()]}</span></div>
      <div class="qz-card"><p class="qz-stem">${esc(q.stem)}</p><div class="qz-opts">${q.options.map((o, k) => `<button data-qo="${k}"><b>${'ABCD'[k]}</b><span>${esc(o)}</span></button>`).join('')}</div>
      <div class="qz-fb" hidden></div><div class="qz-act" hidden><button class="small" data-qmore>Explain in more depth</button><button class="primary" data-qnext>${at + 1 < qs.length ? 'Next question' : 'See my result'}</button></div><div class="qz-more" id="qz-more"></div></div></div>`;
  };
  const done = () => {
    const score = got.filter(Boolean).length, pct = Math.round(100 * score / qs.length);
    st.innerHTML = `<div class="qz"><div class="qz-card qz-sum"><div class="qz-ring" style="--p:${pct}"><b>${score}/${qs.length}</b><span>${pct >= 80 ? 'Excellent' : pct >= 50 ? 'Good start' : 'Keep going'}</span></div>
      <div class="qz-rev">${qs.map((q, i) => `<div class="${got[i] ? 'ok' : 'bad'}"><i>${bdIcon(got[i] ? 'check' : 'cross')}</i><span><b>Q${i + 1}.</b> ${esc(q.stem.length > 110 ? q.stem.slice(0, 110) + '…' : q.stem)}<small>Answer ${q.answer}: ${esc(q.options['ABCD'.indexOf(q.answer)] || '')}</small></span></div>`).join('')}</div>
      <div class="qz-act"><button class="small" data-qboard>Back to the board</button><button class="primary" data-qagain>Another set</button></div></div></div>`;
    vstate('board', 'done'); live.textContent = `Score ${score}/${qs.length}`; bdTeach('Well done. Want another set?', false);
  };
  vz.quiz = {
    pick(k, box) { const q = qs[at], right = 'ABCD'.indexOf(q.answer), ok = k === right; got[at] = ok;
      $$('[data-qo]', box).forEach((b) => { const n = +b.dataset.qo; b.disabled = true; b.classList.toggle('ok', n === right); b.classList.toggle('bad', n === k && !ok); const why = (q.explain?.[n] || '').replace(/^\s*(option\s*)?[A-D][\s:.)\-]+/i, ''); if (why) b.insertAdjacentHTML('beforeend', `<em>${esc(why)}</em>`); });
      const fb = $('.qz-fb', box); fb.hidden = false; fb.className = 'qz-fb ' + (ok ? 'ok' : 'bad'); fb.innerHTML = `<i>${bdIcon(ok ? 'check' : 'cross')}</i><div><b>${ok ? 'Correct' : 'Not quite'}. The answer is ${q.answer}.</b> ${esc(q.why)}</div>`;
      $('.qz-act', box).hidden = false; $('.qz-top .qz-dots').innerHTML = qs.map((_, i) => `<i class="${i <= at ? (got[i] ? 'ok' : 'bad') : ''}"></i>`).join(''); },
    next() { at++; at < qs.length ? ask() : done(); },
    async more(box) { const q = qs[at], host = $('#qz-more'); host.innerHTML = '<p class="viz-wait"><span class="dot"></span> The teacher is explaining…</p>'; let first = true;
      try { const r = await api('/api/board/explain', { json: { topic: md.topic, board: q.stem + '\n' + q.options.map((o, i) => 'ABCD'[i] + '. ' + o).join('\n') + '\nAnswer: ' + q.answer, marked: [], question: 'Explain the concept behind this question in more depth, with a clinical pearl.' }, signal: ctl.signal });
        const rd = r.body.getReader(), dc = new TextDecoder(); let buf = ''; for (;;) { const { value, done: d } = await rd.read(); if (d) break; buf += dc.decode(value, { stream: true }); let i; while ((i = buf.indexOf('\n')) >= 0) { const ev = JSON.parse(buf.slice(0, i) || '{}'); buf = buf.slice(i + 1); if (ev.type === 'line') { if (first) { host.innerHTML = ''; first = false; } sheetLine(ev.text, host); } } }
      } catch (e) { if (e.name !== 'AbortError') host.innerHTML = `<p class="viz-wait">${esc(e.message)}</p>`; } },
    again() { startQuizBoard(md.topic, md.n); }, board() { vz.mode = null; runViz('board'); },
  };
  ask(); bdTeach('Pick the best answer.', false);
}
async function runBoard() {
  const live = $('#viz-live'), st = $('#viz-stage'); if (!live || !vz) return;
  vz.ctl?.abort(); const ctl = vz.ctl = new AbortController(), t0 = performance.now(), mine = vz;
  if (vz.mode?.kind === 'quiz') return runQuiz(live, st, ctl);
  bdState.marks = new Map(); bdState.busy = false; bdState.tool = 'select';
  st.innerHTML = `<div class="bd" id="bd"><div class="bd-tools" role="toolbar" aria-label="Board tools"><button class="on" data-bt="select" title="Click a line or a part of the sketch to mark it">Select</button><button data-bt="pen" title="Draw on the board: whatever you go over is marked">Pen</button><button data-bt="hl" title="Highlight lines">Highlighter</button><button data-bt="erase" title="Rub out your own marks">Eraser</button><button data-bt="clear">Clear my marks</button><span class="bd-hint" id="bd-hint"></span><button id="bd-replay" title="Draw and write it all again">Replay</button><button id="bd-save" title="Download the picture">Save image</button><button id="bd-sim" title="Practice questions on this topic">Quiz me</button><button class="primary" id="bd-explain">Explain the board again</button></div>
    <div class="bd-paper" id="bd-paper"><div class="sheet bd-sheet solo" id="sheet"><figure class="bd-fig" id="drawing"></figure><div id="lines"><div class="bd-load" aria-live="polite"><div class="bd-load-top"><svg class="bd-ecg" viewBox="0 0 220 44" aria-hidden="true"><path d="M2 22h52l8-17 10 34 9-25 6 8h131" pathLength="1"/></svg><div class="bd-msgs"><span>Getting the board ready…</span><span>Gathering the key points…</span><span>Arranging them for you…</span></div></div><div class="bd-sk"><div><i></i><i></i><i></i><i></i></div><div><i></i><i></i><i></i></div><div><i></i><i></i><i></i><i></i></div></div></div></div></div><svg class="bd-ink" id="bd-ink"></svg><div class="bd-pen" id="bd-pen" aria-hidden="true">${PEN_SVG}</div></div><div class="bd-foot"><div class="bd-teacher talk" id="bd-teacher" aria-hidden="true"><div class="bd-say" id="bd-say"></div>${TEACHER_SVG}</div></div>
    <form class="bd-ask" id="bd-ask"><select id="bd-mode" aria-label="What to do"><option value="ask">Ask a doubt</option><option value="mcq">Explain an MCQ</option><option value="essay">Write an essay</option></select><select id="bd-style" aria-label="Answer style" hidden><option value="long10">10-mark answer</option><option value="short5">5-mark note</option><option value="pg">NEET PG revision</option></select><textarea id="bd-q" rows="1" placeholder="Ask the teacher: about what you marked, or anything on the board" autocomplete="off"></textarea><select id="bd-exam" aria-label="Exam"><option value="mbbs">MBBS</option><option value="neetpg">NEET PG</option><option value="fmge">FMGE</option></select><button class="primary">Go</button></form></div>`;
  bdTheme(vz.title); bdPointer(); bdCount(); { const ex = $('#bd-exam'); if (ex) ex.value = examMode(); const md = $('#bd-mode'); if (md && vz.mode) md.value = vz.mode.kind; bdModeUi(); }
  live.innerHTML = '<span class="dot"></span>LIVE · writing'; vstate('board', 'running'); bdTeach('Let us begin with ' + vz.title, true);
  let n = 0, pins = false, ok = false, fromSaved = false, drew = false, noDiagram = false, flowLines = [], flowN = 0;
  const clock = setInterval(() => { if (!ok && $('#viz-live') === live) live.innerHTML = `<span class="dot"></span>LIVE · writing · ${n} line${n === 1 ? '' : 's'} · ${Math.round((performance.now() - t0) / 1000)} s`; }, 400);
  try {
    const md = vz.mode, course = prefs.get('course') || '';
    const r = md?.kind === 'mcq' ? await api('/api/board/mcq', { json: { text: md.text, question_id: md.id, exam: examMode() }, signal: ctl.signal })
      : md?.kind === 'essay' ? await api('/api/board/essay', { json: { question: vz.title, style: md.style, exam: examMode(), course }, signal: ctl.signal })
      : await api('/api/board', { json: { topic: vz.title, context: vz.context, course, module_id: vz.moduleId || 0 }, signal: ctl.signal });
    const reader = r.body.getReader(), dec = new TextDecoder(); let buf = '';
    for (;;) {
      const { value, done } = await reader.read(); if (done) break;
      buf += dec.decode(value, { stream: true });
      let i;
      while ((i = buf.indexOf('\n')) >= 0) {
        const ev = JSON.parse(buf.slice(0, i) || '{}'); buf = buf.slice(i + 1);
        if (ev.type === 'none') { $('#lines').innerHTML = `<p class="viz-wait" style="margin:30px 0">${esc(ev.text)}</p>`; $('#drawing')?.remove(); live.textContent = ''; ok = true; return; }
        if (ev.type === 'error') throw new Error(ev.text);
        if (ev.type === 'cached') fromSaved = true;
        if (ev.type === 'start') aiNote(ev);
        if (ev.type === 'images') { if (ev.items.length) { drew = true; $('#sheet')?.classList.remove('solo'); drawImages(ev.items); } }
        if (ev.type === 'nodiagram') { noDiagram = true; $('#drawing')?.remove(); $('#sheet')?.classList.add('solo'); }
        if (ev.type === 'visual') { pins = ev.pins.length > 0; $('#sheet')?.classList.remove('solo'); drawOnImage(ev); }
        if (ev.type === 'line') { if (n === 0) { $('#lines').innerHTML = ''; narr = { buf: [], head: '' }; try { audio(); } catch {} } sheetLine(ev.text); narrate(ev.text); n++; }
      }
    }
    narrate('', true); vstate('board', 'done'); ok = true; bdTeach('Any questions? Mark a part and ask me.', false); $('#bd-pen')?.classList.remove('on'); live.innerHTML = fromSaved ? `${n} lines · saved copy, instant` : `${n} lines written in ${Math.round((performance.now() - t0) / 1000)} s`;
    bdSync(); bdCount();
  } catch (e) { if (e.name !== 'AbortError') { const s = $('#lines'); if (s) s.innerHTML = `<p class="viz-wait">${esc(e.message)}</p>`; live.textContent = ''; vstate('board', 'stopped'); } ok = true; }
  finally { clearInterval(clock); }
}
async function boardMap(ctl) {
  let host = $('#bmap') || $('#drawing'); if (!host) return;
  if (host.id === 'drawing') { host.insertAdjacentHTML('beforeend', '<div id="bmap"></div>'); host = $('#bmap'); }
  const lines = []; let n = 0;
  const r = await api('/api/visualize', { json: { kind: 'mind', topic: vz.title, context: vz.context, course: prefs.get('course') || '', module_id: vz.moduleId || 0 }, signal: ctl.signal });
  const reader = r.body.getReader(), dec = new TextDecoder(); let buf = '';
  for (;;) {
    const { value, done } = await reader.read(); if (done) break;
    buf += dec.decode(value, { stream: true });
    let i;
    while ((i = buf.indexOf('\n')) >= 0) {
      const ev = JSON.parse(buf.slice(0, i) || '{}'); buf = buf.slice(i + 1);
      if (ev.type === 'line') { lines.push(ev.text); const before = n; n = drawViz('mind', lines, before, host, true); }
    }
  }
}

// a small drawing on the board can be opened large
document.addEventListener('click', (e) => {
  const m = e.target.closest('#bmap svg'); if (!m) return;
  const d = vdlg(); $('#vd-title').textContent = (vz?.title || 'Drawing'); $('#vd-sub').textContent = 'mind map';
  $('#vd-body').className = 'single'; $('#vd-body').innerHTML = `<div class="dg">${$('#bmap').innerHTML}</div>`; if (!d.open) d.showModal();
});
bgJobs();
document.addEventListener('click', (e) => { if (e.target.closest('[data-casesback]')) { e.preventDefault(); hideOverlays(); showBoard(false); navTo('cases'); } });

// ---- chats saved on this device, searchable, and grouped into projects
const sid = (() => { let v = prefs.get('sid'); if (!v) { v = (crypto.randomUUID?.() || String(Math.random()).slice(2) + Date.now()).replace(/[^a-z0-9]/gi, '').slice(0, 32); prefs.set('sid', v); } return v; })();
let chatId = prefs.get('chat-id') || '', chatProject = prefs.get('chat-project') || '', chatSave = 0, projCache = [];
const newChatId = () => 'c' + Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
function snapshot() {
  return [...chat.children].filter((d) => d.classList.contains('msg') && !d.classList.contains('pending') && /\b(user|brain|note)\b/.test(d.className))
    .map((d) => ({ cls: d.classList.contains('user') ? 'user' : d.classList.contains('brain') ? 'brain' : 'note', html: d.innerHTML.replace(/<canvas[\s\S]*?<\/canvas>/g, '') }));
}
function scheduleSave() {
  clearTimeout(chatSave);
  chatSave = setTimeout(async () => {
    const messages = snapshot(); if (!messages.some((m) => m.cls === 'user')) return;
    if (!chatId) { chatId = newChatId(); prefs.set('chat-id', chatId); }
    try { await api('/api/chats/' + chatId, { method: 'PUT', json: { owner: sid, messages, project_id: chatProject || null } }); } catch {}
  }, 1500);
}
new MutationObserver(scheduleSave).observe(chat, { childList: true, subtree: true, characterData: true });
function chatTag() {
  let t = $('#chat-proj');
  if (!t) { $('#chat-head .who')?.insertAdjacentHTML('beforeend', '<button id="chat-proj" class="proj-tag" hidden></button>'); t = $('#chat-proj'); }
  const p = projCache.find((x) => x.id === chatProject);
  t.hidden = !p; t.textContent = p ? `Project: ${p.name}  ✕` : ''; t.title = 'Take this chat out of the project';
}
document.addEventListener('click', async (e) => { if (e.target.id === 'chat-proj') { chatProject = ''; prefs.set('chat-project', ''); if (chatId) await api('/api/chats/' + chatId, { method: 'PATCH', json: { owner: sid, project_id: '' } }).catch(() => {}); chatTag(); } });
function freshChat(project = '') {
  chatId = ''; prefs.set('chat-id', ''); chatProject = project; prefs.set('chat-project', project);
  api('/api/session/reset?session=' + session, { method: 'POST' }).catch(() => {});
  interrupt(); if (phase !== 'asleep') setPhase('idle'); dockAW(), chat.innerHTML = '';
  addMsg('note', project ? 'New chat in this project.' : 'New conversation.'); chatTag();
}
// "New chat" saves the old one (it already is saved) and starts clean
$('#new-chat').addEventListener('click', () => { chatId = ''; prefs.set('chat-id', ''); chatTag(); }, true);

const ago = (t) => { const s = Date.now() / 1000 - t; return s < 90 ? 'just now' : s < 3600 ? Math.round(s / 60) + ' min ago' : s < 86400 ? Math.round(s / 3600) + ' h ago' : new Date(t * 1000).toLocaleDateString(undefined, { day: 'numeric', month: 'short' }); };
async function loadChats() {
  const q = ($('#ch-q').value || '').trim();
  let r; try { r = await getJSON('/api/chats?owner=' + sid + '&q=' + encodeURIComponent(q)); } catch (e) { return toast(e.message, true); }
  projCache = r.projects; chatTag();
  const row = (c) => `<div class="ch-row ${c.id === chatId ? 'now' : ''}"><button class="ch-open" data-copen="${c.id}"><b>${esc(c.title)}</b><small>${esc(ago(c.updated))}${c.snippet ? ' · ' + esc(c.snippet) : ''}</small></button>
    <select data-cmove="${c.id}" aria-label="Move to a project" title="Move to a project"><option value="">${c.project_id ? 'Take out of project' : 'Add to project…'}</option>${r.projects.filter((p) => p.id !== c.project_id).map((p) => `<option value="${p.id}">${esc(p.name)}</option>`).join('')}</select>
    <button class="ch-x" data-crename="${c.id}" title="Rename">Rename</button><button class="ch-x" data-cdel="${c.id}" title="Delete this chat">Delete</button></div>`;
  if (q) { $('#ch-body').innerHTML = r.chats.length ? `<div class="ch-sec"><h3>${r.chats.length} chat${r.chats.length === 1 ? '' : 's'} mention “${esc(q)}”</h3>${r.chats.map(row).join('')}</div>` : '<p class="muted">No chat mentions that.</p>'; return; }
  const loose = r.chats.filter((c) => !c.project_id);
  $('#ch-body').innerHTML = (r.projects.length ? r.projects.map((p) => `<div class="ch-sec proj"><div class="ch-ph"><div><h3>${esc(p.name)}</h3>${p.notes ? `<p class="muted">${esc(p.notes)}</p>` : ''}</div><span><button class="small" data-pnew="${p.id}">New chat here</button><button class="small" data-pedit="${p.id}">Edit</button><button class="small" data-pdel="${p.id}">Delete</button></span></div>
    ${r.chats.filter((c) => c.project_id === p.id).map(row).join('') || '<p class="muted ch-empty">No chats in this project yet.</p>'}</div>`).join('') : '')
    + `<div class="ch-sec"><h3>${r.projects.length ? 'Not in a project' : 'Recent chats'}</h3>${loose.map(row).join('') || '<p class="muted ch-empty">Nothing yet. Ask the tutor a question and it will appear here.</p>'}</div>`;
}
let chTimer = 0;
$('#ch-q').addEventListener('input', () => { clearTimeout(chTimer); chTimer = setTimeout(loadChats, 250); });
$('#ch-newchat').addEventListener('click', () => { freshChat(); navTo('learn'); goHome(); });
async function projectDialog(p) {
  const d = document.createElement('dialog'); d.className = 'vdlg pdlg';
  d.innerHTML = `<form method="dialog"><h3>${p ? 'Edit project' : 'New project'}</h3><label>Name<input id="pj-n" value="${esc(p?.name || '')}" placeholder="e.g. NEET PG revision, Cardiology rotation" maxlength="80"></label><label>What is it for? (optional)<textarea id="pj-t" rows="3" maxlength="600" placeholder="Exam date, subjects, what you want to cover">${esc(p?.notes || '')}</textarea></label><div class="row"><button value="cancel">Cancel</button><button class="primary" value="ok">${p ? 'Save' : 'Create project'}</button></div></form>`;
  document.body.append(d); d.showModal();
  d.addEventListener('close', async () => {
    const name = $('#pj-n', d).value.trim(), notes = $('#pj-t', d).value; const ok = d.returnValue === 'ok'; d.remove();
    if (!ok) return; if (!name) return toast('Give the project a name.', true);
    try { if (p) await api('/api/projects/' + p.id, { method: 'PUT', json: { owner: sid, name, notes } }); else await api('/api/projects', { json: { owner: sid, name, notes } }); } catch (e) { return toast(e.message, true); }
    loadChats();
  });
  setTimeout(() => $('#pj-n', d).focus(), 50);
}
$('#ch-newproj').addEventListener('click', () => projectDialog(null));
$('#ch-body').addEventListener('click', async (e) => {
  const t = e.target, go = (sel) => t.closest(sel)?.dataset;
  if (go('[data-copen]')) {
    const c = await getJSON('/api/chats/' + go('[data-copen]').copen + '?owner=' + sid).catch((x) => toast(x.message, true)); if (!c) return;
    chatId = c.id; prefs.set('chat-id', c.id); chatProject = c.project_id || ''; prefs.set('chat-project', chatProject);
    await api('/api/session/reset?session=' + session, { method: 'POST' }).catch(() => {});
    dockAW(), chat.innerHTML = ''; c.messages.forEach((m) => { const d = document.createElement('div'); d.className = 'msg ' + m.cls; d.innerHTML = m.html; chat.append(d); });
    addMsg('note', 'This is a saved chat. Ask a follow-up; the tutor answers from what you open now, not from this thread.'); chatTag(); goHome(); chat.scrollTop = chat.scrollHeight; return;
  }
  if (go('[data-cdel]')) { if (!confirm('Delete this chat?')) return; await api('/api/chats/' + go('[data-cdel]').cdel + '?owner=' + sid, { method: 'DELETE' }); if (go('[data-cdel]').cdel === chatId) { chatId = ''; prefs.set('chat-id', ''); } return loadChats(); }
  if (go('[data-crename]')) { const id = go('[data-crename]').crename, cur = t.closest('.ch-row').querySelector('b').textContent, n = prompt('Rename this chat', cur); if (n?.trim()) { await api('/api/chats/' + id, { method: 'PATCH', json: { owner: sid, title: n } }); loadChats(); } return; }
  if (go('[data-pnew]')) { freshChat(go('[data-pnew]').pnew); goHome(); return; }
  if (go('[data-pedit]')) return projectDialog(projCache.find((p) => p.id === go('[data-pedit]').pedit));
  if (go('[data-pdel]')) { if (!confirm('Delete this project? Its chats are kept.')) return; await api('/api/projects/' + go('[data-pdel]').pdel + '?owner=' + sid, { method: 'DELETE' }); if (chatProject === go('[data-pdel]').pdel) { chatProject = ''; prefs.set('chat-project', ''); chatTag(); } loadChats(); }
});
$('#ch-body').addEventListener('change', async (e) => { const s = e.target.closest('[data-cmove]'); if (!s) return; await api('/api/chats/' + s.dataset.cmove, { method: 'PATCH', json: { owner: sid, project_id: s.value } }); if (s.dataset.cmove === chatId) { chatProject = s.value; prefs.set('chat-project', s.value); } loadChats(); });
// every launch starts with a clean chat; earlier chats are kept under Chats
(async () => {
  chatId = ''; prefs.set('chat-id', ''); chatProject = ''; prefs.set('chat-project', ''); chatTag();
  const r = await getJSON('/api/chats?owner=' + sid).catch(() => null); if (r) projCache = r.projects;
})();

// ---- sound controls in the chat header: speaker on/off with volume, microphone mute / unmute
{
  const ico = {
    spkOn: '<svg viewBox="0 0 24 24"><path d="M4 9.5v5h3.5L12 18.5v-13L7.5 9.5Z"/><path d="M15.5 9a4 4 0 0 1 0 6M18 6.5a7.5 7.5 0 0 1 0 11"/></svg>',
    spkOff: '<svg viewBox="0 0 24 24"><path d="M4 9.5v5h3.5L12 18.5v-13L7.5 9.5Z"/><path d="m16 9.5 5 5M21 9.5l-5 5"/></svg>',
    micOn: '<svg viewBox="0 0 24 24"><rect x="9" y="3.5" width="6" height="11" rx="3"/><path d="M5.5 11.5a6.5 6.5 0 0 0 13 0M12 18v3"/></svg>',
    micOff: '<svg viewBox="0 0 24 24"><rect x="9" y="3.5" width="6" height="11" rx="3"/><path d="M5.5 11.5a6.5 6.5 0 0 0 13 0M12 18v3M4 4l16 16"/></svg>' };
  $('#chat-foot .opts').insertAdjacentHTML('afterbegin', `<div class="audio-ctl"><button type="button" id="spk" class="icon-btn" aria-label="Speaker"></button><input type="range" id="vol" min="0" max="1" step="0.05" aria-label="Volume" title="Volume"><button type="button" id="mic2" class="icon-btn" aria-label="Microphone"></button></div>`);
  const draw = () => {
    const sp = $('#voice').checked, mic = $('#mic').getAttribute('aria-pressed') === 'true';
    $('#spk').innerHTML = sp ? ico.spkOn : ico.spkOff; $('#spk').classList.toggle('off', !sp); $('#spk').title = sp ? 'Mute the tutor' : 'Unmute the tutor';
    $('#mic2').innerHTML = mic ? ico.micOn : ico.micOff; $('#mic2').classList.toggle('off', !mic); $('#mic2').title = mic ? 'Mute your microphone' : 'Unmute your microphone (hands-free)';
  };
  $('#vol').value = prefs.get('vol') || 1;
  $('#spk').addEventListener('click', () => { const v = $('#voice'); v.checked = !v.checked; v.dispatchEvent(new Event('change')); draw(); });
  $('#vol').addEventListener('input', (e) => { prefs.set('vol', e.target.value); if (outGain) outGain.gain.value = +e.target.value; if (+e.target.value > 0 && !$('#voice').checked) { $('#voice').checked = true; $('#voice').dispatchEvent(new Event('change')); } draw(); });
  $('#mic2').addEventListener('click', () => $('#mic').click());
  $('#voice').addEventListener('change', draw);
  new MutationObserver(draw).observe($('#mic'), { attributes: true, attributeFilter: ['aria-pressed'] });
  draw();
}

// ---- image analysis: type, organ, structures, purpose and measured properties
const PROP_LABEL = { format: 'Format', width: 'Width (px)', height: 'Height (px)', megapixels: 'Megapixels', colour: 'Colour', brightness: 'Brightness (0–1)', contrast: 'Contrast (0–1)', mode: 'Mode', bytes: 'File size (bytes)', Modality: 'DICOM modality', BodyPartExamined: 'Body part', StudyDescription: 'Study', SeriesDescription: 'Series', ViewPosition: 'View', SliceThickness: 'Slice thickness', Rows: 'Rows', Columns: 'Columns', dark_fraction: 'Dark area (0–1)' };
async function analyseImage(file, libraryFile) {
  const out = $('#an-out'); out.hidden = false; out.scrollIntoView?.({ block: 'nearest' });
  const url = libraryFile ? '/library/' + libraryFile : URL.createObjectURL(file);
  out.innerHTML = `<button class="an-x" data-anx aria-label="Close the analysis">Close</button><div class="an-grid"><figure><img src="${esc(url)}" alt=""></figure><div class="an-res"><p class="viz-wait"><span class="dot"></span> Reading the image… the first read takes up to a minute.</p></div></div>`;
  const fd = new FormData(); if (libraryFile) fd.append('library', libraryFile); else fd.append('file', file);
  let r; try { r = await (await api('/api/image/analyze', { method: 'POST', body: fd })).json(); } catch (e) { $('.an-res', out).innerHTML = `<p class="viz-wait">${esc(e.message)}</p>`; return; }
  const d = r.reading, p = r.properties || {};
  const props = Object.entries(PROP_LABEL).filter(([k]) => p[k] !== undefined && p[k] !== '').map(([k, l]) => `<tr><th>${l}</th><td>${esc(String(p[k]))}</td></tr>`).join('');
  $('.an-res', out).innerHTML = d ? `<div class="an-top"><span class="tag">${esc(d.image_type)}</span><span class="tag conf-${esc(d.confidence)}">${esc(d.confidence)} confidence</span></div>
      <h3>${esc(d.title)}</h3>
      <table class="an-t"><tr><th>Organ / region</th><td>${esc(d.organ_or_region)}</td></tr><tr><th>System</th><td>${esc(d.system)}</td></tr>${d.view_or_plane ? `<tr><th>View / plane</th><td>${esc(d.view_or_plane)}</td></tr>` : ''}<tr><th>Purpose</th><td>${esc(d.purpose)}</td></tr></table>
      ${d.structures?.length ? `<p class="an-h">Structures</p><p class="an-chips">${d.structures.map((s) => `<span>${esc(s)}</span>`).join('')}</p>` : ''}
      ${d.key_points?.length ? `<p class="an-h">Teaching points</p><ul>${d.key_points.map((s) => `<li>${esc(s)}</li>`).join('')}</ul>` : ''}
      ${d.visible_text ? `<p class="an-h">Text on the image</p><p>${esc(d.visible_text)}</p>` : ''}
      <details><summary>Measured properties</summary><table class="an-t">${props}</table></details>
      <p class="muted small">${esc(r.caution || '')} ${esc(r.engine?.note || '')}</p>
      <div class="row"><button class="small" data-an-board="${esc(d.organ_or_region)}">Explain ${esc(d.organ_or_region)} on the board</button></div>`
    : `<p class="viz-wait">${esc(r.error || 'Could not read this image.')}</p><details open><summary>Measured properties</summary><table class="an-t">${props}</table></details>`;
}
$('#an-file').addEventListener('change', (e) => { const f = e.target.files[0]; if (f) analyseImage(f); e.target.value = ''; });
document.addEventListener('click', (e) => { const b = e.target.closest('[data-an-board]'); if (b) { navTo('learn'); ask('Explain ' + b.dataset.anBoard + ' on the board'); } });

// ---- Test: build a Grand Test, Part Test, Subject / Topic test or quick revision, take it with a timer, review it
let tmeta = null, tcfg = { kind: 'gt', subjects: [], mode: 'exam', marking: 'neet' }, T = null, tclock = 0;
const mmss = (s) => { s = Math.max(0, Math.round(s)); const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60); return (h ? h + ':' + String(m).padStart(2, '0') : m) + ':' + String(s % 60).padStart(2, '0'); };
async function loadTest() {
  clearInterval(tclock);
  const root = $('#test-root');
  if (!tmeta) { try { tmeta = await getJSON('/api/tests/meta'); } catch (e) { return toast(e.message, true); } }
  const saved = (() => { try { return JSON.parse(localStorage.getItem('test-live') || 'null'); } catch { return null; } })();
  if (saved && saved.sid === sid) { try { const t = await getJSON(`/api/tests/${saved.id}?owner=${sid}`); if (!t.submitted) { T = { ...t, answers: saved.answers || {}, marked: saved.marked || [], at: saved.at || 0, endAt: saved.endAt || 0, feedback: {} }; return runTest(); } } catch {} localStorage.removeItem('test-live'); }
  let hist = []; try { hist = await getJSON('/api/tests?owner=' + sid); } catch {}
  const k = tmeta.kinds[tcfg.kind], needSubs = tcfg.kind === 'pt', oneSub = tcfg.kind === 'subject';
  const count = +($('#t-count')?.value || k.count);
  root.innerHTML = `<div class="t-wrap"><section class="t-build"><h2>Test</h2><p class="muted">Build a test from the question bank, set the time, and take it like the exam.</p>
    <div class="t-kinds">${Object.entries(tmeta.kinds).map(([id, x]) => `<button class="${tcfg.kind === id ? 'on' : ''}" data-tk="${id}"><b>${x.short}</b><span>${esc(x.name)}</span><small>${esc(x.blurb)}</small></button>`).join('')}</div>
    <div class="t-form">
      ${needSubs || oneSub ? `<div class="t-field"><label>${oneSub ? 'Subject' : 'Subjects'}</label><div class="t-chips">${tmeta.subjects.map((s) => `<button class="${tcfg.subjects.includes(s) ? 'on' : ''}" data-ts="${esc(s)}">${esc(s)}</button>`).join('')}</div></div>` : ''}
      ${tcfg.kind === 'topic' ? `<div class="t-field"><label>Topic</label><input id="t-topic" placeholder="For example: nephrotic syndrome, brachial plexus, beta blockers" value="${esc(tcfg.topic || '')}"></div>` : ''}
      <div class="t-row">
        <div class="t-field"><label>Questions</label><input id="t-count" type="number" min="5" max="200" value="${count}"></div>
        <div class="t-field"><label>Time (minutes)</label><input id="t-min" type="number" min="5" max="240" value="${tcfg.mode === 'exam' ? (+($('#t-min')?.value) || Math.ceil(count * 1.05)) : ''}" ${tcfg.mode === 'exam' ? '' : 'disabled placeholder="No limit"'}></div>
        <div class="t-field"><label>Mode</label><div class="seg"><button class="${tcfg.mode === 'exam' ? 'on' : ''}" data-tm="exam">Timed exam</button><button class="${tcfg.mode === 'practice' ? 'on' : ''}" data-tm="practice">Practice</button></div></div>
        <div class="t-field"><label>Marking</label><select id="t-mark"><option value="neet" ${tcfg.marking === 'neet' ? 'selected' : ''}>+4 correct, −1 wrong (NEET PG)</option><option value="plain" ${tcfg.marking === 'plain' ? 'selected' : ''}>+1 correct, no negative</option><option value="quarter" ${tcfg.marking === 'quarter' ? 'selected' : ''}>+1 correct, −¼ wrong</option></select></div>
      </div>
      <p class="muted small">${tcfg.mode === 'exam' ? `${k.name}: the time is fixed when you start and the test submits itself when it runs out. About a minute per question is the exam pace.` : 'Practice: no timer. After you choose an answer you see the correct one and its explanation.'}</p>
      <button class="primary t-go" id="t-start">Start ${esc(k.name)}</button></div></section>
    <section class="t-hist"><h3>My tests</h3>${hist.length ? hist.map((h) => `<button class="t-h" data-th="${h.id}" data-sub="${h.submitted ? 1 : 0}"><span><b>${esc(h.title)}</b><small>${new Date(h.created * 1000).toLocaleDateString(undefined, { day: 'numeric', month: 'short' })} · ${h.count} questions${h.minutes ? ' · ' + h.minutes + ' min' : ''}</small></span><em>${h.submitted ? h.score + '/' + h.total : 'not finished'}</em></button>`).join('') : '<p class="muted">Tests you take appear here with their score.</p>'}</section></div>`;
}
document.addEventListener('click', async (e) => {
  const tk = e.target.closest('[data-tk]'); if (tk) { tcfg.kind = tk.dataset.tk; tcfg.subjects = []; const k = tmeta.kinds[tcfg.kind]; loadTest().then(() => { $('#t-count').value = k.count; if ($('#t-min')) $('#t-min').value = k.minutes; }); return; }
  const ts = e.target.closest('[data-ts]'); if (ts) { const s = ts.dataset.ts; if (tcfg.kind === 'subject') tcfg.subjects = [s]; else tcfg.subjects = tcfg.subjects.includes(s) ? tcfg.subjects.filter((x) => x !== s) : [...tcfg.subjects, s]; tcfg.topic = $('#t-topic')?.value || tcfg.topic; const c = $('#t-count').value, m = $('#t-min')?.value; loadTest().then(() => { $('#t-count').value = c; if ($('#t-min') && m) $('#t-min').value = m; }); return; }
  const tm = e.target.closest('[data-tm]'); if (tm) { tcfg.mode = tm.dataset.tm; const c = $('#t-count').value; loadTest().then(() => { $('#t-count').value = c; }); return; }
  if (e.target.id === 't-start') {
    tcfg.topic = $('#t-topic')?.value || ''; tcfg.marking = $('#t-mark').value;
    const b = e.target; b.disabled = true; b.textContent = 'Building your test…';
    try { const t = await (await api('/api/tests', { json: { owner: sid, kind: tcfg.kind, subjects: tcfg.subjects, topic: tcfg.topic, count: +$('#t-count').value, minutes: +($('#t-min')?.value || 0), marking: tcfg.marking, mode: tcfg.mode } })).json(); startTest(t); }
    catch (err) { toast(err.message, true); b.disabled = false; b.textContent = 'Start'; }
    return;
  }
  const th = e.target.closest('[data-th]'); if (th) { if (th.dataset.sub === '1') { const r = await getJSON(`/api/tests/${th.dataset.th}/result?owner=${sid}`).catch((x) => toast(x.message, true)); if (r) { T = { id: th.dataset.th }; showResult(r); } } else { const t = await getJSON(`/api/tests/${th.dataset.th}?owner=${sid}`); startTest(t); } return; }
});
function startTest(t) {
  T = { ...t, answers: {}, marked: [], at: 0, endAt: t.minutes ? Date.now() + t.minutes * 60000 : 0, feedback: {} };
  saveLive(); runTest();
}
const saveLive = () => { try { localStorage.setItem('test-live', JSON.stringify({ sid, id: T.id, answers: T.answers, marked: T.marked, at: T.at, endAt: T.endAt })); } catch {} };
function runTest() {
  clearInterval(tclock);
  const root = $('#test-root'), Q = T.questions;
  const draw = () => {
    const q = Q[T.at], pick = T.answers[q.id], fb = T.feedback[q.id], practice = T.mode === 'practice';
    root.innerHTML = `<div class="t-run"><header class="t-top"><div><b>${esc(T.title)}</b><small>Question ${q.n} of ${Q.length} · ${esc(q.subject || '')}</small></div><div class="t-right"><span class="t-clock" id="t-clock">${T.endAt ? mmss((T.endAt - Date.now()) / 1000) : 'No time limit'}</span><button class="primary" id="t-submit">Submit test</button></div></header>
      <div class="t-body"><section class="t-q"><p class="t-stem">${esc(q.stem)}</p>
        <div class="t-opts">${q.options.map(([l, v]) => `<button class="${pick === l ? 'on' : ''} ${fb ? (l === fb.correct ? 'right' : pick === l ? 'wrong' : '') : ''}" data-topt="${esc(l)}" ${fb ? 'disabled' : ''}><b>${esc(l)}</b><span>${esc(v)}</span></button>`).join('')}</div>
        ${fb ? `<div class="t-why ${fb.right ? 'ok' : 'no'}"><b>${fb.right ? 'Correct.' : 'The answer is ' + esc(fb.correct) + '.'}</b> ${esc(fb.explanation || '')}</div>` : ''}
        <div class="t-nav"><button data-tnav="-1" ${T.at === 0 ? 'disabled' : ''}>← Previous</button><button data-tmark>${T.marked.includes(q.id) ? 'Unmark' : 'Mark for review'}</button>${pick && !practice ? '<button data-tclear>Clear answer</button>' : ''}<button class="primary" data-tnav="1" ${T.at === Q.length - 1 ? 'disabled' : ''}>Next →</button></div></section>
        <aside class="t-pal"><p class="t-ph">Questions <small>${Object.keys(T.answers).length} of ${Q.length} answered</small></p><div class="t-grid">${Q.map((x, i) => `<button class="${i === T.at ? 'cur' : ''} ${T.answers[x.id] ? 'ans' : ''} ${T.marked.includes(x.id) ? 'mk' : ''}" data-tgo="${i}">${x.n}</button>`).join('')}</div>
          <p class="t-leg"><span class="ans"></span>answered <span class="mk"></span>marked <span class="cur"></span>this one</p></aside></div></div>`;
  };
  draw(); T.draw = draw;
  if (T.endAt) tclock = setInterval(() => { const left = (T.endAt - Date.now()) / 1000, c = $('#t-clock'); if (c) { c.textContent = mmss(left); c.classList.toggle('low', left < 300); } if (left <= 0) { clearInterval(tclock); toast('Time is up. Submitting your test.'); finishTest(); } }, 500);
}
async function finishTest() {
  clearInterval(tclock);
  const used = T.endAt ? Math.min(T.minutes * 60, Math.round(T.minutes * 60 - (T.endAt - Date.now()) / 1000)) : 0;
  try { const r = await (await api(`/api/tests/${T.id}/submit`, { json: { owner: sid, answers: T.answers, seconds: used } })).json(); try { localStorage.removeItem('test-live'); } catch {} showResult(r); } catch (e) { toast(e.message, true); }
}
document.addEventListener('click', async (e) => {
  if (!T || !$('#test-root .t-run')) return;
  const Q = T.questions, q = Q[T.at];
  const opt = e.target.closest('[data-topt]'); if (opt) { T.answers[q.id] = opt.dataset.topt; if (T.mode === 'practice') { try { T.feedback[q.id] = await getJSON(`/api/tests/${T.id}/check?owner=${sid}&qid=${q.id}&pick=${encodeURIComponent(opt.dataset.topt)}`); } catch {} } saveLive(); return T.draw(); }
  const nav = e.target.closest('[data-tnav]'); if (nav) { T.at = Math.max(0, Math.min(Q.length - 1, T.at + +nav.dataset.tnav)); saveLive(); return T.draw(); }
  const go = e.target.closest('[data-tgo]'); if (go) { T.at = +go.dataset.tgo; saveLive(); return T.draw(); }
  if (e.target.closest('[data-tmark]')) { T.marked = T.marked.includes(q.id) ? T.marked.filter((x) => x !== q.id) : [...T.marked, q.id]; saveLive(); return T.draw(); }
  if (e.target.closest('[data-tclear]')) { delete T.answers[q.id]; saveLive(); return T.draw(); }
  if (e.target.id === 't-submit') { const left = Q.length - Object.keys(T.answers).length; if (confirm(left ? `${left} question${left === 1 ? ' is' : 's are'} not answered. Submit anyway?` : 'Submit your test?')) finishTest(); }
});
function showResult(r) {
  const root = $('#test-root'); T = { ...(T || {}), result: r };
  const subs = Object.entries(r.subjects).map(([s, v]) => [s, v, v.correct + v.wrong + v.skipped]).sort((a, b) => b[2] - a[2]);
  const show = (f) => r.review.filter((x) => f === 'all' || x.state === f);
  const list = (f) => show(f).map((x) => `<div class="t-rv ${x.state}"><p><span class="n">Q${x.n}</span><span class="tag">${esc(x.subject || '')}</span><span class="st2 ${x.state}">${x.state === 'skipped' ? 'Not answered' : x.state === 'correct' ? 'Correct' : 'Wrong'}</span></p><p class="t-stem">${esc(x.stem)}</p>
      <div class="t-opts sm">${x.options.map(([l, v]) => `<div class="${l === x.answer ? 'right' : l === x.yours ? 'wrong' : ''}"><b>${esc(l)}</b><span>${esc(v)}</span>${l === x.answer ? '<em>correct</em>' : l === x.yours ? '<em>your answer</em>' : ''}</div>`).join('')}</div>
      ${x.explanation ? `<p class="t-why-s">${esc(x.explanation)}</p>` : ''}</div>`).join('') || '<p class="muted">Nothing here.</p>';
  root.innerHTML = `<div class="t-res"><header><h2>${esc(r.title)}</h2><button id="t-new" class="primary">New test</button></header>
    <div class="t-score"><div class="big"><b>${r.score}</b><span>of ${r.total} marks · ${r.percent}%</span></div><div><b>${r.correct}</b><span>correct</span></div><div><b>${r.wrong}</b><span>wrong</span></div><div><b>${r.skipped}</b><span>not answered</span></div><div><b>${r.accuracy}%</b><span>accuracy on attempted</span></div>${r.seconds ? `<div><b>${mmss(r.seconds)}</b><span>time taken</span></div>` : ''}</div>
    <h3>By subject</h3><table class="t-sub"><thead><tr><th>Subject</th><th>Correct</th><th>Wrong</th><th>Skipped</th><th>Accuracy</th></tr></thead><tbody>${subs.map(([s, v]) => `<tr><td>${esc(s)}</td><td>${v.correct}</td><td>${v.wrong}</td><td>${v.skipped}</td><td><span class="mbar"><i style="width:${Math.round(100 * v.correct / Math.max(1, v.correct + v.wrong))}%"></i></span> ${Math.round(100 * v.correct / Math.max(1, v.correct + v.wrong))}%</td></tr>`).join('')}</tbody></table>
    <h3>Review</h3><div class="seg" id="t-rf"><button class="on" data-trf="wrong">Wrong <small>${r.wrong}</small></button><button data-trf="skipped">Not answered <small>${r.skipped}</small></button><button data-trf="correct">Correct <small>${r.correct}</small></button><button data-trf="all">All</button></div><div id="t-rlist">${list('wrong')}</div></div>`;
  root._list = list;
}
document.addEventListener('click', (e) => {
  const f = e.target.closest('[data-trf]'); if (f) { $$('#t-rf button').forEach((b) => b.classList.toggle('on', b === f)); $('#t-rlist').innerHTML = $('#test-root')._list(f.dataset.trf); }
  if (e.target.id === 't-new') { T = null; loadTest(); }
  const x = e.target.closest('[data-trexp]'); if (x && T?.result) { const q = T.result.review.find((r) => r.id === +x.dataset.trexp); navTo('learn'); ask(`Explain this question on the board: ${q.stem} Options: ${q.options.map(([l, v]) => l + '. ' + v).join('; ')}. Correct answer: ${q.answer}.`); }
});

// ---- a case at a glance: key features, red flags, differentials, tests, management, and more pictures
async function glance(id) {
  const box = $('#cs-glance'); if (!box) return;
  let r; try { r = await getJSON(`/api/cases/${id}/synthesis`); } catch (e) { if ($('#cs-glance')) $('#cs-glance').innerHTML = `<h3>At a glance</h3><p class="muted">${esc(e.message)}</p>`; return; }
  if (!caseNow || caseNow.id !== id || !$('#cs-glance')) return;
  const s = r.summary, ul = (a) => `<ul>${a.map((x) => `<li>${esc(x)}</li>`).join('')}</ul>`;
  $('#cs-glance').innerHTML = `<h3>At a glance</h3><p class="gl-one">${esc(s.one_liner)}</p>
    <div class="gl-grid">
      <div class="gl-card"><h4>Key features</h4>${ul(s.key_features)}</div>
      <div class="gl-card red"><h4>Red flags</h4>${ul(s.red_flags)}</div>
      <div class="gl-card wide"><h4>Differential diagnosis</h4><table><thead><tr><th>Condition</th><th>For</th><th>Against</th></tr></thead><tbody>${s.differentials.map((d) => `<tr><td><b>${esc(d.dx)}</b></td><td>${esc(d.for)}</td><td>${esc(d.against)}</td></tr>`).join('')}</tbody></table></div>
      <div class="gl-card wide"><h4>Investigations</h4><table><thead><tr><th>Test</th><th>In this case</th></tr></thead><tbody>${s.investigations.map((d) => `<tr><td><b>${esc(d.test)}</b></td><td>${esc(d.finding)}</td></tr>`).join('')}</tbody></table></div>
      <div class="gl-card"><h4>Management, in order</h4><ol>${s.management.map((x) => `<li>${esc(x)}</li>`).join('')}</ol></div>
      <div class="gl-card"><h4>Exam pearls</h4>${ul(s.pearls)}${s.mnemonic ? `<p class="gl-mn"><b>Mnemonic:</b> ${esc(s.mnemonic)}</p>` : ''}</div>
    </div><p class="ai-note"><b>Summarised by highly trained AI models from this case.</b> Please verify with the source.</p>`;
  if (r.images.length) { $('#cs-more').hidden = false; $('#cs-pics').innerHTML = r.images.map((im) => `<button class="cs-pic" data-lbimg="${esc(im.file)}" data-lbcap="${esc(im.topic + ' — ' + im.caption)}"><img src="/library/${esc(im.file)}" alt="${esc(im.topic)}" loading="lazy"><span>${esc(im.topic)}</span></button>`).join(''); }
}
document.addEventListener('click', (e) => { const b = e.target.closest('[data-lbimg]'); if (!b) return; $('#lightbox img').src = '/library/' + b.dataset.lbimg; $('#lightbox p').textContent = b.dataset.lbcap; $('#lightbox').showModal(); });

// the chat sits in the middle of the page on Home; when something is opened (a board, a topic, an image, a page) it moves to the right
{
  const app = $('#app'), st = $('#stage');
  const AW = $('#avatar-wrap');
  const sync = () => {
    const home = !app.classList.contains('open') && !st.classList.contains('board') && !st.classList.contains('reading');
    app.classList.toggle('is-home', home);
    const slot = $('#chat-empty .home-avatar');
    if (home && slot) { if (AW.parentElement !== slot) slot.append(AW); } else if (AW.parentElement !== $('#chat-head')) $('#chat-head').append(AW);       // the heart and ECG line live under the logo on Home, in the chat header otherwise
  };
  new MutationObserver(() => { if (!AW.isConnected) $('#chat-head').append(AW); sync(); }).observe($('#chat'), { childList: true });
  new MutationObserver(sync).observe(app, { attributes: true, attributeFilter: ['class'] });
  new MutationObserver(sync).observe(st, { attributes: true, attributeFilter: ['class'] });
  sync();
}

// ---- progress marks on the Show-as tabs: orange = in progress, green = done, red = stopped
function paintStates() { $$('[data-vk]').forEach((b) => { const i = $('.vd', b); if (i) i.dataset.s = vz?.state?.[b.dataset.vk] || ''; }); }
function vstate(k, s) { if (!vz) return; vz.state[k] = s; paintStates(); }
let vzPoll = 0;
function pollStates() {
  clearInterval(vzPoll);
  vzPoll = setInterval(async () => {
    if (!vz) return clearInterval(vzPoll);
    let r; try { r = await getJSON('/api/viz/jobs'); } catch { return; }
    if (!vz) return;
    for (const k of ['board', 'mind', 'flow', 'table']) {
      if (vz.state[k] && vz.state[k] !== 'running') continue;
      const j = (r.jobs || []).find((x) => x.kind === k && x.topic === vz.title && x.module_id === (vz.moduleId || 0));
      if (j) vz.state[k] = j.done ? 'done' : (j.failed || j.none) ? 'stopped' : 'running';
    }
    paintStates();
  }, 2000);
}

// ---- "Aa": the student chooses the handwriting style and how big the writing is
{
  const root = document.documentElement;
  const FONTS = { 'Edu SA Hand': '"Edu SA Hand", "Handlee"', 'Handlee': '"Handlee"', 'Patrick Hand': '"Patrick Hand", "Handlee"', 'Kalam Light': '"Kalam Light", "Handlee"', 'Shadows Into Light Two': '"Shadows Into Light Two", "Handlee"' };
  const apply = () => { root.style.setProperty('--hs', prefs.get('hs') || '1'); root.style.setProperty('--hand', (FONTS[prefs.get('hf')] || FONTS['Edu SA Hand']) + ', "Kohinoor Devanagari", "Segoe Print", cursive'); };
  apply();
  const btn = document.createElement('button'); btn.id = 'aa-btn'; btn.type = 'button'; btn.className = 'ghost'; btn.textContent = 'Aa'; btn.title = 'Writing size and handwriting style';
  const pop = document.createElement('div'); pop.id = 'aa-pop'; pop.hidden = true;
  pop.innerHTML = `<label>Writing size <b id="aa-v"></b></label><input type="range" id="aa-size" min="0.6" max="1.6" step="0.05"><label>Handwriting style</label><select id="aa-font">${Object.keys(FONTS).map((f) => `<option>${f}</option>`).join('')}</select><p class="aa-sample">Nephron: 1, 2, 3 — Heart failure</p><button type="button" class="small" id="aa-reset">Reset</button>`;
  $('#hand-btn').before(btn); document.body.append(pop);
  const show = () => { $('#aa-size').value = prefs.get('hs') || '1'; $('#aa-font').value = prefs.get('hf') || 'Edu SA Hand'; $('#aa-v').textContent = Math.round(+($('#aa-size').value) * 100) + '%'; };
  btn.addEventListener('click', (e) => { e.stopPropagation(); pop.hidden = !pop.hidden; if (!pop.hidden) { const r = btn.getBoundingClientRect(); pop.style.top = r.bottom + 8 + 'px'; pop.style.left = Math.max(8, Math.min(r.left, innerWidth - 280)) + 'px'; show(); } });
  document.addEventListener('click', (e) => { if (!pop.hidden && !e.target.closest('#aa-pop')) pop.hidden = true; });
  $('#aa-size').addEventListener('input', (e) => { prefs.set('hs', e.target.value); apply(); $('#aa-v').textContent = Math.round(+e.target.value * 100) + '%'; });
  $('#aa-font').addEventListener('change', (e) => { prefs.set('hf', e.target.value); apply(); });
  $('#aa-reset').addEventListener('click', () => { prefs.set('hs', '1'); prefs.set('hf', 'Edu SA Hand'); apply(); show(); });
}
// the splash: the logo, then the app
{ const sp = $('#splash'); if (sp) { setTimeout(() => sp.classList.add('out'), 900); setTimeout(() => sp.remove(), 1500); } }
document.addEventListener('click', (e) => { if (e.target.closest('[data-anx]')) $('#an-out').hidden = true; });

// Home shows the tutor's heart and ECG line awake and moving, even before the first question
try { avatar.setState('idle'); } catch {}


// ---- labelled figures from the verified textbooks: in chat answers and on the Images page
const kbFigStore = {};
let bkFigs = { off: 0, items: [], total: 0 };
async function loadBookFigs(more) {
  const box = $('#bk-figs'); if (!box) return;
  if (!more) bkFigs = { off: 0, items: [], total: 0 };
  try {
    const r = await getJSON(`/api/figures?limit=24&offset=${bkFigs.off}&q=${encodeURIComponent($('#lib-q')?.value || '')}&subject=${encodeURIComponent($('#lib-subject')?.value || '')}`);
    bkFigs.items = bkFigs.items.concat(r.items); bkFigs.total = r.total;
  } catch { return; }
  box.innerHTML = bkFigs.total ? `<details class="lt-sub" open><summary><b>From your textbooks</b><small>${bkFigs.total.toLocaleString()} labelled figure${bkFigs.total === 1 ? '' : 's'}</small></summary>
    <div class="bk-grid">${bkFigs.items.map((f, i) => `<button class="bkcard" data-bkfig="${i}"><img loading="lazy" src="${esc(f.image)}" alt=""><b>${esc(f.caption || 'Figure')}</b><small>${esc(f.subject)} · ${esc(f.page)} · ${f.labels.length} label${f.labels.length === 1 ? '' : 's'}</small></button>`).join('')}</div>
    ${bkFigs.items.length < bkFigs.total ? '<p style="text-align:center"><button class="bk-more" id="bk-more">Show more</button></p>' : ''}</details>` : '';
}
function openBookFig(f) {
  let dlg = $('#bkfig'); if (!dlg) { dlg = document.createElement('dialog'); dlg.id = 'bkfig'; document.body.appendChild(dlg); }
  const labels = f.boxes || (Array.isArray(f.labels) ? f.labels : []), state = { test: false, shown: new Set() };
  const draw = () => {
    dlg.innerHTML = `<div class="bkf"><div class="bkf-img"><img src="${esc(f.image)}" alt="">${labels.map((l, i) => `<i class="bkf-box ${state.test && !state.shown.has(i) ? 'hid' : ''}" data-i="${i}" title="${state.test && !state.shown.has(i) ? 'Tap to reveal' : esc(l.t)}" style="left:${l.x * 100}%;top:${l.y * 100}%;width:${l.w * 100}%;height:${l.h * 100}%"></i>`).join('')}</div>
      <div class="bkf-side"><b>${esc(f.caption || 'Figure')}</b><small>${esc(f.subject || '')} · ${esc(f.doc || '')}, ${esc(f.page || f.loc || '')}</small>${f.description ? `<p class="bkf-desc">${esc(f.description)}</p>` : ''}
        ${labels.length ? `<div class="bkf-mode"><button class="${state.test ? '' : 'on'}" data-bkmode="0">Study</button><button class="${state.test ? 'on' : ''}" data-bkmode="1">Test yourself</button></div>
        ${state.test ? `<p class="bkf-hint">The labels are covered. Name each structure, then tap its box to check. ${state.shown.size} of ${labels.length} revealed.</p>` : `<ol class="bkf-list">${labels.map((l, i) => `<li data-i="${i}">${esc(l.t)}</li>`).join('')}</ol>`}` : '<p class="bkf-hint">This figure has no printed labels.</p>'}
        <button class="bkf-x" data-bkclose>Close</button></div></div>`;
    const hl = (i, on) => { dlg.querySelector(`.bkf-box[data-i="${i}"]`)?.classList.toggle('on', on); dlg.querySelector(`.bkf-list li[data-i="${i}"]`)?.classList.toggle('on', on); };
    dlg.querySelectorAll('.bkf-box, .bkf-list li').forEach((el) => { el.onmouseenter = () => hl(el.dataset.i, true); el.onmouseleave = () => hl(el.dataset.i, false); });
    dlg.querySelectorAll('.bkf-box').forEach((el) => el.onclick = () => { if (state.test) { state.shown.add(+el.dataset.i); draw(); } });
    dlg.querySelectorAll('[data-bkmode]').forEach((el) => el.onclick = () => { state.test = el.dataset.bkmode === '1'; state.shown.clear(); draw(); });
    dlg.querySelector('[data-bkclose]').onclick = () => dlg.close();
  };
  draw(); if (!dlg.open) dlg.showModal();
}
document.addEventListener('click', (e) => {
  const a = e.target.closest('[data-bkfig]'); if (a) return openBookFig(bkFigs.items[+a.dataset.bkfig]);
  const b = e.target.closest('[data-kbfig]'); if (b && kbFigStore[b.dataset.kbfig]) return openBookFig(kbFigStore[b.dataset.kbfig]);
  if (e.target.id === 'bk-more') { bkFigs.off = bkFigs.items.length; loadBookFigs(true); }
  if (e.target.id === 'bkfig') e.target.close();
});


// ---- the 3-D anatomy atlas: one entry on the Images page; everything in it comes from the admin's published atlas
async function loadModels3d() {
  const box = $('#bk-3d'); if (!box) return;
  box.innerHTML = `<div class="x3-banner"><div><b>3-D anatomy atlas</b><span>A male and a female body with every organ in its true place, plus skeleton and muscles. Tap a structure to name it, cut the body open, see through layers, or test yourself.</span></div><button data-x3="">Open</button></div>`;
}

// ---- interactive 3-D anatomy: build the body from layers, tap structures, hide, isolate, be tested
async function explore3d(model, node) {
  if (model && !/^(hra|bp3d|custom)-/.test(model)) model = 'bp3d-' + model;          // the older atlas tiles name a set by its short key
  try { const m = await import('/static/atlas3d.js'); await m.openAtlas({ focus: model ? { model, node: node || '' } : null, onAsk: (q) => ask(q) }); }
  catch (e) { console.error('3-D atlas:', e); document.documentElement.dataset.a3err = String(e.stack || e).slice(0, 900); document.getElementById('a3d')?.close(); toast('The 3-D atlas could not start: ' + e.message, true); }
}
document.addEventListener('click', (e) => { const a = e.target.closest('[data-x3]'); if (a) explore3d(a.dataset.x3 || '', a.dataset.x3part || ''); });


// The app opens on the learning dashboard, not on the chat (unless a preview or a shared link asked for something else).
if (!location.search && !location.hash) setTimeout(() => { try { navTo('path'); } catch {} }, 0);

// ---- my path: the learning engine's page (today's tasks, one question at a time, the map of what is known)
function loadPath() { import('/static/path.js').then((x) => x.loadPath({ sid, getJSON, api, toast, esc, ask: (q) => ask(q) })).catch((e) => toast('My path could not be opened: ' + e.message, true)); }

// ---- anatomy in motion: photoreal specimen films with an interactive page (shown only after a person has checked each one)
let motionItems = [];
async function loadMotion() {
  const box = $('#mo-page'); if (!box) return;
  try { motionItems = await getJSON('/api/motion'); } catch (e) { return toast(e.message, true); }
  $('#mo-summary').textContent = motionItems.length ? `${motionItems.length} movement${motionItems.length === 1 ? '' : 's'}. A joint cut open and moving, with its angles measured from the film. Open one to watch it or move it yourself.` : 'A joint cut open and moving, with its angles measured from the film.';
  box.innerHTML = motionItems.length ? `<div class="mo-grid">${motionItems.map((m, i) => `<button class="mo-card" data-motion="${i}">${m.poster_url ? `<img loading="lazy" src="${esc(m.poster_url)}" alt="">` : ''}<span><b>${esc(m.title)}</b><small>${esc(m.region || '')}</small></span></button>`).join('')}</div>
    <p class="muted small" style="margin-top:14px">These are illustrations drawn by an AI model and checked by your teachers before they appear here. For naming and exploring every structure, use the 3-D atlas on the Images page.</p>`
    : '<div class="muted" style="padding:28px 0">Nothing here yet. Films appear after a teacher has checked them.</div>';
}
function openMotion(m) {
  import('/static/motionplay.js').then((x) => x.openMotionPlayer(m, { onAsk: (q) => ask(q), onAtlas: (model, node) => explore3d(model, node) })).catch((e) => toast('The film could not be opened: ' + e.message, true));
}
document.addEventListener('click', (e) => { const a = e.target.closest('[data-motion]'); if (a && motionItems[+a.dataset.motion]) openMotion(motionItems[+a.dataset.motion]); });
