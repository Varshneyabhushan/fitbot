// Keeps the app's pages, so it opens without signal, and the last answer to each read,
// so a screen opened offline shows what was last seen. Writes are never touched here:
// the app's outbox keeps them until they are sent.
const CACHE = 'fitbot-v1';
const SHELL = ['./', 'index.html', 'styles.css', 'app.js', 'api.js', 'ui.js', 'screens.js', 'session.js', 'manifest.webmanifest', 'icon.svg', 'icon.png'];

self.addEventListener('install', (event) => {
  event.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
});
self.addEventListener('activate', (event) => {
  event.waitUntil(caches.keys().then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
    .then(() => self.clients.claim()));
});
// Network first, so an upgrade or a new write is seen at once; the copy only when offline.
self.addEventListener('fetch', (event) => {
  const req = event.request;
  if (req.method !== 'GET' || new URL(req.url).origin !== self.location.origin) return;
  event.respondWith(fetch(req).then((reply) => {
    if (reply.ok) { const copy = reply.clone(); caches.open(CACHE).then((c) => c.put(req, copy)); }
    return reply;
  }).catch(() => caches.match(req).then((hit) => hit || (req.mode === 'navigate' ? caches.match('index.html') : Response.error()))));
});
