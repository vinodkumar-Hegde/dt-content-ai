// Student app on a phone or iPad, laid out like a learning app: a header, a bottom tab bar, a Quick Access grid,
// and a "question of the day" card. Every control reuses a sidebar item or a Today button of the desktop app, so each
// page works exactly as before. Turned on for touch screens and narrow windows only. Nothing here calls the server.

// a touch screen (iPhone, iPad in any orientation) gets this layout; so does a narrow window. A mouse on a wide screen does not.
const WIDE = matchMedia('(min-width: 1025px) and (pointer: fine)');
const $ = (s, r = document) => r.querySelector(s);
const go = (name) => $(`#rail [data-nav="${name}"]`)?.click();
const svg = (p) => `<svg viewBox="0 0 24 24" aria-hidden="true">${p}</svg>`;

// bottom bar: Home, Qbank, Videos, Tests, Profile
const TABS = [
  ['home', 'Home', '<path d="M4 11.5 12 5l8 6.5V20h-5v-5H9v5H4Z"/>'],
  ['qbank', 'Qbank', '<rect x="4" y="4" width="16" height="16" rx="2"/><path d="M8 9h8M8 12.5h8M8 16h5"/>'],
  ['videos', 'Videos', '<circle cx="12" cy="12" r="8"/><path d="m10 9 5 3-5 3Z"/>'],
  ['tests', 'Tests', '<path d="M6 3.5h12v17H6Z"/><path d="m9 8.5 1.5 1.5L13 7.5M9 14l1.5 1.5L13 13M14.5 9h2M14.5 14.5h2"/>'],
  ['profile', 'Profile', '<circle cx="12" cy="9" r="3.5"/><path d="M5 20c.8-3.6 3.6-5.5 7-5.5s6.2 1.9 7 5.5"/>'],
];
// where each bottom-bar item goes, using the desktop's own pages
const ROUTE = {
  home: () => go('path'),
  qbank: () => { go('path'); setTimeout(() => $('#path-page [data-pt-tab="subjects"]')?.click(), 250); },
  videos: () => go('motion'),
  tests: () => go('test'),
  profile: () => go('chats'),
};

// the Quick Access grid: the same items as the desktop sidebar
const TILES = [
  ['mnemonics', 'Mnemonics', '<path d="M9 18h6M10 21h4M12 3a6 6 0 0 0-3.5 10.9c.6.5 1 1.2 1 2.1h5c0-.9.4-1.6 1-2.1A6 6 0 0 0 12 3Z"/>'],
  ['teach', 'My notes', '<path d="M7 3h7l4 4v14H7Z"/><path d="M14 3v4h4M10 12h5M10 16h5"/>'],
  ['library', 'Images', '<rect x="4" y="5" width="16" height="14" rx="2"/><path d="m4 16 4.5-4.5 3.5 3.5 3-3 5 5"/>'],
  ['cases', 'Solve case', '<path d="M4 8h16v11H4Z"/><path d="M9 8V5h6v3M12 11v5M9.5 13.5h5"/>'],
  ['formulas', 'Formulas', '<path d="M6 5h12M9 5c0 6-1 10-4 14M15 5c0 6 1 10 4 14M7 12h10"/>'],
  ['motion', 'Anatomy in motion', '<rect x="4" y="5" width="16" height="14" rx="2"/><path d="m10 9.500 5 2.500-5 2.500Z"/>'],
  ['syllabus', 'Syllabus', '<path d="M4 6.5 12 3l8 3.5-8 3.5Z"/><path d="M7 9.5V15c1.5 1.3 3.2 2 5 2s3.5-.7 5-2V9.5M20 6.5V13"/>'],
  ['learn', 'Ask the tutor', '<path d="M5 6h14v10H10l-4 3v-3H5Z"/>'],
];

function bar() {
  if (document.getElementById('m-tabs')) return;
  const nav = document.createElement('nav');
  nav.id = 'm-tabs'; nav.setAttribute('aria-label', 'Main');
  nav.innerHTML = TABS.map(([n, label, p]) => `<button data-m="${n}">${svg(p)}<span>${label}</span></button>`).join('');
  nav.addEventListener('click', (e) => { const b = e.target.closest('[data-m]'); if (b) ROUTE[b.dataset.m]?.(); });
  document.body.append(nav);
}

function header() {
  if (document.getElementById('m-head')) return;
  const h = document.createElement('header');
  h.id = 'm-head';
  h.innerHTML = `<img src="/static/doctutorials-logo.png" alt="" class="m-logo"><b>The Brain</b>
    <button data-m-ask aria-label="Ask the tutor">${svg('<path d="M5 6h14v10H10l-4 3v-3H5Z"/>')}</button>`;
  h.addEventListener('click', (e) => { if (e.target.closest('[data-m-ask]')) go('learn'); });
  document.body.prepend(h);
}

function sync() {
  // which learning tab is open, so the phone home block shows only on Today (the other tabs start with their own content)
  const pt = document.querySelector('#path-page .tu-tabs .on')?.dataset.ptTab || 'today';
  if (document.body.dataset.ptTab !== pt) document.body.dataset.ptTab = pt;
  const cur = document.querySelector('#rail .on')?.dataset.nav || '';
  const active = cur === 'path' ? 'home' : cur === 'motion' ? 'videos' : cur === 'test' ? 'tests' : cur === 'chats' ? 'profile' : '';
  document.querySelectorAll('#m-tabs [data-m]').forEach((b) => b.classList.toggle('on', b.dataset.m === active));
}

// The question of the day: the first task the learning plan has chosen for today, from the same plan the Today tab uses.
function qod(page) {
  const hero = page.querySelector('.pt-hero');
  if (hero && !page.querySelector('.pt-sit')) return '';            // the task's own card below already says what to start: one place to start, not two
  const top = `<div class="m-qod-top"><small>${page.querySelector('.pt-sit') ? 'Today' : hero ? (hero.querySelector('.pt-kind')?.textContent || 'Today').replace(/^Next up · /, 'Next up: ').replace(/</g, '&lt;') : 'Today'}</small><a data-m-go="qbank">View all</a></div>`;
  if (page.querySelector('.pt-sit')) return top + '<b>You are in the middle of a task. Your place is kept.</b>';
  if (!hero) return top + '<b>Nothing is due right now. Open Qbank to work ahead.</b>';
  const title = hero.querySelector('h3')?.textContent || '';
  const btn = hero.querySelector('[data-pt-resume], [data-pt-start="0"]');
  return top + `<b>${title.replace(/</g, '&lt;')}</b>` + (btn ? `<button class="m-start" data-m-start>${(btn.textContent.trim() || 'Start').replace(/</g, '&lt;')}</button>` : '');
}

// The home page: Quick Access, then the question of the day. Shown on the My learning page; rebuilt after each redraw.
function home() {
  const page = document.getElementById('path-page');
  if (!page) return;
  const have = document.getElementById('m-home');
  if (have) {                                                        // keep the card in step with the task; change only when the text changes, or the observer would loop
    const card = have.querySelector('.m-qod'), html = qod(page);
    if (card && card.dataset.k !== html) { card.dataset.k = html; card.innerHTML = html; }
    return;
  }
  const wrap = document.createElement('section');
  wrap.id = 'm-home';
  wrap.innerHTML = `<h2>Quick access</h2>
    <div class="m-grid">${TILES.map(([n, label, p]) => `<button data-go="${n}">${svg(p)}<span>${label}</span></button>`).join('')}</div>
    <div class="m-qod" data-k="">${qod(page)}</div>`;
  wrap.addEventListener('click', (e) => {
    const b = e.target.closest('[data-go]'); if (b) return go(b.dataset.go);
    if (e.target.closest('[data-m-go]')) return ROUTE.qbank();
    if (e.target.closest('[data-m-start]')) (page.querySelector('[data-pt-resume]') || page.querySelector('[data-pt-start="0"]'))?.click();
  });
  page.prepend(wrap);
}

function on() {
  document.body.classList.add('m-mode');
  header(); bar(); home(); sync();
}
function off() {
  document.body.classList.remove('m-mode');
  document.getElementById('m-tabs')?.remove(); document.getElementById('m-head')?.remove();
}
function apply() { WIDE.matches ? off() : on(); }

WIDE.addEventListener?.('change', apply);
apply();
// the sidebar changes which page is open; the bar, header and home block follow it
new MutationObserver(() => { if (!WIDE.matches) { home(); sync(); } }).observe(document.body, { subtree: true, childList: true, attributes: true, attributeFilter: ['class'] });
