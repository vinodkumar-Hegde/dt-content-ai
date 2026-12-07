// DocTutorials service worker: the network always wins, so a changed screen never runs on old code.
// It only keeps a copy of pages and files so the app still opens (and says why it cannot answer) when the server is out of reach.
const CACHE = 'doctutorials-shell-v1';
self.addEventListener('install', (e) => { self.skipWaiting(); });
self.addEventListener('activate', (e) => { e.waitUntil(caches.keys().then((ks) => Promise.all(ks.filter((k) => k !== CACHE).map((k) => caches.delete(k)))).then(() => self.clients.claim())); });
self.addEventListener('fetch', (e) => {
  const u = new URL(e.request.url);
  if (e.request.method !== 'GET' || u.origin !== location.origin || u.pathname.startsWith('/api/')) return;
  e.respondWith(fetch(e.request).then((r) => { if (r.ok && (u.pathname === '/' || u.pathname.startsWith('/static/'))) { const c = r.clone(); caches.open(CACHE).then((x) => x.put(e.request, c)); } return r; })
    .catch(() => caches.match(e.request).then((m) => m || new Response('The tutor is not reachable. Check that the computer running it is on and on the same network, then reopen the app.', { status: 503, headers: { 'Content-Type': 'text/plain' } }))));
});
