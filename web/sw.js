// Caché de la app para que abra al instante y funcione sin red; los datos siempre se piden a la red primero.
const SHELL = "statsia-v14";
const FILES = ["./", "index.html", "app.css", "app.js", "work.js", "config.js", "manifest.webmanifest", "icons/icon-192.png", "img/marble-bg.jpg", "img/robot-body.webp", "img/robot-tent.webp", "img/robot-legs.webp"];
self.addEventListener("install", (e) => e.waitUntil(caches.open(SHELL).then((c) => c.addAll(FILES)).then(() => self.skipWaiting())));
self.addEventListener("activate", (e) => e.waitUntil(caches.keys().then((ks) =>
  Promise.all(ks.filter((k) => k !== SHELL).map((k) => caches.delete(k)))).then(() => self.clients.claim())));
self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET") return;
  if (url.pathname.endsWith(".json")) return; // datos: siempre red (la app muestra "no disponible" si falla)
  if (url.origin !== location.origin) return; // fotos y logos: caché del navegador
  e.respondWith(fetch(e.request).then((r) => {
    if (r.ok) { const copy = r.clone(); caches.open(SHELL).then((c) => c.put(e.request, copy)); } // no guarda errores 404/500
    return r;
  }).catch(() => caches.match(e.request)));
});
