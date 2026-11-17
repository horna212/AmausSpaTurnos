// Service Worker (PWA): guarda el último cuadrante visto y lo muestra sin conexión (RF-08).
// Se sirve desde /sw.js para controlar todo el sitio.
const CACHE_NAME = 'amaus-cache-v2';

self.addEventListener('install', event => { self.skipWaiting(); });
self.addEventListener('activate', event => {
  event.waitUntil(caches.keys().then(keys => Promise.all(
    keys.filter(k => k !== CACHE_NAME).map(k => caches.delete(k)))));
  self.clients.claim();
});

// Red primero; si responde bien se guarda copia. Sin red, se usa la última copia.
self.addEventListener('fetch', event => {
  const req = event.request;
  if (req.method !== 'GET') return;            // las solicitudes POST siempre van al servidor
  const url = new URL(req.url);
  const cacheable = url.pathname.startsWith('/portal') || url.hostname === 'cdn.tailwindcss.com';
  if (!cacheable) return;
  event.respondWith(
    fetch(req).then(resp => {
      if (resp.ok) { const copia = resp.clone(); caches.open(CACHE_NAME).then(c => c.put(req, copia)); }
      return resp;
    }).catch(() => caches.match(req))
  );
});
