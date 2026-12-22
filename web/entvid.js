// Figura de la pestaña "Trabajo" hecha con el vídeo del usuario (vid/trabajo60.mp4: 60 fotogramas por segundo, siempre
// hacia delante; el final enlaza con el principio). vid/track.json dice, fotograma a fotograma y en coordenadas de 0 a 1
// sobre el cuadrado del vídeo, dónde está el cerebro y el recorrido de cada bola: cae → palma de la mano → cerebro.
// La bola depende solo del instante del vídeo: no puede quedarse parada en el aire ni volver a la mano.
const SRC = "./vid/trabajo60.mp4?v=2"; // subir el número al cambiar el vídeo
const mix = (a, b, k) => a.map((v, i) => v + (b[i] - v) * k);

export async function createEntity() {
  // el vídeo se descarga entero antes de empezar: al repetirse no vuelve a pedir nada a la red (sin parones)
  const [track, blob] = await Promise.all([fetch("./vid/track.json").then((r) => r.json()),
    fetch(SRC).then((r) => { if (!r.ok) throw new Error(`vídeo ${r.status}`); return r.blob(); })]);
  const video = Object.assign(document.createElement("video"), { muted: true, loop: true, playsInline: true, autoplay: true, preload: "auto", src: URL.createObjectURL(blob) });
  video.setAttribute("playsinline", ""); video.setAttribute("muted", "");
  await new Promise((ok, ko) => { video.addEventListener("loadeddata", ok, { once: true }); video.addEventListener("error", ko, { once: true }); video.load(); });
  const play = () => { if (video.paused) video.play().catch(() => {}); };
  play();
  // iPhone en ahorro de energía no deja arrancar el vídeo solo: arranca al primer toque en la pantalla
  addEventListener("pointerdown", play, { passive: true }); addEventListener("touchstart", play, { passive: true });
  const canvas = document.createElement("canvas"), g = canvas.getContext("2d");
  let flash = -1e9, seen = performance.now(), lastT = -1, moved = 0;
  // si la pestaña deja de pedir fotogramas, el vídeo se pausa (no gasta batería en segundo plano)
  setInterval(() => { if (performance.now() - seen > 3000 && !video.paused) video.pause(); }, 500);
  const out = { canvas, blend: "screen", deposit: (now) => { flash = now; } }; // deposit: la información llegó al cerebro, brilla
  out.frame = (now, w, h, dpr) => {
    seen = now; play();
    const W = Math.round(w * dpr), H = Math.round(h * dpr), S = Math.min(w, h), ox = (w - S) / 2, oy = (h - S) / 2; // vídeo cuadrado, entero y centrado
    const at = ([x, y]) => ({ x: ox + x * S, y: oy + y * S });
    // mientras el vídeo salta al principio puede no haber imagen: se conserva la anterior (sin parpadeo)
    if (video.readyState >= 2 && !video.seeking) {
      if (canvas.width !== W || canvas.height !== H) { canvas.width = W; canvas.height = H; }
      g.setTransform(dpr, 0, 0, dpr, 0, 0); g.clearRect(0, 0, w, h);
      g.imageSmoothingQuality = "high";
      g.drawImage(video, ox, oy, S, S);
    }
    const t = video.currentTime; if (t !== lastT) { lastT = t; moved = now; }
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
