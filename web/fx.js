// Movimiento y luz de la interfaz (Motion, la versión sin React de Framer Motion). Solo aspecto: no lee ni cambia ningún dato.
import { animate, spring } from "./vendor/motion.js";
import { ac } from "./work.js"; // un solo motor de audio para toda la app
const root = document.documentElement;
const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
// Equipo modesto o ahorro de datos: sin desenfoques ni luces en movimiento (app.css, .lite). No se mira el número de núcleos:
// el iPhone no dice el real. En su lugar se miden 60 fotogramas ya en marcha y, si va por debajo de unos 35 por segundo, se aligera.
const lite = () => root.classList.add("lite");
if (calm || navigator.deviceMemory <= 2 || navigator.connection?.saveData) lite();
else setTimeout(() => {
  const t = [];
  requestAnimationFrame(function f(now) {
    t.push(now); if (t.length < 61) return requestAnimationFrame(f);
    const gaps = t.slice(1).map((x, i) => x - t[i]).sort((x, y) => x - y);
    if (gaps[30] > 28) lite(); // la mediana: un tirón suelto no cuenta
  });
}, 3000);

// Color del equipo aclarado para que se vea como luz sobre fondo oscuro (hay equipos con negro o azul casi negro)
export function lift(hex) {
  const c = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255), max = Math.max(...c), min = Math.min(...c), l = (max + min) / 2;
  const k = l < 0.56 ? (0.56 - l) / (1 - l) : 0; // mezcla con blanco hasta una claridad mínima
  return `#${c.map((v) => Math.round((v + (1 - v) * k) * 255).toString(16).padStart(2, "0")).join("")}`;
}
// ---- Coreografía copiada del vídeo de referencia del usuario (Starloom, "Admin Dashboard"), medida fotograma a fotograma:
// el contenido se va en 80 ms, los cristales viajan y cambian de tamaño hasta su sitio nuevo (420 ms), el contenido entra
// enfocándose ventana a ventana y las cifras y gráficas crecen desde cero frenando al final (650-800 ms).
const OUT = 80, MOVE = 420, STEP = 35, GLIDE = "cubic-bezier(.3, .9, .25, 1)", SOFT = "cubic-bezier(.165, .84, .44, 1)";
const PANES = ".card,.row-item,.coverage,.kpi,.factor,.explain,.empty,.toggle,.notice,.bpanel,.learn,.bot,.wchart,.term,.skeleton,#view > table.t";
const TEXTS = "h1,h2,.sub,.seg,.search,.bot-now,.bot-stats,.perf-tabs,.hrs,.perf-h,p";
const blur = (px) => (root.classList.contains("lite") ? "none" : `blur(${px}px)`);
const onScreen = (el) => { const q = el.getBoundingClientRect(); return q.width && q.bottom > 0 && q.top < innerHeight ? q : null; };
const panesOf = (el) => [...el.querySelectorAll(PANES)].filter((p) => !p.parentElement.closest(PANES)).map((p) => [p, onScreen(p)]).filter(([, q]) => q).slice(0, 14);

// cristal suelto que hace el viaje entre dos ventanas; al llegar se funde con la ventana de verdad
function ghost(from, to, { delay = 0, first = true, last = true, cls = "" } = {}) {
  const g = document.createElement("div"); g.className = `pane ${cls}`; g.setAttribute("aria-hidden", "true"); document.body.append(g);
  g.style.width = `${to.width}px`; g.style.height = `${to.height}px`; // tamaño final fijo y se escala: lo mueve la gráfica, sin recalcular la página
  const box = (q) => ({ transform: `translate(${q.left}px, ${q.top}px) scale(${q.width / to.width}, ${q.height / to.height})` });
  g.animate([box(from), box(to)], { duration: MOVE, easing: GLIDE, fill: "both" });
  g.animate([{ opacity: first ? 1 : 0 }, { opacity: 1, offset: 0.35 }, { opacity: last ? 1 : 0 }], { duration: MOVE, fill: "both" });
  setTimeout(() => g.animate([{ opacity: last ? 1 : 0 }, { opacity: 0 }], { duration: 220, fill: "forwards" }), MOVE - 120 + delay);
  setTimeout(() => g.remove(), MOVE + 140 + delay);
}

// Cifras que suben desde cero. Al terminar se repone el texto original tal cual: el dato real nunca se recalcula.
const NUMS = ".pct,.line-val,.kpi .v,.bk-v,.row-item .p,.learn-v,.brow b,.lv-row b";
function countUp(el, delay) {
  const nodes = (el.matches(NUMS) ? [el] : [...el.querySelectorAll(NUMS)]).flatMap((n) => [...n.childNodes]).filter((n) => n.nodeType === 3 && /\d/.test(n.data) && !/\p{L}/u.test(n.data) && !n.parentElement.closest(".prob")).map((n) => [n, n.data, ""]); // la probabilidad va aparte: rise()
  if (!nodes.length) return;
  const t0 = performance.now() + delay;
  const put = (at) => nodes.forEach((q) => {
    const [n, full] = q, t = Math.min(1, Math.max(0, at / 650)), k = 1 - (1 - t) ** 4;
    const s = t >= 1 ? full : full.replace(/\d+(\.\d+)?/g, (x, d) => (x * k).toFixed(d ? d.length - 1 : 0));
    if (s !== q[2]) n.data = q[2] = s; // solo se escribe cuando cambia la cifra
  });
  put(0);
  (function f(now) { put(now - t0); if (now - t0 < 700) requestAnimationFrame(f); })(performance.now());
  setTimeout(() => put(1e9), delay + 1200); // pase lo que pase, la cifra real queda puesta
}
// Probabilidad: anillo y número suben juntos, con un solo reloj. Esperan en cero a que la pantalla termine de cargar y, si un fotograma
// se retrasa, el reloj no salta: sigue donde iba. Al terminar se repone el dato original tal cual.
const RISE = 2000, paint = (q, k) => {
  if (k >= 1) { q.n.data = q.full; q.on.forEach((p) => p.style.removeProperty("stroke-dasharray")); q.el.classList.remove("rising"); return; }
  q.on.forEach((p) => (p.style.strokeDasharray = `${(q.v * k).toFixed(2)} 101`));
  const s = q.full.replace(/\d+/, Math.floor(q.v * k)); if (s !== q.last) q.n.data = q.last = s;
};
const rises = new WeakMap();
function prime(el) { // en cero desde el primer fotograma: así no asoma la cifra final antes de subir
  el.querySelectorAll(".prob").forEach((p) => {
    const n = p.querySelector(".pct")?.firstChild; if (rises.has(p) || !/\d/.test(n?.data || "")) return;
    const q = { el: p, n, full: n.data, v: parseFloat(n.data), on: p.querySelectorAll(".arc .on") }; rises.set(p, q); p.classList.add("rising"); paint(q, 0);
  });
}
function rise(el, delay) {
  const all = [...el.querySelectorAll(".prob")].map((p) => rises.get(p)).filter(Boolean); if (!all.length) return;
  let t = 0, last = 0, calmFrames = 0, done = false; const t0 = performance.now();
  requestAnimationFrame(function f(now) {
    const gap = last ? now - last : 99; last = now; if (done) return;
    if (!t) { calmFrames = gap < 24 ? calmFrames + 1 : 0; if (now - t0 < delay + 260 || (calmFrames < 6 && now - t0 < delay + 1500)) return requestAnimationFrame(f); }
    t += Math.min(gap, 34); all.forEach((q) => paint(q, t / RISE));
    if (t < RISE) requestAnimationFrame(f); else done = true;
  });
  setTimeout(() => { if (!done) { done = true; all.forEach((q) => paint(q, 1)); } }, delay + 8000); // pase lo que pase, la cifra real queda puesta
}
// Cada ventana dibuja sus gráficas y cifras una sola vez, cuando se ve (al abrir la pantalla o al llegar a ella desplazando)
const drawn = new IntersectionObserver((es) => es.forEach((e) => {
  if (!e.isIntersecting) return;
  drawn.unobserve(e.target); e.target.classList.add("in"); countUp(e.target, +e.target.dataset.rv || 0); rise(e.target, +e.target.dataset.rv || 0);
}));
export function reveal(el, wait = 0) {
  if (calm) return;
  const vis = panesOf(el), all = [...el.querySelectorAll(PANES + ",.chart,.live-win")];
  all.forEach((p) => { if (!p.parentElement.closest(".card,.row-item")) { p.dataset.rv = 0; p.style.setProperty("--rv", "0ms"); prime(p); } });
  vis.forEach(([p], i) => {
    const d = wait + i * STEP; p.dataset.rv = d; p.style.setProperty("--rv", `${d}ms`);
    p.animate([{ opacity: 0, filter: blur(6) }, { opacity: 1, filter: blur(0) }], { duration: 260, delay: d, easing: "ease-out", fill: "backwards" });
  });
  [...el.querySelectorAll(TEXTS)].filter((t) => !t.closest(PANES) && onScreen(t)).forEach((t) => {
    const title = t.matches("h1, h1 + .sub"); // el título cambia al momento; el resto espera a los cristales
    t.animate([{ opacity: 0, transform: "translateY(7px)" }, { opacity: 1, transform: "none" }], { duration: 240, delay: title ? 0 : wait, easing: SOFT, fill: "backwards" });
  });
  all.forEach((p) => p.dataset.rv != null && drawn.observe(p));
  return vis;
}

// Pastilla del menú: se estira hasta abarcar las dos pestañas y se recoge en la nueva
const nav = document.querySelector(".tabs"), ind = nav.querySelector(".tab-ind"); let at = null;
export function tab(slide = true) {
  const el = nav.querySelector("a.on");
  ind.hidden = !el; if (!el) { at = null; return; } // Ajustes no está en el menú
  const to = { x: el.offsetLeft, y: el.offsetTop, w: el.offsetWidth, h: el.offsetHeight }, from = at; at = to;
  const css = (q) => ({ transform: `translate(${q.x}px, ${q.y}px)`, width: `${q.w}px`, height: `${q.h}px` });
  ind.getAnimations({ subtree: true }).forEach((x) => x.cancel()); Object.assign(ind.style, css(to));
  if (calm || !slide || !from || (from.x === to.x && from.y === to.y)) return;
  const x = Math.min(from.x, to.x), y = Math.min(from.y, to.y), both = { x, y, w: Math.max(from.x + from.w, to.x + to.w) - x, h: Math.max(from.y + from.h, to.y + to.h) - y };
  ind.animate([{ ...css(from), opacity: 1, easing: "ease-out" }, { ...css(both), opacity: 0.35, offset: 0.38, easing: SOFT }, { ...css(to), opacity: 1 }], { duration: 400 });
  // destello: al llegar, un brillo cruza la pastilla y su luz se enciende un instante
  ind.animate([{ transform: "translateX(-130%) skewX(-18deg)" }, { transform: "translateX(230%) skewX(-18deg)" }], { duration: 520, delay: 230, easing: "ease-out", pseudoElement: "::after" });
  ind.animate([{ filter: "brightness(1)" }, { filter: "brightness(1.32)", offset: 0.3 }, { filter: "brightness(1)" }], { duration: 620, delay: 210, easing: "ease-out" });
}
// Sonido al cambiar de sección: una campanita de cristal, con una nota propia para cada una (escala pentatónica: siempre suenan bien seguidas)
const NOTES = [1046.5, 1174.7, 1318.5, 1568, 1760, 2093, 2349.3];
export function chime(ctx, i, t = ctx.currentTime + 0.01) {
  for (const [mult, vol, len] of [[1, 0.13, 0.55], [2, 0.045, 0.32], [3.01, 0.018, 0.16]]) { // nota, brillo y toque del cristal
    const osc = ctx.createOscillator(), g = ctx.createGain(); osc.frequency.value = NOTES[i] * mult;
    g.gain.setValueAtTime(0, t); g.gain.linearRampToValueAtTime(vol, t + 0.004); g.gain.exponentialRampToValueAtTime(0.0001, t + len);
    osc.connect(g).connect(ctx.destination); osc.start(t); osc.stop(t + len);
  }
}
nav.addEventListener("click", (e) => {
  const a = e.target.closest("a"); if (!a || a.classList.contains("on")) return;
  try { const ctx = ac(); if (ctx) chime(ctx, [...nav.querySelectorAll("a")].indexOf(a)); } catch { /* sin sonido: la app sigue igual */ }
}, true);
addEventListener("resize", () => tab(false));
document.fonts?.ready.then(() => tab(false));

// Cambio de pantalla. Con temporizador y no con el final de la animación: si el navegador la detiene, la pantalla cambia igual.
let turn = 0;
export function swap(view, render) {
  const mine = ++turn;
  if (calm) return render();
  const old = panesOf(view); document.querySelectorAll(".pane").forEach((g) => g.remove());
  old.forEach(([p]) => p.animate([{ opacity: 1 }, { opacity: 0 }], { duration: OUT, fill: "forwards" }));
  view.animate([{ opacity: 1 }, { opacity: 0 }], { duration: OUT, fill: "forwards", id: "out" });
  setTimeout(() => {
    if (mine !== turn) return; // se tocó otra pestaña mientras tanto
    render();
    view.getAnimations().forEach((x) => x.id === "out" && x.cancel());
    const now = reveal(view, MOVE - 190) || [], v = view.getBoundingClientRect(), n = now.length, m = old.length;
    if (!n) return;
    const whole = { left: v.left + 16, top: 120, width: v.width - 32, height: innerHeight - 230 }; // sin ventanas previas: un cristal único que se parte
    for (let i = 0; i < Math.max(n, m); i++) ghost(m ? old[Math.min(i, m - 1)][1] : whole, now[Math.min(i, n - 1)][1], { delay: Math.min(i, n) * STEP, first: i < Math.max(1, m), last: i < n });
  }, OUT);
}

// Panel de detalle: la ventana tocada crece hasta convertirse en el panel, y al cerrar vuelve a su sitio
let touched = null;
document.addEventListener("click", (e) => { touched = e.target.closest?.("#view [data-open], #view [data-player]") || touched; }, true);
export function openPanel(sheet, body) {
  if (calm) return;
  const from = touched?.isConnected && onScreen(touched);
  if (from) ghost(from, sheet.getBoundingClientRect(), { cls: "over" });
  reveal(body, from ? 220 : 80);
}
export function closePanel(sheet) {
  const to = !calm && touched?.isConnected && onScreen(touched);
  if (to) ghost(sheet.getBoundingClientRect(), to, { cls: "over" });
  touched = null;
}

// Botones: se hunden al pulsar y vuelven con muelle. Las ventanas de cristal no se mueven (pedido del usuario): solo se iluminan.
const BTN = ".btn, button.chip, .icon-btn, .tabs a, .seg button, .book.kal, .spk, .snd";
let held = null;
const release = () => { if (held) animate(held, { transform: "scale(1)" }, { type: spring, stiffness: 520, damping: 16 }); held = null; };
if (!calm) {
  document.addEventListener("pointerdown", (e) => { held = e.target.closest?.(BTN); if (held) animate(held, { transform: "scale(.93)" }, { duration: 0.08 }); }, { passive: true });
  for (const ev of ["pointerup", "pointercancel"]) document.addEventListener(ev, release, { passive: true });
}
// Luz que sigue al dedo o al ratón dentro de cada ventana
let frame = 0;
const light = (e) => {
  const g = e.target.closest?.(".glass"); if (!g || frame) return;
  frame = requestAnimationFrame(() => { frame = 0; const r = g.getBoundingClientRect(); g.style.setProperty("--mx", `${e.clientX - r.left}px`); g.style.setProperty("--my", `${e.clientY - r.top}px`); });
};
for (const ev of ["pointermove", "pointerdown"]) document.addEventListener(ev, light, { passive: true });

// Mazo: al bajar, la tarjeta de arriba se para, se aleja y se difumina justo lo que la tapa la siguiente, que crece y resalta. Va con el dedo, en ambos
// sentidos, en todas las pantallas con tarjetas seguidas (una columna). Las que no caben enteras esperan a que se vea su final antes de pararse.
const DECK = ".deck > .card, .list > .row-item, #view > .bpanel", oneCol = matchMedia("(max-width: 699px) and (min-height: 600px) and (prefers-reduced-motion: no-preference)");
const soft = (x) => { const t = Math.min(1, Math.max(0, x)); return t * t * (3 - 2 * t); }, clamp = (x) => Math.min(1, Math.max(0, x));
let queued = false, items = [], tall = 0;
const bare = (c) => { c.classList.remove("held", "moving", "gone", "lead"); for (const p of ["top", "transform", "opacity", "filter", "clip-path"]) c.style.removeProperty(p); };
function measure(fresh) { // sitio natural de cada tarjeta: solo se mide al pintar la pantalla o si cambia su altura, no en cada fotograma
  const old = items; items = [];
  if (oneCol.matches) {
    const all = [...document.querySelectorAll(DECK)], lists = new Map(), loose = all.some((c) => c.matches(".bpanel"));
    if (fresh || loose) old.forEach((q) => q.live && bare(q.c));
    const y0 = scrollY, safe = parseFloat(getComputedStyle(root).getPropertyValue("--safe-t")) || 0, was = new Map(old.map((q) => [q.c, q.live]));
    for (const c of all) {
      const h = c.offsetHeight, next = !!c.nextElementSibling?.matches(DECK), p = c.parentElement; let y;
      if (c.matches(".bpanel")) y = c.getBoundingClientRect().top + y0;
      else { // en una lista basta sumar alturas: así se puede medir en marcha sin soltar las que están paradas arriba
        const g = lists.get(p) || { y: p.getBoundingClientRect().top + y0, gap: parseFloat(getComputedStyle(p).rowGap) || 0 }; y = g.y; g.y += h + g.gap; lists.set(p, g);
      }
      items.push({ c, y, h, next, live: !(fresh || loose) && was.get(c), top: Math.min(12 + safe, innerHeight - h - 104) });
    }
    items.forEach((q, i) => { q.gap = q.next ? items[i + 1].y - q.y - q.h : 0; });
  } else old.forEach((q) => bare(q.c));
  tall = root.scrollHeight;
}
export function deck(fresh = true) {
  queued = false; if (fresh || root.scrollHeight !== tall) measure(fresh);
  if (!items.length) return;
  const S = Math.max(0, scrollY), H = innerHeight, max = tall - H, light = root.classList.contains("lite"), last = items.at(-1);
  // línea de lectura: arriba; al empezar está en la primera tarjeta y en la última pantalla baja hasta la última, que nunca llegaría arriba
  const from = Math.max(40, items[0].y - S + 10), end = Math.min(H - 110, last.y + last.h - S - 10), line = from + Math.max(0, end - from) * soft(1 - (max - S) / Math.min(H, max || 1));
  items.forEach((q, i) => {
    const { c, h } = q, raw = q.y - S;
    if (raw > H + 60 || raw + h < -H) { if (q.live) { bare(c); q.live = false; } return; } // lejos de la pantalla: como si no existiera
    const at = q.next ? Math.max(raw, q.top) : raw, seenTop = Math.max(at, 0), n = q.next ? items[i + 1].y - S : Infinity, cover = Math.max(0, at + h + q.gap - Math.max(n, items[i + 1]?.top ?? 0));
    const k = q.next ? clamp(cover / (at + h + q.gap - seenTop)) : 0, off = line < at ? at - line : line > at + h ? line - at - h : 0, near = 1 - clamp(off / (h + 14)), small = h < 130;
    const out = soft(k), scale = (small ? 0.955 + 0.045 * soft(near) : 0.94 + 0.06 * soft(near * 1.15)) * (1 - 0.1 * out);
    q.live = true; c.style.top = `${q.top}px`;
    c.classList.toggle("held", !!q.next); c.classList.toggle("gone", k > 0.995); c.classList.toggle("lead", off === 0 && k < 0.5); c.classList.toggle("moving", (k > 0 && k <= 0.995) || (near > 0 && near < 1));
    c.style.transform = scale > 0.9995 ? "" : `scale(${scale.toFixed(4)})`;
    c.style.opacity = near === 1 && !k ? "" : ((c.matches(".card") ? 0.82 + 0.18 * soft(near * 2.2) : 1) * (1 - soft((k - 0.12) / 0.83))).toFixed(3);
    c.style.filter = k < 0.01 || light ? "" : `blur(${(out * (small ? 5 : 9)).toFixed(1)}px)`;
    const cut = cover - q.gap; c.style.clipPath = cut > 0 && !c.matches(".card") ? `inset(0 0 ${(cut / scale - h * (1 / scale - 1)).toFixed(1)}px 0 round 18px 18px 0 0)` : ""; // cristal translúcido: lo tapado no se transparenta bajo la siguiente
  });
}
const queue = () => { if (!queued) { queued = true; requestAnimationFrame(() => deck(false)); } };
addEventListener("scroll", queue, { passive: true }); addEventListener("resize", () => deck()); oneCol.addEventListener("change", () => deck());
