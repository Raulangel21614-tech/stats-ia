// Mantener pulsada una tarjeta un momento y llevarla a la cesta: se encoge al acercarse, suena a aire y cae dentro.
import { ac } from "./work.js";
const HOLD = 700, NEAR = 95;
let busy = false;
export const dragging = () => busy; // mientras se arrastra no se redibuja la pantalla

// aire al moverla (más fuerte cuanto más rápido) y "zuf" con un golpe suave al caer
function air() {
  const c = ac(); if (!c) return { move() {}, drop() {}, stop() {} };
  const buf = c.createBuffer(1, c.sampleRate, c.sampleRate), d = buf.getChannelData(0);
  for (let i = 0; i < d.length; i++) d[i] = Math.random() * 2 - 1;
  const n = c.createBufferSource(), f = c.createBiquadFilter(), g = c.createGain();
  n.buffer = buf; n.loop = true; f.type = "bandpass"; f.Q.value = 0.9; f.frequency.value = 500; g.gain.value = 0;
  n.connect(f).connect(g).connect(c.destination); n.start();
  return {
    hold() { const t = c.currentTime; g.gain.setValueAtTime(0.0001, t); g.gain.linearRampToValueAtTime(0.28, t + 0.4); g.gain.linearRampToValueAtTime(0, t + 0.55); f.frequency.setValueAtTime(300, t); f.frequency.linearRampToValueAtTime(1500, t + 0.4); },
    move(speed, near) { const t = c.currentTime; g.gain.cancelScheduledValues(t); g.gain.setTargetAtTime(Math.min(0.42, 0.06 + speed * 0.34), t, 0.03); g.gain.setTargetAtTime(0, t + 0.07, 0.09); f.frequency.setTargetAtTime(450 + near * 1500, t, 0.05); },
    drop() {
      const t = c.currentTime; g.gain.cancelScheduledValues(t); g.gain.setValueAtTime(0.02, t); g.gain.linearRampToValueAtTime(0.65, t + 0.12); g.gain.exponentialRampToValueAtTime(0.0001, t + 0.36);
      f.frequency.cancelScheduledValues(t); f.frequency.setValueAtTime(2600, t); f.frequency.exponentialRampToValueAtTime(260, t + 0.32); n.stop(t + 0.4);
      const o = c.createOscillator(), h = c.createGain(); o.frequency.setValueAtTime(150, t + 0.22); o.frequency.exponentialRampToValueAtTime(52, t + 0.38);
      h.gain.setValueAtTime(0.0001, t + 0.21); h.gain.exponentialRampToValueAtTime(0.55, t + 0.235); h.gain.exponentialRampToValueAtTime(0.0001, t + 0.45); o.connect(h).connect(c.destination); o.start(t + 0.21); o.stop(t + 0.5);
    },
    stop() { g.gain.cancelScheduledValues(c.currentTime); g.gain.setTargetAtTime(0, c.currentTime, 0.04); n.stop(c.currentTime + 0.3); },
  };
}
const el = (cls, html = "") => { const d = document.createElement("div"); d.className = cls; d.innerHTML = html; d.setAttribute("aria-hidden", "true"); document.body.append(d); return d; };

// done(tarjeta, cayó): se llama siempre al terminar un arrastre
export function holdToDrag(root, done) {
  root.querySelectorAll("[data-hold]").forEach((card) => { card.onpointerdown = (e) => {
    if (busy || e.button || !e.isPrimary || e.target.closest("[data-stop]")) return;
    busy = true;
    let x = e.clientX, y = e.clientY, last = e.timeStamp, ring, ghost, drop, snd, to, d0, off;
    const x0 = x, y0 = y;
    const show = setTimeout(() => { ring = el("hold-ring", `<svg viewBox="0 0 100 100"><circle cx="50" cy="50" r="45" pathLength="100"/></svg>`); ring.style.left = `${x}px`; ring.style.top = `${y}px`; snd = air(); snd.hold(); }, 150);
    const lift = setTimeout(() => {
      ring?.remove(); navigator.vibrate?.(30);
      const r = card.getBoundingClientRect(); off = [r.left, r.top];
      ghost = card.cloneNode(true); ghost.classList.add("ghost"); ghost.removeAttribute("data-open"); ghost.removeAttribute("data-player");
      ghost.style.cssText += `;left:${r.left}px;top:${r.top}px;width:${r.width}px;height:${r.height}px;opacity:1;clip-path:none;transform-origin:${x0 - r.left}px ${y0 - r.top}px`;
      document.body.append(ghost); card.classList.add("lifted");
      drop = el("bsk-drop", `<img src="img/cesta.webp" alt=""><span>Suéltala aquí</span>`);
      const b = drop.getBoundingClientRect(); to = [b.left + b.width / 2, b.top + 46]; d0 = Math.max(160, Math.hypot(x - to[0], y - to[1]));
      place(0);
    }, HOLD);
    const dist = () => Math.hypot(x - to[0], y - to[1]);
    const place = (speed) => { const k = Math.min(1, dist() / d0), near = dist() < NEAR;
      ghost.style.transform = `translate(${x - x0}px,${y - y0}px) scale(${(0.12 + 0.76 * k).toFixed(3)})`; drop.classList.toggle("near", near); if (speed) snd.move(speed, 1 - k); };
    const move = (m) => { if (m.pointerId !== e.pointerId) return;
      const step = Math.hypot(m.clientX - x, m.clientY - y), dt = Math.max(8, m.timeStamp - last); x = m.clientX; y = m.clientY; last = m.timeStamp;
      if (ghost) place(step / dt); else if (Math.hypot(x - x0, y - y0) > 12) end(); };
    const menu = (m) => m.preventDefault(); // la pulsación larga no abre el menú del navegador
    const end = async (u) => {
      if (u?.pointerId !== undefined && u.pointerId !== e.pointerId) return;
      clearTimeout(show); clearTimeout(lift); ring?.remove();
      removeEventListener("pointermove", move); removeEventListener("pointerup", end); removeEventListener("pointercancel", end); removeEventListener("contextmenu", menu);
      if (!ghost) { snd?.stop(); busy = false; return; }
      const eat = (c) => { c.preventDefault(); c.stopPropagation(); }; // soltar no cuenta como tocar la tarjeta
      addEventListener("click", eat, true); setTimeout(() => removeEventListener("click", eat, true), 350);
      const ok = u?.type === "pointerup" && dist() < NEAR;
      if (ok) snd.drop(); else snd.stop();
      await ghost.animate([{ transform: ghost.style.transform }, { transform: ok ? `translate(${to[0] - x0}px,${to[1] - y0 + 14}px) scale(.02)` : "none" }], { duration: 260, easing: ok ? "ease-in" : "ease-out", fill: "forwards" }).finished.catch(() => {});
      ghost.remove(); card.classList.remove("lifted");
      if (ok) await drop.animate([{ transform: "none" }, { transform: "scale(1.14,.86)" }, { transform: "scale(.95,1.07)" }, { transform: "none" }], { duration: 380 }).finished.catch(() => {});
      drop.remove(); busy = false; done(card, ok);
    };
    addEventListener("pointermove", move); addEventListener("pointerup", end); addEventListener("pointercancel", end); addEventListener("contextmenu", menu);
  }; });
}
// con la tarjeta en el dedo la página no se desplaza (Safari necesita el aviso puesto desde el principio)
document.addEventListener("touchmove", (e) => { if (document.querySelector(".ghost") && e.cancelable) e.preventDefault(); }, { passive: false });
