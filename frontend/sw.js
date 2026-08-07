/* Service worker: cache the app shell so the dashboard opens with no
   signal, and keep the last API answers so a farmer on a patchy GSM link
   still sees the most recent readings. Everything is network-first, falling
   back to the cache when offline. */

const SHELL = "vb-shell-v2";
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

  // Shell: network first too, so a new release is picked up on the next
  // load (the server already sends no-cache for the same reason); the cached
  // copy is only for when there is no connection.
  e.respondWith(fetch(req).then((res) => {
    if (res.ok) caches.open(SHELL).then((c) => c.put(req, res.clone()));
    return res;
  }).catch(() => caches.match(req).then((hit) => hit || caches.match("/index.html"))));
});
