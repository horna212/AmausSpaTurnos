const CACHE_NAME = 'amaus-cache-v1';
const urlsToCache = [
  '/',
  'https://cdn.tailwindcss.com'
];

// Instalación: Guarda los archivos críticos en caché
self.addEventListener('install', event => {
  event.waitUntil(
    caches.open(CACHE_NAME)
      .then(cache => {
        return cache.addAll(urlsToCache);
      })
  );
});

// Intercepción de peticiones (Network first, fallback to cache)
self.addEventListener('fetch', event => {
  event.respondWith(
    fetch(event.request).catch(() => {
      // Si falla la red (offline), busca en la caché
      return caches.match(event.request);
    })
  );
});