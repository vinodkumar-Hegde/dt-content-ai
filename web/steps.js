// Turns a long admin page into one step per screen: a row of step buttons, and only the chosen card shown.
// The page is drawn as before (a root holding several <section class="card">, each starting with an <h3>); this hides all but one.
export function stepify(root, key) {
  if (!root) return;
  const cards = [...root.querySelectorAll(':scope > section.card')];
  if (cards.length < 2) return;
  let at = +(localStorage.getItem('st-step-' + key) || 0); if (!(at >= 0 && at < cards.length)) at = 0;
  root.querySelector(':scope > nav.steps')?.remove();
  const nav = document.createElement('nav'); nav.className = 'subtabs steps'; nav.setAttribute('role', 'tablist');
  nav.innerHTML = cards.map((c, i) => `<button role="tab" data-step="${i}" class="${i === at ? 'on' : ''}">${(c.querySelector('h3')?.textContent || 'Step ' + (i + 1)).replace(/^(Step\s*)?(\d+)\s*·\s*/, '$2. ')}</button>`).join('');
  (root.querySelector(':scope > section.kpis') || { after: (n) => root.prepend(n) }).after(nav);
  const show = (i) => { cards.forEach((c, j) => (c.hidden = j !== i)); nav.querySelectorAll('button').forEach((b, j) => b.classList.toggle('on', j === i)); };
  show(at);
  nav.addEventListener('click', (e) => { const b = e.target.closest('[data-step]'); if (!b) return; at = +b.dataset.step; localStorage.setItem('st-step-' + key, at); show(at); root.scrollIntoView({ block: 'start' }); });
}
