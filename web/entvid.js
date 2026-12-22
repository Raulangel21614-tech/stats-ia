// Figura de la pestaña "Trabajo" hecha con el vídeo del usuario (vid/trabajo60.mp4: 60 fotogramas por segundo, siempre
// hacia delante; el final enlaza con el principio). vid/track.json dice, fotograma a fotograma y en coordenadas de 0 a 1
// sobre el cuadrado del vídeo, dónde está el cerebro y el recorrido de cada bola: cae → palma de la mano → cerebro.
// La bola depende solo del instante del vídeo: no puede quedarse parada en el aire ni volver a la mano.
const SRC = "./vid/trabajo60.mp4?v=5"; // máxima calidad, 25 MB; subir el número al cambiar el vídeo (y rehacer el ligero)
const LIGHT = "./vid/trabajo-ligero.mp4?v=5"; // el mismo vídeo en 2 MB: arranca ya mientras se descarga el bueno la primera vez
const STORE = "statsia-vid"; // el vídeo bueno se guarda en el teléfono: se descarga una sola vez (sw.js no borra este almacén)
const mix = (a, b, k) => a.map((v, i) => v + (b[i] - v) * k);

const get = (url) => fetch(url).then((r) => { if (!r.ok) throw new Error(`vídeo ${r.status}`); return r.blob(); });
const saved = async () => { try { return await (await (await caches.open(STORE)).match(SRC))?.blob(); } catch { return null; } };
async function download() {
  const blob = await get(SRC);
  try { // sin sitio o sin permiso para guardar: se usa igual, solo que otro día se vuelve a descargar
    const c = await caches.open(STORE);
    for (const k of await c.keys()) await c.delete(k); // versiones anteriores
    await c.put(SRC, new Response(blob, { headers: { "Content-Type": "video/mp4" } }));
  } catch { /* se queda sin guardar */ }
  return blob;
}
// siempre desde un blob entero: al repetirse no vuelve a pedir nada a la red (sin parones)
function player(blob, autoplay) {
  const v = Object.assign(document.createElement("video"), { muted: true, loop: true, playsInline: true, autoplay, preload: "auto", src: URL.createObjectURL(blob) });
  v.setAttribute("playsinline", ""); v.setAttribute("muted", ""); v.load(); return v;
}

export async function createEntity() {
  const [track, full] = await Promise.all([fetch("./vid/track.json").then((r) => r.json()), saved()]);
  let video = player(full || await get(LIGHT), true), best = !!full, next = null, drawn = false;
  video.addEventListener("error", async () => { // lo guardado no se puede leer: se borra y se arranca con el ligero
    if (!full) return;
    await caches.delete(STORE).catch(() => {}); video = player(await get(LIGHT), true); best = false;
  }, { once: true });
  const play = () => { if (video.paused) video.play().catch(() => {}); };
  // iPhone en ahorro de energía no deja arrancar el vídeo solo: arranca con el mismo toque que abre Trabajo (o el siguiente)
  const tap = (e) => { if (location.hash.startsWith("#/work") || e.target.closest?.('[data-tab="work"]')) { seen = performance.now(); play(); } };
  ["pointerdown", "touchend", "click"].forEach((k) => addEventListener(k, tap, { capture: true, passive: true }));
  // La primera vez, el bueno se descarga mientras se ve el ligero y lo releva justo al repetirse el vídeo (mismo fotograma: no se nota)
  const upgrade = () => { best = true; download().then((b) => { next = player(b, false); }).catch(() => { setTimeout(() => { best = false; }, 30000); }); };
  const swap = () => { const n = next, old = video; next = null; n.play().then(() => { video = n; old.pause(); URL.revokeObjectURL(old.src); old.removeAttribute("src"); old.load(); }).catch(() => { next = n; }); };
  const canvas = document.createElement("canvas"), g = canvas.getContext("2d");
  let flash = -1e9, seen = performance.now(), lastT = -1, moved = 0;
  // si la pestaña deja de pedir fotogramas, el vídeo se pausa (no gasta batería en segundo plano)
  setInterval(() => { if (performance.now() - seen > 3000 && !video.paused) video.pause(); }, 500);
  const out = { canvas, blend: "screen", deposit: (now) => { flash = now; } }; // deposit: la información llegó al cerebro, brilla
  out.frame = (now, w, h, dpr) => {
    seen = now; play(); if (!best) upgrade();
    const W = Math.round(w * dpr), H = Math.round(h * dpr), S = Math.min(w, h), ox = (w - S) / 2, oy = (h - S) / 2; // vídeo cuadrado, entero y centrado
    const at = ([x, y]) => ({ x: ox + x * S, y: oy + y * S });
    // mientras el vídeo salta al principio puede no haber imagen: se conserva la anterior (sin parpadeo)
    if (video.readyState >= 2 && !video.seeking) {
      if (canvas.width !== W || canvas.height !== H) { canvas.width = W; canvas.height = H; }
      g.setTransform(dpr, 0, 0, dpr, 0, 0); g.clearRect(0, 0, w, h);
      g.imageSmoothingQuality = "high";
      g.drawImage(video, ox, oy, S, S); drawn = true;
    }
    if (!drawn) return null; // aún sin imagen: se ve el primer fotograma (poster)
    const t = video.currentTime; if (next?.readyState >= 3 && t < lastT) swap();
    if (t !== lastT) { lastT = t; moved = now; }
    const f = (t * track.fps) % track.frames, i = Math.floor(f), b = mix(track.brain[i], track.brain[(i + 1) % track.frames], f - i);
    const brain = { ...at(b), rx: b[2] * S, ry: b[3] * S }, e = Math.max(0, 1 - (now - flash) / 900);
    if (e > 0) { // destello del cerebro al recibir
      const R = brain.rx * 1.7, gr = g.createRadialGradient(brain.x, brain.y, 0, brain.x, brain.y, R);
      gr.addColorStop(0, `rgba(255, 120, 230, ${0.55 * e})`); gr.addColorStop(1, "rgba(255, 80, 200, 0)");
      out.glow = { ...brain, R, gr };
    } else out.glow = null;
    // bola de este instante: id del lanzamiento, posición y fase; ninguna si el vídeo está parado
    out.ball = null;
    if (now - moved < 400) track.balls.forEach((p, id) => {
      const k = f - p.from, n = p.path.length - 1;
      if (k < 0 || k >= n) return;
      const j = Math.floor(k);
      out.ball = { id, ...at(mix(p.path[j], p.path[j + 1], k - j)), k: k / n, left: n - k, phase: f < p.land ? "fall" : f < p.release ? "hold" : "throw" };
    });
    out.stalled = now - moved >= 400;
    out.shade = { x: ox + 0.47 * S, y: oy + 0.5 * S, rx: 0.5 * S, ry: 0.56 * S }; // zona de la figura (hombre, médula y cerebro)
    out.size = S; // lado del vídeo en pantalla
    return out;
  };
  return out;
}
