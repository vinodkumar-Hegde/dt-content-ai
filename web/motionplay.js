// Anatomy in motion: our own player for a specimen clip.
// The clip plays; for every frame we know where each structure is and what the joint angle is, so names follow the anatomy as it moves.
// A student can drag the joint, tap a structure for its card (the teacher's note and sentences from the verified books), follow the guided
// steps, or test themselves. Names, notes, steps and measurement labels all come from the admin.
const esc = (s) => String(s ?? '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));

export async function openMotionPlayer(item, { onAsk = null, onAtlas = null } = {}) {
  if (!document.getElementById('mop-css')) { const l = document.createElement('link'); l.id = 'mop-css'; l.rel = 'stylesheet'; l.href = '/static/motionplay.css'; document.head.appendChild(l); }
  let dlg = document.getElementById('mop'); if (!dlg) { dlg = document.createElement('dialog'); dlg.id = 'mop'; document.body.appendChild(dlg); }
  dlg.innerHTML = '<div class="mp"><p class="mp-wait">Opening…</p></div>'; dlg.showModal();
  let D; try { D = await (await fetch(item.data_url)).json(); } catch { dlg.querySelector('.mp-wait').textContent = 'This film could not be opened.'; return; }
  const parts = (item.structures || []).filter((s) => !s.hidden && D.anchors[s.key]);
  const steps = item.chapters || [], measures = (item.measures || []).filter((m) => !m.hidden && D.measures?.[m.key]);
  const aMin = Math.min(...D.angle), aMax = Math.max(...D.angle);
  const S = { mode: 'explore', sel: null, f: 0, step: 0, quiz: null, score: [0, 0], alive: true };

  dlg.innerHTML = `<div class="mp">
    <div class="mp-stage"><div class="mp-frame" style="aspect-ratio:${D.w}/${D.h}"><video src="${esc(item.clip_url)}" muted loop playsinline preload="auto" poster="${esc(item.poster_url || '')}"></video>
        <svg class="mp-ov" viewBox="0 0 ${D.w} ${D.h}" preserveAspectRatio="xMidYMid meet"></svg><div class="mp-ask" id="mp-ask" hidden></div></div>
      <div class="mp-bar"><button id="mp-play" aria-label="Play or pause">Pause</button><input type="range" id="mp-scrub" min="0" max="${D.n - 1}" value="0" aria-label="Move the joint">
        <div class="mp-angle"><small>${esc(item.angle_label || 'Joint angle')}</small><b id="mp-ang">0°</b></div><select id="mp-speed" aria-label="Speed"><option value="1">Normal speed</option><option value="0.5">Half speed</option><option value="0.25">Quarter speed</option></select></div></div>
    <aside class="mp-side"><div class="mp-head"><div><b>${esc(item.title)}</b><small>${esc(item.region || '')}</small></div><button data-mp="close">Close</button></div>
      <div class="mp-tabs"><button data-mode="explore" class="on">Explore</button><button data-mode="labels">All names</button>${steps.length ? '<button data-mode="tour">Steps</button>' : ''}${parts.length >= 4 ? '<button data-mode="test">Test me</button>' : ''}</div>
      <div id="mp-body"></div>
      <div class="mp-meas" id="mp-meas"></div>
      <p class="mp-made">${esc(item.made || '')}</p></aside></div>`;
  const $ = (s) => dlg.querySelector(s), video = $('video'), ov = $('.mp-ov'), R = Math.max(9, D.w / 95);
  const at = (key, f) => D.anchors[key][Math.min(D.n - 1, Math.max(0, f))];
  const name = (key) => parts.find((p) => p.key === key)?.label || key;

  // ---- the overlay: a pin on every structure, following it frame by frame
  function drawOverlay() {
    const f = S.f, q = S.quiz, cx = D.w / 2, H = R * 3, gap = R * 0.5; let pins = '', tags = '';
    const named = [];
    for (const p of parts) {
      const [x, y] = at(p.key, f), sel = S.sel === p.key, flash = q?.flash?.[p.key];
      const show = flash === 'ok' || (S.mode !== 'test' && (S.mode === 'labels' || sel || (S.mode === 'tour' && steps[S.step]?.focus === p.key)));
      if (show) { const w = p.label.length * R * 1.02 + R * 1.6; let left = x < cx;
        if (left && x - R * 2.6 - w < 4) left = false; else if (!left && x + R * 2.6 + w > D.w - 4) left = true;      // a name never leaves the picture
        named.push({ p, x, y, w, left, sel, ly: y }); }
      pins += `<circle cx="${x}" cy="${y}" r="${R * 2.4}" class="mp-hit" data-pin="${esc(p.key)}"/><circle cx="${x}" cy="${y}" r="${R}" class="mp-pin ${sel ? 'sel' : ''} ${flash || ''}" pointer-events="none"/>`;
    }
    for (const side of [true, false]) {                                  // names on one side are stacked so that none covers another
      const col = named.filter((n) => n.left === side).sort((m, n) => m.y - n.y);
      for (let i = 1; i < col.length; i++) if (col[i].ly < col[i - 1].ly + H + gap) col[i].ly = col[i - 1].ly + H + gap;
      const over = col.length ? col[col.length - 1].ly + H / 2 - (D.h - 4) : 0;
      if (over > 0) for (let i = col.length - 1; i >= 0; i--) { col[i].ly -= over; if (i && col[i - 1].ly > col[i].ly - H - gap) col[i - 1].ly = Math.min(col[i - 1].ly, col[i].ly - H - gap + over); }
    }
    const box = (n) => { const tx = n.x + (n.left ? -1 : 1) * R * 2.6; return [n.left ? tx - n.w : tx, n.ly - H / 2, n.w, H]; };
    const all = [...named].sort((m, n) => m.ly - n.ly);                    // a name from the left and one from the right can still meet in the middle: the lower one moves down
    for (let pass = 0; pass < 3; pass++) for (let i = 1; i < all.length; i++) for (let j = 0; j < i; j++) { const [ax, ay, aw] = box(all[i]), [bx2, by, bw] = box(all[j]);
      if (ax < bx2 + bw + gap && bx2 < ax + aw + gap && Math.abs(ay - by) < H + gap) all[i].ly = Math.min(D.h - H / 2 - 4, all[j].ly + H + gap); }
    for (const n of named) { const tx = n.x + (n.left ? -1 : 1) * R * 2.6, bx = n.left ? tx - n.w : tx;
      tags += `<line x1="${n.x}" y1="${n.y}" x2="${tx}" y2="${n.ly}" class="mp-lead"/><rect x="${bx}" y="${n.ly - H / 2}" width="${n.w}" height="${H}" rx="${R * 0.6}" class="mp-tagbg ${n.sel ? 'sel' : ''}"/><text x="${bx + R * 0.8}" y="${n.ly + R * 0.62}" class="mp-tag" font-size="${R * 1.75}">${esc(n.p.label)}</text>`; }
    ov.innerHTML = tags + pins;                                           // pins last, so a name never hides a dot
  }
  function drawNumbers() {
    $('#mp-ang').textContent = D.angle[S.f].toFixed(0) + '°';
    $('#mp-meas').innerHTML = `<div class="mp-m"><span>${esc(item.angle_label || 'Joint angle')}</span><b>${D.angle[S.f].toFixed(1)}°</b><small>${aMin.toFixed(0)}° to ${aMax.toFixed(0)}° in this movement</small></div>`
      + measures.map((m) => `<div class="mp-m"><span>${esc(m.label)}</span><b>${Math.abs(D.measures[m.key][S.f]).toFixed(m.decimals ?? 1)} ${esc(m.unit || '')}</b></div>`).join('');
  }
  function tick() { const f = Math.min(D.n - 1, Math.max(0, Math.round(video.currentTime * D.fps))); if (f !== S.f) { S.f = f; drawOverlay(); drawNumbers(); if (document.activeElement !== $('#mp-scrub')) $('#mp-scrub').value = f; } }
  const loop = () => { if (!S.alive) return; tick(); (video.requestVideoFrameCallback ? video.requestVideoFrameCallback(loop) : requestAnimationFrame(loop)); }; loop();
  const raf = () => { if (!S.alive) return; tick(); requestAnimationFrame(raf); }; if (video.requestVideoFrameCallback) requestAnimationFrame(raf);     // while paused or scrubbing no video frame arrives: keep the overlay in step

  // ---- the panel
  async function card(key) {
    const p = parts.find((x) => x.key === key), box = $('#mp-body'); if (!p) return;
    const head = `<div class="mp-card"><b>${esc(p.label)}</b>${p.note ? `<p>${esc(p.note)}</p>` : ''}<div class="mp-acts">${onAsk ? '<button data-mp="ask" class="pri">Ask the tutor</button>' : ''}<button data-mp="atlas" hidden>See it in 3-D</button></div>`;
    box.innerHTML = head + '</div>';
    let r = null, a = []; try { [r, a] = await Promise.all([fetch('/api/atlas/about?name=' + encodeURIComponent(p.label.toLowerCase())).then((x) => x.json()), fetch('/api/anatomy3d/find?q=' + encodeURIComponent(p.label)).then((x) => x.json())]); } catch {}
    if (S.sel !== key || S.mode !== 'explore') return;
    const quotes = (r?.quotes || []).slice(0, 3);
    box.innerHTML = head + (quotes.length ? `<small class="mp-sub">In your books, word for word</small><ul class="mp-q">${quotes.map((q) => `<li>“${esc(q.text)}” <em>${esc(q.subject)}, ${esc(q.loc)}</em></li>`).join('')}</ul>` : '') + '</div>';
    const b = box.querySelector('[data-mp="atlas"]'); if (b && a?.length && onAtlas) { b.hidden = false; b.onclick = () => { dlg.close(); onAtlas(a[0].model, a[0].node); }; }
  }
  function drawBody() {
    const box = $('#mp-body');
    if (S.mode === 'explore') { if (S.sel) return card(S.sel); box.innerHTML = `<p class="mp-hint">Tap a dot on the film to name that structure. Drag the slider to move the joint yourself.</p><div class="mp-list">${parts.map((p) => `<button data-pick="${esc(p.key)}">${esc(p.label)}</button>`).join('')}</div>`; }
    if (S.mode === 'labels') box.innerHTML = `<p class="mp-hint">Every name stays on its structure as it moves.</p><div class="mp-list">${parts.map((p) => `<button data-pick="${esc(p.key)}">${esc(p.label)}</button>`).join('')}</div>`;
    if (S.mode === 'tour') { const c = steps[S.step]; box.innerHTML = `<div class="mp-card"><small class="mp-sub">Step ${S.step + 1} of ${steps.length}</small><b>${esc(c.title)}</b><p>${esc(c.text)}</p><div class="mp-acts"><button data-mp="prev" ${S.step ? '' : 'disabled'}>Back</button><button data-mp="next" class="pri" ${S.step < steps.length - 1 ? '' : 'disabled'}>Next</button></div></div>`; }
    if (S.mode === 'test') { const q = S.quiz; box.innerHTML = `<div class="mp-card"><small class="mp-sub">${S.score[0]} right of ${S.score[1]}</small><b>Tap: ${esc(name(q.target))}</b><p>${esc(q.note || 'Find it on the film. The names are hidden.')}</p><div class="mp-acts"><button data-mp="show">Show me</button></div></div>`; }
  }
  function nextQuiz() { const pool = parts.filter((p) => p.key !== S.quiz?.target); S.quiz = { target: pool[Math.floor(Math.random() * pool.length)].key, tries: 0, flash: {} }; drawBody(); drawOverlay(); }
  function answer(key) { const q = S.quiz; if (!q || q.done) return; q.tries++;
    if (key === q.target) { q.done = true; S.score[1]++; if (q.tries === 1) S.score[0]++; q.flash = { [q.target]: 'ok' }; q.note = q.tries === 1 ? 'Correct.' : 'Correct this time.'; }
    else if (q.tries >= 2 || key === null) { q.done = true; S.score[1]++; q.flash[q.target] = 'ok'; q.note = 'It is here.'; }
    else { q.flash[key] = 'no'; q.note = `That is the ${name(key).toLowerCase()}. Try once more.`; }
    drawBody(); drawOverlay(); if (q.done) setTimeout(() => S.alive && S.mode === 'test' && nextQuiz(), 1700); }
  function setMode(m) { S.mode = m; S.sel = null; S.quiz = null; dlg.querySelectorAll('[data-mode]').forEach((b) => b.classList.toggle('on', b.dataset.mode === m));
    if (m === 'test') { S.score = [0, 0]; return nextQuiz(); } if (m === 'tour') S.step = 0; drawBody(); drawOverlay(); }

  ov.addEventListener('click', (e) => { const k = e.target.closest('[data-pin]')?.dataset.pin; if (S.mode === 'test') { if (k) answer(k); return; } if (S.mode === 'tour') return; S.sel = k || null; if (k && S.mode !== 'explore') { S.mode = 'explore'; dlg.querySelectorAll('[data-mode]').forEach((b) => b.classList.toggle('on', b.dataset.mode === 'explore')); } drawBody(); drawOverlay(); });
  dlg.onclick = (e) => { const t = e.target, a = t.closest('[data-mp]')?.dataset.mp;
    if (t === dlg || a === 'close') return dlg.close();
    if (t.dataset.mode) return setMode(t.dataset.mode);
    if (t.dataset.pick) { S.mode = 'explore'; dlg.querySelectorAll('[data-mode]').forEach((b) => b.classList.toggle('on', b.dataset.mode === 'explore')); S.sel = t.dataset.pick; drawBody(); return drawOverlay(); }
    if (a === 'prev' || a === 'next') { S.step += a === 'next' ? 1 : -1; drawBody(); return drawOverlay(); }
    if (a === 'show') return answer(null);
    if (a === 'ask' && onAsk && S.sel) { const n = name(S.sel); dlg.close(); onAsk(`Explain the ${n.toLowerCase()}: its attachments, action, nerve supply and what it does in this movement (${item.title.toLowerCase()}).`); } };
  $('#mp-play').onclick = () => { if (video.paused) { video.play(); $('#mp-play').textContent = 'Pause'; } else { video.pause(); $('#mp-play').textContent = 'Play'; } };
  $('#mp-scrub').oninput = (e) => { video.pause(); $('#mp-play').textContent = 'Play'; video.currentTime = (+e.target.value + 0.01) / D.fps; };
  $('#mp-speed').onchange = (e) => { video.playbackRate = +e.target.value; };
  dlg.addEventListener('close', () => { S.alive = false; video.pause(); dlg.innerHTML = ''; }, { once: true });
  drawBody(); drawOverlay(); drawNumbers(); video.play().catch(() => { $('#mp-play').textContent = 'Play'; });
}
