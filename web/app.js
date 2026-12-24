// Stats IA — PWA sin compilación. Solo lee los JSON que publica el ciclo automático; nunca inventa datos.
import { LOC, LANG, setLang, tr } from "./i18n.js";
import { work, ac, sonify, battle, sampler, platt, calAB, chime } from "./work.js";
import { holdToDrag, dragging } from "./basket.js";
import { enablePush, pushState, ready as pushReady, syncPush } from "./push.js";
import { lift, tab, swap, reveal, openPanel, closePanel, deck } from "./fx.js";
import { wave } from "./flag.js";
const APP = "v138"; // la misma que en sw.js (lo comprueba una prueba)
const CFG = window.STATSIA_CONFIG || {};
const DATA = CFG.DATA_BASE || (location.pathname.includes("/web/") ? "../data/out/" : "data/");
const LABEL = {
  pts: "Puntos", reb: "Rebotes", ast: "Asistencias", "3pm": "Triples", pra: "Pts+Reb+Ast",
  pass_yds: "Yardas de pase", pass_tds: "TD de pase", pass_att: "Intentos de pase", rush_yds: "Yardas por tierra",
  rush_att: "Acarreos", rec_yds: "Yardas por recepción", rec: "Recepciones", td: "Touchdown (anytime)",
};
const AVAIL = { available: ["Disponible", "good"], pending: ["Pendiente de confirmación", "warn"], out: ["Baja", "bad"] };
const state = { today: null, players: null, history: null, live: null, validation: null, filter: {} };
const $ = (s, el = document) => el.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const ico = (n) => `<svg class="ico" aria-hidden="true"><use href="#i-${n}"/></svg>`; // iconos de index.html
const dark = (url) => url?.replace(/(teamlogos\/\w+\/)500\//, "$1500-dark/"); // logo oficial de ESPN para fondo oscuro
const pct = (p) => (p == null ? "—" : `${Math.round(p * 100)}%`);
const num = (v, d = 1) => (v == null || Number.isNaN(v) ? "—" : Number(v).toFixed(d).replace(/\.0$/, ""));
// horas en formato AM/PM (no militar), en la hora del teléfono
const h12 = (d) => `${d.getHours() % 12 || 12}:${String(d.getMinutes()).padStart(2, "0")} ${d.getHours() < 12 ? "AM" : "PM"}`;
const time = (iso) => (iso ? h12(new Date(iso)) : "—");
const weekday = new Intl.DateTimeFormat(LOC, { weekday: "short" }); // uno solo: crear uno por fecha frenaba el Historial
const dayTime = (iso) => (iso ? `${weekday.format(new Date(iso))} ${h12(new Date(iso))}` : "—");
// cronómetro hasta el inicio del partido
function countdown(iso, st) {
  if (st === "post") return "Final";
  const ms = new Date(iso) - Date.now();
  if (!iso || Number.isNaN(ms)) return "—";
  if (ms <= 0 || st === "in") return "En juego";
  const s = Math.floor(ms / 1000), d = Math.floor(s / 86400), two = (n) => String(n).padStart(2, "0");
  return `Empieza en ${d ? `${d} d ` : ""}${two(Math.floor(s / 3600) % 24)}:${two(Math.floor(s / 60) % 60)}:${two(s % 60)}`;
}
// relojito con la hora real del teléfono: agujas de horas, minutos y segundos
function hands() {
  const d = new Date(), s = d.getSeconds(), m = d.getMinutes() + s / 60, h = (d.getHours() % 12) + m / 60;
  return { h: h * 30, m: m * 6, s: s * 6 };
}
function clock() {
  const a = hands();
  return `<svg class="clk" viewBox="-12 -12 24 24" aria-hidden="true"><circle r="10.5"/>${[0, 90, 180, 270].map((t) => `<line class="tick" y1="-10.5" y2="-8" transform="rotate(${t})"/>`).join("")}
    <line class="hh" y2="-5" transform="rotate(${a.h})"/><line class="mm" y2="-8" transform="rotate(${a.m})"/><line class="ss" y2="-9" transform="rotate(${a.s})"/><circle class="dot" r="1.3"/></svg>`;
}
setInterval(() => {
  const a = hands();
  document.querySelectorAll(".clk").forEach((c) => { for (const k of ["hh", "mm", "ss"]) c.querySelector(`.${k}`)?.setAttribute("transform", `rotate(${a[k[0]]})`); });
}, 1000);
setInterval(() => document.querySelectorAll(".kick[data-start]").forEach((el) => {
  const t = countdown(el.dataset.start, el.dataset.state), c = el.querySelector(".kick-c");
  if (c && c.textContent !== t) c.textContent = t;
}), 1000);
const ago = (iso) => {
  if (!iso) return "—";
  const m = Math.round((Date.now() - new Date(iso)) / 60000);
  return m < 1 ? "ahora" : m < 60 ? `hace ${m} min` : `hace ${Math.round(m / 60)} h`;
};
const img = (src, cls, alt = "") =>
  src ? `<img class="${cls}" src="${esc(src)}" alt="${esc(alt)}" loading="lazy">` : `<span class="${cls}"></span>`;

addEventListener("error", (e) => { if (e.target.tagName === "IMG") e.target.style.visibility = "hidden"; }, true); // foto o logo que no carga: se oculta
// los enlaces y logos llegan en los datos: solo se aceptan los de las webs esperadas
const kalshiUrl = (u) => (/^https:\/\/kalshi\.com\//.test(u || "") ? u : "https://kalshi.com/");
const logoOk = (c) => /^https:\/\/a\.espncdn\.com\/[\w./-]+$/.test(c.team.logo || "");

// dirección de la última versión publicada; sin ella (local o fallo) vale la de siempre. Ver tools/publish_data.sh
async function version() {
  if (!CFG.DATA_BASE) return DATA;
  try {
    const r = await fetch(`${DATA}v/${Math.floor(Date.now() / 15000) % 40}.txt`, { cache: "no-store", signal: AbortSignal.timeout(15000) }), id = (await r.text()).trim();
    return r.ok && /^[0-9a-f]{40}$/.test(id) ? DATA.replace(/data\/$/, `${id}/`) : DATA;
  } catch { return DATA; }
}

async function load(name, base = state.base || DATA) {
  try {
    const r = await fetch(`${base}${name}?t=${Date.now() / 10000 | 0}`, { cache: "no-store", signal: AbortSignal.timeout(30000) }); // sin respuesta no se queda esperando
    if (!r.ok) throw new Error(r.status);
    return await r.json();
  } catch (e) {
    return null; // la vista muestra "no disponible", nunca datos inventados
  }
}

// una sola lectura a la vez: así una respuesta lenta no puede llegar después de otra más nueva y pisarla
let running, again;
function refresh() {
  if (running) { again = true; return running; }
  return (running = (async () => { do { again = false; await update(); } while (again); })().finally(() => { running = null; }));
}

async function update() {
  const base = await version();
  const got = (base !== DATA && base === state.base) || (base === DATA && Date.now() < state.retry) ? state.today : await load("today.json", base);
  // GitHub reparte varias copias guardadas: una más vieja que la que ya hay en pantalla se descarta
  const today = newer(got, state.today) ? got : state.today, from = got && today === got ? base : state.base;
  const failedBefore = state.failed, staleBefore = state.stale;
  state.failed = !today;
  const first = today && !state.today;
  const changed = today && today.updated_at !== state.today?.updated_at;
  // players.json es casi todo el gasto de datos: solo se baja si la pantalla o la cesta lo usan
  const full = today && needPlayers() && (changed || state.playersAt !== today.updated_at);
  if (changed || full) {
    const files = [...(changed ? ["history", "live", "validation", "brain"] : []), ...(full ? ["players"] : [])];
    // cada pieza tiene que ser de este mismo análisis (el ciclo las escribe en segundos); con la versión exacta lo son siempre
    const same = (f, x) => { const d = x && f !== "validation" ? new Date(x.updated_at) - new Date(today.updated_at) : 0; return x && (from !== DATA || (d >= 0 && d < 50000)) ? x : null; };
    const set = await Promise.all(files.map(async (f) => same(f, await load(`${f}.json`, from))));
    // o entra el conjunto completo o se queda el anterior entero. Solo si ese ya está caducado (20 min) entra lo que haya, sin la pieza que falta
    if (state.today && !isStale(state.today.updated_at) && set.includes(null)) { state.retry = Date.now() + (from === DATA ? 60000 : 0); renderMeta(); return; }
    const { history, live, validation, brain, players } = Object.fromEntries(files.map((f, i) => [f, set[i]]));
    if (full && players) state.playersAt = today.updated_at;
    if (changed) Object.assign(state, { today, history, live, validation: validation ?? state.validation, form: null, brain, players: null });
    if (full) state.players = players;
    if (state.openPid && $("#sheet").classList.contains("open")) perf(state.openPid); // el detalle abierto se pone al día solo
    if (state.bsk) drawBasket(); else watchPicks();
  }
  state.base = from;
  sendPicks();
  state.stale = alerts(state.today); // cambia solo si aparece o se va un aviso: entonces se redibuja
  renderMeta();
  // la pestaña Trabajo no se redibuja: su figura toma los datos nuevos solo, en el siguiente jugador
  if ((changed || full || state.failed !== failedBefore || state.stale !== staleBefore) && !$("#sheet").classList.contains("open") && !dragging() && (viewKey() !== "work" || !$("#term"))) first ? swap($("#view"), route) : route(false); // la primera carga abre con la animación de entrada
}

const needPlayers = () => state.worth || state.ask || !!state.openPid || state.bsk || ["nba", "nfl", "live", "work"].includes(viewKey()) || picked().some((p) => age(p.start_time) < 0);
const newer = (a, b) => !!a && (!b || new Date(a.updated_at) >= new Date(b.updated_at));
// Cada fuente cambia a su ritmo, así que cada una tiene su límite (minutos). Las lesiones solo aprietan en la última hora.
// 5 min: en una hora medida la edad máxima en el teléfono fue de 3 min 45 s, así que no salta con el funcionamiento normal.
const LIMIT = { nba: 180, nfl: 24 * 60, injuries: 5, prices: 5 };
const age = (iso) => (iso ? (Date.now() - new Date(iso)) / 60000 : Infinity);
// jugada pendiente de verificar: la probabilidad no se toca (es el cálculo), se retira la confianza. Solo un análisis nuevo la devuelve.
const oldInjuries = (c) => { const f = state.today?.freshness, left = -age(c.start_time); return left > 0 && (isStale(state.today?.updated_at) || (!!f && left <= 60 && age(f.injuries) > LIMIT.injuries)); };
// un compañero dado por baja sin confirmar infla la jugada: se avisa y el aviso se va con el análisis que ya lo tenga confirmado
const waiting = (c) => (age(c.start_time) < 0 && c.waiting?.length ? c.waiting : null);
const oldPrices = () => !!state.today?.freshness && age(state.today.freshness.prices) > LIMIT.prices;
const oldStats = (t) => ["nba", "nfl"].filter((lg) => t?.freshness?.stats && t.coverage?.[lg]?.games && age(t.freshness.stats[lg]?.at) > LIMIT[lg]);
const alerts = (t) => (t ? [isStale(t.updated_at), age(t.updated_at) > 60, oldPrices(), oldStats(t), (t.top || []).map(oldInjuries)].join() : "");

// análisis parado: más de 20 min sin publicar (lo normal son 1-6). Se avisa para no fiarse de datos viejos.
const isStale = (iso) => !!iso && Date.now() - new Date(iso) > 20 * 60000;
const staleNotice = () => (isStale(state.today?.updated_at) ? `<div class="notice">${ico("triangle-alert")} <span>El análisis lleva demasiado tiempo sin actualizarse. Las lesiones y probabilidades pueden haber cambiado: espera al próximo análisis.</span> <span>Actualizado ${ago(state.today.updated_at)}</span></div>` : "");

function renderMeta() {
  const t = state.today;
  const bad = (t?.sources || []).filter((s) => !s.ok);
  $("#meta").innerHTML = t ? `Actualizado ${ago(t.updated_at)}${bad.length ? ` · <span style="color:var(--warn)">${bad.length} fuente(s) con fallo</span>` : ""}` : "Sin datos";
  $("#day").textContent = t ? new Date(`${t.day}T12:00:00`).toLocaleDateString(LOC, { weekday: "long", day: "numeric" }) : "";
  $(".brand .dot").classList.toggle("bad", !t || bad.length > 0 || isStale(t.updated_at));
}

// ---------------------------------------------------------------- vistas
const views = { "": home, nba: () => league("nba"), nfl: () => league("nfl"), live, history, settings, brain,
  work: () => work(state, { esc, num, ago, LABEL, DATA }) };

function route(animate = true) {
  const key = location.hash.replace(/^#\/?/, "").replace("?d", "").split("/")[0];
  const fn = views[key] || home;
  battle(!views[key] || key === ""); // música de combate solo en el Top 5 (Inicio)
  document.querySelectorAll(".tabs a").forEach((a) => a.classList.toggle("on", (a.dataset.tab === (key || "home"))));
  document.body.dataset.tab = views[key] ? key || "home" : "home"; // el diseño por pantalla (app.css) cambia según la sección
  document.body.classList.toggle("dark", key === "work"); // Trabajo va en negro, como el vídeo
  tab(animate);
  const v = $("#view"), typing = document.activeElement?.dataset?.search, at = typing && document.activeElement.selectionStart; // si se está escribiendo en la lupa, el teclado sigue abierto
  v.innerHTML = (["history", "settings", "work", "brain"].includes(key) ? "" : staleNotice()) + fn(animate);
  v.classList.toggle("still", !animate); // al refrescar datos no se repiten las animaciones de entrada
  bind(v); if (key === "history") more(v);
  const box = typing && $(`[data-search="${typing}"]`); if (box) { box.focus(); box.setSelectionRange(at, at); }
}


// bocina pequeña junto al título del Top 5: pone o quita la música de combate
// vista "Con valor": solo con precio vigente y ventaja después de la comisión. Si no hay, se dice; nunca se rellena
const worth = (t) => (age(t.freshness?.prices) > LIMIT.prices || isStale(t.updated_at) ? [] : (t.value || []).filter((c) => age(c.start_time) < 0 && !oldInjuries(c)));
function worthView(t) {
  const list = worth(t), L = t.value_log, old = age(t.freshness?.prices) > LIMIT.prices || isStale(t.updated_at);
  return (old ? `<div class="empty">Precios de Kalshi sin actualizar: esta vista se oculta hasta tener un precio vigente.</div>`
    : list.length ? `<p class="muted small">Busca en todos los jugadores analizados. Precio de Kalshi leído ${ago(t.freshness.prices)}; puede cambiar antes de comprar.</p><div class="cards deck">${list.map((c, i) => card(c, i + 1)).join("")}</div>`
    : `<div class="empty">Ahora mismo ninguna jugada compensa su precio. La app vuelve a buscar en cada análisis.</div>`)
    + `<p class="muted small">${L?.n ? `Comprobadas: ${L.won} de ${L.n} · resultado a ese precio ${L.return >= 0 ? "+" : ""}${pct(L.return)}.` : "En prueba: todavía no hay resultados que demuestren que esta vista gana."} Una ventaja calculada no garantiza el acierto.</p>`;
}
// mientras falte algún quinteto de la NBA, la selección puede cambiar
const provisional = (list) => { const n = list.filter((c) => c.league === "nba" && (c.pregame?.lineup?.status || "unknown") === "unknown").length;
  return n ? `<p class="muted small">Provisional: quinteto sin confirmar en ${n} de ${list.length}.</p>` : ""; };
// Un parlay se cierra antes de su primer partido, así que se decide por turnos: jugadas cuyos partidos empiezan con una hora o menos de
// diferencia. Media hora antes del primero se dice cuáles siguen en pie. La revisión en sí la hace cada análisis hasta el inicio.
function turns(list) {
  const out = [];
  for (const c of list.filter((c) => age(c.start_time) < 0).sort((a, b) => new Date(a.start_time) - new Date(b.start_time))) {
    const g = out.at(-1);
    if (g && new Date(c.start_time) - new Date(g[0].start_time) <= 3600000) g.push(c); else out.push([c]);
  }
  return out;
}
function finalList(list) {
  const all = turns(list);
  if (!all.length || isStale(state.today.updated_at)) return "";
  const last = (c) => c.name.split(" ").slice(1).join(" ") || c.name; // apellido, o el nombre entero si dos lo comparten
  const names = (l) => l.map((c) => esc(list.filter((x) => last(x) === last(c)).length > 1 ? c.name : last(c))).join(", "), final = (g) => time(new Date(new Date(g[0].start_time) - 30 * 60000));
  // el más fuerte de los turnos siguientes, si supera a alguno de los tres mejores del primero
  const third = all[0].map((c) => c.pick.p).sort((a, b) => b - a).slice(0, 3).at(-1), b = all.slice(1).flat().filter((c) => c.availability === "available" && c.pick.p > third).sort((x, y) => y.pick.p - x.pick.p)[0];
  const better = b ? `<br>Hay uno mejor a las ${time(b.start_time)}: ${esc(b.name)}, ${pct(b.pick.p)}` : "";
  return `<div class="notice"><b>Turnos para tu parlay</b>${all.map((g, i) => {
    const at = g[0].start_time, ok = g.filter((c) => c.availability === "available" && !oldInjuries(c) && !waiting(c)), rest = g.filter((c) => !ok.includes(c));
    return `<br><b>${time(at)}</b> · ${age(at) < -30 ? `${names(g)} · lista final ${final(g)}`
      : `<b>Lista final</b>${ok.length ? ` · ${names(ok)}` : ""}${rest.length ? `<br>Sin confirmar: ${names(rest)}` : ""}`}${i ? "" : better}`; }).join("")}</div>`;
}
// Las cinco de más probabilidad de todo el día: las que ya empezaron conservan su sitio con la probabilidad que tenían, ganen o pierdan,
// y solo las quita otra más alta. Las que quedan fuera siguen en el historial y, si no han empezado, se pueden elegir abajo.
function strongest(t) {
  const begun = (state.history?.items || []).filter((i) => i.day === t.day && ["pending", "won", "lost"].includes(i.status) && age(i.start_time) >= 0).map((i) => {
    const id = i.key.split("|")[1], b = liveBox(i.day)?.[id];
    return { player_id: id, name: i.player, stat: i.stat, line: i.line, proj: i.proj, p: i.p, value: i.actual ?? b?.v?.[i.stat], minutes: b?.min, detail: { won: "Cumplida", lost: "Fallada" }[i.status] || b?.detail || "", top: true, begun: true }; });
  const next = (t.top || []).filter((c) => !begun.some((r) => r.player_id === c.player_id));
  const keep = [...begun, ...next].sort((a, b) => (b.p ?? b.pick.p) - (a.p ?? a.pick.p)).slice(0, 5);
  return { cards: keep.filter((c) => !c.begun), begun: keep.filter((c) => c.begun), rest: next.filter((c) => !keep.includes(c)) };
}
// días con pocas jugadas: lo que hay, con su línea fácil a la vista. No es Top 5 ni cuenta en el historial
function moreOptions(t) {
  const list = age(t.freshness?.prices) > LIMIT.prices || isStale(t.updated_at) ? [] : (t.more || []).filter((r) => age(r.start_time) < 0);
  return list.length ? `<h2>Más opciones de hoy · línea fácil</h2>
    <div class="list">${list.map((r) => `<button class="row-item" data-open="${esc(r.player_id)}" data-stat="${esc(r.stat)}" data-line="${esc(r.line)}"><div class="grow"><b>${esc(r.name)}</b><div class="muted small">${esc(LABEL[r.stat])} ${num(r.line, 0)}+ · ${esc(r.team)} vs ${esc(r.opp)}${r.ask == null ? "" : ` · cuesta ${pct(r.ask)} en Kalshi${r.ask > r.p ? ": caro" : ""}`}${r.new_qb ? `<br>Ojo: su mariscal, ${esc(r.new_qb)}, tiene pocos partidos` : ""}</div></div><div class="p">${pct(r.p)}</div></button>`).join("")}</div>` : "";
}
const speaker = (on) => `<button class="spk" type="button" data-spk aria-pressed="${on}" aria-label="${on ? "Quitar la música" : "Poner la música"}">
  ${ico(on ? "volume-2" : "volume-x")}</button>`;
function home() {
  const t = state.today;
  if (!t) return `<h1>Hoy</h1>${state.failed
    ? `<div class="empty">No se pudo cargar el análisis. Comprueba tu conexión; se reintenta sola cada 10 segundos.</div>`
    : `<div class="skeleton one"></div><p class="sub">Cargando el análisis…</p>`}`;
  const top = t.top || [];
  const on = localStorage.getItem("battle-music") !== "0";
  const s = strongest(t);
  let html = `<h1 class="h-spk">${state.worth ? "Con valor hoy" : `Top ${s.cards.length + s.begun.length || ""} del día`}${speaker(on)}${basketBtn()}</h1>${CAP}${state.news?.length ? `<button class="notice bsk-news" type="button" data-basket><b>Novedad en tu parlay</b><br>${state.news.map(esc).join("<br>")}</button>` : ""}${install()}`;
  if (t.games?.length) html += `<div class="perf-tabs">${[["", "Más probables"], ["1", "Con valor"]].map(([v, n]) => `<button type="button" class="chip${!!v === !!state.worth ? " on" : ""}" aria-pressed="${!!v === !!state.worth}" data-worth-view="${v}">${n}</button>`).join("")}</div>${finalList(state.worth ? worth(t) : top)}${provisional(state.worth ? worth(t) : top)}`;
  if (!t.games?.length) html += `<h2>Hoy</h2><div class="empty">No hay partidos de NBA ni NFL hoy.</div>`;
  else if (age(t.updated_at) > 60) html += `<div class="empty">Jugadas en pausa: los datos son de hace más de una hora y pueden estar vencidos. Volverán solas con el próximo análisis.</div>`;
  else if (!top.length && !s.begun.length && !state.worth) html += `<h2>Selección</h2><div class="empty">Ningún jugador cumple hoy los requisitos de fiabilidad. No se inventan selecciones para llenar la pantalla.</div>`;
  else if (state.worth) html += worthView(t);
  else {
    const old = oldStats(t);
    if (old.length) html += `<div class="notice">Estadísticas ${old.map((l) => l.toUpperCase()).join(" · ")} sin actualizar: puede faltar algún partido reciente en los cálculos.</div>`;
    if (s.cards.length) html += `<div class="cards deck">${s.cards.map((c, i) => card(c, i + 1)).join("")}</div>`;
    if (s.begun.length) html += `<h2>Entre las 5 más fuertes del día · ya empezaron</h2><div class="list">${s.begun.map(liveRow).join("")}</div>`;
    if (s.rest.length) html += `<h2>Con menos probabilidad · aún puedes elegirlas</h2><div class="list">${s.rest.map(rowItem).join("")}</div>`;
  }
  if (!state.worth) html += moreOptions(t);
  if (t.others?.length) html += `<h2>Menor confianza o pendientes</h2><div class="list">${t.others.map(rowItem).join("")}</div>`;
  const ev = (t.events || []).filter((e) => e.type === "replaced");
  if (ev.length) html += `<h2>Cambios</h2><div class="factors">${ev.map((e) => `<div class="factor neg"><b>${esc(e.player)}</b> sustituido: ${esc(e.reason)} <span class="muted small">· ${time(e.at)}</span></div>`).join("")}</div>`;
  return html;
}

// Cesta del parlay: las jugadas elegidas se guardan en este teléfono tal como estaban al elegirlas, por día, y se vigilan en cada análisis
const baskets = () => { try { return JSON.parse(localStorage.getItem("parlay")) || []; } catch { return []; } };
const picked = () => baskets().find((b) => b.day === state.today?.day)?.picks || [];
// la cesta que se ve: la de hoy o, si aún está vacía, la de ayer hasta el mediodía (para ver cómo quedó)
const current = () => { const d = state.today?.day, y = d && new Date(Date.parse(d) - 864e5).toISOString().slice(0, 10), all = baskets();
  return all.find((b) => b.day === d) || (new Date().getHours() < 12 && all.find((b) => b.day === y)) || { day: d, picks: [] }; };
const savePicks = (picks, day = state.today.day) => localStorage.setItem("parlay", JSON.stringify([{ day, picks }, ...baskets().filter((b) => b.day !== day)].sort((a, b) => b.day.localeCompare(a.day)).filter((b) => b.picks.length).slice(0, 60)));
const samePick = (c, stat, line) => (p) => p.player_id === c.player_id && p.stat === stat && p.line === line;
// terminado el parlay: "3/3" todo en verde, o "2/3" con las acertadas en verde y el total en rojo (las anuladas no cuentan)
const ended = (ps, d) => { const e = ps.map((p) => pickState(p, d).end).filter((x) => x !== "void"), won = e.filter((x) => x === "won").length;
  return e.length && e.every(Boolean) ? { cls: won === e.length ? "good" : "bad", txt: `<i class="${won ? "ok" : ""}">${won}</i><i>/</i><i>${e.length}</i>` } : null; };
// la cesta con el resultado dentro: atrás la cesta entera, en medio los números y delante solo su pared frontal
const basketPic = (r) => `<span class="bsk-pic"><img src="img/cesta.webp" alt="">${r ? `<b class="bsk-res ${r.cls}">${r.txt}</b><img class="bsk-front" src="img/cesta.webp" alt="">` : ""}</span>`;
const basketBtn = () => { const { day, picks } = current(), n = picks.length, r = ended(picks, day);
  return `<button class="spk bsk" type="button" data-basket aria-label="Tu parlay">${basketPic(r)}${!r && n ? `<b class="${state.news?.length ? "bad" : ""}">${state.news?.length ? "!" : n}</b>` : ""}</button>`; };
const CAP = `<button class="bsk-cap" type="button" data-basket><span>Recolecta aquí las que decidas para tu parlay<small>Mantén presionado el jugador y arrastra hacia la cesta</small></span><svg viewBox="0 0 28 30" aria-hidden="true"><path d="M2 25C13 28 20 20 19 6M12.5 11.5 19 4.5l6 7.5"/></svg></button>`;
// se puede arrastrar a la cesta: tiene porcentaje y su partido no ha empezado
const hold = (c, pk) => (pk?.p != null && age(c.start_time) < 0 ? "data-hold" : "");
const inBasket = (c) => (picked().some((p) => p.player_id === c.player_id) ? ` · <span style="color:var(--win)">en tu cesta</span>` : "");
function addPick(c, stat, pk) {
  const { league, player_id, name, headshot, team, opp, is_home, start_time, game_id, participation, quality, availability } = c;
  const p = { league, player_id, name, headshot, team, opp, is_home, start_time, game_id, participation, quality, availability, stat, line: pk.line, p: pk.p, proj: pk.proj, kalshi: pk.kalshi, at: new Date().toISOString() };
  p.seen = pickState(p, state.today.day).key;
  if (!picked().length) state.news = []; // empieza la cesta de hoy: los avisos de la de ayer ya no cuentan
  savePicks([...picked().filter((x) => x.player_id !== player_id), p]); // el mismo jugador con otra línea se cambia, no se repite
  sendPicks(); // ya, por si se cierra la app justo después
}
const dropPick = (pid) => { savePicks(picked().filter((p) => p.player_id !== pid)); sendPicks(); };
// cómo va una jugada guardada: resultado oficial, en vivo o avisos antes del partido. Siempre contra la línea que se eligió
function pickState(p, day) {
  const h = state.history?.items?.find((i) => i.key === `${day}|${p.player_id}|${p.stat}`);
  const real = !h ? undefined : ["won", "lost"].includes(h.status) ? h.actual : h.status === "void" ? null : h.real;
  if (real === null) return { end: "void", key: "void", cls: "warn", notes: ["Anulada: no jugó"] };
  const score = (v, over) => { const won = v >= p.line, end = won ? "won" : over ? "lost" : null;
    return { end, key: end || "live", cls: won ? "good" : over ? "bad" : "", notes: [`${won ? "Cumplida" : over ? "Fallada" : "En juego"}: ${num(v, 0)} de ${p.line}`] }; };
  if (real !== undefined) return score(real, true);
  const mins = age(p.start_time);
  if (mins >= 0) {
    const b = mins < 300 ? liveBox(day)?.[p.player_id] : null, v = b?.v?.[p.stat];
    return v == null ? { key: "live", cls: "", notes: [mins < 300 ? "Empezando: aún sin datos" : "Esperando el resultado oficial"] } : score(v, b.state === "post");
  }
  if (day !== state.today?.day || !state.players) return { key: p.seen, cls: "", notes: [] };
  const c = [...(state.today.top || []), ...(state.today.others || []), ...(state.players.players || [])].find((x) => x.player_id === p.player_id);
  if (!c || c.availability === "out") return { key: "out", cls: "bad", notes: ["Ya no aparece en el análisis: puede ser baja"] };
  const s = c.stats?.[p.stat], now = s?.line === p.line ? s.p : s?.lines?.[p.line], notes = [];
  if (oldInjuries(c)) notes.push("Pendiente de verificación");
  if (c.availability !== "available") notes.push(AVAIL[c.availability]?.[0] || "Pendiente");
  if (waiting(c)) notes.push("Pendiente por lesión", `Falta confirmar: ${waiting(c).join(", ")}`);
  if (now != null && now <= p.p - 0.03) notes.push("Ha bajado desde que la elegiste");
  return { c, s, now, key: notes.join("|"), cls: notes.length ? "warn" : "good", notes: notes.length ? notes : ["Todo bien: sin cambios importantes"] };
}
// el servidor vigila las mismas jugadas con la app cerrada (push.js)
const sendPicks = async () => { await pushReady; if (!state.today) return; const b = pushState(); await syncPush(state.today.day, picked()); if (state.bsk && b !== pushState()) drawBasket(); };
const PUSH_ON = !!CFG.PUSH_URL;
const PUSH = { on: `<div class="factor pos">Vigiladas también con la app cerrada: te avisamos al teléfono.</div>`, sending: `<div class="factor">Enviando tus jugadas al servidor…</div>`,
  off: `<button class="btn primary" type="button" data-push style="width:100%">Avisarme con la app cerrada</button>`,
  denied: `<div class="notice">Los avisos están bloqueados. Actívalos en Ajustes del teléfono → Notificaciones → Stats IA.</div>`,
  none: `<div class="notice">Para recibir avisos con la app cerrada, añade Stats IA a la pantalla de inicio y ábrela desde su icono.</div>` };
// vigilancia: en cada análisis nuevo se comparan las elegidas con lo último que viste en la cesta
function watchPicks() {
  const { day, picks } = current();
  state.news = picks.map((p) => ({ p, s: pickState(p, day) })).filter(({ p, s }) => s.key !== "live" && s.key !== p.seen).map(({ p, s }) => `${p.name}: ${s.notes.join(" · ")}`);
  const say = state.news.join(" — ");
  if (say && say !== state.said) {
    document.querySelector(".toast")?.remove();
    const t = document.createElement("button"); t.className = "toast"; t.type = "button"; t.innerHTML = `<img src="img/cesta.webp" alt=""><span><b>Novedad en tu parlay</b><br>${state.news.map(esc).join("<br>")}</span>`;
    t.onclick = () => { t.remove(); openBasket(); }; document.body.append(t); setTimeout(() => t.remove(), 9000); chime();
  }
  state.said = say;
}
const hits = (ps, d) => { const e = ps.map((p) => pickState(p, d).end), n = e.filter((x) => x === "won" || x === "lost").length; return n ? `${e.filter((x) => x === "won").length} de ${n} acertadas` : "Sin resultados todavía"; };
// la misma tarjeta del Top 5, con los datos de ahora y la línea que se eligió
function pickCard(p, day, i) {
  const s = pickState(p, day), same = s.s?.line === p.line;
  const c = { ...p, ...(s.c ? { participation: s.c.participation, availability: s.c.availability, quality: s.c.quality, game_state: s.c.game_state, start_time: s.c.start_time } : {}), pick: { line: p.line, p: s.now ?? p.p, proj: s.s?.proj ?? p.proj, kalshi: (same ? s.s.kalshi : p.kalshi) || {} } };
  return `<div class="cards">${card(c, i + 1, s)}</div><div class="bsk-foot"><span class="muted small">Elegida a las ${time(p.at)} · ${pct(p.p)}${s.now == null ? "" : ` · ahora ${pct(s.now)}`}</span>
    ${age(p.start_time) < 0 ? `<button class="btn" type="button" data-drop="${esc(p.player_id)}">Quitar</button>` : ""}</div>`;
}
function drawBasket() {
  const { day, picks } = current(), today = day === state.today.day, st = picks.map((p) => pickState(p, day)), first = picks.map((p) => p.start_time).sort()[0], open = first && age(first) < 0;
  if (picks.length) savePicks(picks.map((p, i) => ({ ...p, seen: st[i].key })), day); state.news = []; state.said = ""; // visto
  const old = baskets().filter((b) => b.day !== day);
  let html = `<div class="bsk-head ${st.some((s) => s.end === "lost") ? "bad" : ended(picks, day)?.cls || ""}">${basketPic(ended(picks, day))}<div><div id="sheet-title" style="font-size:21px;font-weight:800">${today ? "Tu parlay de hoy" : "Tu parlay de ayer"}</div><div class="muted small">${picks.length ? `Vigilando ${picks.length} · última revisión ${ago(state.today.updated_at)}` : "Cesta vacía"}</div></div></div>`;
  if (!picks.length) html += `<div class="empty">Mantén presionado un momento cualquier jugador con porcentaje y arrástralo hasta la cesta. Se queda guardado y vigilado aunque el Top 5 cambie.</div>`;
  if (!today) html += `<p class="muted small">Se quita solo al mediodía o cuando eches la primera jugada de hoy.</p>`;
  if (picks.length && today && PUSH_ON) html += `<div class="bsk-push">${PUSH[pushState()]}</div>`;
  if (picks.length > 1) html += `<div class="levels"><div class="kpi"><div class="k">${open ? "Probabilidad de que salgan todas" : "Probabilidad al elegirlas"}</div><div class="v">${pct(picks.reduce((a, p, i) => a * (open ? st[i].now ?? p.p : p.p), 1))}</div></div>
    <div class="kpi"><div class="k">${open ? "Ciérralo antes de las" : "Resultado"}</div><div class="v ${open || !ended(picks, day) ? "" : `${ended(picks, day).cls}-t`}">${open ? time(first) : hits(picks, day)}</div></div></div>`;
  if (new Set(picks.map((p) => p.game_id)).size < picks.length) html += `<p class="muted small">Tienes jugadas del mismo partido: una influye en la otra y ese cálculo es solo aproximado.</p>`;
  html += picks.map((p, i) => pickCard(p, day, i)).join("");
  if (old.length) html += `<h2>Parlays anteriores</h2>${old.map((b) => `<details class="coverage"><summary><b>${esc(new Date(`${b.day}T12:00:00`).toLocaleDateString(LOC, { weekday: "long", day: "numeric", month: "long" }))}</b> <span class="small ${ended(b.picks, b.day) ? `${ended(b.picks, b.day).cls}-t` : "muted"}">· ${hits(b.picks, b.day)}</span></summary>
    ${b.picks.map((p) => { const s = pickState(p, b.day); return `<div class="factor ${s.end === "won" ? "pos" : s.end === "lost" ? "neg" : ""}"><b>${esc(p.name)}</b> ${esc(LABEL[p.stat])} ${p.line}+ · ${pct(p.p)}<br><span class="muted small">${esc(s.notes.join(" · "))}</span></div>`; }).join("")}</details>`).join("")}`;
  html += `<p class="muted small" style="margin-top:14px">${PUSH_ON ? "Si activas los avisos, tus jugadas elegidas se envían al servidor solo para vigilarlas y se borran a los pocos días. La app no apuesta por ti." : "Se guarda solo en este teléfono y te avisa mientras la app está abierta. La app no apuesta por ti."}</p>`;
  const el = $("#sheet-body"); el.innerHTML = html; bind(el);
  el.querySelectorAll("[data-drop]").forEach((b) => { b.onclick = () => { dropPick(b.dataset.drop); drawBasket(); }; });
  const pb = el.querySelector("[data-push]"); if (pb) pb.onclick = () => enablePush().catch(() => {}).then(() => { drawBasket(); sendPicks(); });
}
function openBasket() { if (!state.today) return; state.openPid = null; state.bsk = state.redraw = true; $("#sheet").style.setProperty("--tint", ""); drawBasket(); openSheet(); }

function pregamePanel(t) {
  const pre = t?.pregame;
  if (!pre) return "";
  const rows = pre.strict || [];
  return `<h2>Regularidad NBA · 9 de 10</h2>
    <p class="muted small">${pre.mode === "enforce" ? "Filtro activo en el Top 5 NBA." : "En evaluación paralela: no cambia el Top 5 original."} Datos previos al partido, sin usar el precio de Kalshi. No garantiza resultados.</p>
    ${isStale(t.updated_at) || Date.now()-new Date(t.updated_at)>10*60000 ? '<div class="notice">Revisión previa desactualizada. Espera la siguiente revisión.</div>' :
      rows.length ? `<div class="list">${rows.map(r=>`<button class="row-item" data-open="${esc(r.player_id)}" data-stat="${esc(r.stat)}" data-line="${esc(r.line)}">
      <div class="grow"><b>${esc(r.name)}</b><div class="muted small">${esc(LABEL[r.stat])} ${num(r.line,0)}+ · ${r.hits}/10 · fallo máximo ${num(r.worst_miss)} · ${esc(r.team)} vs ${esc(r.opp)}</div></div><div class="p">${pct(r.p)}</div></button>`).join("")}</div>` :
      '<div class="empty">Todavía no hay jugadores con datos suficientes que pasen todos los filtros previos al partido.</div>'}
    <p class="muted small">Evaluaciones en sombra: ${num(pre.shadow?.evaluated?.n,0)} · con filtro: ${num(pre.shadow?.strict?.n,0)}. Sin promoción automática hasta validar.</p>`;
}

function pregameDetail(c, stat, pk) {
  const p = c.pregame;
  if (!p) return "";
  const r = p.restriction || {};
  const labels = {unknown:"Sin confirmación", confirmed_cap:"Límite confirmado", reported_cap:"Límite reportado", reported_unclear:"Posible restricción",
    confirmed_unrestricted:"Sin límite confirmado", reported_unrestricted:"Sin límite reportado (no confirmado)", conflict:"Informes contradictorios"};
  const l = p.lineup || {};
  const q = p.scenarios?.[stat]?.[String(pk?.line)];
  const safe = (u) => { try { const x = new URL(u); return x.protocol === "https:" ? x.href : null; } catch { return null; } };
  function source(u, caption) { const x=safe(u); return x ? `<a class="small" href="${esc(x)}" target="_blank" rel="noopener noreferrer">${esc(caption)}</a>` : ""; }
  return `<h2>Información previa al partido</h2>${Date.now()-new Date(p.checked_at)>10*60000 ? '<div class="notice">Información previa de hace más de 10 minutos; puede haber cambiado.</div>' : ""}<div class="factors">
    <div class="factor ${p.report_status === "not_listed" ? "pos" : "neg"}">Parte de lesiones (ESPN): ${esc(p.report_status === "not_listed" ? "no figura" : p.report_status)} · ${esc(dayTime(p.checked_at))}</div>
    <div class="factor">Minutos: ${esc(labels[r.status] || r.status || "Sin confirmación")}${r.cap == null ? "" : " · máximo "+num(r.cap)+" min"} · ${esc(dayTime(r.at))} ${source(r.url,"Ver fuente")}</div>
    ${r.evidence ? `<div class="muted small">${esc(r.evidence)}</div>` : ""}
    <div class="factor">Quinteto: ${esc({confirmed_lineup:"Titular confirmado",confirmed_bench:"Suplente confirmado",reported_lineup:"Titular reportado",unknown:"Sin confirmar"}[l.status] || "Sin confirmar")} ${source(l.url,"Ver fuente")}</div>
    <div class="factor">Noticias: ${p.news_ok ? "Consultadas" : "Sin verificar / fuera de ventana"} · ${esc(dayTime(p.news_checked_at))}</div>
    ${q ? `<div class="factor ${q.blockers?.length ? "neg" : "pos"}">Regularidad: ${q.hits ?? "—"}/10 · peor fallo ${num(q.worst_miss)} · ${esc(q.blockers?.length ? q.blockers.join(" · ") : "Pasa los filtros de regularidad")}</div>` : ""}
    ${q?.cap_p == null ? "" : `<div class="notice">Escenario con límite: ${pct(q.base_p)} → ${pct(q.cap_p)}. Estimación condicionada, no recalibrada; no sustituye la probabilidad principal.</div>`}
    <p class="muted small">No figurar en el parte no demuestra que no haya restricciones.</p>
  </div>`;
}

function coverage(cov) {
  if (!cov) return "";
  const tot = (k) => (cov.nba?.[k] || 0) + (cov.nfl?.[k] || 0);
  const ident = tot("identified"), ok = tot("analyzed");
  const p = ident ? (100 * ok) / ident : 0;
  const lg = (name, c) => c && c.games ? `<div style="grid-column:1/-1;margin-top:6px"><b>${name}</b></div>
    <div>Partidos <b>${c.games}</b></div><div>Equipos <b>${c.teams}</b></div>
    <div>Jugadores identificados <b>${c.identified}</b></div><div>Analizados <b>${c.analyzed}</b></div>
    <div>Descartados por lesión <b>${c.out}</b></div><div>Pendientes <b>${c.pending}</b></div>
    <div>Sin datos suficientes <b>${c.insufficient}</b></div><div>Cobertura <b>${c.coverage_pct ?? "—"}%</b></div>` : "";
  return `<details class="coverage"><summary><div class="row"><div><b>Cobertura del análisis ${p.toFixed(1)}%</b>
    <div class="muted small">${ok} de ${ident} jugadores · ${tot("games")} partidos · toca para ver el detalle</div></div></div>
    <div class="bar"><i style="width:${p}%"></i></div></summary>
    <div class="cov-grid">${lg("NBA", cov.nba)}${lg("NFL", cov.nfl)}</div>
    <p class="muted small" style="margin:10px 0 0">"Sin datos suficientes": menos partidos de los que exige el modelo o sin un rol relevante (en la NFL, QB suplente o menos de 3 oportunidades por partido). "Pendientes": duda en el parte médico; se analizan, pero no entran en el Top 5.</p></details>`;
}

// Botón pequeño de Kalshi: enlace verificado al mercado exacto (o el motivo si no existe).
function books(c, k) {
  return `<div class="books">${k.found ? `<a class="book kal" href="${esc(kalshiUrl(k.url))}" target="_blank" rel="noopener" data-stop>Ver en Kalshi ${ico("arrow-up-right")}</a>`
    : `<span class="book off" title="${esc(k.reason || "sin mercado")}">Kalshi: sin mercado</span>`}${c.net != null ? `<span class="mkt">Valor neto <b>+${num(c.net * 100)}</b> · compra ${num(c.ask * 100, 0)} ¢ + comisión ${num((c.pick.p - c.net - c.ask) * 100)} ¢</span>` : k.market_p == null ? "" : `<span class="mkt">Kalshi ${pct(k.market_p)} · motor ${pct(k.market_p + k.edge)}${k.edge < 0 ? " · precio caro" : ""}${oldPrices() ? " · precio sin actualizar" : ""}</span>`}</div>`;
}

// color de la tarjeta: el oficial del equipo. Los dos que son demasiado claros para letras blancas usan su otro color oficial
const teamColor = (c) => soften(({ "nba GS": "#1d428a", "nfl NO": "#101820" })[`${c.league} ${c.team.abbr}`] || (HEX.test(c.team.color || "") ? c.team.color : "#3a3a3e"));
// el mismo color, más claro y apagado: se mezcla con gris perla todo lo que permita seguir leyendo las letras blancas (contraste 4)
function soften(hex) {
  const rgb = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16)), mix = (to, k) => rgb.map((v, i) => Math.round(v + (to[i] - v) * k));
  const contrast = (c) => { const [r, g, b] = c.map((v) => ((v /= 255) <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4)); return 1.05 / (0.2126 * r + 0.7152 * g + 0.0722 * b + 0.05); };
  let k = 0.42; while (k > 0 && contrast(mix([196, 200, 210], k)) < 4) k -= 0.02;
  let out = mix([196, 200, 210], Math.max(k, 0)); for (let d = 0; contrast(out) < 4; d += 0.02) out = mix([40, 42, 48], d); // los muy claros se bajan un poco
  return `rgb(${out})`;
}
// color y logo del equipo como bandera de fondo: tarjetas del Top 5 y filas de jugadores
const teamStyle = (c) => `style="--team:${teamColor(c)}${logoOk(c) ? `;--logo:url('${esc(dark(c.team.logo))}')` : ""}"`;
const flag = (c, i) => (logoOk(c) ? `<span class="flag" aria-hidden="true" data-logo="${esc(dark(c.team.logo))}" data-i="${i}" style="animation-delay:${-i * 0.7}s"></span>` : "");
// Historial solo guarda las siglas del equipo: aquí va su color oficial (ESPN); el logo sale de las mismas siglas
const COLORS = {
  nba: "ATL:c8102e BOS:008348 BKN:000000 CHA:008ca8 CHI:ce1141 CLE:860038 DAL:0064b1 DEN:0e2240 DET:1d428a GS:fdb927 HOU:ce0e2d IND:0c2340 LAC:12173f LAL:552583 MEM:5d76a9 MIA:98002e MIL:00471b MIN:266092 NO:0a2240 NY:1d428a OKC:007ac1 ORL:0150b5 PHI:1d428a PHX:29127a POR:e03a3e SAC:5a2d81 SA:000000 TOR:d91244 UTAH:4e008e WSH:e31837",
  nfl: "ARI:a40227 ATL:a71930 BAL:29126f BUF:00338d CAR:0085ca CHI:0b1c3a CIN:fb4f14 CLE:472a08 DAL:002a5c DEN:0a2343 DET:0076b6 GB:204e32 HOU:021018 IND:003b75 JAX:007487 KC:e31837 LV:000000 LAC:0080c6 LAR:003594 MIA:008e97 MIN:4f2683 NE:002a5c NO:d3bc8d NYG:003c7f NYJ:115740 PHI:06424d PIT:000000 SF:aa0000 SEA:002a5c TB:bd1c36 TEN:4495d2 WSH:5a1414",
};
const teamOf = (league, abbr) => {
  const hex = ` ${COLORS[league]} `.match(new RegExp(` ${abbr}:(\\w{6}) `))?.[1];
  return { league, team: { abbr, color: hex && `#${hex}`, logo: hex && `https://a.espncdn.com/i/teamlogos/${league}/500/scoreboard/${abbr.toLowerCase()}.png` } };
};
function card(c, rank, mine) {
  const pk = c.pick, k = pk.kalshi || {};
  const [av, avc] = AVAIL[c.availability] || ["—", ""];
  const part = c.participation || {};
  const partTxt = c.league === "nba" ? `${num(part.value)} min proyectados` : part.value != null ? `${part.value}% de snaps` : "participación —";
  const lvl = { Alta: "good", Media: "warn", Baja: "bad" }[c.level] || "";
  return `<button class="card gold"${mine ? "" : " data-hold"} data-open="${esc(c.player_id)}"${c.net == null ? "" : ` data-worth data-stat="${esc(c.stat)}"`} data-tint="${esc(c.team.color || "")}" ${teamStyle(c)}>
    <span class="gold-ring" aria-hidden="true"></span>
    ${flag(c, rank)}
    <span class="rank">${mine ? "Tu parlay " : ""}#${rank} · ${c.league.toUpperCase()}</span>
    <div class="who"><div class="name" style="--n:${c.name.length - c.name.indexOf(" ") - 1}">${bigName(c.name)}</div>
      <div class="match">${img(dark(c.team.logo), "logo")}${esc(c.team.abbr)} <span>${c.is_home ? "vs" : "@"}</span> ${img(dark(c.opp.logo), "logo")}${esc(c.opp.abbr)} · ${dayTime(c.start_time)}</div></div>
    <div class="hero">${img(c.headshot, "cut", c.name)}<div class="prob">${ring(pk.p)}<div class="pct">${pct(pk.p)}</div><div class="stat-name">Probabilidad</div></div></div>
    <div class="pickline"><div><div class="stat-name">${esc(LABEL[c.stat])}</div><div class="line-val">${pk.line}+<small>proy. ${num(pk.proj)}</small></div></div></div>
    <div class="chips">${mine ? mine.notes.map((n) => `<span class="chip ${mine.cls}">${esc(n)}</span>`).join("") : oldInjuries(c) ? `<span class="chip warn">Pendiente de verificación</span>` : waiting(c) ? `<span class="chip warn">Pendiente por lesión</span><span class="chip warn">Falta confirmar: ${esc(waiting(c).join(", "))}</span>` : `<span class="chip ${lvl}">Confianza ${esc(c.level)}</span>`}${mine && (!mine.c || avc === "warn") ? "" : `<span class="chip ${avc}">${esc(av)}</span>`}${!mine && picked().some(samePick(c, c.stat, pk.line)) ? `<span class="chip good">En tu cesta</span>` : ""}${oldInjuries(c) ? `<span class="chip warn">Lesiones revisadas ${ago(state.today.freshness?.injuries || state.today.updated_at)}</span>` : ""}
      <span class="chip">${esc(partTxt)}</span><span class="chip">Datos: ${esc(c.quality)}</span></div>
    <div class="card-foot">${books(c, k)}
      <div class="kick" data-start="${esc(c.start_time || "")}" data-state="${esc(c.game_state || "")}"><span class="kick-h">${clock()} ${time(c.start_time)}</span><span class="kick-c">${countdown(c.start_time, c.game_state)}</span></div></div>
  </button>`;
}

// nombre pequeño arriba y apellido grande debajo
const bigName = (n) => { const [a, ...b] = n.split(" "); return b.length ? `<small>${esc(a)}</small> ${esc(b.join(" "))}` : esc(n); };
// probabilidad en anillo: el tramo encendido es exactamente p
const ring = (p) => { const d = `pathLength="100" d="M26.200 97A50 50 0 1 1 34.600 102.600"`, on = `stroke-dasharray="${(p * 100).toFixed(1)} 101"`;
  return `<svg class="arc ring" viewBox="0 0 120 120" aria-hidden="true"><path ${d}/>${p > 0 ? `<path class="on rim" ${on} ${d}/><path class="on" ${on} ${d} clip-path="url(#r-a)"/><path class="on b" ${on} ${d} clip-path="url(#r-b)"/>` : ""}</svg>`; };

// probabilidad dibujada como la línea de tres puntos de la cancha: el tramo encendido es exactamente p
const arc = (p) => `<svg class="arc" viewBox="0 0 120 74" aria-hidden="true"><path pathLength="100" d="${COURT}"/>${p > 0 ? `<path class="on" pathLength="100" stroke-dasharray="${(p * 100).toFixed(1)} 101" d="${COURT}"/>` : ""}</svg>`;
const COURT = "M10 70V56a50 50 0 0 1 100 0v14";

function rowItem(c, i) {
  const pk = c.pick || c.stats?.[c.best] || {};
  const [av, avc] = AVAIL[c.availability] || ["—", ""];
  return `<button class="row-item team" data-open="${esc(c.player_id)}" ${hold(c, pk)} data-tint="${esc(c.team.color || "")}" ${teamStyle(c)}>${flag(c, i)}${img(c.headshot, "photo sm", c.name)}
    <div class="grow"><div class="t">${esc(c.name)}</div><div class="muted small">${esc(LABEL[c.stat || c.best] || "")} ${pk.line ?? ""}+ · ${esc(c.team.abbr)} ${c.is_home ? "vs" : "@"} ${esc(c.opp.abbr)} · <span style="color:var(--${avc === "good" ? "mute" : avc === "warn" ? "warn" : "loss"})">${esc(av)}</span>${inBasket(c)}</div></div>
    <div class="p">${pct(pk.p)}</div></button>`;
}

// para buscar: sin tildes, mayúsculas, puntos, apóstrofos ni el espacio final que añade el teclado del móvil
const plain = (s) => s.normalize("NFD").replace(/-/g, " ").replace(/[^a-z0-9 ]/gi, "").toLowerCase().trim();
// todos los jugadores de la liga con sus últimos partidos (roster.json): solo se baja al usar la lupa
let rosterJob = null; // si ya se está bajando, todos esperan la misma descarga
function getRoster() {
  if (Date.now() - (state.rosterAt || 0) < (state.roster?.players ? 36e5 : 5e3)) return rosterJob || Promise.resolve(false); // cada hora; si falló, a los 5 s
  state.rosterAt = Date.now();
  return (rosterJob = load("roster.json").then((R) => { state.roster = R || state.roster || { players: null }; rosterJob = null; return true; }));
}
function moreplayers(lg, q, shown) {
  getRoster().then((fresh) => fresh && route(false));
  if (!state.roster) return `<p class="muted small">Buscando en toda la liga…</p>`;
  if (!state.roster.players) return `<div class="empty">No se pudo cargar la lista completa de jugadores. Prueba otra vez en un momento.</div>`;
  const all = state.roster.players.filter((c) => c.league === lg && !shown.has(c.id) && plain(c.name).includes(q)), list = all.slice(0, 20);
  if (!list.length) return shown.size ? "" : `<div class="empty">No hay ningún jugador con ese nombre en los datos.</div>`;
  return `<h2>Fuera del análisis de hoy</h2><div class="list">${list.map((c, i) => { const t = teamOf(lg, c.team), b = lastBox(c.id);
    return `<button class="row-item team" data-any="${esc(c.id)}" data-tint="${esc(t.team.color || "")}" ${teamStyle(t)}>${flag(t, i)}${img(c.headshot, "photo sm", c.name)}<div class="grow"><div class="t">${esc(c.name)}</div>
      <div class="muted small">${esc([c.team, c.pos].filter(Boolean).join(" · "))} · ${b ? esc(b.detail || "") : `último partido ${shortDate(c.games[0][0])}`}</div></div></button>`; }).join("")}</div>${all.length > 20 ? `<p class="muted small">Se ven los 20 primeros: escribe más letras.</p>` : ""}`;
}
const shortDate = (d) => new Date(`${d}T12:00:00`).toLocaleDateString(LOC, { day: "numeric", month: "short", year: "2-digit" });
// lo que lleva alguien que no está en el análisis de hoy: solo puede venir de un partido de anoche aún sin cerrar
const lastBox = (pid) => state.live?.prev?.box?.[pid];
function league(lg) {
  const P = state.players;
  if (!P) return `<h1>${lg.toUpperCase()}</h1>${skeleton(2)}`;
  const games = (P.games || []).filter((g) => g.league === lg);
  const f = state.filter[lg] || { game: "", q: "" };
  let list = (P.players || []).filter((c) => c.league === lg && (!f.game || c.game_id === f.game));
  const q = plain(f.q);
  if (q) list = list.filter((c) => plain(c.name).includes(q));
  list.sort((a, b) => (b.stats?.[b.best]?.p || 0) - (a.stats?.[a.best]?.p || 0) || a.name.localeCompare(b.name));
  const gbtn = (g) => `<button data-game="${esc(g.id)}" data-lg="${lg}" class="${f.game === g.id ? "on" : ""}">${esc(g.away?.abbr)} @ ${esc(g.home?.abbr)} · ${time(g.start_time)}</button>`;
  return `<h1 class="h-spk">${lg.toUpperCase()}${basketBtn()}</h1>${CAP}<p class="sub">${list.length} jugadores analizados hoy con el mismo motor. Toca uno para ver todas sus líneas.</p>
    ${games.length ? `<div class="seg"><button data-game="" data-lg="${lg}" class="${!f.game ? "on" : ""}">Todos</button>${games.map(gbtn).join("")}</div>` : ""}
    <input class="search" placeholder="Buscar jugador" value="${esc(f.q)}" data-search="${lg}" autocomplete="off">
    ${!games.length && q ? "" : !games.length ? `<div class="empty">No hay partidos de ${lg.toUpperCase()} hoy.</div>` : list.length ? `<div class="list">${list.map((c, i) => {
      const s = c.best ? c.stats[c.best] : null;
      const [av] = AVAIL[c.availability] || ["—"];
      return `<button class="row-item team" data-player="${esc(c.player_id)}" ${hold(c, s)} data-tint="${esc(c.team.color || "")}" ${teamStyle(c)}>${flag(c, i)}${img(c.headshot, "photo sm", c.name)}<div class="grow"><div class="t">${esc(c.name)}</div>
        <div class="muted small">${esc(c.team.abbr)} ${c.is_home ? "vs" : "@"} ${esc(c.opp.abbr)} · ${s ? `${esc(LABEL[c.best])} ${s.line}+` : "sin línea favorable"} · ${esc(av)}${inBasket(c)}</div></div>
        <div class="p">${s ? pct(s.p) : "—"}</div></button>`;
    }).join("")}</div>` : q ? "" : `<div class="empty">Sin resultados.</div>`}${q ? moreplayers(lg, q, new Set(list.map((c) => c.player_id))) : ""}`;
}

// pasada la medianoche los partidos de anoche van aparte (`prev`) hasta que tengan resultado
const liveBox = (day) => (day === state.today?.day ? state.live?.box : day === state.live?.prev?.day ? state.live?.prev?.box : null);

function live() {
  const L = state.live, t = state.today;
  if (!L) return `<h1>En vivo</h1><div class="empty">Seguimiento en vivo no disponible ahora.</div>`;
  // al empezar su partido, una selección deja el Top 5 (ya no se puede predecir): se recupera del historial con lo que lleva
  const shown = new Set((L.rows || []).map((r) => r.player_id)), begun = (state.history?.items || []).map((i) => ({ ...i, player_id: i.key.split("|")[1] })).filter((i) => ["pending", "won", "lost"].includes(i.status) && liveBox(i.day)?.[i.player_id] && (i.day !== t?.day || !shown.has(i.player_id)))
    .map((i) => { const b = liveBox(i.day)[i.player_id]; return { player_id: i.player_id, name: i.player, stat: i.stat, line: i.line, proj: i.proj, value: b.v?.[i.stat], minutes: b.min, state: b.state, detail: b.detail, top: true }; });
  const rows = [...begun, ...(L.rows || [])];
  const playing = rows.filter((r) => r.state === "in" || r.state === "post");
  const games = {}; // resto de jugadores analizados cuyo partido está en juego o terminado, agrupados por partido
  for (const c of state.players?.players || []) {
    const b = L.box?.[c.player_id], s = c.best && c.stats?.[c.best];
    if (!b || !s) continue;
    (games[c.game_id] ||= { c, b, list: [] }).list.push({ player_id: c.player_id, name: c.name, stat: c.best, line: s.line, proj: s.proj, value: b.v?.[c.best], minutes: b.min, state: b.state, top: true });
  }
  const others = Object.values(games).sort((x, y) => (x.b.state === "in" ? 0 : 1) - (y.b.state === "in" ? 0 : 1)).map(({ c, b, list }) =>
    `<h2>${esc(c.team.abbr)} ${c.is_home ? "vs" : "@"} ${esc(c.opp.abbr)} <span class="muted small">· ${b.state === "in" ? "EN VIVO" : "FINAL"}${b.detail ? ` · ${esc(b.detail)}` : ""}</span></h2>
    <div class="list">${list.sort((x, y) => (y.value || 0) / y.line - (x.value || 0) / x.line).map((r, i) => liveRow({ ...r, detail: "" }, i)).join("")}</div>`).join("");
  const html = playing.length ? playing.map(liveRow).join("") : `<div class="empty">Ninguna selección del día ha empezado todavía.${rows.length ? `<br><br>Próximo: ${dayTime((t?.games || []).filter((g) => g.state === "pre").map((g) => g.start_time).sort()[0])}` : ""}</div>`;
  return `<h1>En vivo</h1><p class="sub">Rendimiento real de las selecciones del día · ${ago(L.updated_at)}. Datos de ESPN según su disponibilidad.</p><div class="list">${html}</div>
    ${others ? `<h2>Todos los jugadores en juego</h2><p class="sub">Su mejor línea analizada frente a lo que lleva ahora.</p>${others}` : ""}`;
}

function liveRow(r, i) {
  const c = state.players?.players?.find((p) => p.player_id === r.player_id);
  const prog = r.value == null ? 0 : Math.min(100, (100 * r.value) / r.line);
  const done = r.value != null && r.value >= r.line;
  return `<div class="row-item${c ? " team" : ""}" data-tint="${esc(c?.team.color || "")}" ${c ? teamStyle(c).replace('"--', '"display:block;--') : 'style="display:block"'}>${c ? flag(c, i) : ""}<div style="display:flex;justify-content:space-between;gap:8px">
    <div><div class="t">${esc(r.name)}${r.top ? "" : ' <span class="muted small">(menor confianza)</span>'}</div><div class="muted small">${esc(LABEL[r.stat])} · línea ${r.line}+ · proy. ${num(r.proj)}${r.p == null ? "" : ` · ${pct(r.p)}`}${r.minutes != null ? ` · ${num(r.minutes)} min` : ""}</div></div>
    <div style="text-align:right"><div class="p" style="color:${done ? "var(--win)" : "inherit"}">${num(r.value, 0)} / ${r.line}</div><div class="muted small">${esc(r.detail || "")}</div></div></div>
    <div class="progress"><i class="${done ? "done" : ""}" style="width:${prog}%"></i></div></div>`;
}

// Autoaprendizaje = experiencia (resultados oficiales evaluados, hasta LEARN_N) × acierto real. Solo sube si la app
// acumula partidos Y acierta más; no hay ninguna cifra inventada.
const LEARN_N = 300;
// Registro diario: se recalcula desde el historial inmutable (cada resultado oficial), así que no se puede perder.
function learnLog(items) {
  const days = {};
  for (const i of items) if (i.status === "won" || i.status === "lost") (days[i.day] ||= { won: 0, lost: 0 })[i.status]++;
  let n = 0, w = 0;
  return Object.keys(days).sort().map((d) => { n += days[d].won + days[d].lost; w += days[d].won;
    return { d, ...days[d], v: Math.round(Math.min(1, n / LEARN_N) * (w / n) * 100) }; }).reverse();
}
function selfLearning(all, items = []) {
  const n = all.n || 0, hit = n ? all.hit_rate : 0, exp = Math.min(1, n / LEARN_N), v = Math.round(exp * hit * 100);
  const log = learnLog(items), date = (d) => new Date(`${d}T12:00:00`).toLocaleDateString(undefined, { day: "numeric", month: "short" });
  const rows = log.slice(0, 14).map((r) => `<tr><td>${esc(date(r.d))}</td><td><span class="learn-mini"><i style="width:${r.v}%"></i></span> ${r.v}%</td><td class="ok">${r.won}</td><td class="bad">${r.lost}</td></tr>`).join("");
  return `<div class="learn"><div class="learn-h"><b>Autoaprendizaje de la app</b><b class="learn-v">${v}%</b></div>
    <div class="learn-bar"><i style="width:${v}%"></i></div>
    <p class="muted small">Experiencia: ${n} de ${LEARN_N} resultados oficiales evaluados (${Math.round(exp * 100)}%) · acierto real: ${n ? pct(hit) : "—"}.
    Sube sola con cada partido que la app evalúa y con cada mejora de su acierto; 100% sería acertar todo con ${LEARN_N} resultados o más.</p>
    ${rows ? `<table class="t learn-log"><tr><th>Día</th><th>Autoaprendizaje</th><th>Acertadas</th><th>Perdidas</th></tr>${rows}</table>` : ""}</div>`;
}
const FIRST = 14; // tarjetas del Historial que se pintan al entrar; el resto, al terminar el cambio de pantalla (more)
let later = [];
function more(v) {
  const list = v.querySelector(".list"), rest = later; later = [];
  if (!list || !rest.length) return;
  setTimeout(function add() {
    if (!list.isConnected) return;
    const box = document.createElement("div"); box.innerHTML = rest.splice(0, 20).join(""); glass(box);
    list.append(...box.children); wave(list);
    if (rest.length) requestAnimationFrame(add); else deck(false);
  }, 750);
}
function history(animate) {
  const H = state.history, V = state.validation;
  let html = `<h1>Historial</h1><p class="sub">Nada se borra: se conservan la predicción original, su hora y cada actualización.</p>`;
  if (H) {
    const c = H.counts || {}, all = H.periods?.all || {};
    html += selfLearning(all, H.items || []);
    html += `<div class="kpis"><div class="kpi"><div class="k">Aciertos</div><div class="v">${all.n ? pct(all.hit_rate) : "—"}</div></div>
      <div class="kpi"><div class="k">Ganadas / perdidas</div><div class="v">${c.won || 0} / ${c.lost || 0}</div></div>
      <div class="kpi"><div class="k">Anuladas · sustituidas</div><div class="v">${c.void || 0} · ${c.replaced || 0}</div></div></div>`;
    const per = (k, n) => { const s = H.periods?.[k] || {}; return `<tr><td>${n}</td><td>${s.n || 0}</td><td>${s.n ? pct(s.hit_rate) : "—"}</td><td>${s.n ? pct(s.mean_p) : "—"}</td><td>${s.proj_mae ?? "—"}</td></tr>`; };
    html += `<h2>Rendimiento</h2><table class="t"><tr><th>Periodo</th><th>n</th><th>Acierto</th><th>Prometido</th><th>Error proy.</th></tr>
      ${per("last_7", "7 días")}${per("last_14", "14 días")}${per("last_30", "30 días")}${per("all", "Total")}</table>`;
    const grp = (o, name) => Object.entries(o || {}).filter(([, s]) => s.n).map(([k, s]) => `<tr><td>${esc(name(k))}</td><td>${s.n}</td><td>${pct(s.hit_rate)}</td><td>${pct(s.mean_p)}</td><td>${s.minutes_mae ?? "—"}</td></tr>`).join("");
    const rows = grp(H.by_league, (k) => k.toUpperCase()) + grp(H.by_stat, (k) => LABEL[k] || k);
    if (rows) html += `<h2>Por deporte y categoría</h2><table class="t"><tr><th></th><th>n</th><th>Acierto</th><th>Prometido</th><th>Error min.</th></tr>${rows}</table>`;
    if (H.calibration?.length) html += `<h2>Precisión de las probabilidades</h2><table class="t"><tr><th>Tramo</th><th>n</th><th>Prometido</th><th>Real</th></tr>${H.calibration.map((b) => `<tr><td>${b.bin}</td><td>${b.n}</td><td>${pct(b.predicted)}</td><td>${pct(b.observed)}</td></tr>`).join("")}</table>`;
    const items = H.items || [], rows150 = items.slice(0, 150).map(histItem); later = animate ? rows150.slice(FIRST) : [];
    html += `<h2>Predicciones</h2>${items.length > 150 ? `<p class="muted small">Se ven las 150 más recientes; las anteriores siguen guardadas y cuentan en el acierto.</p>` : ""}${items.length ? `<div class="list">${rows150.slice(0, animate ? FIRST : 150).join("")}</div>` : `<div class="empty">Todavía no hay predicciones liquidadas.</div>`}`;
  } else html += `<div class="empty">Historial no disponible ahora.</div>`;
  if (V) html += validationBlock(V);
  return html;
}

const REVIEW = { PRELIMINARY: "preliminar", UPDATED: "actualizada", FINAL_PRE_GAME: "final antes del partido" };
function histItem(i, n) {
  const c = teamOf(i.league, i.team);
  const tag = { won: "Ganada", lost: "Perdida", void: "Anulada", replaced: "Sustituida", pending: "Pendiente" }[i.status];
  const vers = (i.versions || []).map((v) => `<tr><td>${dayTime(v.published_at)}</td><td>v${v.version}</td><td>${v.line}+</td><td>${pct(v.p)}</td><td>${esc((v.reason || "").replace(/^revisión ([A-Z_]+)$/, (m, k) => (REVIEW[k] ? `revisión ${REVIEW[k]}` : m)))}</td></tr>`).join("");
  return `<details class="row-item team" data-tint="${esc(c.team.color || "")}" ${teamStyle(c).replace('"--', '"display:block;--')}><summary style="display:flex;align-items:center;gap:10px">${flag(c, n)}
    <div class="grow"><div class="t" style="white-space:normal">${esc(i.player)} · ${esc(LABEL[i.stat])} ${i.line}+</div>
    <div class="muted small">${esc(i.day)} · ${i.league.toUpperCase()} · ${esc(i.team)} vs ${esc(i.opp)} · ${pct(i.p)} · proy. ${num(i.proj)}${i.actual != null ? ` · real ${num(i.actual)}` : ""}</div></div>
    <span class="tag ${i.status}">${tag}</span></summary>
    <table class="t" style="margin-top:8px"><tr><th>Publicada</th><th></th><th>Línea</th><th>Prob.</th><th>Motivo</th></tr>${vers}</table></details>`;
}

function validationBlock(V) {
  const rows = (lg) => Object.entries(V[lg]?.stats || {}).map(([k, s]) => `<tr><td>${esc(s.label)}</td><td>${s.validated ? "✅" : "⏳"}</td>
    <td>${s.favorites_65 ? `${pct(s.favorites_65.mean_p)} → ${pct(s.favorites_65.hit_rate)}` : "—"}</td><td>${s.ece != null ? `${(s.ece * 100).toFixed(1)}%` : "—"}</td></tr>`).join("");
  return `<h2>Validación del motor (temporadas no vistas)</h2><p class="muted small">Solo las estadísticas ✅ pueden entrar en el Top 5. "Favoritos": cuando el motor dijo ≥65 %, cuánto se cumplió de verdad. Actualizado ${dayTime(V.generated_at)}.</p>
    <table class="t"><tr><th>NBA${V.nba?.test_season ? ` (prueba ${V.nba.test_season - 1}-${String(V.nba.test_season).slice(2)})` : ""}</th><th></th><th>Favoritos</th><th>Error calib.</th></tr>${rows("nba")}</table>
    <table class="t" style="margin-top:12px"><tr><th>NFL${V.nfl?.test_seasons?.length ? ` (prueba ${V.nfl.test_seasons.join(", ")})` : ""}</th><th></th><th>Favoritos</th><th>Error calib.</th></tr>${rows("nfl")}</table>`;
}

// ---------------------------------------------------------------- Cerebro: indicadores reales del servidor (brain.json)
// Prudencia aprendida: cuánto bajan hoy las probabilidades por lo que se cumplió de verdad (nunca suben).
// prudencia por liga ({nba, nfl}); los datos antiguos traían una sola, sin liga
// Resultados reales por motor, liga y tipo de jugada; la muestra dice si ya se puede decidir algo (150 primera lectura, 300 y 21 días)
function engines(S) {
  if (!S?.by_engine) return "";
  const size = (r) => r.n >= S.needed.n && r.days >= S.needed.days ? "Suficiente para decidir" : r.n >= 150 ? "Primera lectura" : "Muestra pequeña";
  const all = [S.current, ...new Set(S.by_engine.map((r) => r.version).filter((v) => v !== S.current))];
  return `<section class="bpanel"><div class="bp-h">RESULTADOS POR MOTOR</div>${all.map((v) => {
    const rows = S.by_engine.filter((r) => r.version === v);
    return `<p class="bp-t"><b>${v === S.current ? "Motor actual" : "Motor anterior"}</b> · ${v ? esc(v.split("-")[0]) : "versión sin anotar"}</p>${["nba", "nfl"].map((lg) => {
      const q = rows.filter((r) => r.league === lg), n = q.reduce((a, r) => a + r.n, 0), avg = (k) => pct(q.reduce((a, r) => a + r[k] * r.n, 0) / n);
      if (!n) return v === S.current ? `<p class="bp-t">${lg.toUpperCase()}: sin resultados todavía</p>` : "";
      return `<table class="t"><tr><th>${lg.toUpperCase()}</th><th>n</th><th>Prometía</th><th>Acertó</th><th>Muestra</th></tr>
        ${q.map((r) => `<tr><td>${esc(LABEL[r.stat] || r.stat)}</td><td>${r.n}</td><td>${pct(r.promised)}</td><td>${pct(r.real)}</td><td class="muted small">${size(r)}</td></tr>`).join("")}
        ${q.length > 1 ? `<tr><td><b>Total</b></td><td><b>${n}</b></td><td><b>${avg("promised")}</b></td><td><b>${avg("real")}</b></td><td></td></tr>` : ""}</table>`;
    }).join("")}`; }).join("")}</section>`;
}
const byLeague = (R) => (R?.nba || R?.nfl ? Object.entries(R) : [["", R]]);
function brain() {
  const B = state.brain;
  if (!B) return `<h1>Cerebro</h1><div class="empty">El servidor aún no ha publicado los indicadores del cerebro. Aparecerán solos tras su próximo análisis.</div>`;
  const N = state.brainP || 30, per = B.periods?.[`last_${N}`] || { n: 0 }, all = B.periods?.all || { n: 0 };
  const fresh = !!B.status.last_run && !isStale(B.status.last_run); // latido real, con el reloj de ahora (no el del servidor al publicar)
  const kpi = (k, v) => `<div class="bk"><div class="bk-k">${k}</div><div class="bk-v">${v}</div></div>`;
  const cov = B.status.coverage || {};
  let h = `<h1>Cerebro</h1><p class="sub">Lo que el motor está haciendo y aprendiendo, con datos reales del servidor. Actualizado ${ago(B.updated_at)}.</p>`;
  h += `<section class="bpanel"><div class="bp-h">ESTADO</div><div class="bstate"><span class="bdot${fresh ? " on" : ""}"></span>
    <b>${fresh ? "Analizando el mercado" : "Sin análisis reciente"}</b><span class="muted">último análisis ${ago(B.status.last_run)}</span></div>
    <p class="bp-t">${esc(B.status.mode)}</p>
    <div class="bks">${kpi("Cobertura NBA", cov.nba?.coverage_pct != null ? `${cov.nba.coverage_pct}%` : "—")}${kpi("Cobertura NFL", cov.nfl?.coverage_pct != null ? `${cov.nfl.coverage_pct}%` : "—")}
    ${kpi("Fuentes con fallo", B.status.sources_failed.length)}</div>${B.status.sources_failed.length ? `<p class="bp-t bad">${B.status.sources_failed.map(esc).join(" · ")}</p>` : ""}</section>`;
  h += `<section class="bpanel"><div class="bp-h">MODELO</div><div class="bks">${kpi("Campeón", esc(B.model.champion || "—"))}${kpi("Promovidos", B.model.promoted)}${kpi("Rechazados", B.model.rejected)}</div>
    ${(B.model.events || []).slice().reverse().slice(0, 5).map((e) => `<p class="bp-t"><b>${esc(e.kind)}</b> ${esc(e.version || "")} · ${esc(e.detail)} <span class="muted">${dayTime(e.at)}</span></p>`).join("")}</section>`;
  const L = B.learning, cats = Object.entries(L.categories || {}), tot = cats.reduce((a, [, n]) => a + n, 0);
  const CAT = { success: "Acierto", variance: "Variabilidad normal", efficiency: "Eficiencia", minutes: "Minutos", snaps: "Snaps", availability: "Disponibilidad" };
  h += `<section class="bpanel"><div class="bp-h">APRENDIZAJE</div><div class="bks">${kpi("Predicciones evaluadas", L.evaluated)}${kpi("Jugadores en memoria", L.players_in_memory)}${kpi("Patrones activos", (L.patterns || []).length)}</div>
    ${tot ? cats.map(([k, n]) => `<div class="brow"><span>${esc(CAT[k] || k)}</span><div class="bbar"><i style="width:${(100 * n / tot).toFixed(0)}%"></i></div><b>${n}</b></div>`).join("")
      : `<p class="bp-t">Aún no hay resultados oficiales evaluados.</p>`}
    ${(L.patterns || []).map((p) => `<p class="bp-t">◆ ${esc(p.description)} <span class="muted">(t=${p.t_stat})</span></p>`).join("")}
    <p class="bp-t">Experimentos: ${Object.entries(L.experiments || {}).map(([k, n]) => `${esc({ proposed: "propuestos", approved: "aprobados", rejected: "rechazados" }[k] || k)} ${n}`).join(" · ") || "ninguno todavía"}</p>
    ${L.recent ? `<p class="bp-t">Últimas ${L.recent.hours} h: ${L.recent.n ? `${L.recent.n} resultados aprendidos · prometía ${pct(L.recent.promised)}, real ${pct(L.recent.real)}${L.recent.minutes_bias == null ? "" : ` · minutos NBA ${L.recent.minutes_bias > 0 ? "+" : ""}${num(L.recent.minutes_bias)} de media`}` : "sin resultados nuevos"}</p>` : ""}
    ${L.shadow ? `<p class="bp-t">Corrección aprendida en prueba (sin aplicar): ${esc(L.shadow.status)} · ${L.shadow.n} de ${L.shadow.needed} resultados${L.shadow.n ? ` · error ${L.shadow.mae_base} → ${L.shadow.mae_corrected} con corrección` : ""}</p>` : ""}
    ${L.supervisor ? ["nba", "nfl"].map((lg) => { const s = L.supervisor[lg], q = L.supervisor.needed; return `<p class="bp-t">Supervisor ${lg.toUpperCase()} (modelo actual): ${s.n} de ${q.n} resultados · ${s.days} de ${q.days} días${s.n ? ` · promete ${pct(s.promised)}, acierta ${pct(s.real)}` : ""}${s.price ? ` · al precio de Kalshi: ${s.price.return >= 0 ? "+" : ""}${pct(s.price.return)} en ${s.price.n} jugadas` : ""}</p>`; }).join("") : ""}
    ${byLeague(B.recalibration).map(([lg, r]) => r?.n ? `<p class="bp-t">Prudencia aplicada: ${lg ? `${lg.toUpperCase()} · ` : ""}${r.n} resultados · prometía ${pct(r.promised)}, real ${pct(r.real)} · peso ${pct(r.weight)} · desplazamiento ${r.shift}</p>` : "").join("")}
    ${B.lab ? `<p class="bp-t">Laboratorio (${esc(dayTime(B.lab.generated_at))}): ${B.lab.tested.length} variantes probadas, ${B.lab.tested.filter((x) => x.promoted).length} adoptadas · ${B.lab.tested.map((x) => `${esc(x.setting)} ${x.value}: ${x.promoted ? "adoptada" : "rechazada"}`).join(" · ")}</p>` : `<p class="bp-t">Laboratorio: primera prueba el próximo lunes.</p>`}</section>`;
  h += engines(L.supervisor);
  h += `<section class="bpanel"><div class="bp-h">RENDIMIENTO REAL</div><div class="perf-tabs">${[7, 30, 90, 180].map((d) => `<button type="button" class="chip${d === N ? " on" : ""}" data-bp="${d}">${d} días</button>`).join("")}</div>
    ${per.n ? `<div class="bks">${kpi("Evaluadas", per.n)}${kpi("Acierto real", pct(per.hit_rate))}${kpi("Prometido", pct(per.mean_p))}${kpi("Brier", num(per.brier, 3))}${kpi("Error medio", num(per.mae))}${kpi("Sesgo", num(per.bias))}${kpi("Error minutos", num(per.minutes_mae))}</div>`
      : `<p class="bp-t">Sin predicciones evaluadas en los últimos ${N} días.</p>`}
    <p class="bp-t muted">Total histórico: ${all.n || 0} evaluadas${all.n ? ` · acierto ${pct(all.hit_rate)} vs prometido ${pct(all.mean_p)}` : ""}.</p></section>`;
  const days = (B.daily || []).filter((d) => d.n);
  if (days.length >= 2) {
    const W = 320, H = 110, mx = Math.max(0.35, ...days.map((d) => d.brier)), X = (i) => 10 + (i / (days.length - 1)) * (W - 20), Y = (v) => H - 14 - (v / mx) * (H - 28);
    h += `<section class="bpanel"><div class="bp-h">EVOLUCIÓN DEL ERROR (Brier diario, menos es mejor)</div><svg class="bsvg" viewBox="0 0 ${W} ${H}">
      <g class="draw"><polygon fill="var(--accent)" opacity=".18" points="${X(0)},${H - 14} ${days.map((d, i) => `${X(i)},${Y(d.brier)}`).join(" ")} ${X(days.length - 1)},${H - 14}"/>
      <polyline fill="none" stroke="var(--accent)" stroke-width="2" points="${days.map((d, i) => `${X(i)},${Y(d.brier)}`).join(" ")}"/>
      ${days.map((d, i) => `<circle cx="${X(i)}" cy="${Y(d.brier)}" r="2.5" fill="var(--win)"><title>${esc(d.day)}: ${d.brier} (${d.n})</title></circle>`).join("")}</g></svg></section>`;
  }
  if ((B.calibration || []).length) h += `<section class="bpanel"><div class="bp-h">CALIBRACIÓN REAL (prometido vs acertado)</div>${B.calibration.map((c) => `<div class="brow"><span>${esc(c.bin)}</span><div class="bbar two"><i style="width:${c.predicted * 100}%"></i><i class="obs" style="width:${c.observed * 100}%"></i></div><b>${pct(c.observed)} · ${c.n}</b></div>`).join("")}</section>`;
  h += `<section class="bpanel"><div class="bp-h">DETERIORO</div>${(B.drift || []).length ? B.drift.map((d) => `<p class="bp-t bad">⚠ ${esc(d.detail)}</p>`).join("") : `<p class="bp-t">Sin señales de deterioro con la evidencia actual.</p>`}</section>`;
  const I = B.integrity || {};
  h += `<section class="bpanel"><div class="bp-h">INTEGRIDAD DEL HISTORIAL</div><p class="bp-t ${I.ok ? "" : "bad"}">${I.ok ? `✓ ${I.checked} versiones comprobadas: nada alterado ni borrado` : `⚠ ${(I.issues || []).map(esc).join(" · ")}`}</p></section>`;
  const cr = Object.entries(B.top5?.critic || {});
  if (cr.length) h += `<section class="bpanel"><div class="bp-h">CRÍTICO · TOP 5</div>${cr.map(([n, a]) => `<p class="bp-t">${a === "APPROVE" ? "✓" : "⚠"} ${esc(n)} · ${esc({ APPROVE: "aprobado", FLAG_UNCERTAINTY: "con incertidumbre", REJECT: "rechazado" }[a] || a || "—")}</p>`).join("")}</section>`;
  if (state.today) h += pregamePanel(state.today) + coverage(state.today.coverage); // lo técnico que antes salía en Inicio
  return h;
}

function settings() {
  const topics = CFG.NTFY_TOPICS || {};
  const t = Object.entries({ top5: "Los cinco jugadores del día", changes: "Cambios, lesiones y sustituciones", final: "Verificación final antes de cada partido" });
  return `<h1>Ajustes</h1><h2>Instalar en el teléfono</h2>${install(true)}
    <h2>Notificaciones</h2><p class="sub">Llegan con la app gratuita <b>ntfy</b> (iPhone y Android), sin cuentas. Cada tipo se activa o desactiva por separado: suscríbete solo a los que quieras.</p>
    ${CFG.NTFY_PREFIX ? `<div class="factors">${t.map(([k, name]) => `<div class="toggle"><div><b>${name}</b><div class="muted small">Tema: ${esc(CFG.NTFY_PREFIX)}-${k}</div></div>
      <a class="btn primary" href="https://ntfy.sh/${esc(CFG.NTFY_PREFIX)}-${k}" target="_blank" rel="noopener">Suscribirse</a></div>`).join("")}</div>
      <p class="muted small">En la app ntfy: “+” → escribe el tema. Para desactivar un tipo, quita esa suscripción.</p>` : `<div class="empty">Notificaciones aún no configuradas en el servidor.</div>`}
    <h2>Idioma · Language</h2><div class="toggle"><div><b>${LANG === "en" ? "English" : "Español"}</b><div class="muted small">Español por defecto · Spanish by default</div></div>
      <div class="langs"><button class="btn${LANG === "es" ? " primary" : ""}" type="button" data-lang="es">Español</button><button class="btn${LANG === "en" ? " primary" : ""}" type="button" data-lang="en">English</button></div></div>
    <h2>Sonido</h2><div class="toggle"><div><b>Música de combate en el Top 5</b><div class="muted small">Suena al entrar en Inicio, a volumen moderado.</div></div>
      <button class="btn${localStorage.getItem("battle-music") === "0" ? "" : " primary"}" type="button" data-battle>${localStorage.getItem("battle-music") === "0" ? "Desactivada" : "Activada"}</button></div>
    <h2>Versión y frescura</h2>${versions()}
    <h2>Fuentes</h2><div class="factors">${(state.today?.sources || []).map((s) => `<div class="factor ${s.ok ? "pos" : "neg"}">${esc(s.name)} · ${s.ok ? "correcto" : `fallo: ${esc(s.error)}`} · ${time(s.at)}</div>`).join("") || '<div class="empty">Sin datos.</div>'}</div>
    <h2>Aviso</h2><p class="muted small">Las probabilidades salen de un motor estadístico propio validado con temporadas pasadas; no usan precios de Kalshi. No garantizan resultados. La app nunca compra ni apuesta. Fotos y logos: ESPN, solo uso personal.</p>`;
}

function versions() {
  const t = state.today, f = t?.freshness, row = (name, at, lim, real = "", bad = false) => `<div class="factor ${bad || age(at) > lim ? "neg" : "pos"}">${name} · consultado ${at ? ago(at) : "—"}${real}</div>`;
  return `<div class="factors"><div class="factor">App: ${APP} · Motor del servidor: ${esc([t?.engine?.code, t?.engine?.model].filter(Boolean).join(" · ") || "—")}</div>
    ${f ? row("Lesiones", f.injuries, 20, f.injuries_news ? ` · última novedad ${ago(f.injuries_news)}` : "", age(f.injuries_news) > 24 * 60) + row("Precios de Kalshi", f.prices, LIMIT.prices) + ["nba", "nfl"].map((lg) => (f.stats?.[lg] ? row(`Estadísticas ${lg.toUpperCase()}`, f.stats[lg].at, LIMIT[lg], ` · último partido contado: ${dayTime(f.stats[lg].last_game)}${f.stats[lg].teams?.length ? " · incompletas" : ""}`, f.stats[lg].teams?.length > 0) : "")).join("") : ""}</div>`;
}

function install(always) {
  const standalone = matchMedia("(display-mode: standalone)").matches || navigator.standalone;
  if (standalone) return always ? `<div class="factor pos">La app ya está instalada en este dispositivo.</div>` : "";
  if (!always && localStorage.getItem("install-hidden")) return "";
  const ios = /iphone|ipad|ipod/i.test(navigator.userAgent);
  const how = ios ? "En Safari toca <b>Compartir</b> y luego <b>Añadir a pantalla de inicio</b>."
    : deferredInstall ? `<button class="btn primary" data-install>Instalar app</button>` : "En Chrome abre el menú ⋮ y toca <b>Instalar app</b> o <b>Añadir a pantalla de inicio</b>.";
  return `<div class="notice" style="background:var(--glass);border-color:var(--line);color:var(--text)">${ico("smartphone")} Instálala en tu teléfono: ${how}
    ${always ? "" : `<button class="small muted" data-hide-install style="margin-left:6px;text-decoration:underline">Ocultar</button>`}</div>`;
}

// ---------------------------------------------------------------- detalle
// últimos partidos de un jugador de la lista completa: media y tabla, sin probabilidades
function recent(r) {
  if (!r?.games?.length) return "";
  const cols = r.stats, avg = (i, n) => { const v = r.games.slice(0, n).map((g) => g[3 + i]).filter((x) => x != null); return v.length ? num(v.reduce((a, x) => a + x, 0) / v.length) : "—"; };
  return `<h2>Media de sus últimos ${r.games.length} partidos</h2><div class="stat-grid">${cols.map((k, i) => `<div class="kpi"><div class="k">${esc(LABEL[k] || k)}</div><div class="v">${avg(i, 10)}</div>${r.games.length > 5 ? `<div class="muted small">últimos 5: ${avg(i, 5)}</div>` : ""}</div>`).join("")}</div>
    <h2>Partido a partido</h2><div style="overflow-x:auto"><table class="t"><tr><th>Fecha</th><th>Rival</th>${r.league === "nba" ? "<th>Min</th>" : ""}${cols.map((k) => `<th>${esc(LABEL[k] || k)}</th>`).join("")}</tr>
    ${r.games.map((g) => `<tr><td style="white-space:nowrap">${shortDate(g[0])}</td><td>${esc(g[1])}</td>${r.league === "nba" ? `<td>${num(g[2], 0)}</td>` : ""}${g.slice(3).map((v) => `<td>${num(v, 0)}</td>`).join("")}</tr>`).join("")}</table></div>`;
}
// ficha de quien no está en el análisis de hoy: jugada guardada en la cesta (con `day`) o jugador buscado en la lupa
const keptNow = (p, day) => { const s = pickState(p, day); return s.notes.map((n) => `<span class="chip ${s.cls}">${esc(n)}</span>`).join(""); };
function plainDetail(p, day) {
  const past = (state.history?.items || []).filter((i) => i.key.split("|")[1] === p.player_id).slice(0, 10);
  $("#sheet-body").innerHTML = `<div class="row-item team" data-tint="${esc(p.team.color || "")}" ${teamStyle(p)}>${flag(p, 0)}${img(p.headshot, "photo", p.name)}
      <div><div id="sheet-title" style="font-size:21px;font-weight:800">${esc(p.name)}</div>
      <div class="match">${img(dark(p.team.logo), "logo")}${esc(p.team.abbr)}${day ? ` ${p.is_home ? "vs" : "@"} ${img(dark(p.opp.logo), "logo")}${esc(p.opp.abbr)} · ${dayTime(p.start_time)}` : p.pos ? ` · ${esc(p.pos)}` : ""}</div></div></div>
    ${day ? `<div class="kpis"><div class="kpi"><div class="k">${esc(LABEL[p.stat])}</div><div class="v">${p.line}+</div></div>
      <div class="kpi"><div class="k">Proyección</div><div class="v">${num(p.proj)}</div></div>
      <div class="kpi"><div class="k">Probabilidad al elegirla</div><div class="v">${pct(p.p)}</div></div></div>
    <div class="chips" id="kept-now">${keptNow(p, day)}</div>` : `<div class="notice">No está en el análisis de hoy, así que no hay probabilidad calculada. Estos son sus datos reales.</div>`}
    <h2>Desempeño en cada estadística</h2><div id="perf"><p class="muted small">Cargando…</p></div>
    ${past.length ? `<h2>Sus últimas selecciones</h2><div class="list">${past.map(histItem).join("")}</div>` : ""}`;
  glass($("#sheet-body"), p.team.color);
  $("#sheet").style.setProperty("--tint", HEX.test(p.team.color || "") ? lift(p.team.color) : "");
  state.kept = { ...p, day: day || state.live?.prev?.day, picked: day ? { [p.stat]: { line: p.line, proj: p.proj, lines: { [p.line]: p.p } } } : {} };
  state.bsk = false; state.openPid = p.player_id; state.perfStat = p.stat; state.perfN = 10; perf(p.player_id);
  openSheet();
}
// lo que necesita la gráfica cuando no hay análisis de hoy: sus partidos salen de la lista completa. Sin jugada elegida, la línea es su media
function keptData(k) {
  const g = state.roster?.players?.find((x) => x.id === k.player_id), stats = { ...k.picked }, v = {};
  if (!g) return { c: { ...k, stats }, f: null };
  const games = [...g.games].reverse();
  g.stats.forEach((s, i) => { v[s] = games.map((x) => x[3 + i]);
    stats[s] ||= { line: Math.max(1, Math.floor(v[s].reduce((a, x) => a + (x ?? 0), 0) / games.length)), mean: true }; });
  const own = (s) => k.picked[s] || v[s].reduce((a, x) => a + (x ?? 0), 0) >= games.length; // primero lo que de verdad suele hacer
  return { c: { ...k, stats: Object.fromEntries(Object.entries(stats).sort(([a], [b]) => !!own(b) - !!own(a))) }, g, f: { games: games.map((x) => ({ date: x[0], opp: x[1] })), v } };
}

function openDetail(pid, statOverride, lineOverride) {
  const fromToday = [...(state.today?.top || []), ...(state.today?.others || [])].find((c) => c.player_id === pid);
  const fromPlayers = (state.players?.players || []).find((c) => c.player_id === pid);
  const c = fromToday || fromPlayers;
  // jugada de la cesta de ayer (o que ya no está en el análisis): su ficha sale de lo guardado, no del partido de hoy
  const kept = state.bsk && current().picks.find((p) => p.player_id === pid);
  if (kept && (current().day !== state.today.day || (!c && state.players))) return plainDetail(kept, current().day);
  if (!c) { // aún sin la lista completa: se pide y se abre
    if (!state.players && !state.ask) { state.ask = true; refresh().then(() => { if (state.players) openDetail(pid, statOverride, lineOverride); }).finally(() => { state.ask = false; }); }
    return;
  }
  state.kept = null;
  const stat = statOverride || c.stat || c.best;
  const basePk = c.stats?.[stat] || c.pick;
  const scenario = lineOverride != null ? c.pregame?.scenarios?.[stat]?.[String(lineOverride)] : null;
  const easy = lineOverride != null && (state.today.more || []).find((r) => r.player_id === pid && r.stat === stat && r.line === Number(lineOverride)); // de "Más opciones"
  const pk = easy ? { ...basePk, line: easy.line, p: easy.p, kalshi: { found: true, url: easy.url, ask: easy.ask } } : scenario && Number(lineOverride) !== basePk?.line ? { ...basePk, line:Number(lineOverride), p:scenario.base_p,
    kalshi:{found:false,reason:"Línea analizada por el filtro independiente; mercado no verificado"} } : basePk;
  const d = fromToday && stat === (fromToday.stat || fromToday.best) && pk?.line === basePk?.line ? fromToday.detail : null;
  const [av, avc] = AVAIL[c.availability] || ["—", ""];
  const part = c.participation || {};
  const val = state.validation?.[c.league]?.stats?.[stat];
  let html = `<div class="row-item team" data-tint="${esc(c.team.color || "")}" ${teamStyle(c)}>${flag(c, 0)}${img(c.headshot, "photo", c.name)}
      <div><div id="sheet-title" style="font-size:21px;font-weight:800">${esc(c.name)}</div>
      <div class="match">${img(dark(c.team.logo), "logo")}${esc(c.team.abbr)} ${c.is_home ? "vs" : "@"} ${img(dark(c.opp.logo), "logo")}${esc(c.opp.abbr)} · ${dayTime(c.start_time)}</div></div></div>`;
  if (pk) {
    html += `<div class="kpis"><div class="kpi"><div class="k">${esc(LABEL[stat])}</div><div class="v">${pk.line}+</div></div>
      <div class="kpi"><div class="k">Proyección</div><div class="v">${num(pk.proj)}</div></div>
      <div class="kpi"><div class="k">Probabilidad</div><div class="v" style="color:var(--win)">${pct(pk.p)}</div></div></div>
      <div class="levels"><div class="kpi"><div class="k">${c.league === "nba" ? "Minutos proyectados (estimación, no oficial)" : "Participación proyectada"}</div><div class="v">${c.league === "nba" ? `${num(part.value)} ± ${num(part.sd)}` : part.value != null ? `${part.value}% snaps` : "—"}</div></div>
      <div class="kpi"><div class="k">Disponibilidad</div><div class="v" style="color:var(--${avc === "good" ? "win" : avc === "warn" ? "warn" : "loss"})">${esc(av)}</div></div>
      <div class="kpi"><div class="k">Calidad de los datos</div><div class="v">${esc(c.quality)} · ${c.games_used} partidos</div></div>
      <div class="kpi"><div class="k">Confianza del modelo</div><div class="v">${val ? (val.validated ? "Validado" : "En validación") : "—"}</div><div class="muted small">${esc(val?.verdict || "")}</div></div></div>`;
    if (c.injury?.status) html += `<div class="notice">${esc(c.injury.status)}${c.injury.detail ? ` — ${esc(c.injury.detail)}` : ""}</div>`;
  }
  const canAdd = pk?.line != null && age(c.start_time) < 0, addTxt = () => (picked().some(samePick(c, stat, pk.line)) ? "Quitar de tu parlay" : "Añadir a tu parlay");
  if (canAdd) html += `<button class="btn bsk-add" type="button"><img src="img/cesta.webp" alt=""><span>${addTxt()}</span></button>`;
  if (c.league === "nba") html += pregameDetail(c,stat,pk);
  if (d) html += `<h2>Distribución de resultados posibles</h2>${distChart(d.distribution, pk.line)}
      <p class="muted small">Área a la derecha de la línea = probabilidad de superar el objetivo (antes de calibrar).</p>`; // va antes de las barras: como ellas cargan después, la empujaban hacia abajo
  html += `<h2>Desempeño en cada estadística</h2><div id="perf"><p class="muted small">Cargando…</p></div>`;
  if (d) {
    html += `<h2>Por qué fue seleccionado</h2><div class="explain">${esc(d.explanation)}</div>
      ${d.positives.length || d.negatives.length ? `<h2>Factores</h2><div class="factors">${d.positives.map((x) => `<div class="factor pos">${esc(x)}</div>`).join("")}${d.negatives.map((x) => `<div class="factor neg">${esc(x)}</div>`).join("")}</div>` : ""}
      <h2>Contra ${esc(c.opp.abbr)}</h2>${d.vs_opp.length ? `<table class="t"><tr><th>Fecha</th><th>${esc(LABEL[stat])}</th></tr>${d.vs_opp.map((g) => `<tr><td>${g.date}</td><td>${num(g.value)}</td></tr>`).join("")}</table>` : `<p class="muted">Sin enfrentamientos recientes en los datos.</p>`}`;
  }
  const stats = Object.entries(c.stats || {});
  if (stats.length) html += `<h2>Todas las estadísticas</h2><table class="t"><tr><th>Estadística</th><th>Proy.</th><th>Línea</th><th>Prob.</th><th></th></tr>
    ${stats.map(([s, v]) => `<tr><td>${esc(LABEL[s])}</td><td>${num(v.proj)}</td><td>${v.line}+</td><td>${pct(v.p)}</td><td class="small muted">${v.validated ? "" : "en validación"}</td></tr>`).join("")}</table>
    <h2>Probabilidad por línea (${esc(LABEL[stat])})</h2><div class="stat-grid">${Object.entries(pk?.lines || {}).map(([L, p]) => `<div class="kpi"><div class="k">${L}+ ${(pk.kalshi_lines || []).includes(+L) ? "· Kalshi" : ""}</div><div class="v">${pct(p)}</div></div>`).join("")}</div>`;
  if (c.pregame?.scenarios?.[stat]) html += `<h2>Regularidad por línea</h2><table class="t"><tr><th>Línea</th><th>Últ. 10</th><th>Peor fallo</th><th>Base</th><th>Con límite</th></tr>${Object.entries(c.pregame.scenarios[stat]).map(([L,q])=>`<tr><td>${esc(L)}+</td><td>${q.hits ?? "—"}/10</td><td>${num(q.worst_miss)}</td><td>${pct(q.base_p ?? pk?.lines?.[L])}</td><td>${pct(q.cap_p)}</td></tr>`).join("")}</table>`;
  const k = pk?.kalshi || {};
  html += books(c, k) + (k.found ? `<p class="muted small">Kalshi: mercado ${esc(k.ticker)} · ${esc({ active: "activo", open: "abierto", closed: "cerrado", settled: "liquidado" }[k.status] || k.status)}. Verificado: jugador, equipo, fecha, estadística y línea.${k.market_p == null ? "" : ` El precio de Kalshi (${pct(k.market_p)}) es solo informativo: no cambia la probabilidad del motor.${k.edge < 0 ? " Precio caro: Kalshi cobra más de lo que el motor calcula, así que aunque acierte puede no compensar a la larga." : ""}`}</p>`
    : `<p class="muted small">Kalshi: mercado no encontrado (${esc(k.reason || "sin mercado")}).</p>`);
  html += `<p class="muted small" style="margin-top:14px">Fuentes: ESPN (box scores, lesiones, plantillas)${c.league === "nfl" ? ", nflverse (snaps, oportunidades, parte oficial NFL)" : ""}, Kalshi (mercado y precio, solo informativo). Actualizado ${dayTime(state.today?.updated_at)}.</p>`;
  $("#sheet-body").innerHTML = html;
  glass($("#sheet-body"), c.team.color);
  if (canAdd) $(".bsk-add").onclick = (e) => { if (picked().some(samePick(c, stat, pk.line))) dropPick(pid); else addPick(c, stat, pk); state.redraw = true; e.currentTarget.lastElementChild.textContent = addTxt(); };
  $("#sheet").style.setProperty("--tint", HEX.test(c.team.color || "") ? lift(c.team.color) : "");
  // cada gráfica suena con sus propios datos al abrir el detalle y al tocarla
  $("#sheet-body").querySelectorAll("svg.chart[data-sound]").forEach((el, i) => {
    const play = (d) => sonify(el.dataset.sound, el.dataset.vals.split(",").map(Number), d);
    play(0.3 + i * 1.3);
    el.addEventListener("click", (e) => { // al tocar una barra suena su nota; fuera de las barras, toda la gráfica
      if (el.dataset.dragged) { delete el.dataset.dragged; return; } // se estaba moviendo la línea
      const b = e.target.closest("[data-v]");
      if (b) sonify(el.dataset.sound, [+b.dataset.v]); else play(0);
    });
  });
  chartDrag($("#sheet-body"));
  state.bsk = false; state.openPid = pid; state.openLine = easy || null; state.perfStat = stat; state.perfN = 10; perf(pid);
  openSheet();
}

function openSheet() {
  const sheet = $("#sheet"), bd = $("#backdrop");
  sheet.hidden = bd.hidden = false;
  sheet.scrollTop = 0;
  requestAnimationFrame(() => { sheet.classList.add("open"); bd.classList.add("open"); document.body.classList.add("sheet-open"); });
  openPanel(sheet, $("#sheet-body"));
  history_push();
}

function closeDetail() {
  state.openPid = null;
  state.bsk = false;
  if (state.redraw) { state.redraw = false; if (["home", "nba", "nfl"].includes(document.body.dataset.tab)) route(false); } // la cesta y sus marcas, al día
  const sheet = $("#sheet"), bd = $("#backdrop");
  if (sheet.classList.contains("open")) closePanel(sheet);
  sheet.classList.remove("open"); bd.classList.remove("open"); document.body.classList.remove("sheet-open");
  setTimeout(() => { sheet.hidden = bd.hidden = true; }, 380);
}
function history_push() { if (location.hash.indexOf("?d") < 0) window.history.pushState({ sheet: 1 }, "", location.hash + "?d"); }
addEventListener("popstate", () => { if ($("#sheet").classList.contains("open")) closeDetail(); });

// Desempeño: últimos 10 partidos reales en cada estadística analizada y, si juega ahora, lo que lleva en vivo
async function perf(pid) {
  if (!$("#sheet").classList.contains("open")) await new Promise((r) => setTimeout(r, 420)); // primero se abre el panel; su gráfica se prepara después
  const old = state.kept?.player_id === pid;
  if (old) await getRoster(); else if (!state.form) state.form = await load("form.json");
  const k = old && state.kept ? keptData(state.kept) : null;
  if (k && state.openPid === pid && $("#kept-now")) $("#kept-now").innerHTML = keptNow(state.kept, state.kept.day); // al día con los números de abajo
  const el = $("#perf"), c = k ? k.c : [...(state.today?.top || []), ...(state.today?.others || []), ...(state.players?.players || [])].find((x) => x.player_id === pid);
  if (!el || !c || state.openPid !== pid) return;
  const f = k ? k.f : state.form?.players?.[pid], L = k ? liveBox(k.c.day)?.[pid] : state.live?.box?.[pid];
  if (k && !state.roster?.players) { // no llegó la lista: se ve lo que hay y se vuelve a intentar mientras la ficha siga abierta
    el.innerHTML = `${L ? liveWindow(c, L) : ""}<p class="muted small">Cargando sus últimos partidos…</p>`;
    setTimeout(() => { if (state.openPid === pid && state.kept) perf(pid); }, 6000);
    return;
  }
  if (!f?.games?.length) { el.innerHTML = `<p class="muted small">Sin partidos recientes en los datos.</p>`; return; }
  const stats = Object.entries(c.stats || {}).filter(([s]) => f.v?.[s]);
  if (!stats.find(([s]) => s === state.perfStat)) state.perfStat = (stats.find(([s]) => s === (c.stat || c.best)) || stats[0] || [])[0];
  // botones de estadística: al tocar uno se ven sus últimos 5 y 10 partidos
  let html = `<div class="perf-tabs">${stats.map(([s]) => `<button type="button" class="chip${s === state.perfStat ? " on" : ""}" data-perf="${esc(s)}">${esc(LABEL[s] || s)}</button>`).join("")}</div>`;
  const N = state.perfN || 10; // por defecto, los últimos 10
  html += `<div class="perf-tabs">${[10, 5].map((n) => `<button type="button" class="chip${n === N ? " on" : ""}" data-perfn="${n}">Últimos ${n}</button>`).join("")}</div>`;
  html += L ? liveWindow(c, L) : "";
  const own = c.stats?.[state.perfStat], v = !k && own && state.openLine?.player_id === pid && state.openLine.stat === state.perfStat ? { ...own, line: state.openLine.line } : own, vals = f.v?.[state.perfStat];
  if (v && vals) {
    const all = f.games.map((g, i) => ({ opp: g.opp, logo: teamLogo(c.league, g.opp), date: g.date ? `${+g.date.slice(8)}/${+g.date.slice(5, 7)}` : "",
      value: vals[i] ?? 0, hit: (vals[i] ?? 0) >= v.line }));
    const rate = (arr) => (arr.length ? arr.filter((x) => x.hit).length / arr.length : null);
    const vsOpp = all.filter((x) => x.opp === c.opp?.abbr);
    const pill = (k, r, nn) => `<span class="hr ${r == null ? "" : r >= 0.6 ? "good" : r < 0.5 ? "bad" : "mid"}"><b>${k}</b> ${r == null ? "—" : pct(r)}${nn ? ` <small>${nn}</small>` : ""}</span>`;
    html += `<div class="hrs">${pill("L5", rate(all.slice(-5)))}${pill("L10", rate(all))}${c.opp ? pill(`vs ${esc(c.opp.abbr)}`, rate(vsOpp), vsOpp.length ? `(${vsOpp.length})` : "") : ""}</div>${v.mean ? `<p class="muted small">Sin jugada elegida: la línea es su media.</p>` : ""}`;
    const live = L?.v?.[state.perfStat] != null && !(k && f.games.at(-1).date === c.day) ? [{ opp: "VIVO", value: L.v[state.perfStat], hit: L.v[state.perfStat] >= v.line, live: true }] : [];
    for (const n of [N]) {
      const g = all.slice(-n), avg = g.length ? g.reduce((a, x) => a + x.value, 0) / g.length : null, hits = g.filter((x) => x.hit).length;
      html += `<div class="perf"><div class="perf-h"><b>Últimos ${g.length} partidos · ${esc(LABEL[state.perfStat] || state.perfStat)} ${v.line}+</b>
        <span class="muted small">superó ${hits} de ${g.length} · media ${num(avg)}${v.proj != null ? ` · proy. ${num(v.proj)}` : ""}</span></div>${barChart([...g, ...live], v.line, avg, v.proj, v.lines || {}, `${pid}|${state.perfStat}${k ? `|${v.line}` : ""}`, v)}</div>`;
    }
  }
  el.innerHTML = html + (k ? recent(k.g) : "");
  chartDrag(el); reveal(el);
  const ch = el.querySelector('svg.chart[data-sound="bars"]'); // dominó: cada barra suena al caer y al final, un remate
  if (ch) { const v = ch.dataset.vals.split(",").map(Number); sonify("bars", v, 0); chime((v.length * DOMINO + 350) / 1000); }
  el.querySelectorAll("[data-perf]").forEach((b) => b.addEventListener("click", () => { state.perfStat = b.dataset.perf; perf(pid); }));
  el.querySelectorAll("[data-perfn]").forEach((b) => b.addEventListener("click", () => { state.perfN = +b.dataset.perfn; perf(pid); }));
}
const DOMINO = 110; // ms por barra en el sonido (las barras se escalonan en app.css; igual que el intervalo de notas de la voz "bars")
function liveWindow(c, L) {
  const rows = Object.entries(c.stats || {}).map(([s, v]) => {
    const x = L.v?.[s] ?? 0, w = Math.min(100, (x / v.line) * 100);
    return `<div class="lv-row"><span>${esc(LABEL[s] || s)}</span><div class="lv-bar"><i class="${x >= v.line ? "ok" : ""}" style="width:${w.toFixed(0)}%"></i></div><b>${num(x)} / ${v.line}+</b></div>`;
  }).join("");
  return `<div class="live-win"><div class="live-h"><span class="live-dot"></span>${L.state === "in" ? "EN VIVO" : "FINAL"}${L.detail ? ` · ${esc(L.detail)}` : ""}${L.min != null ? ` · ${num(L.min)} min` : ""}</div>${rows}</div>`;
}

// Gráfica de partidos, minimalista. La línea discontinua (objetivo) se puede arrastrar: se ajusta a cada línea que el motor
// analizó y muestra su probabilidad real del modelo y cuántos de estos partidos la superó.
// logo del rival (ESPN) a partir de su abreviatura; en la NFL, WAS y LA se llaman wsh y lar en ESPN
const teamLogo = (league, abbr) => (abbr ? (league === "nfl"
  ? `https://a.espncdn.com/i/teamlogos/nfl/500-dark/${({ WAS: "wsh", LA: "lar" })[abbr] || abbr.toLowerCase()}.png`
  : `https://a.espncdn.com/i/teamlogos/nba/500-dark/scoreboard/${abbr.toLowerCase()}.png`) : null);
function barChart(games, line, avg, proj, lines = {}, key = "", st = null) {
  const W = 340, H = 176, pad = 28, padL = 46, top = 26, n = games.length || 1; // padL: hueco a la izquierda para la llama
  const max = Math.max(line, proj || 0, ...games.map((g) => g.value), ...Object.keys(lines).map(Number)) * 1.1 || 1;
  const y = (v) => H - pad - (v / max) * (H - pad - top);
  const bw = (W - padL - pad) / n;
  const bars = games.map((g, i) => {
    // mismo estilo que la distribución: columnas juntas; el verde del botón de Kalshi si superó la línea, rojo si no
    const gap = 1, x = padL + i * bw + gap / 2, h = H - pad - y(g.value), bh = Math.max(h, 1.5), w = Math.max(bw - gap, 1);
    const fill = `url(#g-${g.live ? "live" : g.hit ? "hit" : "low"})`, inside = bh > 18;
    return `<rect class="b" x="${x}" y="${y(g.value)}" width="${w}" height="${bh}" rx="1.5" fill="${fill}" style="--i:${i}"/>
      <rect class="hit" x="${padL + i * bw}" y="0" width="${bw}" height="${H}" data-v="${(g.value / max).toFixed(3)}"/>
      <text class="${inside ? `val in${g.hit && !g.live ? " over" : ""}` : "val"}" style="--i:${i}" x="${x + w / 2}" y="${inside ? y(g.value) + 12 : y(g.value) - 4}" text-anchor="middle">${num(g.value, 0)}</text>
      ${g.logo ? `<image class="tlogo" href="${esc(g.logo)}" x="${x + w / 2 - 8}" y="${H - 22}" width="16" height="16"><title>${esc(g.opp)}</title></image>`
        : `<text class="lbl" x="${x + w / 2}" y="${H - 10}" text-anchor="middle">${esc(g.opp)}</text>`}
      ${g.date ? `<text class="dt" x="${x + w / 2}" y="${H - 1}" text-anchor="middle">${esc(g.date)}</text>` : ""}`;
  }).join("");
  const past = games.filter((g) => !g.live).map((g) => g.value), step = max > 80 ? 5 : 1;
  if (past.length) line = Math.max(step, Math.floor(Math.min(...past) / step) * step); // empieza en su resultado mínimo
  const ty = y(line - 0.5), p0 = (key && probFor(key, st)?.(line)) ?? lines[String(line)];
  return `<svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="Últimos partidos frente al objetivo" data-sound="bars" data-vals="${games.map((g) => (g.value / max).toFixed(3)).join(",")}"
    data-max="${max}" data-line="${line}" data-key="${esc(key)}" data-lines='${esc(JSON.stringify(lines))}' data-past="${past.join(",")}">

    <line class="base" x1="${padL}" x2="${W - pad}" y1="${H - pad}" y2="${H - pad}"/>${bars}
    <text class="tgt-v" x="${pad}" y="13" data-unit="${esc(LABEL[key.split("|")[1]] || "")}">${line}+ ${esc(LABEL[key.split("|")[1]] || "")}</text>
    ${avg != null ? `<line class="avg" x1="${padL}" x2="${W - pad}" y1="${y(avg)}" y2="${y(avg)}"/>` : ""}
    <g class="tgt-g" transform="translate(0 ${ty})"><line class="tgt" x1="${pad + 12}" x2="${W - pad}" y1="0" y2="0" style="stroke:${probColor(p0)}"/>
      <g transform="translate(${pad - 4} 0) scale(.78)"><g class="flame"><path class="flame-b" d="${FLAME}" style="fill:${probColor(p0)}"/><path class="flame-c" d="${FLAME}" transform="translate(0 5) scale(.55)"/></g>
      <text class="tgt-t" x="0" y="6" text-anchor="middle">${p0 != null ? pct0(p0) : "—"}</text></g>
      <circle class="knob" cx="${W - pad}" cy="0" r="4.5" style="fill:${probColor(p0)}"/></g></svg>`;
}
// probabilidad del modelo para cualquier línea: 20 000 simulaciones del propio motor (mismos parámetros) + calibración;
// en las líneas que analizó el servidor se usa su número exacto
const PROB = new Map();
function probFor(key, st) {
  if (PROB.has(key)) return PROB.get(key);
  let fn = null;
  if (st?.math) {
    const m = st.math, draw = sampler(m), xs = new Float64Array(20000);
    for (let i = 0; i < xs.length; i++) xs[i] = draw();
    xs.sort();
    const atLeast = (t) => { let lo = 0, hi = xs.length; while (lo < hi) { const mid = (lo + hi) >> 1; xs[mid] < t ? (lo = mid + 1) : (hi = mid); } return (xs.length - lo) / xs.length; };
    fn = (L) => st.lines?.[String(L)] ?? platt(atLeast(m.model === "yards" ? L - 0.5 : L), calAB(m));
  } else if (st?.lines) fn = (L) => st.lines[String(L)] ?? null;
  PROB.set(key, fn); return fn;
}
const pct0 = (p) => `${Math.round(p * 100)}%`;
const FLAME = "M0 -24 C 5 -15 15 -8 15 4 C 15 12 8 17 0 17 C -8 17 -15 12 -15 4 C -15 -6 -7 -11 -3 -17 C -2 -12 0 -9 2 -8 C 1 -14 0 -19 0 -24 Z"; // llama de vela
const probColor = (p) => p == null ? "#8a8f98" : `hsl(${Math.round(Math.max(0, Math.min(1, p ?? 0)) * 120)}, 72%, 40%)`; // rojo (improbable) → verde (probable)
// arrastrar la línea objetivo de cada gráfica (dedo o ratón)
function chartDrag(root) {
  root.querySelectorAll("svg.chart[data-lines]").forEach((svg) => {
    if (svg.dataset.drag) return; svg.dataset.drag = "1";
    const lines = JSON.parse(svg.dataset.lines || "{}"), max = +svg.dataset.max;
    const g = svg.querySelector(".tgt-g"), t = g.querySelector(".tgt-t"), ln = g.querySelector(".tgt"), fl = g.querySelector(".flame-b"), fn = PROB.get(svg.dataset.key);
    const H = 176, pad = 28, top = 26, y = (v) => H - pad - (v / max) * (H - pad - top), step = max > 80 ? 5 : 1; // mismas medidas que barChart
    let on = false;
    const move = (e) => {
      const pt = svg.createSVGPoint(); pt.x = e.clientX; pt.y = e.clientY;
      const v = ((H - pad - pt.matrixTransform(svg.getScreenCTM().inverse()).y) / (H - pad - top)) * max;
      const L = Math.min(Math.floor(max / step) * step, Math.max(step, Math.round(v / step) * step)); // de abajo a arriba, líneas enteras
      const p = fn ? fn(L) : lines[String(L)] ?? null;
      g.setAttribute("transform", `translate(0 ${y(L - 0.5)})`); t.textContent = p != null ? pct0(p) : "—"; ln.style.stroke = fl.style.fill = g.querySelector(".knob").style.fill = probColor(p);
      const tv = svg.querySelector(".tgt-v"); tv.textContent = tr(`${L}+ ${tv.dataset.unit}`); // cantidad en la que está la línea svg.dataset.dragged = "1";
    };
    svg.addEventListener("pointerdown", (e) => { on = true; svg.setPointerCapture(e.pointerId); move(e); e.stopPropagation(); });
    svg.addEventListener("pointermove", (e) => { if (on) move(e); });
    for (const ev of ["pointerup", "pointercancel"]) svg.addEventListener(ev, () => { on = false; });
  });
}

function distChart(dist, line) {
  if (!dist?.p?.length) return "";
  const W = 340, H = 120, pad = 14, n = dist.p.length;
  const max = Math.max(...dist.p) || 1, bw = (W - 2 * pad) / n;
  const bars = dist.p.map((p, i) => {
    const v = dist.start[i], h = (p / max) * (H - 2 * pad - 12);
    const over = v >= line - 0.5; // turquesa si supera la línea; violeta apagado si no
    return `<rect class="b" x="${pad + i * bw}" y="${H - pad - 12 - h}" width="${Math.max(bw - 1, 1)}" height="${h}" rx="1.5" fill="url(#g-${over ? "over" : "under"})" style="--i:${i / 3}"/>
      <rect class="hit" x="${pad + i * bw}" y="0" width="${bw}" height="${H}" data-v="${(p / max).toFixed(3)}" data-tip="${esc(`${num(v, 0)}${dist.step > 1 ? `–${num(v + dist.step - 1, 0)}` : ""}: ${(p * 100).toFixed(1)} % de las simulaciones${over ? " · supera la línea" : ""}`)}"/>`;
  }).join("");
  const xl = pad + ((line - 0.5 - dist.start[0]) / dist.step) * bw;
  const ticks = [0, 0.25, 0.5, 0.75, 1].map((f) => { const i = Math.min(n - 1, Math.round(f * (n - 1))); return `<text class="lbl" x="${pad + i * bw}" y="${H - 1}">${num(dist.start[i], 0)}</text>`; }).join("");
  return `<svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="Distribución de resultados" data-sound="dist" data-vals="${dist.p.map((p) => (p / max).toFixed(3)).join(",")}">${bars}${ticks}
    <line class="tgt" x1="${xl}" x2="${xl}" y1="${pad - 4}" y2="${H - pad - 12}"/></svg>`;
}

const skeleton = (n) => `<div class="cards">${'<div class="skeleton"></div>'.repeat(n)}</div>`;

// ---------------------------------------------------------------- eventos
let deferredInstall = null;
addEventListener("beforeinstallprompt", (e) => { e.preventDefault(); deferredInstall = e; });

// Ventanas de cristal: cada una con el tinte de su equipo y su propio ritmo; solo se animan las visibles.
// Al tocarlas no se mueven: solo suena el cristal.
const WIN = ".card,.row-item,.coverage,.kpi,.factor,.explain,.empty,.toggle";
const HEX = /^#[0-9a-f]{6}$/i; // el color viene de ESPN: solo se acepta un hex limpio dentro del style
const seen = new IntersectionObserver((es) => es.forEach((e) => e.target.classList.toggle("vis", e.isIntersecting)));
function glass(root, tint) {
  root.querySelectorAll(WIN).forEach((el) => {
    el.classList.add("glass");
    const t = el.dataset.tint || tint;
    if (HEX.test(t || "")) el.style.setProperty("--tint", lift(t));
    el.style.setProperty("--d", `${(-Math.random() * 8).toFixed(2)}s`);
    seen.observe(el);
    el.addEventListener("click", clink); // click y no pointerdown: así no suena al desplazar la lista
  });
  wave(root); deck();
}

// Sonido de cristal sintetizado (sin archivos): parciales inarmónicos que se apagan rápido, como una copa.
function clink() {
  try {
    const audio = ac(); if (!audio) return;
    const t = audio.currentTime + 0.01, f = 1300 + Math.random() * 300, out = audio.createGain();
    out.gain.value = 0.3;
    out.connect(audio.destination);
    // modos de vibración de una copa de cristal (frecuencia relativa, volumen, duración en s)
    [[1, 1, 1.6], [2.32, 0.45, 1.0], [4.25, 0.25, 0.6], [6.63, 0.12, 0.35]].forEach(([r, v, d]) => {
      const o = audio.createOscillator(), g = audio.createGain();
      o.frequency.value = f * r;
      g.gain.setValueAtTime(0, t);
      g.gain.linearRampToValueAtTime(v, t + 0.004);
      g.gain.exponentialRampToValueAtTime(0.0001, t + d);
      o.connect(g).connect(out);
      o.start(t); o.stop(t + d + 0.05);
    });
  } catch (e) { /* sin audio en este dispositivo: la app sigue igual */ }
}

function bind(root) {
  root.querySelectorAll("[data-worth-view]").forEach((b) => b.addEventListener("click", () => { state.worth = !!b.dataset.worthView; route(false); refresh(); }));
  root.querySelectorAll("[data-bp]").forEach((b) => b.addEventListener("click", () => { state.brainP = +b.dataset.bp; route(false); }));
  root.querySelectorAll("[data-lang]").forEach((b) => b.addEventListener("click", () => setLang(b.dataset.lang)));
  root.querySelector("[data-spk]")?.addEventListener("click", (e) => {
    const on = localStorage.getItem("battle-music") === "0"; // se invierte
    localStorage.setItem("battle-music", on ? "1" : "0"); battle(on);
    e.currentTarget.outerHTML = speaker(on); bind(root.querySelector(".h-spk") || root);
  });
  // onclick y no addEventListener: la bocina vuelve a enlazar esta fila al cambiar
  root.querySelectorAll("[data-basket]").forEach((b) => { b.onclick = () => openBasket(); });
  holdToDrag(root, (el, ok) => { const id = el.dataset.open || el.dataset.player, c = ok && [...(el.dataset.worth != null ? state.today.value : []), ...state.today.top, ...(state.today.others || []), ...(state.players?.players || [])].find((x) => x.player_id === id); if (c) addPick(c, c.stat || c.best, c.pick || c.stats[c.best]); route(false); });
  root.querySelector("[data-battle]")?.addEventListener("click", () => {
    localStorage.setItem("battle-music", localStorage.getItem("battle-music") === "0" ? "1" : "0"); route(false);
  });
  root.querySelectorAll("[data-open]").forEach((el) => el.addEventListener("click", (e) => {
    if (e.target.closest("[data-stop]")) return; // el botón de Kalshi abre Kalshi, no el panel
    openDetail(el.dataset.open, el.dataset.stat, el.dataset.line);
  }));
  glass(root);
  root.querySelectorAll("[data-any]").forEach((el) => el.addEventListener("click", () => { const r = state.roster.players.find((c) => c.id === el.dataset.any); plainDetail({ player_id: r.id, name: r.name, headshot: r.headshot, pos: r.pos, ...teamOf(r.league, r.team) }); }));
  root.querySelectorAll("[data-player]").forEach((el) => el.addEventListener("click", () => openDetail(el.dataset.player)));
  root.querySelectorAll("[data-game]").forEach((el) => el.addEventListener("click", () => {
    const lg = el.dataset.lg; state.filter[lg] = { ...(state.filter[lg] || { q: "" }), game: el.dataset.game }; route(false);
  }));
  root.querySelectorAll("[data-search]").forEach((el) => el.addEventListener("input", () => {
    const lg = el.dataset.search; state.filter[lg] = { ...(state.filter[lg] || { game: "" }), q: el.value };
    route(false);
  }));
  root.querySelectorAll("[data-install]").forEach((el) => el.addEventListener("click", async () => { await deferredInstall?.prompt(); deferredInstall = null; route(false); }));
  root.querySelectorAll("[data-hide-install]").forEach((el) => el.addEventListener("click", (e) => { e.stopPropagation(); localStorage.setItem("install-hidden", "1"); route(false); }));
}

$("#sheet-close").addEventListener("click", () => window.history.back());
$("#backdrop").addEventListener("click", () => window.history.back());
addEventListener("keydown", (e) => { if (e.key === "Escape" && $("#sheet").classList.contains("open")) window.history.back(); });
$("#settings-btn").addEventListener("click", () => { location.hash = "#/settings"; });
const viewKey = () => location.hash.replace(/^#\/?/, "").replace("?d", "").split("/")[0];
let shown = viewKey();
addEventListener("hashchange", () => {
  if (location.hash.includes("?d")) return;
  closeDetail();
  if (viewKey() !== shown) { shown = viewKey(); refresh(); swap($("#view"), () => { scrollTo(0, 0); route(); }); } // solo si cambias de sección
});
// Bloqueo de zoom en iOS (Safari ignora user-scalable=no fuera de la app instalada)
["gesturestart", "gesturechange"].forEach((ev) => document.addEventListener(ev, (e) => e.preventDefault(), { passive: false }));
document.addEventListener("touchmove", (e) => { if (e.scale && e.scale !== 1) e.preventDefault(); }, { passive: false });

// Actualización constante: los datos se refrescan cada 10 s y la app busca una versión nueva cada 5 min; si la hay, se
// recarga sola (salvo con el detalle abierto, para no cortar lo que se está mirando).
if ("serviceWorker" in navigator) navigator.serviceWorker.register("sw.js").then((reg) => {
  setInterval(() => reg.update().catch(() => {}), 5 * 60000);
  let had = !!navigator.serviceWorker.controller, waiting = false;
  const reload = () => { if ($("#sheet").classList.contains("open")) { waiting = true; return; } location.reload(); };
  navigator.serviceWorker.addEventListener("controllerchange", () => { if (had) reload(); had = true; });
  addEventListener("popstate", () => { if (waiting) setTimeout(reload, 400); });
}).catch(() => {});
route();
refresh().then(() => { if (location.search === "?cesta") { history.replaceState(null, "", location.pathname); openBasket(); } }); // abierta desde un aviso
navigator.serviceWorker?.addEventListener("message", (e) => { if (e.data === "cesta") openBasket(); });
setInterval(refresh, 10_000); // cada 10 s: solo descarga today.json (pequeño) salvo que haya análisis nuevo
document.addEventListener("visibilitychange", () => { if (!document.hidden) refresh(); });
