// Lets the report app open with no signal. API calls always go to the network;
// the app shell is served from cache when the network fails. Map library, fonts
// and map tiles you have already seen are kept too, so the map still draws offline.
const CACHE = "nightproof-report-v5", TILES = "nightproof-tiles-v2", MAX_TILES = 1500;
const SHELL = ["/report/", "/report/index.html", "/report/report.js", "/report/report.css", "/report/manifest.json",
  "/shared/np.css", "/shared/api.js", "/shared/icons.js", "/shared/map.js", "/shared/sign.js", "/shared/icon-192.png"];
const MAP_HOSTS = ["unpkg.com", "basemaps.cartocdn.com", "tiles.basemaps.cartocdn.com", "server.arcgisonline.com"];
self.addEventListener("install", (e) => e.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting())));
self.addEventListener("activate", (e) => e.waitUntil(caches.keys().then((ks) =>
  Promise.all(ks.filter((k) => k.startsWith("nightproof-report") && k !== CACHE).map((k) => caches.delete(k)))).then(() => self.clients.claim())));
async function trim() {
  const c = await caches.open(TILES), ks = await c.keys();
  for (const k of ks.slice(0, Math.max(0, ks.length - MAX_TILES))) await c.delete(k);
}
self.addEventListener("fetch", (e) => {
  const u = new URL(e.request.url);
  if (e.request.method !== "GET") return;
  if (MAP_HOSTS.includes(u.hostname)) {
    // Cache first: tiles and the pinned library version never change.
    e.respondWith(caches.open(TILES).then(async (c) => {
      const hit = await c.match(e.request);
      if (hit) return hit;
      const r = await fetch(e.request);
      if (r.ok) { c.put(e.request, r.clone()); if (Math.random() < 0.02) trim(); }
      return r;
    }));
    return;
  }
  if (u.origin !== location.origin || u.pathname.startsWith("/api/")) return;
  e.respondWith(fetch(e.request).then((r) => {
    if (r.ok) { const copy = r.clone(); caches.open(CACHE).then((c) => c.put(e.request, copy)); }
    return r;
  }).catch(() => caches.match(e.request, { ignoreSearch: true })));
});
