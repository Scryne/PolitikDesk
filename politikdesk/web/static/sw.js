/* PolitikDesk Service Worker (PWA & Offline Workstation) */
const CACHE_NAME = 'politikdesk-shell-v3';
const STATIC_ASSETS = [
  '/static/manifest.webmanifest',
  '/static/icon-192.svg',
  '/static/icon-512.svg',
  '/static/fonts/ibm-plex-mono-latin-ext.woff2',
  '/static/fonts/ibm-plex-mono-latin.woff2',
  '/static/fonts/schibsted-grotesk-latin-ext.woff2',
  '/static/fonts/schibsted-grotesk-latin.woff2'
];

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => {
      return cache.addAll(STATIC_ASSETS).catch((err) => {
        console.warn('SW static precache error:', err);
      });
    }).then(() => self.skipWaiting())
  );
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys().then((keys) => {
      return Promise.all(
        keys.filter((key) => key !== CACHE_NAME).map((key) => caches.delete(key))
      );
    }).then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', (event) => {
  const url = new URL(event.request.url);

  // Sadece aynı origin isteklerine bak
  if (url.origin !== self.location.origin) return;

  // Statik varlıklar: Cache-first
  if (url.pathname.startsWith('/static/')) {
    event.respondWith(
      caches.match(event.request).then((cached) => {
        return cached || fetch(event.request).then((response) => {
          if (response && response.status === 200) {
            const responseClone = response.clone();
            caches.open(CACHE_NAME).then((cache) => {
              cache.put(event.request, responseClone);
            });
          }
          return response;
        });
      })
    );
    return;
  }

  // HTML Gezinmesi / API: Network-first
  if (event.request.mode === 'navigate') {
    event.respondWith(
      fetch(event.request).catch(() => {
        return caches.match(event.request).then((cached) => {
          if (cached) return cached;
          return new Response(
            '<!doctype html><html lang="tr"><head><meta charset="utf-8"><title>Çevrimdışı · PolitikDesk</title>' +
            '<meta name="viewport" content="width=device-width,initial-scale=1"><style>body{background:#0e1013;color:#f0f2f5;font:450 15px/1.5 "Schibsted Grotesk","Segoe UI",sans-serif;display:flex;align-items:center;justify-content:center;height:100vh;margin:0;text-align:center;}' +
            '.box{padding:2rem;max-width:400px;}' +
            'h1{font-size:1.25rem;margin-bottom:0.5rem;}p{color:#b1b8c4;margin:0;}</style></head>' +
            '<body><div class="box"><h1>Sunucuya ulaşılamıyor</h1><p>Bağlantını ve PolitikDesk sunucusunun açık olduğunu kontrol et, sonra sayfayı yenile.</p></div></body></html>',
            { headers: { 'Content-Type': 'text/html; charset=utf-8' } }
          );
        });
      })
    );
  }
});
