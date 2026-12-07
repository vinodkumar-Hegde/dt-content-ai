// Decorative layers for Home and the chat: aurora background, floating line icons, heart glow, greeting, suggestion chips, typing dots.
// Purely additive: it never moves #avatar-wrap and never touches #chat-empty's existing children.
const $ = (s, r = document) => r.querySelector(s);
const SVG = (p) => `<svg viewBox="0 0 48 48" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${p}</svg>`;
const ICONS = [
  SVG('<path d="M24 41S7 31 7 19a8.5 8.5 0 0 1 17-2 8.5 8.5 0 0 1 17 2c0 12-17 22-17 22Z"/><path d="M11 24h8l3-6 4 11 3-5h8"/>'),                                  // heart
  SVG('<path d="M24 8v18M24 26c-3 6-6 8-10 8s-6-3-6-8c0-7 3-14 7-14 3 0 5 2 5 6M24 26c3 6 6 8 10 8s6-3 6-8c0-7-3-14-7-14-3 0-5 2-5 6"/>'),                       // lungs
  SVG('<path d="M16 38c-5 0-8-3-8-7 0-2 1-4 2-5-2-2-3-4-2-7 1-4 4-5 7-5 1-4 5-6 9-5 4-2 9 1 9 5 4 1 6 4 5 8 0 2-1 4-2 5 1 4-1 8-6 8-3 3-8 3-10 0-1 1-3 3-5 3Z"/><path d="M24 11v26M17 20c3 0 5 2 7 2M31 27c-3 0-5 2-7 2"/>'), // brain
  SVG('<path d="M14 6c0 10 20 10 20 18S14 32 14 42M34 6c0 10-20 10-20 18s20 8 20 18M17 12h14M17 36h14M19 24h10"/>'),                                           // DNA
  SVG('<rect x="6" y="17" width="36" height="14" rx="7" transform="rotate(-35 24 24)"/><path d="m18 14 12 20" transform="rotate(0)"/>'),                         // pill
  SVG('<path d="M12 6v12a8 8 0 0 0 16 0V6M10 6h4M26 6h4M20 26v6a7 7 0 0 0 14 0v-3"/><circle cx="34" cy="26" r="3.5"/>'),                                         // stethoscope
  SVG('<path d="M18 8h8l2 14h-12ZM21 22v6M13 40h22M16 40c0-7 4-12 10-12 4 0 7 2 7 6"/><path d="M30 32h5"/>'),                                                      // microscope
  SVG('<path d="M12 10a4 4 0 1 1 6-2l12 14a4 4 0 1 1 5 5 4 4 0 1 1-6 2L17 15a4 4 0 0 1-5-5Z"/>'),                                                                // bone
  SVG('<path d="M4 24c5-9 12-13 20-13s15 4 20 13c-5 9-12 13-20 13S9 33 4 24Z"/><circle cx="24" cy="24" r="6.5"/><circle cx="24" cy="24" r="2" />'),                // eye
  SVG('<path d="M24 5v38M10 12c8 0 14 3 14 6s-6 6-14 6M38 24c-8 0-14 3-14 6s6 6 14 6M10 18v0"/>'),                                                                // spine/ribs-ish
];
// [icon index, left %, top %, size px, drift seconds, delay s, rotation deg]
const FLOAT = [[0, 7, 14, 54, 38, 0, -8], [1, 88, 20, 58, 44, -9, 6], [2, 16, 66, 62, 46, -17, 5], [3, 80, 70, 56, 40, -5, -10], [4, 44, 9, 36, 34, -12, 12],
  [5, 93, 46, 50, 42, -22, -6], [6, 4, 40, 50, 48, -28, 8], [7, 62, 88, 44, 36, -14, 20], [8, 30, 86, 42, 41, -3, -4], [9, 70, 8, 40, 45, -19, 9]];

function layer() {
  const stage = $('#stage');
  if (!stage || $('#fx-bg')) return;
  const bg = document.createElement('div');
  bg.id = 'fx-bg'; bg.setAttribute('aria-hidden', 'true');
  bg.innerHTML = '<i class="fx-blob b1"></i><i class="fx-blob b2"></i><i class="fx-blob b3"></i><i class="fx-blob b4"></i><div class="fx-floats">'
    + FLOAT.map(([n, l, t, s, d, dl, r]) => `<span class="fx-ico" style="left:${l}%;top:${t}%;width:${s}px;height:${s}px;--d:${d}s;--dl:${dl}s;--r:${r}deg">${ICONS[n]}</span>`).join('') + '</div>';
  stage.prepend(bg);
}

function greeting() {
  const h = new Date().getHours();
  return h < 5 ? 'Still up, doctor' : h < 12 ? 'Good morning' : h < 17 ? 'Good afternoon' : h < 21 ? 'Good evening' : 'Good night';
}
const CHIPS = [
  ['Explain the heart by drawing', '<path d="M12 20S4 15 4 9.5A4.2 4.2 0 0 1 12 8a4.2 4.2 0 0 1 8 1.5C20 15 12 20 12 20Z"/>'],
  ['Quiz me on anatomy', '<circle cx="12" cy="12" r="8"/><path d="M9.6 9.5a2.5 2.5 0 1 1 3.6 2.2c-.8.5-1.2 1-1.2 1.8M12 16.6v.1"/>'],
  ['Write an essay on DKA', '<path d="M5 20l1-4L17 5l3 3L9 19Zm9-13 3 3"/>'],
  ['Explain an MCQ', '<path d="M6 4h12v16H6Z"/><path d="m9 9 1.5 1.5L13 8M9 15l1.5 1.5L13 14M15 9.5h1.5M15 15.5h1.5"/>'],
];

function inject() {
  const empty = $('#chat-empty');
  if (empty && $('.home-only', empty) && !$('.fx-greet', empty)) {
    const g = document.createElement('div');
    g.className = 'fx-greet home-only';
    g.innerHTML = `<h2>${greeting()}, doctor.</h2><p>What shall we study today?</p>`;
    $('.home-avatar', empty).after(g);
  }
  const foot = $('#chat-foot');
  if (foot && !$('.fx-chips', foot)) {
    const c = document.createElement('div');
    c.className = 'fx-chips';
    c.innerHTML = CHIPS.map(([t, p]) => `<button type="button" class="fx-chip"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${p}</svg><span>${t}</span></button>`).join('');
    c.addEventListener('click', (e) => {
      const b = e.target.closest('.fx-chip'); if (!b) return;
      const inp = $('#ask-input'); inp.value = $('span', b).textContent; inp.focus();
      inp.setSelectionRange(inp.value.length, inp.value.length);
      inp.dispatchEvent(new Event('input', { bubbles: true }));
    });
    foot.append(c);
  }
}

function typing(p) {
  if (p.classList?.contains('pending') && !$('.fx-typing', p)) p.insertAdjacentHTML('afterbegin', '<span class="fx-typing" aria-label="Thinking"><i></i><i></i><i></i></span>');
}

function start() {
  layer(); inject();
  const chat = $('#chat');
  if (chat) new MutationObserver((muts) => {
    inject();
    for (const m of muts) m.addedNodes.forEach((n) => n.nodeType === 1 && typing(n));
  }).observe(chat, { childList: true });
  const root = document.documentElement;
  const vis = () => root.classList.toggle('fx-paused', document.hidden);
  document.addEventListener('visibilitychange', vis); vis();
}
if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
// app.js builds #chatcol after load, so retry briefly until it exists
let tries = 0; const t = setInterval(() => { inject(); if (($('.fx-chips') && $('.fx-greet')) || ++tries > 40) clearInterval(t); }, 250);
