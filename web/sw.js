/* Life OS Service Worker — offline app shell caching.
 * Never caches /api/* responses (handled by server.py or lifeos-local.js IndexedDB).
 */
const CACHE_NAME = "lifeos-shell-v8";
const APP_SHELL = [
  "./",
  "./login.html",
  "./interstitial.html",
  "./index.html",
  "./personal.html",
  "./family.html",
  "./priorities.html",
  "./child.html",
  "./meals.html",
  "./sync.html",
  "./conflicts.html",
  "./finances.html",
  "./health.html",
  "./history.html",
  "./goal-page.html",
  "./stats.html",
  "./housing.html",
  "./care-log.html",
  "./lifeos-local.js",
  "./lifeos-session.js",
  "./manifest.json",
  "./icon.svg",
  "./apple-touch-icon.png",
  "./icon-192.png",
  "./icon-512.png",
  "./icon-maskable-512.png"
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then(async (cache) => {
      // Cache assets individually so a single optional or auth-gated URL in server mode never fails SW install.
      await Promise.all(
        APP_SHELL.map(async (url) => {
          try {
            const req = new Request(url, { cache: "no-cache" });
            const res = await fetch(req);
            if (res && res.ok && res.type === "basic") {
              await cache.put(url, res);
            }
          } catch {}
        })
      );
    }).then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (event) => {
  const req = event.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;

  // Never cache API calls or private reminder images in the service worker.
  if (url.pathname.includes("/api/") || url.pathname.endsWith("/reminder.png")) {
    return;
  }

  const isIcon = /\/(apple-touch-icon|icon(-192|-512|-maskable-512)?)\.(png|svg)$/.test(url.pathname);
  if (isIcon) {
    event.respondWith(
      caches.match(req).then((cached) => {
        if (cached) return cached;
        return fetch(req).then((res) => {
          if (res && res.ok) {
            const copy = res.clone();
            caches.open(CACHE_NAME).then((c) => c.put(req, copy)).catch(() => {});
          }
          return res;
        });
      })
    );
    return;
  }

  // Network-first for HTML/JS/manifest so git pushes & local edits arrive immediately when online,
  // with full offline fallback from cache.
  event.respondWith(
    fetch(req)
      .then((res) => {
        if (res && res.ok && res.type === "basic") {
          const copy = res.clone();
          caches.open(CACHE_NAME).then((c) => c.put(req, copy)).catch(() => {});
        }
        return res;
      })
      .catch(async () => {
        const direct = await caches.match(req, { ignoreSearch: true });
        if (direct) return direct;
        if (req.mode === "navigate") {
          const fallback = await caches.match("./login.html") || await caches.match("./index.html");
          if (fallback) return fallback;
        }
        return new Response("Offline", { status: 503, statusText: "Offline" });
      })
  );
});
