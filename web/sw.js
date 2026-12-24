// Caché de la app para que abra al instante y funcione sin red; los datos siempre se piden a la red primero.
const SHELL = "statsia-v125";
const FILES = ["./", "index.html", "app.css", "app.js", "work.js", "basket.js", "push.js", "i18n.js", "fx.js", "flag.js", "vendor/motion.js", "fonts/archivo.woff2", "img/grano.png", "img/cesta.webp", "img/cancha.svg", "img/campo.svg", "img/cancha-h.svg", "img/campo-h.svg", "config.js", "manifest.webmanifest", "icons/icon-192.png"];
self.addEventListener("install", (e) => e.waitUntil(caches.open(SHELL).then((c) => c.addAll(FILES.map((f) => new Request(f, { cache: "reload" })))).then(() => self.skipWaiting())));
self.addEventListener("activate", (e) => e.waitUntil(caches.keys().then((ks) =>
  Promise.all(ks.filter((k) => k !== SHELL && k !== "statsia-vid").map((k) => caches.delete(k)))).then(() => self.clients.claim())));
self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET") return;
  if (url.pathname.endsWith(".json")) return; // datos: siempre red (la app muestra "no disponible" si falla)
  if (url.origin !== location.origin) return; // fotos y logos: caché del navegador
  if (url.pathname.endsWith(".mp4")) return; // vídeo: el navegador lo pide por partes (Safari lo necesita así)
  // no-cache: siempre la versión vigente (evita mezclar un app.js nuevo con un work.js viejo y la pantalla en blanco)
  e.respondWith(fetch(e.request, { cache: "no-cache" }).then((r) => {
    if (r.ok) { const copy = r.clone(); caches.open(SHELL).then((c) => c.put(e.request, copy)); } // no guarda errores 404/500
    return r;
  }).catch(() => caches.match(e.request)));
});
// avisos del parlay: llegan aunque la app esté cerrada; al tocarlos se abre en la cesta
self.addEventListener("push", (e) => {
  const d = e.data?.json() || {};
  e.waitUntil(self.registration.showNotification(d.title || "Tu parlay", { body: d.body || "", icon: "icons/icon-192.png", tag: d.body }));
});
self.addEventListener("notificationclick", (e) => {
  e.notification.close();
  e.waitUntil(self.clients.matchAll({ type: "window" }).then(([w]) => (w ? w.focus().then((c) => c.postMessage("cesta")) : self.clients.openWindow("./?cesta"))));
});
