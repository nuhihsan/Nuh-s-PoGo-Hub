/* Keeps the app itself on the phone so it opens without a connection. Prices always come fresh. */
const V = 'cards-1', SHELL = ['./', 'index.html', 'manifest.webmanifest', 'cabin.woff2', 'names.json', 'reader-worker.js', 'reader.json', 'reader.bin', 'icon-180.png', 'icon-192.png'];
self.addEventListener('install', e => e.waitUntil(caches.open(V).then(c => c.addAll(SHELL)).then(() => skipWaiting())));
self.addEventListener('activate', e => e.waitUntil(caches.keys().then(k => Promise.all(k.filter(x => x.startsWith('cards-') && x !== V).map(x => caches.delete(x)))).then(() => clients.claim())));
self.addEventListener('fetch', e => {
  const u = new URL(e.request.url); if (e.request.method !== 'GET' || u.origin !== location.origin) return;
  const keep = r => { if (r.ok) { const c = r.clone(); e.waitUntil(caches.open(V).then(k => k.put(e.request, c))); } return r; };
  if (u.pathname.includes('/ocr/')) e.respondWith(caches.match(e.request).then(h => h || fetch(e.request).then(keep)));
  else e.respondWith(fetch(e.request, {cache: 'no-cache'}).then(keep).catch(() => caches.match(e.request, {ignoreSearch: true}).then(h => h || (e.request.mode === 'navigate' ? caches.match('./') : Response.error()))));
});
