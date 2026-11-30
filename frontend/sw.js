// Service worker: caches ONLY the static app shell so the app opens on weak networks.
// API responses (which may contain personal data) are never cached.
const CACHE = "hetu-shell-v36";
const SHELL = ["/", "/index.html", "/styles.css", "/app.js", "/ocr.js", "/voice.js", "/manifest.json", "/icons/icon.svg", "/icons.js", "/i18n/mr.json", "/i18n/downloads.json", "/fonts/playfair-400.woff2", "/fonts/playfair-400-italic.woff2", "/fonts/tiro-deva-400.woff2", "/fonts/poppins-latin-400.woff2", "/fonts/poppins-latin-500.woff2", "/fonts/poppins-latin-600.woff2", "/fonts/poppins-devanagari-400.woff2", "/fonts/poppins-devanagari-500.woff2", "/fonts/poppins-devanagari-600.woff2"];

self.addEventListener("install", (e) => e.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL))));
self.addEventListener("activate", (e) => e.waitUntil(
  caches.keys().then((ks) => Promise.all(ks.filter((k) => k !== CACHE).map((k) => caches.delete(k))))));
self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (url.origin !== location.origin || url.pathname.startsWith("/api/") || url.pathname.startsWith("/sandbox/") || e.request.method !== "GET") return;
  e.respondWith(fetch(e.request).then((r) => {
    const copy = r.clone();
    caches.open(CACHE).then((c) => c.put(e.request, copy));
    return r;
  }).catch(() => caches.match(e.request)));
});
