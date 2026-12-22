// Movimiento y luz de la interfaz (Motion, la versión sin React de Framer Motion). Solo aspecto: no lee ni cambia ningún dato.
import { animate, spring } from "./vendor/motion.js";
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
  const box = (q) => ({ transform: `translate(${q.left}px, ${q.top}px)`, width: `${q.width}px`, height: `${q.height}px` });
  g.animate([box(from), box(to)], { duration: MOVE, easing: GLIDE, fill: "both" });
  g.animate([{ opacity: first ? 1 : 0 }, { opacity: 1, offset: 0.35 }, { opacity: last ? 1 : 0 }], { duration: MOVE, fill: "both" });
  setTimeout(() => g.animate([{ opacity: last ? 1 : 0 }, { opacity: 0 }], { duration: 220, fill: "forwards" }), MOVE - 120 + delay);
  setTimeout(() => g.remove(), MOVE + 140 + delay);
}

// Cifras que suben desde cero. Al terminar se repone el texto original tal cual: el dato real nunca se recalcula.
const NUMS = ".pct,.line-val,.kpi .v,.bk-v,.row-item .p,.learn-v,.brow b,.lv-row b";
function countUp(el, delay) {
  const nodes = (el.matches(NUMS) ? [el] : [...el.querySelectorAll(NUMS)]).flatMap((n) => [...n.childNodes]).filter((n) => n.nodeType === 3 && /\d/.test(n.data) && !/\p{L}/u.test(n.data)).map((n) => [n, n.data]);
  if (!nodes.length) return;
  const t0 = performance.now() + delay;
  const put = (k) => nodes.forEach(([n, full]) => { n.data = k >= 1 ? full : full.replace(/\d+(\.\d+)?/g, (x, d) => (x * k).toFixed(d ? d.length - 1 : 0)); });
  put(0);
  (function f(now) { const t = Math.min(1, Math.max(0, (now - t0) / 650)); put(t >= 1 ? 1 : 1 - (1 - t) ** 4); if (t < 1) requestAnimationFrame(f); })(performance.now());
  setTimeout(() => put(1), delay + 1500); // pase lo que pase, la cifra real queda puesta
}
// Cada ventana dibuja sus gráficas y cifras una sola vez, cuando se ve (al abrir la pantalla o al llegar a ella desplazando)
const drawn = new IntersectionObserver((es) => es.forEach((e) => {
  if (!e.isIntersecting) return;
  drawn.unobserve(e.target); e.target.classList.add("in"); countUp(e.target, +e.target.dataset.rv || 0);
}));
export function reveal(el, wait = 0) {
  if (calm) return;
  const vis = panesOf(el), all = [...el.querySelectorAll(PANES + ",.chart,.live-win")];
  all.forEach((p) => { if (!p.parentElement.closest(".card,.row-item")) { p.dataset.rv = 0; p.style.setProperty("--rv", "0ms"); } });
  vis.forEach(([p], i) => {
    const d = wait + i * STEP; p.dataset.rv = d; p.style.setProperty("--rv", `${d}ms`);
    p.animate([{ opacity: 0, filter: blur(9) }, { opacity: 1, filter: blur(0) }], { duration: 260, delay: d, easing: "ease-out", fill: "backwards" });
  });
  [...el.querySelectorAll(TEXTS)].filter((t) => !t.closest(PANES) && onScreen(t)).forEach((t) => {
    const title = t.matches("h1, h1 + .sub"); // el título cambia al momento; el resto espera a los cristales
    t.animate([{ opacity: 0, transform: "translateY(7px)" }, { opacity: 1, transform: "none" }], { duration: 240, delay: title ? 0 : wait, easing: SOFT, fill: "backwards" });
  });
  all.forEach((p) => p.dataset.rv != null && drawn.observe(p));
  return vis;
}

// Luces de fondo: cada sección las tiene en otro sitio y viajan al cambiar (violeta, turquesa, magenta; en % de la pantalla)
const LIGHTS = [[[14, 14], [90, 16], [58, 100]], [[44, 34], [92, 88], [6, 96]], [[82, 12], [16, 88], [94, 92]], [[62, 6], [6, 52], [96, 88]]];
const order = ["home", "nba", "nfl", "live", "work", "brain", "history", "settings"], blobs = document.querySelectorAll(".aura i");
export function aura(key) {
  const p = LIGHTS[Math.max(0, order.indexOf(key || "home")) % LIGHTS.length];
  blobs.forEach((el, i) => { el.style.transform = `translate(${p[i][0]}vw, ${p[i][1]}vh)`; });
}

// Pastilla del menú: se estira hasta abarcar las dos pestañas y se recoge en la nueva
const nav = document.querySelector(".tabs"), ind = nav.querySelector(".tab-ind"); let at = null;
export function tab(slide = true) {
  const el = nav.querySelector("a.on");
  ind.hidden = !el; if (!el) { at = null; return; } // Ajustes no está en el menú
  const to = { x: el.offsetLeft, y: el.offsetTop, w: el.offsetWidth, h: el.offsetHeight }, from = at; at = to;
  const css = (q) => ({ transform: `translate(${q.x}px, ${q.y}px)`, width: `${q.w}px`, height: `${q.h}px` });
  ind.getAnimations().forEach((x) => x.cancel()); Object.assign(ind.style, css(to));
  if (calm || !slide || !from || (from.x === to.x && from.y === to.y)) return;
  const x = Math.min(from.x, to.x), y = Math.min(from.y, to.y), both = { x, y, w: Math.max(from.x + from.w, to.x + to.w) - x, h: Math.max(from.y + from.h, to.y + to.h) - y };
  ind.animate([{ ...css(from), easing: "ease-out" }, { ...css(both), offset: 0.38, easing: SOFT }, css(to)], { duration: 400 });
}
addEventListener("resize", () => tab(false));
document.fonts?.ready.then(() => tab(false));

// Cambio de pantalla. Con temporizador y no con el final de la animación: si el navegador la detiene, la pantalla cambia igual.
let turn = 0;
export function swap(view, render) {
  const mine = ++turn;
  if (calm) return render();
  const old = panesOf(view); document.querySelectorAll(".pane").forEach((g) => g.remove());
  old.forEach(([p]) => p.animate([{ opacity: 1, filter: blur(0) }, { opacity: 0, filter: blur(7) }], { duration: OUT, fill: "forwards" }));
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
