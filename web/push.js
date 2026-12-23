// Avisos del parlay con la app cerrada: se activan con un toque y las jugadas elegidas se envían al servidor que las vigila.
// En iPhone solo funcionan con la app añadida a la pantalla de inicio. El servidor está en el repositorio parley-ia (stats_cesta.py).
const CFG = window.STATSIA_CONFIG || {}, KEY = "parlay-sync";
const able = "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;
const saved = () => localStorage.getItem(KEY);
let sub = null, busy = false, want = "";
export const ready = able ? navigator.serviceWorker.getRegistration().then(async (r) => { sub = (await r?.pushManager.getSubscription()) || null; }).catch(() => {}) : Promise.resolve();
// "on": el servidor ya tiene las jugadas de ahora · "sending" · "off": sin activar · "denied" · "none": este navegador no puede
export const pushState = () => (!able || !CFG.PUSH_URL ? "none" : Notification.permission === "denied" ? "denied" : !sub ? "off" : want && saved() === want ? "on" : "sending");

export async function enablePush() {
  if (await Notification.requestPermission() !== "granted") return;
  const reg = await navigator.serviceWorker.ready, b = atob(CFG.VAPID_PUBLIC.replace(/-/g, "+").replace(/_/g, "/") + "=");
  sub = (await reg.pushManager.getSubscription()) || await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: Uint8Array.from(b, (c) => c.charCodeAt(0)) });
}
// Se llama en cada refresco: solo envía si algo cambió, y si falla vuelve a intentarlo en el siguiente
export async function syncPush(day, picks) {
  if (!sub || !day || !CFG.PUSH_URL) return;
  const list = picks.map(({ league, player_id, name, stat, line, p, start_time }) => ({ league, player_id, name, stat, line, p, start_time }));
  want = JSON.stringify([day, sub.endpoint, list]);
  if (busy || saved() === want || (!list.length && !saved()?.startsWith(`["${day}"`))) return;
  busy = true;
  const sent = want, k = sub.toJSON().keys;
  try {
    const r = await fetch(`${CFG.PUSH_URL}/rest/v1/rpc/stats_basket_save`, { method: "POST", headers: { apikey: CFG.PUSH_KEY, "Content-Type": "application/json" },
      body: JSON.stringify({ p_endpoint: sub.endpoint, p_p256dh: k.p256dh, p_auth: k.auth, p_day: day, p_picks: list }) });
    if (r.ok) localStorage.setItem(KEY, sent);
  } catch { /* sin conexión: se reintenta */ } finally { busy = false; }
}
