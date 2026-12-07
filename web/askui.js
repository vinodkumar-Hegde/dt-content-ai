// "Ask the tutor": gathers the scattered controls of the top bar behind one Settings button, and gives the empty chat a plain heading.
// It only moves and labels existing elements; every handler bound to them elsewhere keeps working.
const $ = (s, r = document) => r.querySelector(s);
function build() {
  const right = $('.appbar-right'); if (!right || $('.ask-set')) return;
  const wrap = document.createElement('div'); wrap.className = 'ask-set';
  wrap.innerHTML = '<button type="button" aria-haspopup="true" aria-expanded="false"><svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><path d="M4 7h10M18 7h2M4 12h4M12 12h8M4 17h12M20 17h0"/><circle cx="16" cy="7" r="2"/><circle cx="10" cy="12" r="2"/><circle cx="18" cy="17" r="2"/></svg>Settings</button>'
    + '<div class="ask-pop" hidden><h5>Language and voice</h5><div class="ask-a"></div><h5>Reading</h5><div class="row ask-b"></div><h5>Sound</h5><div class="ask-c"></div></div>';
  const pop = $('.ask-pop', wrap), btn = $('button', wrap);
  for (const id of ['#lang', '#gender']) { const f = $(id)?.closest('label.field'); if (f) $('.ask-a', pop).append(f); }
  for (const id of ['#aa-btn', '#hand-btn', '#focus-btn']) { const b = $(id); if (b) $('.ask-b', pop).append(b); }
  const audio = $('#chat-foot .opts .audio-ctl'); if (audio) $('.ask-c', pop).append(audio);
  right.insertBefore(wrap, $('#chat-toggle') || null);
  document.body.append(pop);              // on the page itself, so no panel can cover it; placed under the button each time it opens
  const toggle = (on) => { if (on) { const r = btn.getBoundingClientRect(); pop.style.top = (r.bottom + 8) + 'px'; pop.style.left = Math.max(8, r.right - 280) + 'px'; } pop.hidden = !on; btn.setAttribute('aria-expanded', String(on)); };
  btn.addEventListener('click', (e) => { e.stopPropagation(); toggle(pop.hidden); });
  document.addEventListener('click', (e) => { if (!pop.hidden && !e.target.closest('.ask-set, .ask-pop') && !e.target.closest('#aa-pop, .aa-pop')) toggle(false); });
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && !pop.hidden) { toggle(false); btn.focus(); } });

  const empty = $('#chat-empty');
  if (empty && !$('.ask-head')) {
    const h = document.createElement('div'); h.className = 'ask-head';
    h.innerHTML = '<h2>Ask the tutor</h2><p>Ask a doubt, paste an MCQ, or ask for a topic to be explained on the board. Answers come from your verified books, with the page shown.</p>';
    empty.prepend(h);
  }
  const foot = $('#chat-foot');
  if (foot && !$('.ask-note')) { const n = document.createElement('p'); n.className = 'ask-note'; n.textContent = 'Where your verified books do not cover a question, the tutor says so. Anything it answers from general knowledge is marked with a warning.'; foot.append(n); }
  const inp = $('#ask-input'); if (inp) inp.placeholder = 'Type your question…';
  document.title = 'DocTutorials AI Tutor';
}
if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', build); else build();
setTimeout(build, 1500);      // some of these elements are created a moment after load
