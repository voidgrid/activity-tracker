// Minimal service worker — just enough for Android/Chrome install eligibility
// (a registered service worker with a fetch handler is a requirement) plus a
// small cache-fallback for the static shell assets. Entry/day/week/month
// pages are dynamic and always require the network; this does not attempt
// offline support for them.
const CACHE_NAME = "activity-tracker-shell-v1";
const SHELL_ASSETS = [
  "/static/style.css",
  "/static/htmx.min.js",
  "/static/manifest.json",
  "/static/icon-192.png",
  "/static/icon-512.png",
];

self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(CACHE_NAME).then((cache) => cache.addAll(SHELL_ASSETS)));
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(self.clients.claim());
});

self.addEventListener("fetch", (event) => {
  event.respondWith(fetch(event.request).catch(() => caches.match(event.request)));
});
