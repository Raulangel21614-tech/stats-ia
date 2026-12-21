// Figura de la pestaña "Trabajo" hecha con el vídeo del usuario (vid/trabajo.mp4: el vídeo original hacia delante y
// hacia atrás, "bumerán", sin repetir los fotogramas de los extremos para que no se note el corte).
// Misma interfaz que ent3d.js: dibuja la figura y dice dónde están las manos y el cerebro en pantalla; las partículas y
// los datos reales los dibuja work.js. Las posiciones se midieron fotograma a fotograma en el vídeo original
// (145 fotogramas a 24 por segundo, coordenadas de 0 a 1 sobre el cuadrado del vídeo).
const FPS = 24, N = 145, LOOP = 2 * N - 2; // 288 fotogramas = 12 s
const THROW = 45; // la mano en lo más alto, junto a los ojos del cerebro: ahí lanza la información
// centro de las manos (las dos juntas abajo; durante el lanzamiento, la mano que sube)
const HAND = [[0, 0.15, 0.64], [8, 0.14, 0.62], [20, 0.12, 0.61], [32, 0.12, 0.63], [36, 0.13, 0.63], [38, 0.18, 0.36], [40, 0.16, 0.22],
  [42, 0.46, 0.07], [44, 0.52, 0.065], [46, 0.53, 0.07], [48, 0.55, 0.1], [52, 0.55, 0.15], [56, 0.4, 0.45], [60, 0.12, 0.65],
  [72, 0.1, 0.58], [84, 0.15, 0.5], [96, 0.1, 0.6], [104, 0.08, 0.6], [106, 0.12, 0.44], [108, 0.25, 0.23], [110, 0.23, 0.2], [112, 0.25, 0.25],
  [114, 0.24, 0.38], [116, 0.06, 0.6], [124, 0.06, 0.62], [132, 0.1, 0.6], [144, 0.15, 0.64]]; // incluye cuando se lleva la mano al pecho
const clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x));
const ease = (k) => (k < 0.5 ? 2 * k * k : 1 - (-2 * k + 2) ** 2 / 2);
function hand(s) {
  let i = 0; while (i < HAND.length - 2 && HAND[i + 1][0] <= s) i++;
  const [f0, x0, y0] = HAND[i], [f1, x1, y1] = HAND[i + 1], k = ease(clamp((s - f0) / (f1 - f0)));
  return [x0 + (x1 - x0) * k, y0 + (y1 - y0) * k];
}
// fotograma del vídeo original (0–144) y sentido (+1 hacia delante, −1 hacia atrás) en cada instante del bucle
const source = (p) => (p < N ? [p, 1] : [LOOP - p, -1]);
// qué hace la figura: recoge abajo → sube la mano → lanza al cerebro → vuelve
function phase(s, dir) {
  if (dir > 0) {
    if (s < 36) return ["COLLECT_INFORMATION", 0];
    if (s < THROW) return ["LIFT_BOTH_HANDS", 0];
    if (s < THROW + 7) return ["RELEASE_INFORMATION_DOWNWARD", clamp((s - THROW) / 3)];
    if (s < 70) return ["RETURN_TO_ORIGINAL_POSITION", 0];
    return ["COLLECT_INFORMATION", 0];
  }
  if (s > 58) return ["COLLECT_INFORMATION", 0];
  if (s > THROW) return ["LIFT_BOTH_HANDS", 0];
  if (s > THROW - 7) return ["RELEASE_INFORMATION_DOWNWARD", clamp((THROW - s) / 3)];
  if (s > 25) return ["RETURN_TO_ORIGINAL_POSITION", 0];
  return ["COLLECT_INFORMATION", 0];
}

export async function createEntity({ calm = false } = {}) {
  const BRAIN = await fetch("./vid/brain.json").then((r) => r.json()); // centro y tamaño del cerebro en cada fotograma
  const video = Object.assign(document.createElement("video"), { muted: true, loop: true, playsInline: true, autoplay: !calm, preload: "auto", src: "./vid/trabajo.mp4?v=1920" }); // ?v: que los móviles no usen el vídeo anterior guardado
  video.setAttribute("playsinline", ""); video.setAttribute("muted", "");
  await new Promise((ok, ko) => { video.addEventListener("loadeddata", ok, { once: true }); video.addEventListener("error", ko, { once: true }); });
  if (!calm) video.play().catch(() => {});
  // iPhone en ahorro de energía no deja arrancar el vídeo solo: arranca al primer toque en la pantalla
  const kick = () => { if (video.paused) video.play().catch(() => {}); };
  addEventListener("pointerdown", kick, { passive: true }); addEventListener("touchstart", kick, { passive: true });
  const canvas = document.createElement("canvas"), g = canvas.getContext("2d");
  let flash = -1e9, seen = performance.now();
  // si la pestaña deja de pedir fotogramas, el vídeo se pausa (no gasta batería en segundo plano)
  const idle = setInterval(() => { if (performance.now() - seen > 3000 && !video.paused) video.pause(); }, 500);
  const out = { canvas, blend: "screen", state: "COLLECT_INFORMATION", pour: 0, bundle: null, brain: null, palms: [] };
  out.deposit = (now) => { flash = now; }; // la información llegó al cerebro: brilla
  out.stop = () => { clearInterval(idle); video.pause(); };
  out.frame = (now, w, h, dpr) => {
    seen = now;
    if (!calm && video.paused && video.readyState >= 2) video.play().catch(() => {});
    const W = Math.round(w * dpr), H = Math.round(h * dpr);
    if (canvas.width !== W || canvas.height !== H) { canvas.width = W; canvas.height = H; }
    const S = Math.min(w, h), ox = (w - S) / 2, oy = (h - S) / 2; // vídeo cuadrado, entero y centrado
    g.setTransform(dpr, 0, 0, dpr, 0, 0); g.clearRect(0, 0, w, h);
    g.imageSmoothingQuality = "high";
    g.drawImage(video, ox, oy, S, S);
    const p = Math.floor((video.currentTime * FPS) + 0.001) % LOOP, [s, dir] = source(p);
    const [st, pour] = calm ? ["COLLECT_INFORMATION", 0] : phase(s, dir);
    const b = BRAIN[s] || BRAIN[0], [hx, hy] = hand(s);
    const brain = { x: ox + b[0] * S, y: oy + b[1] * S, rx: b[2] * S, ry: b[3] * S };
    const e = Math.max(0, 1 - (now - flash) / 900); // destello del cerebro al recibir
    if (e > 0) {
      const R = brain.rx * 1.7, gr = g.createRadialGradient(brain.x, brain.y, 0, brain.x, brain.y, R);
      gr.addColorStop(0, `rgba(255, 120, 230, ${0.55 * e})`); gr.addColorStop(1, "rgba(255, 80, 200, 0)");
      g.globalCompositeOperation = "lighter"; g.fillStyle = gr; g.beginPath(); g.arc(brain.x, brain.y, R, 0, 7); g.fill();
      g.globalCompositeOperation = "source-over";
    }
    out.shade = { x: ox + 0.47 * S, y: oy + 0.5 * S, rx: 0.5 * S, ry: 0.56 * S }; // zona de la figura (hombre, médula y cerebro)
    out.size = S; // lado del vídeo en pantalla
    Object.assign(out, { state: st, pour, frameNo: s, dir, bundle: { x: ox + hx * S, y: oy + hy * S }, brain, palms: [] });
    return out;
  };
  return out;
}
