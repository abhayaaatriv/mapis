/**
 * Service Worker - Offline-First Support
 * ========================================
 * Caches map tiles, static assets, and API responses.
 * Queues road submissions when offline and syncs on reconnect.
 */

const CACHE_NAME    = "rural-roads-v1";
const API_CACHE     = "rural-roads-api-v1";
const OFFLINE_QUEUE = "offline-submissions";

// Static assets to pre-cache
const STATIC_ASSETS = [
  "/",
  "/index.html",
  "/manifest.json",
  "/static/js/main.js",
  "/static/css/main.css",
  "/offline.html",
];

// Map tile URL patterns to cache
const TILE_PATTERNS = [
  /maps\.mappls\.com/,
  /maptiles\.mappls\.com/,
  /apis\.mappls\.com.*tiles/,
];

// API endpoints to cache with stale-while-revalidate
const CACHE_API_PATTERNS = [
  /\/api\/roads/,
  /\/api\/leaderboard/,
];

// ── Install ───────────────────────────────────────────────────────────────────
self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => {
      console.log("[SW] Pre-caching static assets");
      return cache.addAll(STATIC_ASSETS.filter(Boolean));
    })
  );
  self.skipWaiting();
});

// ── Activate ──────────────────────────────────────────────────────────────────
self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(
        keys
          .filter((k) => k !== CACHE_NAME && k !== API_CACHE)
          .map((k) => caches.delete(k))
      )
    )
  );
  self.clients.claim();
});

// ── Fetch Interceptor ─────────────────────────────────────────────────────────
self.addEventListener("fetch", (event) => {
  const { request } = event;
  const url = request.url;

  // Map tiles: cache-first with long TTL
  if (TILE_PATTERNS.some((p) => p.test(url))) {
    event.respondWith(tileStrategy(request));
    return;
  }

  // Road submission: queue if offline
  if (url.includes("/api/submit-road") && request.method === "POST") {
    event.respondWith(submitRoadStrategy(request));
    return;
  }

  // API reads: stale-while-revalidate
  if (CACHE_API_PATTERNS.some((p) => p.test(url))) {
    event.respondWith(staleWhileRevalidate(request, API_CACHE));
    return;
  }

  // Static assets: cache-first
  event.respondWith(
    caches.match(request).then((cached) => cached || fetch(request))
  );
});

// ── Strategies ─────────────────────────────────────────────────────────────────

async function tileStrategy(request) {
  const cache  = await caches.open(CACHE_NAME + "-tiles");
  const cached = await cache.match(request);
  if (cached) return cached;

  try {
    const response = await fetch(request);
    if (response.ok) {
      cache.put(request, response.clone());
    }
    return response;
  } catch {
    return new Response("", { status: 503 });
  }
}

async function staleWhileRevalidate(request, cacheName) {
  const cache  = await caches.open(cacheName);
  const cached = await cache.match(request);

  const fetchPromise = fetch(request)
    .then((response) => {
      if (response.ok) cache.put(request, response.clone());
      return response;
    })
    .catch(() => null);

  return cached || (await fetchPromise) || offlineFallback();
}

async function submitRoadStrategy(request) {
  try {
    // Online: submit normally
    const response = await fetch(request.clone());
    return response;
  } catch {
    // Offline: queue submission in IndexedDB
    const body = await request.clone().json();
    await queueOfflineSubmission(body);

    return new Response(
      JSON.stringify({
        queued: true,
        message: "Road saved offline. Will sync when connection returns.",
        offline_id: `offline-${Date.now()}`,
      }),
      {
        status: 202,
        headers: { "Content-Type": "application/json" },
      }
    );
  }
}

function offlineFallback() {
  return new Response(JSON.stringify({ error: "Offline", data: [] }), {
    headers: { "Content-Type": "application/json" },
  });
}

// ── IndexedDB Queue ───────────────────────────────────────────────────────────

function openDB() {
  return new Promise((resolve, reject) => {
    const req = indexedDB.open("rural-roads-offline", 1);
    req.onupgradeneeded = (e) => {
      const db = e.target.result;
      if (!db.objectStoreNames.contains("submissions")) {
        db.createObjectStore("submissions", { keyPath: "id", autoIncrement: true });
      }
    };
    req.onsuccess = () => resolve(req.result);
    req.onerror   = () => reject(req.error);
  });
}

async function queueOfflineSubmission(data) {
  const db = await openDB();
  const tx = db.transaction("submissions", "readwrite");
  tx.objectStore("submissions").add({
    ...data,
    offline_created_at: new Date().toISOString(),
    synced: false,
  });
}

async function syncOfflineSubmissions(token) {
  const db = await openDB();
  const tx = db.transaction("submissions", "readwrite");
  const store = tx.objectStore("submissions");

  return new Promise((resolve) => {
    const req = store.getAll();
    req.onsuccess = async () => {
      const submissions = req.result.filter((s) => !s.synced);
      const results = [];

      for (const sub of submissions) {
        try {
          const resp = await fetch("/api/submit-road", {
            method: "POST",
            headers: {
              "Content-Type": "application/json",
              Authorization: `Bearer ${token}`,
            },
            body: JSON.stringify(sub),
          });

          if (resp.ok) {
            store.delete(sub.id);
            results.push({ id: sub.id, status: "synced" });
          }
        } catch {
          results.push({ id: sub.id, status: "failed" });
        }
      }
      resolve(results);
    };
  });
}

// ── Background Sync ───────────────────────────────────────────────────────────
self.addEventListener("sync", (event) => {
  if (event.tag === "sync-roads") {
    event.waitUntil(
      self.clients.matchAll().then((clients) => {
        if (clients.length > 0) {
          clients[0].postMessage({ type: "SYNC_STARTED" });
        }
      })
    );
  }
});

// ── Message Handler ───────────────────────────────────────────────────────────
self.addEventListener("message", (event) => {
  if (event.data?.type === "SYNC_NOW") {
    const token = event.data.token;
    syncOfflineSubmissions(token).then((results) => {
      event.source?.postMessage({ type: "SYNC_COMPLETE", results });
    });
  }
});
