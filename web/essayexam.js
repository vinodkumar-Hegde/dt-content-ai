// The essay written as in an exam: a clock, a ruled answer sheet, and a pad to draw the diagram by hand (mouse, finger or pen).
// The state lives on the caller's object E (E.draft, E.strokes, E.startedAt, E.limit), so a redraw of the page never loses the answer or the drawing.
let clock = null, tool = 'pen', drawing = null;
const $ = (s, r = document) => r.querySelector(s);
const INK = { pen: '#1b2357', red: '#c62828' };
const mmss = (s) => `${Math.floor(s / 60)}:${String(Math.max(0, s) % 60).padStart(2, '0')}`;

export function begin(E, marks) { E.startedAt = Date.now(); E.limit = marks >= 10 ? 15 * 60 : 8 * 60; E.strokes = E.strokes || []; E.hand = E.hand ?? true; }

export function drawExam(box, E, H) {
  const e = H.esc, r = E.rubric;
  if (!E.startedAt) begin(E, r.marks);
  box.innerHTML = `<div class="tu-panel ex">
    <div class="ex-head"><div><span class="pt-kind">Essay exam · ${r.marks} marks</span><p class="pt-stem">${e(r.question)}</p></div><div class="ex-clock"><b id="ex-clock">–</b><small>time left</small></div></div>
    <small class="muted">Marked against ${r.n_points} points from your verified books${r.sections.length ? ' (' + r.sections.map(e).join(', ') + ')' : ''}. ${r.status === 'reviewed' ? `Marking list reviewed by ${e(r.reviewer)}.` : 'The marking list is not yet reviewed by faculty: treat the mark as a guide.'}${r.uncovered?.length ? ` Your books gave no marking points for: ${r.uncovered.map(e).join(', ')}.` : ''}</small>
    <div class="ex-two">
      <div class="ex-sheet"><div class="ex-bar"><b>Answer sheet</b><label><input type="checkbox" id="ex-hand" ${E.hand ? 'checked' : ''}> handwriting</label><small class="muted" id="tu-wc"></small></div>
        <textarea id="tu-essay" class="${E.hand ? 'hand' : ''}" placeholder="Write as you would in the exam. Use headings and points. Draw your diagram on the right and refer to it here." spellcheck="false">${e(E.draft || '')}</textarea></div>
      <div class="ex-padwrap"><div class="ex-bar"><b>Diagram</b>
          <span class="ex-tools">${[['pen', 'Pen'], ['red', 'Red pen'], ['text', 'Label'], ['erase', 'Eraser']].map(([k, l]) => `<button type="button" class="${tool === k ? 'on' : ''}" data-ex-tool="${k}">${l}</button>`).join('')}<button type="button" data-ex-undo>Undo</button><button type="button" data-ex-clear>Clear</button></span></div>
        <div class="ex-pad" id="ex-pad"><canvas id="ex-canvas" aria-label="Drawing pad for your diagram"></canvas></div><small class="muted">Draw with the mouse, a finger or a pen. “Label” lets you click and type a name.</small></div>
    </div>
    <div class="pt-go tu-row"><button class="pt-btn ghost" data-tu="essay-new">Leave this exam</button><button class="pt-btn big" data-tu="essay-mark" ${E.busy ? 'disabled' : ''}>${E.busy || 'Hand in'}</button></div></div>`;
  mount(E); tickClock(E);
  const t = $('#tu-essay'); t.addEventListener('input', () => { E.draft = t.value; words(); }); words();
  $('#ex-hand').addEventListener('change', (ev) => { E.hand = ev.target.checked; t.classList.toggle('hand', E.hand); });
}
function words() { const t = $('#tu-essay'), o = $('#tu-wc'); if (t && o) o.textContent = (t.value.match(/\w+/g) || []).length + ' words'; }

function tickClock(E) {
  clearInterval(clock);
  const show = () => { const el = $('#ex-clock'); if (!el) return clearInterval(clock); const left = Math.round(E.limit - (Date.now() - E.startedAt) / 1000); el.textContent = mmss(Math.max(0, left)); el.classList.toggle('low', left <= 60);
    if (left <= 0 && !E.busy) { clearInterval(clock); $('[data-tu="essay-mark"]')?.click(); } };
  show(); clock = setInterval(show, 1000);
}

// ---- the pad: strokes are kept as fractions of the pad's size, so the drawing survives a resize or a redraw
function mount(E) {
  const wrap = $('#ex-pad'), cv = $('#ex-canvas'); if (!cv) return;
  const size = () => { const w = wrap.clientWidth, h = Math.round(w * 0.78), d = window.devicePixelRatio || 1; cv.style.width = w + 'px'; cv.style.height = h + 'px'; cv.width = Math.round(w * d); cv.height = Math.round(h * d); paint(E); };
  const at = (ev) => { const r = cv.getBoundingClientRect(); return [(ev.clientX - r.left) / r.width, (ev.clientY - r.top) / r.height]; };
  cv.addEventListener('pointerdown', (ev) => {
    if (tool === 'text') { if (wrap.querySelector('.ex-label')) return; return label(E, wrap, cv, ev); }
    cv.setPointerCapture(ev.pointerId); drawing = { tool, pts: [at(ev)] }; E.strokes.push(drawing); paint(E); ev.preventDefault();
  });
  cv.addEventListener('pointermove', (ev) => { if (!drawing) return; drawing.pts.push(at(ev)); paint(E); });
  const stop = () => { drawing = null; };
  cv.addEventListener('pointerup', stop); cv.addEventListener('pointercancel', stop);
  wrap.closest('.ex').addEventListener('click', (ev) => {
    const b = ev.target.closest('[data-ex-tool]'); if (b) { tool = b.dataset.exTool; document.querySelectorAll('[data-ex-tool]').forEach((x) => x.classList.toggle('on', x === b)); cv.style.cursor = tool === 'text' ? 'text' : 'crosshair'; }
    if (ev.target.closest('[data-ex-undo]')) { E.strokes.pop(); paint(E); }
    if (ev.target.closest('[data-ex-clear]') && (!E.strokes.length || confirm('Clear the whole diagram?'))) { E.strokes.length = 0; paint(E); }
  });
  new ResizeObserver(size).observe(wrap); size();
}
function label(E, wrap, cv, ev) {
  const r = cv.getBoundingClientRect(), x = ev.clientX - r.left, y = ev.clientY - r.top;
  const inp = document.createElement('input'); inp.className = 'ex-label'; inp.style.left = x + 'px'; inp.style.top = (y - 12) + 'px'; inp.setAttribute('aria-label', 'Label text'); wrap.append(inp);
  let committed = false;                                  // Enter removes the box, which also fires blur: the label must be added once only
  const done = () => { if (committed) return; committed = true; const v = inp.value.trim(); inp.remove(); if (v) { E.strokes.push({ tool: 'text', x: x / r.width, y: y / r.height, text: v.slice(0, 40) }); paint(E); } };
  inp.addEventListener('keydown', (k) => { if (k.key === 'Enter') { k.preventDefault(); done(); } if (k.key === 'Escape') inp.remove(); });
  inp.addEventListener('blur', done, { once: true }); setTimeout(() => inp.focus(), 0); ev.preventDefault();
}
function paint(E, target) {
  const cv = target || $('#ex-canvas'); if (!cv) return; const g = cv.getContext('2d'), W = cv.width, Hh = cv.height, d = W / (parseFloat(cv.style.width) || W);
  g.fillStyle = '#fff'; g.fillRect(0, 0, W, Hh); g.lineCap = 'round'; g.lineJoin = 'round';
  for (const s of E.strokes || []) {
    if (s.tool === 'text') { g.fillStyle = INK.pen; g.font = `${Math.round(19 * d)}px "Edu SA Hand", "Patrick Hand", cursive`; g.textBaseline = 'middle'; g.fillText(s.text, s.x * W, s.y * Hh); continue; }
    g.strokeStyle = s.tool === 'erase' ? '#fff' : INK[s.tool] || INK.pen; g.lineWidth = (s.tool === 'erase' ? 18 : 2.4) * d;
    g.beginPath(); s.pts.forEach(([x, y], i) => (i ? g.lineTo(x * W, y * Hh) : g.moveTo(x * W, y * Hh))); if (s.pts.length === 1) g.lineTo(s.pts[0][0] * W + 0.1, s.pts[0][1] * Hh); g.stroke();
  }
}

// what is handed in with the text: the drawing as a picture (only if something was drawn), and the time taken
export function collect(E) {
  clearInterval(clock);
  const marks = (E.strokes || []).filter((s) => s.tool !== 'erase').length;
  let png = '';
  if (marks) { const cv = document.createElement('canvas'); cv.width = 1000; cv.height = 780; cv.style.width = '1000px'; paint(E, cv); png = cv.toDataURL('image/png'); }
  return { drawing: png, strokes: marks, secs: Math.round((Date.now() - (E.startedAt || Date.now())) / 1000), limit: E.limit || 0 };
}

// on the result page: the student's diagram beside the book's figure, with the book's labels as a self-check list
export function resultExtra(r, H) {
  const e = H.esc, f = r.figure;
  if (!r.drawing && !f) return '';
  const labels = f ? (Array.isArray(f.labels) ? f.labels.map((l) => l.t || l) : String(f.labels || '').split(';')).map((x) => String(x).trim()).filter(Boolean) : [];
  return `<h4>Your diagram${f ? ' and the book’s' : ''}</h4><div class="ex-cmp">
    ${r.drawing ? `<figure><img src="${e(r.drawing)}" alt="Your diagram"><figcaption>Your diagram</figcaption></figure>` : '<figure class="none"><figcaption>You did not draw a diagram. In a 10-mark answer a labelled diagram usually carries marks of its own.</figcaption></figure>'}
    ${f ? `<figure><img src="${e(f.image)}" alt=""><figcaption>${e(f.caption || 'From your books')} <small>${e((f.doc || '').replace(/_/g, ' ').slice(0, 40))} ${e(f.loc || '')}</small></figcaption></figure>` : ''}</div>
    ${labels.length ? `<p class="muted">A diagram is not marked automatically. Check yours against the book: tick each label your diagram shows.</p><div class="ex-ticks">${labels.slice(0, 14).map((l) => `<label><input type="checkbox"> ${e(l)}</label>`).join('')}</div>` : (r.drawing ? '<p class="muted">Your books have no labelled figure matching this question to compare with.</p>' : '')}
    ${r.seconds ? `<p class="muted">Time used: ${mmss(r.seconds)}${r.limit ? ' of ' + mmss(r.limit) : ''}.</p>` : ''}`;
}
