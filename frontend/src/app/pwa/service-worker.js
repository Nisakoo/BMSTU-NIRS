const CACHE_PREFIX = "smeshariki-static-";
const STATIC_CACHE = typeof cacheName === "string" ? cacheName : `${CACHE_PREFIX}dev`;

function isStaticAsset(pathname) {
  return pathname.startsWith("/assets/")
    || pathname.startsWith("/pwa/")
    || pathname === "/manifest.webmanifest";
}

async function cacheFirst(request) {
  const cache = await caches.open(STATIC_CACHE);
  const cached = await cache.match(request);
  if (cached) return cached;
  const response = await fetch(request);
  if (response && response.ok) {
    await cache.put(request, response.clone());
  }
  return response;
}

self.addEventListener("activate", (event) => {
  const cleanup = typeof caches === "undefined"
    ? Promise.resolve()
    : caches.keys().then((keys) => Promise.all(
      keys
        .filter((key) => key.startsWith(CACHE_PREFIX) && key !== STATIC_CACHE)
        .map((key) => caches.delete(key)),
    ));
  event.waitUntil(cleanup.then(() => self.clients.claim()));
});

self.addEventListener("fetch", (event) => {
  const { request } = event;
  if (request.method !== "GET") return;

  const url = new URL(request.url);
  if (url.origin !== self.location.origin || url.pathname === "/api" || url.pathname.startsWith("/api/")) return;

  if (request.mode === "navigate") {
    event.respondWith(fetch(request).catch(() => new Response(offlinePage, {
      status: 503,
      headers: {
        "Content-Type": "text/html; charset=utf-8",
        "Cache-Control": "no-store",
      },
    })));
    return;
  }

  if (typeof caches !== "undefined" && isStaticAsset(url.pathname)) {
    event.respondWith(cacheFirst(request));
  }
});
