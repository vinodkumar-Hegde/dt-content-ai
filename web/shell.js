// The app shell: a tidy, grouped left menu (expanded or icons-only, with New chat and recent chats), a chat header that says which
// conversation this is, one microphone. Pure DOM; app.js is untouched.
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const get = (k) => { try { return localStorage.getItem(k); } catch { return null; } };
const put = (k, v) => { try { localStorage.setItem(k, v); } catch {} };
const esc = (s) => String(s ?? '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const app = $('#app'), rail = $('#rail');

if (app && rail) {
  const PLUS = '<svg viewBox="0 0 24 24"><path d="M12 5v14M5 12h14"/></svg>';
  const CHEV = '<svg viewBox="0 0 24 24"><path d="m14.5 6-6 6 6 6"/></svg>';
  app.classList.remove('rail-off'); put('rail-off', '0');
  let wide = (get('rail-wide') ?? (innerWidth >= 1200 ? '1' : '0')) === '1';

  // ---- header: wordmark when expanded, the small mark when icons-only; the arrow always says how to change it
  const logo = $('.rail-logo', rail);
  const head = document.createElement('div'); head.className = 'rail-head';
  logo.replaceWith(head);
  logo.classList.add('full'); head.append(logo);
  head.insertAdjacentHTML('beforeend', '<img class="rail-logo mark" src="/static/doctutorials-mark.png" alt="DocTutorials">');
  head.insertAdjacentHTML('beforeend', `<button type="button" id="rail-collapse" aria-label="Collapse the menu">${CHEV}</button>`);
  head.insertAdjacentHTML('afterend', `<button type="button" id="rail-new" data-tip="New chat">${PLUS}<span>New chat</span></button>`);

  // ---- items in three groups, each with a tooltip for the icons-only mode
  const by = (n) => $(`[data-nav="${n}"]`, rail);
  const groups = [['Learn', ['path', 'learn', 'syllabus', 'library', 'motion', 'formulas']], ['Practice', ['cases', 'test']], ['My space', ['teach', 'chats']]];
  let last = $('#rail-new');
  for (const [name, ids] of groups) {
    const h = document.createElement('h5'); h.className = 'rail-h'; h.textContent = name; last.after(h); last = h;
    for (const id of ids) { const b = by(id); if (!b) continue; b.dataset.tip = $('span', b)?.textContent || id; last.after(b); last = b; }
  }
  const admin = $('a[href="/admin"]', rail);
  if (admin) { admin.dataset.tip = 'Admin'; admin.insertAdjacentHTML('beforebegin', '<div id="rail-recent" aria-label="Recent chats"><div class="rr-head"><h5 class="rail-h">Recent chats</h5><button type="button" id="rail-all">All</button></div><div id="rail-recent-list"></div></div>'); }

  const apply = () => {
    app.classList.toggle('rail-wide', wide);
    const label = wide ? 'Collapse the menu' : 'Expand the menu';
    for (const b of [$('#rail-collapse'), $('#rail-toggle')]) if (b) { b.title = label; b.setAttribute('aria-label', label); b.setAttribute('aria-pressed', String(wide)); }
    put('rail-wide', wide ? '1' : '0');
  };
  const flip = () => { wide = !wide; apply(); };
  $('#rail-collapse').addEventListener('click', flip);
  const old = $('#rail-toggle');
  if (old) { const nb = old.cloneNode(true); old.replaceWith(nb); nb.addEventListener('click', flip); const sp = $('span', nb); if (sp) sp.textContent = 'Menu'; }
  apply();

  $('#rail-new').addEventListener('click', () => { $('#new-chat')?.click(); by('learn')?.click(); setTimeout(recent, 800); });
  $('#rail-all')?.addEventListener('click', () => by('chats')?.click());

  // ---- recent chats
  const sid = () => get('sid') || '';
  async function recent() {
    if (!sid() || !$('#rail-recent-list')) return;
    let r; try { r = await (await fetch('/api/chats?owner=' + encodeURIComponent(sid()))).json(); } catch { return; }
    const now = get('chat-id'), list = (r.chats || []).slice(0, 7);
    $('#rail-recent-list').innerHTML = list.length
      ? list.map((c) => `<button type="button" class="rr${c.id === now ? ' now' : ''}" data-rc="${esc(c.id)}" title="${esc(c.title)}">${esc(c.title || 'Untitled chat')}</button>`).join('')
      : '<p>Ask a question and your chat is kept here.</p>';
  }
  $('#rail-recent-list')?.addEventListener('click', (e) => {
    const b = e.target.closest('[data-rc]'); if (!b) return;
    const body = $('#ch-body'); if (!body) return;
    const hook = document.createElement('button'); hook.dataset.copen = b.dataset.rc; hook.hidden = true; body.append(hook); hook.click(); hook.remove();    // opens it exactly as the Chats page does
    by('learn')?.click(); setTimeout(recent, 1200);
  });
  recent(); window.addEventListener('focus', recent);
  let rt = 0; new MutationObserver(() => { clearTimeout(rt); rt = setTimeout(recent, 4000); }).observe($('#chat'), { childList: true, subtree: true, characterData: true });
}

// ---- the chat header: which conversation this is, and a clear New chat button
{
  const who = $('#chat-head .who'), nc = $('#new-chat'), chat = $('#chat');
  if (who && chat) {
    who.innerHTML = '<strong id="chat-title">New chat</strong><span id="chat-sub">Ask anything about your course</span>';
    if (nc) { nc.innerHTML = '<svg viewBox="0 0 24 24"><path d="M12 5v14M5 12h14"/></svg><span>New chat</span>'; nc.classList.add('nc-btn'); }
    const refresh = () => {
      const msgs = $$('.msg.user', chat), first = msgs[0];
      const t = first ? first.innerText.replace(/\s+/g, ' ').trim() : '';
      $('#chat-title').textContent = t ? (t.length > 42 ? t.slice(0, 40) + '…' : t) : 'New chat';
      app.classList.toggle('has-chat', msgs.length > 0);
      $('#chat-sub').textContent = msgs.length ? `${msgs.length} question${msgs.length === 1 ? '' : 's'} · saved automatically` : 'Ask anything about your course';
    };
    new MutationObserver(refresh).observe(chat, { childList: true });
    refresh();
  }
}
