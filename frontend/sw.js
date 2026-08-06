/* Service worker: cache the app shell so the dashboard opens with no
   signal, and keep the last API answers so a farmer on a patchy GSM link
   still sees the most recent readings. Shell: cache-first refreshed in the
   background. API GETs: network-first, falling back to the cache. */

const SHELL = "vb-shell-v1";
const API_CACHE = "vb-api-v1";
const SHELL_FILES = ["/", "/index.html", "/app.js", "/farm3d.js", "/styles.css",
  "/vendor/chart.umd.js", "/vendor/three.module.min.js", "/icon.svg", "/manifest.webmanifest"];

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(SHELL).then((c) => c.addAll(SHELL_FILES)));
  self.skipWaiting();
});

self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys().then((keys) => Promise.all(
    keys.filter((k) => k !== SHELL && k !== API_CACHE).map((k) => caches.delete(k)))));
  self.clients.claim();
});

self.addEventListener("fetch", (e) => {
  const req = e.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  if (url.origin !== location.origin) return;

  if (url.pathname.startsWith("/api/")) {
    e.respondWith(fetch(req).then((res) => {
      if (res.ok) caches.open(API_CACHE).then((c) => c.put(req, res.clone()));
      return res;
    }).catch(() => caches.match(req).then((hit) => hit || Response.error())));
    return;
  }

  e.respondWith(caches.match(req).then((hit) => {
    const network = fetch(req).then((res) => {
      if (res.ok) caches.open(SHELL).then((c) => c.put(req, res.clone()));
      return res;
    });
    return hit || network;
  }));
});
