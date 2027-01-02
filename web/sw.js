/* Life OS Service Worker — offline app shell caching.
 * Never caches /api/* responses (handled by server.py or lifeos-local.js IndexedDB).
 */
const CACHE_NAME = "lifeos-shell-v79";
const DYNAMIC_ICON_PATHS = new Set([
  "/manifest.json",
  "/reminder.png",
  "/icon-192.png",
  "/icon-512.png",
  "/icon-maskable-512.png",
  "/apple-touch-icon.png"
]);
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
  "./shopping.html",
  "./food-reviews.html",
  "./house.html",
  "./maintenance.html",
  "./storage.html",
  "./pets.html",
  "./vehicles.html",
  "./tech-notes.html",
  "./contacts.html",
  "./family-tree.html",
  "./media.html",
  "./references.html",
  "./diary.html",
  "./sync.html",
  "./conflicts.html",
  "./finances.html",
  "./health.html",
  "./exercises.html",
  "./mental-health.html",
  "./intimacy.html",
  "./history.html",
  "./goal-page.html",
  "./admin.html",
  "./dashboard-settings.html",
  "./stats.html",
  "./housing.html",
  "./care-log.html",
  "./romance.html",
  "./lifeos-local.js",
  "./lifeos-session.js",
  "./icon.svg"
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
            if (res && res.ok && !res.redirected && res.type === "basic") {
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

  // Never cache /api/* responses in the service worker (handled by lifeos-local.js IndexedDB).
  if (url.pathname.includes("/api/")) {
    return;
  }

  // Per-user dynamic manifest, reminder image, and app icons: network-first so switching
  // profiles or uploading a new picture updates immediately without stale cached icons.
  if (DYNAMIC_ICON_PATHS.has(url.pathname)) {
    event.respondWith((async () => {
      try {
        const netRes = await fetch(new Request(req.url, { method: "GET", credentials: "same-origin", cache: "no-cache" }));
        if (netRes && netRes.ok && !netRes.redirected && netRes.type === "basic") {
          const copy = netRes.clone();
          caches.open(CACHE_NAME).then((c) => c.put(req, copy)).catch(() => {});
        }
        return netRes;
      } catch {
        const cached = await caches.match(req);
        if (cached) return cached;
        return new Response("Offline", { status: 503, statusText: "Offline" });
      }
    })());
    return;
  }

  // Per-user HTML pages: network-first (with fast timeout fallback to cache) so the
  // browser always gets fresh server-injected manifest/apple-touch-icon tags for Add to Home Screen.
  if (req.mode === "navigate" || url.pathname.endsWith(".html")) {
    event.respondWith((async () => {
      const ctrl = typeof AbortController !== "undefined" ? new AbortController() : null;
      const timer = ctrl ? setTimeout(() => { try { ctrl.abort(); } catch {} }, 2000) : null;
      try {
        const fetchReq = ctrl
          ? new Request(req.url, { method: "GET", credentials: "same-origin", cache: "no-cache", signal: ctrl.signal })
          : req;
        const netRes = await fetch(fetchReq);
        if (timer) clearTimeout(timer);
        if (netRes && netRes.ok && !netRes.redirected && netRes.type === "basic") {
          const copy = netRes.clone();
          caches.open(CACHE_NAME).then((c) => c.put(req, copy)).catch(() => {});
        }
        return netRes;
      } catch {
        if (timer) clearTimeout(timer);
        const cached = await caches.match(req, { ignoreSearch: true })
          || await caches.match("./index.html")
          || await caches.match("./personal.html")
          || await caches.match("./family.html")
          || await caches.match("./login.html");
        if (cached) return cached;
        return new Response("Offline", { status: 503, statusText: "Offline" });
      }
    })());
    return;
  }

  // Stale-while-revalidate for remaining cached app shell assets (JS/SVG):
  // returns cached shell in 0ms (instant offline launch) while silently refreshing
  // in the background with a short abort timeout so mobile browsers never spin when offline.
  event.respondWith((async () => {
    const cached = await caches.match(req, { ignoreSearch: true });
    const startBgFetch = () => {
      const ctrl = typeof AbortController !== "undefined" ? new AbortController() : null;
      const timer = ctrl ? setTimeout(() => { try { ctrl.abort(); } catch {} }, 1500) : null;
      const fetchReq = ctrl ? new Request(req.url, { method: "GET", credentials: "same-origin", cache: "no-cache", signal: ctrl.signal }) : req;
      return fetch(fetchReq)
        .then((res) => {
          if (timer) clearTimeout(timer);
          if (res && res.ok && !res.redirected && res.type === "basic") {
            const copy = res.clone();
            caches.open(CACHE_NAME).then((c) => c.put(req, copy)).catch(() => {});
          }
          return res;
        })
        .catch(() => {
          if (timer) clearTimeout(timer);
          return null;
        });
    };

    if (cached) {
      if (typeof navigator === "undefined" || navigator.onLine !== false) {
        event.waitUntil(startBgFetch());
      }
      return cached;
    }

    // Not cached yet: wait briefly for network, else fall back to cached login/index.
    const netRes = await startBgFetch();
    if (netRes) return netRes;
    if (req.mode === "navigate") {
      const fallback = await caches.match("./index.html") || await caches.match("./personal.html") || await caches.match("./family.html") || await caches.match("./login.html");
      if (fallback) return fallback;
    }
    return new Response("Offline", { status: 503, statusText: "Offline" });
  })());
});
