/* Keeps the app itself on the phone so it opens at once and without a connection. Prices always come fresh. The list of scans and the card list are stored elsewhere, so an update never touches it. */
const V = 'cards-5', FIXED = ['cabin.woff2', 'names.json', 'names-ja.json', 'reader.json', 'reader.bin', 'reader.wasm', 'icon-180.png', 'icon-192.png'], SHELL = ['./', 'index.html', 'manifest.webmanifest', 'reader-worker.js', ...FIXED];
self.addEventListener('install', e => e.waitUntil(caches.open(V).then(c => c.addAll(SHELL.map(u => new Request(u, {cache: 'no-cache'})))).then(() => skipWaiting())));
/* the page reader is large and doesn't change, so bring it along from the old version */
self.addEventListener('activate', e => e.waitUntil((async () => {
  const now = await caches.open(V); for (const k of await caches.keys()) if (k.startsWith('cards-') && k !== V) { const old = await caches.open(k); for (const r of await old.keys()) if (new URL(r.url).pathname.includes('/ocr/')) { const h = await old.match(r); if (h) await now.put(r, h); } await caches.delete(k); }
  await clients.claim();
})()));
self.addEventListener('fetch', e => {
  const u = new URL(e.request.url); if (e.request.method !== 'GET' || u.origin !== location.origin) return;
  const keep = r => { if (r.ok) { const c = r.clone(); e.waitUntil(caches.open(V).then(k => k.put(e.request, c))); } return r; }, saved = () => caches.match(e.request, {ignoreSearch: true}).then(h => h || (e.request.mode === 'navigate' ? caches.match('./') : undefined));
  if (u.pathname.includes('/ocr/') || FIXED.some(f => u.pathname.endsWith('/' + f))) return e.respondWith(saved().then(h => h || fetch(e.request).then(keep)));
  /* the newest version, unless the connection takes more than three seconds */
  e.respondWith((async () => { const net = fetch(e.request, {cache: 'no-cache'}).then(keep); net.catch(() => {}); const first = await Promise.race([net.catch(() => null), new Promise(ok => setTimeout(ok, 3000, null))]); return first || await saved() || net.catch(() => Response.error()); })());
});
