// Pestaña "Trabajo": una figura (hombre de malla de rodillas con un cerebro detrás) recoge con las dos manos cada dato real que analiza y lo lleva hasta el cerebro (y la foto y los logos
// reales del jugador) y repite en vivo, jugador por jugador, los cálculos REALES del último
// análisis del servidor. Usa los parámetros exactos que publica el servidor (stats[s].math) y las mismas fórmulas
// que el motor de Python (nba_model.simulate / nfl_model.samples): 20 000 simulaciones por jugador, en el teléfono.
// No cambia ninguna probabilidad: muestra la del servidor y la recalculada aquí, una al lado de la otra.

import { LOC, tr } from "./i18n.js";
const N_SIMS = 20000;
const W = { run: 0, hits: {} }; // estado de la ejecución visible (una a la vez)

export function work(state, h) {
  const t = state.today, pl = state.players?.players;
  if (!t || !pl) return `<h1>Trabajo</h1><div class="empty">Esperando el análisis del servidor para poder repetir sus cálculos.</div>`;
  if (!queue(state).length) return `<h1>Trabajo</h1><div class="empty">El servidor aún no ha publicado los cálculos detallados.
    Aparecerán solos tras su próximo análisis (en pocos minutos).</div>`;
  requestAnimationFrame(() => start(state, h));
  return `<h1>Trabajo</h1>
  <p class="sub">El motor repite aquí, en vivo, los cálculos reales del análisis publicado ${h.ago(t.updated_at)}: los mismos
  datos, los mismos parámetros y 20 000 simulaciones por jugador. Primero el Top 5, después por hora de partido.</p>
  <section class="bot" id="bot">
    <canvas id="bot-canvas" aria-hidden="true"></canvas>

  </section>
  <div class="bot-now"><span id="bot-now">Iniciando…</span><button class="snd" id="snd" type="button" aria-pressed="false">🔈 Sonido</button></div>
  <div class="bot-stats" id="bot-stats"></div>
  <figure class="wchart wide"><figcaption>Distribución de las 20 000 simulaciones</figcaption>
    <canvas class="bot-hist" id="bot-hist" data-snd="hist" aria-label="Distribución simulada"></canvas></figure>
  <div class="charts">
    <figure class="wchart"><figcaption>Convergencia de p</figcaption><canvas id="c-conv" data-snd="conv"></canvas></figure>
    <figure class="wchart"><figcaption>Probabilidad por línea</figcaption><canvas id="c-lines" data-snd="lines"></canvas></figure>
    <figure class="wchart"><figcaption id="c-in-t">Minutos esperados</figcaption><canvas id="c-in" data-snd="in"></canvas></figure>
    <figure class="wchart" id="c-adj-f"><figcaption>Ajustes del partido</figcaption><canvas id="c-adj" data-snd="adj"></canvas></figure>
    <figure class="wchart"><figcaption>Proyección vs línea</figcaption><canvas id="c-proj" data-snd="proj"></canvas></figure>
    <figure class="wchart"><figcaption>Calibración (Platt)</figcaption><canvas id="c-cal" data-snd="cal"></canvas></figure>
    <figure class="wchart wide"><figcaption>Todas sus estadísticas (p del servidor)</figcaption><canvas id="c-all" data-snd="all"></canvas></figure>
  </div>
  <pre class="term" id="term" aria-live="off"></pre>`;
}

// ------------------------------------------------------------------ cola de trabajo (prioridad real)
function queue(state) {
  const top = (state.today.top || []).map((c) => c.player_id);
  const rows = state.players.players.filter((p) => p.stats && Object.values(p.stats).some((s) => s.math));
  const rank = (p) => (top.includes(p.player_id) ? top.indexOf(p.player_id) : 99);
  return rows.sort((a, b) => rank(a) - rank(b) || String(a.start_time).localeCompare(String(b.start_time)));
}
function mainStat(p, state) {
  const inTop = (state.today.top || []).find((c) => c.player_id === p.player_id);
  if (inTop && p.stats[inTop.stat]?.math) return inTop.stat;
  if (p.best && p.stats[p.best]?.math) return p.best;
  return Object.entries(p.stats).filter(([, s]) => s.math).sort((a, b) => b[1].p - a[1].p)[0][0];
}

// ------------------------------------------------------------------ simulación (mismas fórmulas que el servidor)
const U = () => Math.random() || 1e-12;
const normal = () => Math.sqrt(-2 * Math.log(U())) * Math.cos(2 * Math.PI * Math.random());
function gammaRV(k, scale) { // Marsaglia-Tsang
  if (k < 1) return gammaRV(k + 1, scale) * Math.pow(U(), 1 / k);
  const d = k - 1 / 3, c = 1 / Math.sqrt(9 * d);
  for (;;) {
    let x, v;
    do { x = normal(); v = 1 + c * x; } while (v <= 0);
    v = v * v * v; const u = U();
    if (u < 1 - 0.0331 * x ** 4 || Math.log(u) < 0.5 * x * x + d * (1 - v + Math.log(v))) return d * v * scale;
  }
}
function poisson(lam) { // Knuth por tramos de 30 (exacto también con medias grandes)
  let n = 0;
  while (lam > 0) {
    const l = Math.min(lam, 30), L = Math.exp(-l); let p = 1, k = -1;
    do { k++; p *= U(); } while (p > L);
    n += k; lam -= l;
  }
  return n;
}
const negbin = (k, mu) => (k >= 1e5 ? poisson(mu) : poisson(gammaRV(k, mu / k)));
function binom(n, p) { let x = 0; for (let i = 0; i < n; i++) x += Math.random() < p; return x; }

export function sampler(m) {
  if (m.model === "nba") return () => negbin(m.k, Math.max(m.rate * Math.min(48, Math.max(0, m.min + m.min_sd * normal())), 1e-9));
  if (m.model === "td" || m.model === "anytd") return () => poisson(m.proj);
  if (m.model === "count") return () => negbin(m.opp_k, m.opp_mu);
  if (m.model === "rec") return () => binom(negbin(m.opp_k, m.opp_mu), Math.min(1, Math.max(0, m.eff)));
  return () => { const n = negbin(m.opp_k, m.opp_mu); return n > 0 ? gammaRV(n * m.alpha, m.eff / m.alpha) : 0; }; // yardas
}
const logit = (p) => Math.log(p / (1 - p));
// calibración del servidor + prudencia aprendida de los resultados reales (m.recal, desplazamiento logit; 0 si no hay)
export const calAB = (m) => [m.platt[0] + (m.recal || 0), m.platt[1]];
export const platt = (p, ab) => 1 / (1 + Math.exp(-(ab[0] + ab[1] * logit(Math.min(Math.max(p, 1e-6), 1 - 1e-6)))));

// ------------------------------------------------------------------ bucle visible
const frame = () => new Promise((r) => requestAnimationFrame(r));
const wait = (ms) => new Promise((r) => setTimeout(r, ms));

function start(state, h) {
  bindTips();
  const term = document.getElementById("term");
  if (!term) return;
  const run = ++W.run;
  const alive = () => run === W.run && term.isConnected;
  Object.assign(W, { hist: null, done: 0, cands: 0, simsTotal: 0, tint: "#39ff9f", chips: [], flash: 0 });
  drawBot(alive);
  const btn = document.getElementById("snd");
  btn.addEventListener("click", () => { SND.on = !SND.on; localStorage.setItem("work-sound", SND.on ? "1" : ""); soundState(btn, alive); });
  SND.on = !!localStorage.getItem("work-sound"); soundState(btn, alive); // el navegador lo activa en el primer toque
  analyzeAll(state, h, term, alive);
}

async function analyzeAll(state, h, term, alive) {
  const f = h.num;
  const say = async (txt, cls = "") => {
    const el = document.createElement("span"); if (cls) el.className = cls;
    term.append(el, "\n");
    for (let i = 0; i < txt.length; i += 3) { if (!alive()) return; el.textContent = txt.slice(0, i + 3); if (i % 12 === 0) await frame(); }
    while (term.childNodes.length > 160) term.firstChild.remove();
    term.scrollTop = term.scrollHeight;
  };
  // cada dato real que se calcula aparece en la ventana y vuela al cerebro
  const step = async (...chips) => { chips.forEach((t) => catchData(t)); await wait(260); };
  for (let i = 0; alive(); i++) {
    const q = queue(state);
    if (!q.length) { await wait(2000); continue; }
    const idx = i % q.length, p = q[idx], round = Math.floor(i / q.length) + 1;
    {
      const s = mainStat(p, state), st = p.stats[s], m = st.math, L = st.line, lab = h.LABEL[s] || s;
      const vs = p.is_home ? "vs" : "@", topN = (state.today.top || []).findIndex((c) => c.player_id === p.player_id && c.stat === s);
      W.tint = bright(p.team.color) ? p.team.color : "#39ff9f"; // colores muy oscuros no se verían sobre el fondo negro
      W.hist = null; const hc = document.getElementById("bot-hist"); if (hc) fit(hc)[0].clearRect(0, 0, hc.width, hc.height);
      setNow(`${p.name} · ${lab} ${L}+ · ${idx + 1}/${q.length}`);
      const pmin = state.today.p_min, ks = Object.keys(st.lines || {}).map(Number).sort((a, b) => a - b);
      W.conv = []; ["c-conv", "c-proj"].forEach(panel);
      W.bg = [`${p.name} · ${p.team.abbr} ${vs} ${p.opp.abbr}`, `${p.league.toUpperCase()} · ${p.position || ""} · calidad ${p.quality}`, `${p.games_used} partidos previos`,
        ...Object.entries(p.stats).map(([k, v]) => `${h.LABEL[k] || k} ${v.line}+  p ${(v.p * 100).toFixed(1)}%  proy ${v.proj}`),
        ...Object.entries(st.lines || {}).map(([l, v]) => `${lab} ${l}+ → ${(v * 100).toFixed(1)}%`),
        ...Object.entries(m).filter(([, v]) => v != null).map(([k2, v]) => `${k2} = ${Array.isArray(v) ? v.join(", ") : v}`),
        st.validation, st.kalshi?.found ? `kalshi ${st.kalshi.ticker}` : `kalshi: ${st.kalshi?.reason || "sin mercado"}`].map(tr); // fondo: solo datos reales del jugador (traducidos antes de recortarlos)
      const sAll = chartAll(p, s, h.LABEL, pmin), sIn = chartIn(m), sAdj = chartAdj(m); chartCal(m, null); chartLines(st, ks, null, 0, pmin, m);
      grow((e) => { chartAll(p, s, h.LABEL, pmin, e); chartIn(m, e); chartAdj(m, e); }, alive); // crecen hasta su valor real
      // simulación real: arranca ya y avanza en tandas pequeñas mientras se explica el cálculo; así las gráficas trabajan
      // todo el rato con los números que se van obteniendo
      const sim = (async () => {
        const draw = sampler(m), thr = m.model === "yards" ? L - 0.5 : L, bin = m.model === "yards" ? 10 : 1;
        document.querySelectorAll(".wchart").forEach((f) => f.classList.add("busy"));
        const counts = new Map(), thrs = ks.map((l) => (m.model === "yards" ? l - 0.5 : l)), lh = ks.map(() => 0); let hits = 0;
        for (let n = 0; n < N_SIMS;) {
          if (!alive()) break;
          for (const end = Math.min(N_SIMS, n + 80); n < end; n++) {
            const x = draw(); if (x >= thr) hits++;
            for (let j = 0; j < thrs.length; j++) if (x >= thrs[j]) lh[j]++;
            const b = Math.floor(x / bin); counts.set(b, (counts.get(b) || 0) + 1);
          }
          W.hist = { counts, bin, line: L, n, hits }; drawHist();
          W.conv.push({ n, p: platt(hits / n, calAB(m)) }); chartConv(st.p); chartLines(st, ks, lh, n, pmin, m);
          chartProj(st, counts, bin); chartCal(m, hits / n); // percentiles y punto de calibración, con las simulaciones hechas hasta ahora
          await frame();
        }
        W.simsTotal = (W.simsTotal || 0) + N_SIMS;
        document.querySelectorAll(".wchart").forEach((f) => f.classList.remove("busy"));
        return { counts, hits, bin };
      })();
      if (SND.on) { sonify("all", sAll); sonify("in", sIn, 0.8); if (sAdj) sonify("adj", sAdj, 1.9); } // cada gráfica suena con sus datos
      catchPic(p.headshot, p.name.split(" ").pop(), "photo"); catchPic(p.team?.logo, p.team?.abbr, "logo"); catchPic(p.opp?.logo, p.opp?.abbr, "logo");
      await say(`\n▸ [${idx + 1}/${q.length}] ${p.name} (${p.team.abbr} ${vs} ${p.opp.abbr}) · ${p.league.toUpperCase()} · ${lab}`, "hd");

      await step(`${p.games_used} partidos`, `calidad ${p.quality}`);
      await say(`  [datos] ${p.games_used} partidos previos · calidad ${p.quality} · ${p.availability === "available" ? "disponible" : p.availability === "pending" ? "pendiente de confirmar" : p.availability}${p.injury?.status ? ` · parte: ${p.injury.status}` : ""}`);
      if (m.model === "nba") {
        await step(`min μ ${f(m.min, 2)}`, `σ ${f(m.min_sd, 2)}`);
        await say(`  [minutos] M ~ Normal(μ=${f(m.min, 2)}, σ=${f(m.min_sd, 2)}) recortada a [0, 48]`);
        await step(`tasa ${f(m.base_rate, 4)}/min`);
        await say(`  [tasa] (n·media_reciente + media_posición·${m.prior_min}) / (n·min_recientes + ${m.prior_min})`);
        await say(`         = (${f(m.n, 1)}·${f(m.ew_stat, 2)} + ${f(m.prior, 4)}·${m.prior_min}) / (${f(m.n, 1)}·${f(m.ew_min, 1)} + ${m.prior_min}) = ${f(m.base_rate, 4)} por minuto`);
        await step(`defensa ×${f(m.f_def, 3)}`, `ritmo ×${f(m.f_pace, 3)}`, `bajas ×${f(m.f_usage, 3)}`);
        await say(`  [ajustes] defensa ${p.opp.abbr} ×${f(m.f_def, 3)} · ritmo ×${f(m.f_pace, 3)} · bajas en su equipo ×${f(m.f_usage, 3)} · ${p.is_home ? "local" : "visitante"} ×${f(m.f_home, 3)}`);
        await say(`         tasa = ${f(m.base_rate, 4)} × ${f(m.f_def * m.f_pace * m.f_usage * m.f_home, 4)} = ${f(m.rate, 4)} por minuto`);
        await say(`  [proyección] ${f(m.rate, 4)} × ${f(m.min, 2)} min = ${f(st.proj, 2)} ${lab}`, "hi");
        await step(`proy ${f(st.proj, 2)}`, `k ${m.k >= 1e5 ? "∞" : f(m.k, 2)}`);
        await say(`  [monte carlo] ${N_SIMS.toLocaleString(LOC)} partidos: minutos ~ Normal → ${lab} | minutos ~ Binomial negativa(k=${m.k >= 1e5 ? "∞, Poisson" : f(m.k, 2)})`);
      } else {
        const opp = { targets: "targets", carries: "acarreos", attempts: "intentos de pase", "targets+carries": "toques (targets + acarreos)" }[m.opp] || m.opp;
        await step(`μ ${f(m.opp_mu, 2)}`);
        await say(`  [oportunidades] ${opp} esperados μ=${f(m.opp_mu, 2)}${m.opp_k ? ` · dispersión k=${m.opp_k >= 1e5 ? "∞" : f(m.opp_k, 2)}` : ""}`);
        await step(m.model === "count" ? `${opp}` : `eff ${f(m.eff, 4)}`);
        await say(m.model === "count" ? `  [tasa] cuenta directa de ${opp}` : `  [eficiencia] ${m.model === "rec" ? "recepción por target" : m.model === "yards" ? "yardas por oportunidad" : "touchdowns por oportunidad"} = ${f(m.eff, 4)}`);
        await step(`proy ${f(st.proj, 2)}`);
        await say(`  [proyección] ${m.model === "count" ? f(m.opp_mu, 2) : `${f(m.opp_mu, 2)} × ${f(m.eff, 4)}`} = ${f(st.proj, 2)} ${lab}`, "hi");
        await step(`20 000 simulaciones`);
        await say(`  [monte carlo] ${N_SIMS.toLocaleString(LOC)} partidos: ${{ td: "TD ~ Poisson(λ)", anytd: "TD ~ Poisson(λ)", count: "N ~ Binomial negativa", rec: "N ~ Binomial negativa → recepciones ~ Binomial(N, eff)", yards: `N ~ Binomial negativa → yardas ~ Gamma(N·${f(m.alpha, 2)}, eff/${f(m.alpha, 2)})` }[m.model]}`);
      }
      const { counts, hits, bin } = await sim; if (!alive()) return;
      const raw = hits / N_SIMS, cal = platt(raw, calAB(m));
      const sCal = chartCal(m, raw), sProj = chartProj(st, counts, bin);
      if (SND.on) {
        const keys = [...counts.keys()].sort((a, b) => a - b);
        sonify("hist", norm(keys.map((b) => counts.get(b)))); sonify("conv", norm(W.conv.map((c) => c.p)), 1.1);
        sonify("lines", ks.map((l) => st.lines[String(l)]), 2.4); sonify("proj", sProj, 3.2); sonify("cal", sCal, 4.4);
      }
      await say(`  [resultado] ${hits.toLocaleString(LOC)} de ${N_SIMS.toLocaleString(LOC)} simulaciones ≥ ${L} → p bruta = ${(raw * 100).toFixed(1)}%`);
      await step(`${hits.toLocaleString(LOC)} ≥ ${L}`, `p ${(cal * 100).toFixed(1)}%`);
      await say(`  [calibración] p = 1 / (1 + e^−(${f(calAB(m)[0], 3)} + ${f(m.platt[1], 3)}·logit ${(raw * 100).toFixed(1)}%)) = ${(cal * 100).toFixed(1)}%`);
      await say(`         servidor: ${(st.p * 100).toFixed(1)}% · aquí: ${(cal * 100).toFixed(1)}% · diferencia ${Math.abs(cal - st.p) * 100 < 1.5 ? "solo por azar de la simulación ✓" : `${(Math.abs(cal - st.p) * 100).toFixed(1)} pts`}`, "ok");
      if (st.ece != null) await step(`ECE ${(st.ece * 100).toFixed(1)}%`);
      await say(`  [validación] ${st.validation}${st.ece != null ? ` · error de calibración ${(st.ece * 100).toFixed(1)}%` : ""}`);
      await step(st.kalshi?.found ? `Kalshi ${L}+ ✓` : "sin Kalshi");
      await say(`  [kalshi] ${st.kalshi?.found ? `${st.kalshi.ticker} · ${{ active: "activo", open: "abierto", closed: "cerrado", settled: "liquidado" }[st.kalshi.status] || st.kalshi.status}` : `sin mercado: ${st.kalshi?.reason || "no encontrado"}`}`);
      const why = st.candidate ? `✓ CANDIDATO (p ≥ ${Math.round(state.today.p_min * 100)}% y modelo validado)`
        : !st.validated ? "✗ descartado: modelo no validado para esta estadística"
        : st.p < state.today.p_min ? `✗ descartado: p ${(st.p * 100).toFixed(1)}% < ${Math.round(state.today.p_min * 100)}%`
        : "✗ descartado: la línea queda demasiado baja frente a la proyección";
      await say(`  [decisión] ${why}${topN >= 0 ? `  ★ TOP 5 · #${topN + 1}` : ""}`, st.candidate ? "ok" : "bad");
      const others = Object.entries(p.stats).filter(([k]) => k !== s).map(([k, v]) => `${h.LABEL[k] || k} ${v.line}+ ${(v.p * 100).toFixed(0)}%`);
      if (others.length) await say(`  [resto] ${others.join(" · ")}`, "dim");
      W.done++; W.cands += st.candidate ? 1 : 0;
      setStats(round);
      await wait(500);
    }
  }
  function setNow(t) { const el = document.getElementById("bot-now"); if (el) el.textContent = t; }
  function setStats(round) {
    const el = document.getElementById("bot-stats");
    if (el) el.innerHTML = `<span><b>${W.done}</b> jugadores repasados</span><span><b>${W.cands}</b> candidatos</span><span><b>${(W.simsTotal || 0).toLocaleString(LOC)}</b> simulaciones</span>${round > 1 ? `<span>vuelta ${round}</span>` : ""}`;
  }
}

// ------------------------------------------------------------------ dibujo
function bright(hex) {
  if (!/^#[0-9a-f]{6}$/i.test(hex || "")) return false;
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
  return 0.299 * r + 0.587 * g + 0.114 * b > 70;
}
function fit(c) {
  const r = c.getBoundingClientRect(), d = Math.min(devicePixelRatio || 1, 4); // nitidez máxima de la pantalla
  if (c.width !== Math.round(r.width * d)) { c.width = Math.round(r.width * d); c.height = Math.round(r.height * d); }
  const g = c.getContext("2d"); g.setTransform(d, 0, 0, d, 0, 0); g.imageSmoothingQuality = "high"; return [g, r.width, r.height];
}
const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;

// ------------------------------------------------------------------ sonido (sintetizado aquí, sin archivos)
// Música "hacker" original: bajo en la menor a 118 ppm, bombo, charles y arpegio; y un chasquido al llegar cada dato al cerebro.
// Un solo motor de audio para toda la app. En iPhone, "playback" hace que suene aunque el interruptor de silencio
// esté puesto (si no, el teléfono calla todo el audio web). Se reactiva al tocar y al volver a la app.
let AC = null;
export function ac() {
  if (!AC) {
    const C = window.AudioContext || window.webkitAudioContext; if (!C) return null;
    AC = new C();
    try { if (navigator.audioSession) navigator.audioSession.type = "playback"; } catch (e) { /* no disponible */ }
  }
  if (AC.state !== "running") AC.resume().catch(() => {});
  return AC;
}
const wake = () => { if (AC && AC.state !== "running") AC.resume().catch(() => {}); };
["pointerdown", "touchend", "click", "keydown"].forEach((e) => addEventListener(e, wake, { capture: true, passive: true }));
document.addEventListener("visibilitychange", () => { if (!document.hidden) wake(); });

// Sonido propio de cada gráfica (sonificación): los valores reales de la gráfica se convierten en notas de una escala,
// cada gráfica con su instrumento: más alto = valor más alto.
const SCALE = [0, 3, 5, 7, 10];
const note = (v) => { const i = Math.round(Math.max(0, Math.min(1, v || 0)) * 10); return 220 * 2 ** ((12 * Math.floor(i / 5) + SCALE[i % 5]) / 12); };
const VOICES = {
  bars: { type: "sine", dur: 0.35, gap: 0.11, harm: 4, vol: 0.22 },          // últimos partidos: marimba
  dist: { type: "triangle", dur: 1.1, glide: true, vol: 0.12 },               // distribución: barrido suave
  // Trabajo: sonidos de estilo hacker, cada gráfica el suyo (siempre con los valores reales de la gráfica)
  hist: { type: "square", dur: 0.05, gap: 0.03, lp: 3500, oct: 2, vol: 0.06 },                // distribución: blips de datos
  conv: { type: "square", dur: 1.1, glide: true, lp: 1800, oct: 2, vol: 0.05, end: true },     // convergencia: radar que fija el blanco
  lines: { type: "square", dur: 0.07, gap: 0.07, lp: 2600, oct: 2, vol: 0.06, trill: true },   // probabilidad por línea: módem 8 bits
  in: { type: "sawtooth", dur: 1.1, glide: true, lp: 520, oct: 0.5, vol: 0.12 },               // minutos / oportunidades: zumbido eléctrico
  adj: { click: true, gap: 0.1, vol: 0.35 },                                                   // ajustes: clics de relé
  proj: { type: "sine", dur: 1.1, gap: 0.32, drop: 0.55, harm: 2, vol: 0.14 },                 // proyección vs línea: ping de sonar
  cal: { type: "sawtooth", dur: 0.18, gap: 0.12, drop: 0.3, lp: 4000, oct: 2, vol: 0.05 },     // calibración: barrido láser
  all: { type: "square", dur: 0.06, gap: 0.09, bubble: true, lp: 3000, oct: 2, vol: 0.06 },    // todas sus estadísticas: pitidos de ordenador
};
export function sonify(kind, vals, delay = 0) {
  const c = ac(), V = VOICES[kind];
  if (!c || !V || !vals?.length) return;
  if (vals.length > 24) { const st = vals.length / 24; vals = Array.from({ length: 24 }, (_, i) => vals[Math.floor(i * st)]); }
  const out = c.createGain(); out.gain.value = V.vol; out.connect(c.destination);
  const t0 = c.currentTime + 0.03 + delay, mul = V.oct || 1;
  const osc = (type, f, at, dur, vol) => {
    const o = c.createOscillator(), g = c.createGain(); o.type = type; o.frequency.setValueAtTime(f, at);
    g.gain.setValueAtTime(0.0001, at); g.gain.exponentialRampToValueAtTime(vol, at + 0.01); g.gain.exponentialRampToValueAtTime(0.0001, at + dur);
    let n = o; if (V.lp) { const lp = c.createBiquadFilter(); lp.frequency.value = V.lp; o.connect(lp); n = lp; }
    n.connect(g).connect(out); o.start(at); o.stop(at + dur + 0.05); return o;
  };
  if (V.glide) {
    const o = osc(V.type, note(vals[0]) * mul, t0, V.dur, 1);
    vals.forEach((v, i) => o.frequency.linearRampToValueAtTime(note(v) * mul, t0 + (i / Math.max(1, vals.length - 1)) * V.dur * 0.9));
    if (V.end) for (const k of [0, 0.09]) osc("square", note(vals.at(-1)) * mul * 2, t0 + V.dur + k, 0.05, 0.8); // blanco fijado: bip-bip
    return;
  }
  vals.forEach((v, i) => {
    const at = t0 + i * V.gap, f = note(v) * mul;
    if (V.click) { // relé: chasquido de ruido corto, más agudo cuanto mayor el valor
      const b = c.createBuffer(1, Math.ceil(c.sampleRate * 0.015), c.sampleRate), d = b.getChannelData(0);
      for (let j = 0; j < d.length; j++) d[j] = (Math.random() * 2 - 1) * (1 - j / d.length);
      const n = c.createBufferSource(), bp = c.createBiquadFilter(); n.buffer = b; bp.type = "bandpass"; bp.frequency.value = f * 4; bp.Q.value = 4;
      n.connect(bp).connect(out); n.start(at); return;
    }
    const o = osc(V.type, f, at, V.dur, 1);
    if (V.bubble) o.frequency.exponentialRampToValueAtTime(f * 1.6, at + V.dur);
    if (V.drop) o.frequency.exponentialRampToValueAtTime(f * V.drop, at + V.dur);
    if (V.trill) osc(V.type, f * 1.5, at + V.dur * 0.5, V.dur * 0.5, 0.7);
    if (V.harm) osc("sine", f * V.harm, at, V.dur * 0.4, 0.3);
  });
}
// Remate al terminar el dominó: dos notas cortas y brillantes.
export function chime(delay = 0) {
  const c = ac(); if (!c) return;
  const t = c.currentTime + 0.03 + delay;
  [[1318.5, 0], [1760, 0.09]].forEach(([f, k]) => {
    const o = c.createOscillator(), g = c.createGain(); o.type = "sine"; o.frequency.value = f;
    g.gain.setValueAtTime(0.0001, t + k); g.gain.exponentialRampToValueAtTime(0.12, t + k + 0.01); g.gain.exponentialRampToValueAtTime(0.0001, t + k + 0.35);
    o.connect(g).connect(c.destination); o.start(t + k); o.stop(t + k + 0.4);
  });
}
const norm = (a) => { const lo = Math.min(...a), hi = Math.max(...a); return a.map((v) => (hi > lo ? (v - lo) / (hi - lo) : 0.5)); };

// Música de combate del Top 5: se compone en vivo (tambores taiko, cuerdas graves en ostinato, bajo y metales en re menor,
// progresión i–VI–VII–V). No es un archivo en bucle: las notas se programan sin parar, así que nunca se nota un corte.
// Entra y sale con un fundido suave y suena a volumen moderado.
const BT = { want: false, off: 0, timer: 0, next: 0, step: 0, out: null };
const ROOTS = [38, 34, 36, 33], CHORD = [[0, 3, 7], [0, 4, 7], [0, 4, 7], [0, 4, 7]]; // Rem, Sib, Do, La
const TAIKO = [1, 0, 0, 0.6, 0, 0, 0.8, 0, 1, 0, 0.5, 0, 0, 0.6, 0.8, 0.9];
export function battle(play) {
  if (play && localStorage.getItem("battle-music") === "0") play = false;
  const c = play ? ac() : AC;
  if (!c) return;
  BT.want = play; if (!play) BT.off = performance.now();
  if (play && !BT.out) { BT.out = c.createGain(); BT.out.gain.value = 0; BT.out.connect(c.createDynamicsCompressor()).connect(c.destination); }
  if (!BT.out) return;
  BT.out.gain.cancelScheduledValues(c.currentTime);
  BT.out.gain.setTargetAtTime(play ? 0.11 : 0, c.currentTime, play ? 0.9 : 0.45); // fundido de entrada / salida
  if (play && !BT.timer) {
    BT.next = c.currentTime + 0.1;
    BT.timer = setInterval(() => {
      if (!BT.want && performance.now() - BT.off > 3500) { clearInterval(BT.timer); BT.timer = 0; return; } // ya en silencio: se apaga
      if (BT.next < c.currentTime) BT.next = c.currentTime + 0.05; // tras una pausa no se amontonan notas
      while (BT.next < c.currentTime + 0.2) { battleStep(c, BT.step++, BT.next); BT.next += 60 / 92 / 4; }
    }, 25);
  }
}
function bTone(c, type, f, at, dur, vol, cutoff, attack = 0.01) {
  const o = c.createOscillator(), g = c.createGain(), lp = c.createBiquadFilter();
  o.type = type; o.frequency.setValueAtTime(f, at); lp.frequency.value = cutoff;
  g.gain.setValueAtTime(0.0001, at); g.gain.exponentialRampToValueAtTime(vol, at + attack); g.gain.exponentialRampToValueAtTime(0.0001, at + dur);
  o.connect(lp).connect(g).connect(BT.out); o.start(at); o.stop(at + dur + 0.05); return o;
}
function battleStep(c, i, at) {
  const s = i % 16, bar = Math.floor(i / 16) % 4, root = ROOTS[bar], ch = CHORD[bar];
  if (TAIKO[s]) { // taiko: golpe grave que cae de tono + chasquido de la piel
    const k = bTone(c, "sine", s === 0 ? 62 : 82, at, 0.45, TAIKO[s] * 0.9, 600); k.frequency.exponentialRampToValueAtTime(36, at + 0.3);
    const b = c.createBuffer(1, c.sampleRate * 0.06, c.sampleRate), d = b.getChannelData(0);
    for (let j = 0; j < d.length; j++) d[j] = (Math.random() * 2 - 1) * (1 - j / d.length);
    const n = c.createBufferSource(), f = c.createBiquadFilter(), g = c.createGain();
    n.buffer = b; f.type = "lowpass"; f.frequency.value = 900; g.gain.value = TAIKO[s] * 0.25; n.connect(f).connect(g).connect(BT.out); n.start(at);
  }
  if (s % 2 === 0) { // cuerdas en corcheas: dos sierras algo desafinadas (ensemble)
    const steps = [0, 0, ch[1], 0, ch[2], 0, ch[1], 12], nn = root + 12 + steps[(s / 2) % 8];
    for (const det of [-6, 6]) bTone(c, "sawtooth", hz(nn) * 2 ** (det / 1200), at, 0.2, 0.07, 1300);
  }
  if (s === 0 || s === 8) bTone(c, "sawtooth", hz(root), at, 1.25, 0.3, 280, 0.03); // bajo
  if ((s === 0 && bar % 2 === 0) || s === 10) for (const iv of ch) bTone(c, "sawtooth", hz(root + 24 + iv), at, 0.55, 0.05, 950, 0.05); // metales
}

const SND = { ctx: null, on: false, out: null, timer: 0, next: 0, step: 0 };
function soundState(btn, alive) {
  btn.textContent = SND.on ? "🔊 Sonido" : "🔈 Sonido"; btn.setAttribute("aria-pressed", SND.on);
  clearInterval(SND.timer);
  if (!SND.on) { if (SND.out) SND.out.gain.setTargetAtTime(0, SND.ctx.currentTime, 0.05); return; }
  if (!SND.ctx) { SND.ctx = ac(); if (!SND.ctx) return; SND.out = SND.ctx.createGain(); SND.out.gain.value = 0; SND.out.connect(SND.ctx.destination); }
  const c = SND.ctx; ac(); SND.out.gain.setTargetAtTime(0.22, c.currentTime, 0.05);
  SND.next = c.currentTime + 0.05;
  SND.timer = setInterval(() => { // programador con margen: el ritmo no depende de la pantalla
    if (!alive()) { clearInterval(SND.timer); SND.out.gain.setTargetAtTime(0, c.currentTime, 0.05); return; }
    if (SND.next < c.currentTime) SND.next = c.currentTime + 0.05; // tras una pausa (otra app, pantalla apagada) no se amontonan notas
    while (SND.next < c.currentTime + 0.15) { beat(SND.step++, SND.next); SND.next += 60 / 118 / 4; }
  }, 25);
}
const hz = (n) => 440 * 2 ** ((n - 69) / 12);
function tone(type, f, at, dur, vol, cutoff = 2200) {
  const c = SND.ctx, o = c.createOscillator(), g = c.createGain(), lp = c.createBiquadFilter();
  o.type = type; o.frequency.setValueAtTime(f, at); lp.frequency.value = cutoff;
  g.gain.setValueAtTime(0.0001, at); g.gain.exponentialRampToValueAtTime(vol, at + 0.008); g.gain.exponentialRampToValueAtTime(0.0001, at + dur);
  o.connect(lp).connect(g).connect(SND.out); o.start(at); o.stop(at + dur + 0.05);
  return o;
}
function noise(at, dur, vol, hp) {
  const c = SND.ctx, b = c.createBuffer(1, c.sampleRate * dur, c.sampleRate), d = b.getChannelData(0);
  for (let i = 0; i < d.length; i++) d[i] = Math.random() * 2 - 1;
  const s = c.createBufferSource(), f = c.createBiquadFilter(), g = c.createGain();
  s.buffer = b; f.type = "highpass"; f.frequency.value = hp; g.gain.setValueAtTime(vol, at); g.gain.exponentialRampToValueAtTime(0.0001, at + dur);
  s.connect(f).connect(g).connect(SND.out); s.start(at);
}
const BASS = [45, 45, 57, 45, 48, 45, 55, 45, 43, 43, 55, 43, 40, 40, 52, 47];
const ARP = [69, 72, 76, 72, 67, 71, 74, 71, 64, 67, 71, 67, 64, 68, 71, 74];
function beat(i, at) {
  const s = i % 16, bar = Math.floor(i / 16) % 4;
  if (s % 4 === 0) { const k = tone("sine", 150, at, 0.25, 0.9, 800); k.frequency.exponentialRampToValueAtTime(42, at + 0.18); } // bombo
  if (s % 2 === 1) noise(at, 0.04, 0.12, 7000); // charles
  if (s === 4 || s === 12) noise(at, 0.12, 0.18, 1800); // caja
  tone("sawtooth", hz(BASS[(s + bar * 4) % 16] - 12), at, 0.13, 0.22, 380 + 300 * Math.sin(i / 9)); // bajo
  if (bar >= 2 || s % 2 === 0) tone("square", hz(ARP[(s * 3 + bar) % 16]), at, 0.09, 0.05, 2600); // arpegio
}
// metálico: parciales inarmónicos que suenan a chapa golpeada; servo: zumbido que sube
function clank() {
  if (!SND.on || !SND.ctx) return;
  const at = SND.ctx.currentTime;
  for (const [f, v] of [[312, 0.22], [728, 0.14], [1189, 0.1], [1871, 0.06]]) tone("triangle", f * (0.95 + Math.random() * 0.1), at, 0.35, v, 5000);
  noise(at, 0.05, 0.2, 3000);
}
function servo() {
  if (!SND.on || !SND.ctx) return;
  const at = SND.ctx.currentTime, o = tone("sawtooth", 90, at, 0.28, 0.06, 900);
  o.frequency.exponentialRampToValueAtTime(240, at + 0.25);
}
function chomp() { if (SND.on && SND.ctx) { const at = SND.ctx.currentTime; tone("square", 880, at, 0.06, 0.05); tone("square", 1320, at + 0.06, 0.08, 0.04); } }

// ---------------------------------------------------------------- figura
// Entidad 3D (ent3d.js): el hombre de rodillas recoge la información entre las dos manos, la junta en un bulto de
// fragmentos de luz, lo agarra, lo lleva con los brazos hasta encima del cerebro y lo deja caer; el cerebro lo absorbe y
// un pulso de luz baja por la médula y los tentáculos. Aquí se dibujan las partículas (en el lienzo 2D, encima de la
// figura). Las etiquetas son datos reales del análisis en curso; los puntos de luz pequeños son decoración.
let ENT3D = null; // una sola figura (un solo contexto WebGL) aunque se entre y salga de la pestaña
const ease = (k) => (k < 0.5 ? 2 * k * k : 1 - (-2 * k + 2) ** 2 / 2);
const lerp = (a, b, k) => a + (b - a) * k;
const bez = (a, c, b, e) => [0, 1].map((i) => (1 - e) ** 2 * a[i] + 2 * (1 - e) * e * c[i] + e * e * b[i]);

// Datos que aparecen junto a la figura. Fotos y logos: las imágenes reales del jugador y de los equipos; si una no
// carga, no se muestra nada en su lugar.
const PICS = new Map();
function catchPic(url, text, kind) {
  if (!url) return;
  if (!PICS.has(url)) PICS.set(url, Object.assign(new Image(), { src: url }));
  const im = PICS.get(url);
  if (im.complete && !im.naturalWidth) return;
  catchData(text || "", im, kind);
}
function catchData(text, img = null, kind = "") {
  let best = null, far = -1; // de 12 sitios al azar (a la izquierda, delante de las manos), el más alejado de las demás etiquetas
  for (let i = 0; i < 12; i++) {
    const x = 0.06 + Math.random() * 0.4, y = 0.12 + Math.random() * 0.78;
    const d = Math.min(9, ...W.chips.map((c) => Math.hypot((c.x - x) * 2.2, c.y - y)));
    if (d > far) { far = d; best = { x, y }; }
  }
  W.chips.push({ text, img, kind, ...best, born: performance.now() });
  if (W.chips.length > 10) W.chips.splice(W.chips.findIndex((c) => !c.fly), 1);
}

const FALL = 900, GAP = 250, THROWT = 650; // ms: caída de cada dato a las manos, pausa entre uno y otro, vuelo al cerebro
const MAXF = navigator.hardwareConcurrency > 4 ? 320 : 180; // fragmentos del bulto (menos en equipos modestos)
const DOTS = navigator.hardwareConcurrency > 4 ? 40 : 22; // puntos de luz entrantes a la vez
function drawBot(alive) {
  W.held = []; // datos reales que tiene en las manos
  const calm = false; // la figura es el vídeo del usuario: se reproduce siempre (también con "reducir movimiento")
  const c = document.getElementById("bot-canvas");
  ENT3D ||= import("./entvid.js").then((m) => m.createEntity({ calm })).catch(() => null); // vídeo del usuario en bumerán
  let ent = null; ENT3D.then((e) => { ent = e; });
  const pool = Array.from({ length: calm ? 0 : DOTS }, () => ({ on: false }));
  const frags = Array.from({ length: MAXF }, () => ({ on: false })); // bulto: fragmentos que giran entre las manos
  let fill = 0, lastState = "";
  const loop = (now) => {
    if (!alive() || !c.isConnected) return;
    const [g, w, hgt] = fit(c), t = calm ? 0 : now / 1000, dt = Math.min(0.05, (now - (W.last || now)) / 1000); W.last = now;
    g.clearRect(0, 0, w, hgt);
    if (W.bg?.length) { // fondo: columnas con los datos reales del jugador, subiendo despacio, y la simulación en vivo
      g.font = "600 10.5px ui-monospace, Menlo, Consolas, monospace"; g.textAlign = "left"; g.textBaseline = "middle";
      g.fillStyle = "#3b5323"; // verde militar oscuro
      const lh = 15, n = W.bg.length, cols = 2, off = calm ? 0 : (now / 70) % (n * lh);
      for (let cI = 0; cI < cols; cI++) for (let y = -off + cI * 37; y < hgt + n * lh; y += lh) {
        if (y < -lh || y > hgt) continue;
        g.fillText(W.bg[((Math.round((y + off - cI * 37) / lh) % n) + n + cI * 5) % n].slice(0, Math.floor(w / cols / 6.2)), 6 + (cI * w) / cols, y);
      }
      const H = W.hist;
      if (H) {
        g.font = "700 13px ui-monospace, Menlo, Consolas, monospace"; g.fillStyle = "#2c4016";
        g.fillText(`SIM ${H.n.toLocaleString(LOC)} / ${N_SIMS.toLocaleString(LOC)} · ≥ ${H.line}: ${H.hits.toLocaleString(LOC)} (${H.n ? ((H.hits / H.n) * 100).toFixed(1) : 0}%)`, 8, 14);
      }
    }
    const E = ent && ent.frame(now, w, hgt, devicePixelRatio || 1);
    if (E?.shade) { // sombra suave detrás de la figura: las columnas de datos se ven alrededor, no a través del cuerpo
      const { x, y, rx, ry } = E.shade, gr = g.createRadialGradient(0, 0, 0, 0, 0, 1);
      gr.addColorStop(0, "rgba(0, 0, 0, .96)"); gr.addColorStop(0.72, "rgba(0, 0, 0, .9)"); gr.addColorStop(1, "rgba(0, 0, 0, 0)");
      g.save(); g.translate(x, y); g.scale(rx, ry); g.fillStyle = gr; g.beginPath(); g.arc(0, 0, 1, 0, 7); g.fill(); g.restore();
    }
    if (E) { g.globalCompositeOperation = E.blend || "source-over"; g.drawImage(E.canvas, 0, 0, w, hgt); g.globalCompositeOperation = "source-over"; } // fondo negro del vídeo: deja ver el panel
    const st = E ? E.state : "IDLE_RECEPTION", bundle = E ? [E.bundle.x, E.bundle.y] : [w * 0.3, hgt * 0.6];
    const collecting = st === "COLLECT_INFORMATION" || st === "GRASP_DATA_BUNDLE";
    if (E && st !== lastState) { if (st === "LIFT_BOTH_HANDS") servo(); lastState = st; }
    const S = Math.max(0.6, Math.min(1.4, hgt / 520)); // tamaño de los efectos según el lienzo
    g.globalCompositeOperation = "lighter";
    // información entrante (decorativa): desde la izquierda hasta entre las dos manos
    for (const p of pool) {
      if (!p.on && collecting && st === "COLLECT_INFORMATION" && Math.random() < dt * 1.4) Object.assign(p, { on: true, born: now, life: 900 + Math.random() * 700,
        from: [Math.random() * w * 0.3, hgt * (0.1 + Math.random() * 0.8)], bend: (Math.random() - 0.5) * 140, jit: [Math.random() * 12 - 6, Math.random() * 12 - 6] });
      if (!p.on) continue;
      const e = (now - p.born) / p.life;
      if (e >= 1) { p.on = false; fill = Math.min(MAXF, fill + 6); continue; }
      const to = [bundle[0] + p.jit[0] * S, bundle[1] + p.jit[1] * S], mid = [(p.from[0] + to[0]) / 2, (p.from[1] + to[1]) / 2 + p.bend];
      const [x, y] = bez(p.from, mid, to, ease(e)), [x0, y0] = bez(p.from, mid, to, ease(Math.max(0, e - 0.07)));
      g.strokeStyle = "rgba(120, 240, 255, .5)"; g.lineWidth = 1.2; g.beginPath(); g.moveTo(x0, y0); g.lineTo(x, y); g.stroke();
      g.fillStyle = "rgba(200, 255, 250, .95)"; g.beginPath(); g.arc(x, y, 1.6, 0, 7); g.fill();
    }
    // el bulto: cientos de fragmentos que se juntan y giran entre las palmas; sigue a las manos mientras lo llevan
    const held = E && !calm && st !== "RELEASE_INFORMATION_DOWNWARD" && st !== "RETURN_TO_ORIGINAL_POSITION";
    let n = 0;
    for (const f of frags) {
      if (!f.on && held && n < fill) Object.assign(f, { on: true, fall: false, r: Math.cbrt(Math.random()), th: Math.random() * 6.283, ph: Math.acos(2 * Math.random() - 1),
        spd: 0.6 + Math.random() * 1.6, sz: 0.6 + Math.random() * 1.3, hue: Math.random() < 0.7 ? "150, 245, 255" : "190, 255, 200", born: now });
      if (!f.on) continue;
      n++;
      if (!f.fall) {
        const R = (5 + 15 * Math.sqrt(fill / MAXF)) * S, a = f.th + t * f.spd;
        const x = bundle[0] + R * f.r * Math.sin(f.ph) * Math.cos(a), z = Math.sin(f.ph) * Math.sin(a), y = bundle[1] + R * f.r * Math.cos(f.ph) * 0.8;
        f.x = x; f.y = y;
        // al soltar: el bulto se deshace poco a poco y cada fragmento cae sobre el cerebro
        if (E && st === "RELEASE_INFORMATION_DOWNWARD" && E.pour > 0.2 && Math.random() < dt * 6) { // la mano lo lanza: cada fragmento vuela en arco hasta el cerebro
          const T = 0.45 + Math.random() * 0.2, tx = E.brain.x + (Math.random() - 0.5) * E.brain.rx, ty = E.brain.y - E.brain.ry * 0.6;
          Object.assign(f, { fall: true, vx: (tx - x) / T, vy: (ty - y) / T - 0.5 * 900 * S * T, hit: 0 });
        }
        g.fillStyle = `rgba(${f.hue}, ${0.45 + 0.45 * (z + 1) / 2})`; g.fillRect(x - f.sz / 2, y - f.sz / 2, f.sz, f.sz);
        continue;
      }
      if (!f.hit) {
        f.vy += 900 * S * dt; f.x += f.vx * dt; f.y += f.vy * dt;
        const b = E.brain, u = (f.x - b.x) / b.rx, top = Math.abs(u) < 1 ? b.y - b.ry * Math.sqrt(1 - u * u) * 0.85 : b.y;
        if (f.y >= top) { f.hit = now; if (now - (W.flash || 0) > 900) { W.flash = now; E && ent.deposit(now); chomp(); clank(); } }
        g.fillStyle = `rgba(${f.hue}, .9)`; g.fillRect(f.x - f.sz / 2, f.y - f.sz * 1.5, f.sz, f.sz * 3);
      } else { // contacto: un destello pequeño que se apaga mientras el cerebro lo absorbe
        const e = Math.max(0, (now - f.hit) / 450);
        if (e >= 1) { f.on = false; continue; }
        g.fillStyle = `rgba(200, 255, 250, ${0.8 * (1 - e)})`; g.beginPath(); g.arc(f.x, f.y + e * 3, 1 + 3 * e, 0, 7); g.fill();
      }
    }
    if (E && st === "RETURN_TO_ORIGINAL_POSITION") fill = 0;
    if (held && n) { // brillo del bulto, suave para no tapar las manos
      const R = (8 + 18 * Math.sqrt(fill / MAXF)) * S, gr = g.createRadialGradient(bundle[0], bundle[1], 0, bundle[0], bundle[1], R * 1.6);
      gr.addColorStop(0, "rgba(160, 250, 235, .35)"); gr.addColorStop(1, "rgba(60, 200, 255, 0)");
      g.fillStyle = gr; g.beginPath(); g.arc(bundle[0], bundle[1], R * 1.6, 0, 7); g.fill();
    }
    g.globalCompositeOperation = "source-over";
    // cada dato real cae, uno a uno, desde arriba hasta las manos (mientras recogen) y se queda en ellas; cuando sube la
    // mano, los lanza uno tras otro en arco hasta el cerebro
    if (collecting && !W.chips.some((c) => c.fly) && now - (W.landed || 0) > GAP) {
      const ch = W.chips.find((c) => !c.fly);
      if (ch) { ch.fly = now; ch.from = [bundle[0] / w + (Math.random() - 0.5) * 0.14, -0.05]; }
    }
    for (const ch of [...W.chips]) {
      if (!ch.fly) continue;
      const e = Math.min(1, (now - ch.fly) / FALL);
      ch.x = lerp(ch.from[0], bundle[0] / w, ease(e)); ch.y = lerp(ch.from[1], bundle[1] / hgt, e * e); // cae acelerando
      if (e >= 1) {
        W.chips.splice(W.chips.indexOf(ch), 1); fill = Math.min(MAXF, fill + 14); W.landed = now;
        W.held.push(ch); if (W.held.length > 4) W.held.shift();
      }
    }
    const throwing = E && st === "RELEASE_INFORMATION_DOWNWARD";
    W.held.forEach((ch, i) => {
      if (throwing && !ch.thrown) { ch.thrown = now + i * 140; ch.from = [ch.x, ch.y]; }
      if (ch.thrown && now >= ch.thrown) {
        const e = Math.min(1, (now - ch.thrown) / THROWT), to = [E.brain.x / w, (E.brain.y - E.brain.ry * 0.4) / hgt];
        ch.x = lerp(ch.from[0], to[0], e); ch.y = lerp(ch.from[1], to[1], e) - 0.12 * Math.sin(Math.PI * e);
        ch.fade = e > 0.8 ? (1 - e) / 0.2 : 1;
        if (e >= 1) { ch.done = true; W.flash = now; ent.deposit(now); chomp(); }
      } else if (!ch.thrown) { // en las manos, en abanico
        const a = (i - (W.held.length - 1) / 2) * 0.9;
        ch.x = bundle[0] / w + Math.sin(a) * 0.04; ch.y = bundle[1] / hgt - 0.035 - Math.cos(a) * 0.02;
      }
    });
    W.held = W.held.filter((c) => !c.done);
    // etiquetas con los datos reales que está analizando; las fotos y logos, en un círculo
    g.textAlign = "center"; g.textBaseline = "middle";
    for (const ch of [...W.chips.filter((c) => c.fly), ...W.held]) { // solo el que cae y los que tiene en las manos
      g.font = "700 11px ui-monospace, Menlo, Consolas, monospace"; // el dato entero dentro de la pantalla, sin cortarse
      const half = ch.img ? 20 : g.measureText(ch.text).width / 2 + 9, x = Math.min(w - half - 2, Math.max(half + 2, ch.x * w));
      const y = ch.y * hgt;
      g.globalAlpha = ch.fade ?? 1;
      if (ch.img) {
        const r = 17, im = ch.img;
        g.fillStyle = "#fff"; g.beginPath(); g.arc(x, y, r, 0, 7); g.fill();
        if (im.complete && im.naturalWidth) {
          const fit2 = ch.kind === "photo" ? Math.max : Math.min, sc = fit2((2 * r) / im.naturalWidth, (2 * r) / im.naturalHeight) * (ch.kind === "photo" ? 1 : 0.8);
          g.save(); g.beginPath(); g.arc(x, y, r, 0, 7); g.clip();
          g.drawImage(im, x - (im.naturalWidth * sc) / 2, y - (im.naturalHeight * sc) / 2 + (ch.kind === "photo" ? 3 : 0), im.naturalWidth * sc, im.naturalHeight * sc);
          g.restore();
        }
        g.strokeStyle = W.tint; g.lineWidth = 2; g.beginPath(); g.arc(x, y, r, 0, 7); g.stroke();
        if (ch.text) {
          g.font = "700 9px ui-monospace, Menlo, Consolas, monospace"; const tw = g.measureText(ch.text).width + 10;
          g.fillStyle = "rgba(10, 14, 20, .86)"; g.beginPath(); g.roundRect(x - tw / 2, y + r - 2, tw, 13, 6.5); g.fill();
          g.fillStyle = "#eafff5"; g.fillText(ch.text, x, y + r + 4.5);
        }
      } else {
        g.font = "700 11px ui-monospace, Menlo, Consolas, monospace"; const tw = g.measureText(ch.text).width + 14;
        g.fillStyle = "rgba(10, 14, 20, .86)"; g.strokeStyle = W.tint; g.lineWidth = 1.2;
        g.beginPath(); g.roundRect(x - tw / 2, y - 10, tw, 20, 10); g.fill(); g.stroke();
        g.fillStyle = "#eafff5"; g.fillText(ch.text, x, y + 0.5);
      }
      g.globalAlpha = 1;
    }
    requestAnimationFrame(loop);
  };
  requestAnimationFrame(loop);
}

// ---------------------------------------------------------------- gráficas del análisis
// Todas usan solo datos reales: lo que publicó el servidor para ese jugador o el resultado de la simulación en curso.
// Son interactivas: al tocar un punto suena su nota (la del valor real de ese punto).
// escenario hacker: tinta neón sobre panel negro
const TXT = "#c8ffe3", FAINT = "rgba(184, 255, 217, .55)", DARK = "rgba(184, 255, 217, .45)", RED = "#ff5c7a", ORANGE = "#ff922b";
const PAL = ["#22d3ee", "#39ff9f", "#ffd43b", "#ff4fd8", "#a78bfa", "#2dd4bf", "#ff922b", "#b6ff3b", "#ff5c7a"];
const heat = (p) => `hsl(${Math.round(Math.max(0, Math.min(1, p)) * 130)}, 72%, 45%)`; // rojo (baja) → amarillo → verde (alta)
function panel(id) {
  const c = document.getElementById(id); if (!c) return null;
  const [g, w, h] = fit(c); g.clearRect(0, 0, w, h);
  // aspecto de monitor: rejilla fina verde y marcas en las esquinas
  g.strokeStyle = "rgba(57, 255, 159, .07)"; g.lineWidth = 1; g.beginPath();
  for (let x = 0.5; x < w; x += 12) { g.moveTo(x, 0); g.lineTo(x, h); }
  for (let y = 0.5; y < h; y += 12) { g.moveTo(0, y); g.lineTo(w, y); }
  g.stroke();
  g.strokeStyle = "rgba(57, 255, 159, .7)"; g.beginPath();
  for (const [x, y, dx, dy] of [[1, 1, 1, 1], [w - 1, 1, -1, 1], [1, h - 1, 1, -1], [w - 1, h - 1, -1, -1]]) { g.moveTo(x + 7 * dx, y); g.lineTo(x, y); g.lineTo(x, y + 7 * dy); }
  g.stroke();
  g.font = "10px ui-monospace, Menlo, Consolas, monospace"; g.textBaseline = "middle"; g.lineWidth = 1;
  W.hits[id] = [];
  return [g, w, h];
}
// barras de segmentos (tipo LED): se corta la barra en bloques con líneas finas del color del fondo
function seg(g, x, y, w, h, vertical = true) {
  g.fillStyle = "rgba(3, 8, 6, .75)";
  if (vertical) for (let yy = y + h - 3; yy > y; yy -= 3.5) g.fillRect(x, yy, w, 1);
  else for (let xx = x + 3; xx < x + w; xx += 3.5) g.fillRect(xx, y, 1, h);
}
const glow = (g, on) => { g.shadowColor = "rgba(57, 255, 159, .9)"; g.shadowBlur = on ? 8 : 0; };
const hit = (id, x0, y0, x1, y1, t, v) => W.hits[id]?.push({ x0, y0, x1, y1, t, v });
// valor real actual de cada gráfica, junto a su título (se actualiza con cada tanda de simulaciones)
function liveVal(id, text) {
  const cap = document.getElementById(id)?.closest("figure")?.querySelector("figcaption");
  if (!cap) return;
  const el = cap.querySelector(".lv") || cap.appendChild(Object.assign(document.createElement("b"), { className: "lv" }));
  if (el.textContent !== text) el.textContent = text;
}
function dashed(g, x0, y0, x1, y1, col) { g.save(); g.setLineDash([3, 3]); g.strokeStyle = col; g.beginPath(); g.moveTo(x0, y0); g.lineTo(x1, y1); g.stroke(); g.restore(); }
const pct = (p) => `${(p * 100).toFixed(1)}%`;
const lingrad = (g, x0, y0, x1, y1, stops) => { const gr = g.createLinearGradient(x0, y0, x1, y1); stops.forEach((c, i) => gr.addColorStop(i / (stops.length - 1), c)); return gr; };

function bindTips() {
  document.querySelectorAll(".wchart canvas").forEach((c) => {
    const find = (e) => {
      const r = c.getBoundingClientRect(), x = e.clientX - r.left, y = e.clientY - r.top;
      let best = null, bd = Infinity;
      for (const q of W.hits[c.id] || []) {
        const dx = x < q.x0 ? q.x0 - x : x > q.x1 ? x - q.x1 : 0, dy = y < q.y0 ? q.y0 - y : y > q.y1 ? y - q.y1 : 0, d = dx * dx + dy * dy;
        if (d < bd) { bd = d; best = q; }
      }
      if (best && bd <= 900 && best.v != null) sonify(c.dataset.snd, [best.v]);
    };
    c.addEventListener("pointerdown", find);
  });
}

// p calibrada según avanzan las simulaciones, frente a la del servidor (línea discontinua)
function chartConv(serverP) {
  const P = panel("c-conv"), C = W.conv; if (!P || !C.length) return;
  const [g, w, h] = P, ys = [...C.map((c) => c.p), serverP];
  let lo = Math.min(...ys), hi = Math.max(...ys); const m = Math.max(0.02, (hi - lo) * 0.3); lo -= m; hi += m;
  const X = (n) => 4 + (n / N_SIMS) * (w - 8), Y = (p) => h - 14 - ((p - lo) / (hi - lo)) * (h - 28);
  g.fillStyle = lingrad(g, 0, 12, 0, h - 14, ["rgba(57, 255, 159, .28)", "rgba(57, 255, 159, 0)"]);
  g.beginPath(); g.moveTo(X(C[0].n), h - 14); C.forEach((c) => g.lineTo(X(c.n), Y(c.p))); g.lineTo(X(C.at(-1).n), h - 14); g.fill();
  dashed(g, 0, Y(serverP), w, Y(serverP), DARK);
  g.strokeStyle = lingrad(g, 0, 0, w, 0, ["#22d3ee", "#39ff9f", "#b6ff3b"]); g.lineWidth = 2; glow(g, true);
  g.beginPath(); C.forEach((c, i) => (i ? g.lineTo(X(c.n), Y(c.p)) : g.moveTo(X(c.n), Y(c.p)))); g.stroke(); glow(g, false);
  const last = C.at(-1);
  liveVal("c-conv", pct(last.p));
  g.fillStyle = ORANGE; g.beginPath(); g.arc(X(last.n), Y(last.p), 3.5, 0, 7); g.fill();
  C.forEach((c) => hit("c-conv", X(c.n) - 3, Y(c.p) - 6, X(c.n) + 3, Y(c.p) + 6, `Tras ${c.n.toLocaleString(LOC)} simulaciones: p ${pct(c.p)} · servidor ${pct(serverP)}`, c.p));
  g.fillStyle = TXT; g.textAlign = "left"; g.fillText(`aquí ${pct(last.p)}`, 4, 7); g.textAlign = "right"; g.fillText(`servidor ${pct(serverP)}`, w - 4, 7);
  g.fillStyle = FAINT; g.textAlign = "left"; g.fillText(`${last.n.toLocaleString(LOC)} simulaciones`, 4, h - 5);
}
// barras: p del servidor en cada línea (color de rojo a verde según p); puntos: la misma p recalculada aquí; rojo: mínimo
function chartLines(st, ks, lh, n, pmin, m) {
  const P = panel("c-lines"); if (!P || !ks.length) return;
  const [g, w, h] = P, bw = (w - 8) / ks.length, Y = (p) => h - 14 - p * (h - 26);
  dashed(g, 0, Y(pmin), w, Y(pmin), RED);
  g.textAlign = "center";
  ks.forEach((l, i) => {
    const x = 4 + i * bw + bw / 2, p = st.lines[String(l)], here = lh && n ? platt(lh[i] / n, calAB(m)) : null;
    g.fillStyle = lingrad(g, 0, Y(p), 0, Y(0), [heat(p), "rgba(57, 255, 159, .08)"]); g.fillRect(x - bw * 0.3, Y(p), bw * 0.6, Y(0) - Y(p)); seg(g, x - bw * 0.3, Y(p), bw * 0.6, Y(0) - Y(p));
    if (l === st.line) { g.strokeStyle = "#eafff5"; g.lineWidth = 1.5; g.strokeRect(x - bw * 0.3, Y(p), bw * 0.6, Y(0) - Y(p)); liveVal("c-lines", `${l}+ ${pct(here ?? p)}`); }
    if (here != null) { g.fillStyle = "#eafff5"; g.beginPath(); g.arc(x, Y(here), 2.6, 0, 7); g.fill(); }
    g.fillStyle = TXT; g.fillText(`${l}+`, x, h - 5);
    if (bw > 26) { g.fillStyle = FAINT; g.fillText(`${Math.round(p * 100)}`, x, Math.max(7, Y(p) - 6)); }
    hit("c-lines", x - bw / 2, 0, x + bw / 2, h, `${l}+ · servidor ${pct(p)}${here != null ? ` · aquí ${pct(here)}` : ""} · ${p >= pmin ? "supera" : "no llega a"} el mínimo de ${pct(pmin)}`, p);
  });
}
// entrada del modelo: minutos ~ Normal(μ, σ) en la NBA; oportunidades ~ Binomial negativa (o Poisson) en la NFL
const erf = (x) => { const t = 1 / (1 + 0.3275911 * Math.abs(x)), y = 1 - ((((1.061405429 * t - 1.453152027) * t + 1.421413741) * t - 0.284496736) * t + 0.254829592) * t * Math.exp(-x * x); return x >= 0 ? y : -y; };
const Phi = (z) => 0.5 * (1 + erf(z / Math.SQRT2));
function grow(draw, alive, ms = 700) { // dibuja una gráfica creciendo de 0 a su valor real
  const t0 = performance.now();
  const f = (now) => { if (!alive()) return; const e = Math.min(1, (now - t0) / ms); draw(ease(e)); if (e < 1) requestAnimationFrame(f); };
  requestAnimationFrame(f);
}
function chartIn(m, e = 1) {
  const P = panel("c-in"), t = document.getElementById("c-in-t"); if (!P) return;
  const [g, w, h] = P, base = h - 14;
  if (m.model === "nba") {
    if (t) t.textContent = "Minutos esperados";
    const pdf = (x) => Math.exp(-(((x - m.min) / m.min_sd) ** 2) / 2), X = (x) => 4 + (x / 48) * (w - 8);
    g.fillStyle = "rgba(57, 255, 159, .08)"; g.fillRect(X(m.min - m.min_sd), 12, X(m.min + m.min_sd) - X(m.min - m.min_sd), base - 12); // μ ± σ
    g.fillStyle = lingrad(g, X(0), 0, X(48), 0, ["#22d3ee", "#39ff9f", "#b6ff3b"]); g.globalAlpha = 0.55; g.beginPath(); g.moveTo(X(0), base);
    for (let x = 0; x <= 48; x += 0.5) g.lineTo(X(x), base - pdf(x) * (h - 30) * e);
    g.lineTo(X(48), base); g.fill(); g.globalAlpha = 1;
    dashed(g, X(m.min), 12, X(m.min), base, DARK);
    for (let a = 0; a < 48; a += 8) { // probabilidad del modelo en cada tramo (recortado a [0, 48] como en el motor)
      const pa = a === 0 ? 0 : Phi((a - m.min) / m.min_sd), pb = a + 8 >= 48 ? 1 : Phi((a + 8 - m.min) / m.min_sd);
      hit("c-in", X(a), 0, X(a + 8), h, `${a}–${a + 8} min: ${pct(pb - pa)} según el modelo (μ ${m.min.toFixed(1)}, σ ${m.min_sd.toFixed(1)})`, pdf(a + 4));
    }
    g.fillStyle = TXT; g.textAlign = "left"; g.fillText(`μ ${m.min.toFixed(1)} min · σ ${m.min_sd.toFixed(1)}`, 4, 7); liveVal("c-in", `μ ${m.min.toFixed(1)}`);
    g.fillStyle = FAINT; [0, 12, 24, 36, 48].forEach((x) => { g.textAlign = "center"; g.fillText(x, Math.min(w - 8, Math.max(6, X(x))), h - 5); });
    return Array.from({ length: 17 }, (_, i) => pdf(i * 3));
  }
  if (t) t.textContent = "Oportunidades esperadas";
  const mu = m.opp_mu, kk = m.opp_k, top = Math.max(8, Math.ceil(mu * 2.4)), pm = [];
  let v = kk ? (kk / (kk + mu)) ** kk : Math.exp(-mu);
  for (let n = 0; n <= top; n++) { pm.push(v); v *= kk ? ((n + kk) / (n + 1)) * (mu / (kk + mu)) : mu / (n + 1); }
  const mx = Math.max(...pm), bw = (w - 8) / pm.length;
  pm.forEach((q, n) => {
    const hh = (q / mx) * (h - 30) * e, x = 4 + n * bw;
    g.fillStyle = `hsl(${185 - (n / top) * 45}, 100%, ${n === Math.round(mu) ? 60 : 40}%)`; g.fillRect(x + 1, base - hh, bw - 2, hh); seg(g, x + 1, base - hh, bw - 2, hh);
    hit("c-in", x, 0, x + bw, h, `${n} oportunidades: ${pct(q)} según el modelo`, q / mx);
  });
  g.fillStyle = TXT; g.textAlign = "left"; g.fillText(`μ ${mu.toFixed(2)}${kk ? ` · k ${kk.toFixed(2)}` : " · Poisson"}`, 4, 7); liveVal("c-in", `μ ${mu.toFixed(2)}`);
  g.fillStyle = FAINT; g.fillText("0", 4, h - 5); g.textAlign = "right"; g.fillText(String(top), w - 4, h - 5);
  return pm.map((q) => q / mx);
}
// multiplicadores del partido alrededor de ×1 (NBA): defensa rival, ritmo, bajas del equipo y campo
function chartAdj(m, e = 1) {
  const f = document.getElementById("c-adj-f"); if (f) f.hidden = m.model !== "nba";
  const P = m.model === "nba" && panel("c-adj"); if (!P) return null;
  const [g, w, h] = P, rows = [["defensa", m.f_def], ["ritmo", m.f_pace], ["bajas", m.f_usage], ["local", m.f_home], ["total", m.f_def * m.f_pace * m.f_usage * m.f_home]];
  const span = Math.max(0.03, ...rows.map(([, v]) => Math.abs(v - 1))) * 1.15, cx = 52 + (w - 100) / 2, rh = (h - 6) / rows.length;
  dashed(g, cx, 2, cx, h - 2, DARK);
  rows.forEach(([lab, v], i) => {
    const y = 3 + i * rh + rh / 2, len = ((v - 1) / span) * ((w - 100) / 2) * e, col = i === 4 ? "#343a40" : PAL[i];
    g.fillStyle = lingrad(g, cx, 0, cx + len, 0, [col + "55", col]); g.fillRect(Math.min(cx, cx + len), y - rh * 0.3, Math.abs(len), rh * 0.6); seg(g, Math.min(cx, cx + len), y - rh * 0.3, Math.abs(len), rh * 0.6, false);
    g.fillStyle = TXT; g.textAlign = "left"; g.fillText(lab, 4, y);
    g.fillStyle = v >= 1 ? "#12905a" : RED; g.textAlign = "right"; g.fillText(`×${v.toFixed(3)}`, w - 4, y);
    hit("c-adj", 0, y - rh / 2, w, y + rh / 2, `${lab}: ×${v.toFixed(4)} (${v >= 1 ? "+" : ""}${((v - 1) * 100).toFixed(1)} % sobre su tasa)`, 0.5 + (v - 1) / span / 2);
  });
  liveVal("c-adj", `×${rows[4][1].toFixed(3)}`);
  return rows.map(([, v]) => 0.5 + (v - 1) / span / 2);
}
// dónde cae la línea dentro de lo simulado: banda del 10 % al 90 %, mediana, proyección y línea
function chartProj(st, counts, bin) {
  const P = panel("c-proj"); if (!P) return;
  const [g, w, h] = P, keys = [...counts.keys()].sort((a, b) => a - b), tot = [...counts.values()].reduce((a, b) => a + b, 0);
  const q = (p) => { let acc = 0; for (const k of keys) { acc += counts.get(k); if (acc >= p * tot) return k * bin; } return keys.at(-1) * bin; };
  const p10 = q(0.1), p50 = q(0.5), p90 = q(0.9), mx = Math.max(p90, st.line, st.proj) * 1.25 || 1;
  const X = (v) => 6 + (v / mx) * (w - 12), y = h / 2;
  g.fillStyle = lingrad(g, X(p10), 0, X(p90), 0, ["#ff5c7a", "#ffd43b", "#39ff9f"]); g.globalAlpha = 0.55;
  g.beginPath(); g.roundRect(X(p10), y - 10, X(p90) - X(p10), 20, 6); g.fill(); g.globalAlpha = 1;
  g.fillStyle = "#eafff5"; g.fillRect(X(p50) - 1, y - 12, 2, 24);
  dashed(g, X(st.line), 10, X(st.line), h - 12, RED);
  g.fillStyle = "#03080a"; g.beginPath(); g.arc(X(st.proj), y, 6, 0, 7); g.fill(); g.fillStyle = ORANGE; g.beginPath(); g.arc(X(st.proj), y, 4.2, 0, 7); g.fill();
  g.fillStyle = TXT; g.textAlign = "left"; g.fillText(`proy ${st.proj}  ·  línea ${st.line}+`, 4, 7);
  g.fillStyle = FAINT; g.fillText(`10%: ${p10}  mediana: ${p50}  90%: ${p90}`, 4, h - 5); liveVal("c-proj", `${p10}–${p90}`);
  hit("c-proj", X(p10) - 4, y - 12, X(p10) + 4, y + 12, `El 10 % de las ${tot.toLocaleString(LOC)} simulaciones queda por debajo de ${p10}`, p10 / mx);
  hit("c-proj", X(p90) - 4, y - 12, X(p90) + 4, y + 12, `El 90 % de las simulaciones queda por debajo de ${p90}`, p90 / mx);
  hit("c-proj", X(p50) - 3, y - 12, X(p50) + 3, y + 12, `Mediana de las simulaciones: ${p50}`, p50 / mx);
  hit("c-proj", X(st.proj) - 6, y - 8, X(st.proj) + 6, y + 8, `Proyección del modelo: ${st.proj}`, st.proj / mx);
  hit("c-proj", X(st.line) - 4, 10, X(st.line) + 4, h - 12, `Línea analizada: ${st.line}+ · p del servidor ${pct(st.p)}`, st.line / mx);
  return [p10, p50, st.proj, st.line, p90].map((v) => v / mx);
}
// curva de calibración del modelo: p bruta → p calibrada; el punto es la de este jugador
function chartCal(m, raw) {
  const P = panel("c-cal"); if (!P) return;
  const [g, w, h] = P, X = (p) => 4 + p * (w - 8), Y = (p) => h - 4 - p * (h - 16);
  dashed(g, X(0), Y(0), X(1), Y(1), DARK);
  g.strokeStyle = lingrad(g, X(0), 0, X(1), 0, ["#ff4fd8", "#a78bfa", "#22d3ee"]); g.lineWidth = 2.2; glow(g, true); g.beginPath();
  for (let i = 1; i < 100; i++) { const p = i / 100; (i === 1 ? g.moveTo : g.lineTo).call(g, X(p), Y(platt(p, calAB(m)))); }
  g.stroke(); glow(g, false);
  for (let i = 1; i < 20; i++) { const p = i / 20, c = platt(p, calAB(m)); hit("c-cal", X(p) - 4, Y(c) - 8, X(p) + 4, Y(c) + 8, `Si la simulación da ${pct(p)}, la calibración la deja en ${pct(c)}`, c); }
  g.fillStyle = TXT; g.textAlign = "left"; g.fillText(`a ${m.platt[0].toFixed(3)} · b ${m.platt[1].toFixed(3)}`, 4, 7);
  if (raw != null) {
    const c = platt(raw, calAB(m)); g.fillStyle = "#03080a"; g.beginPath(); g.arc(X(raw), Y(c), 5.5, 0, 7); g.fill();
    g.fillStyle = ORANGE; g.beginPath(); g.arc(X(raw), Y(c), 3.8, 0, 7); g.fill();
    g.fillStyle = TXT; g.textAlign = "right"; g.fillText(`${pct(raw)} → ${pct(c)}`, w - 4, h - 8); liveVal("c-cal", pct(c));
    hit("c-cal", X(raw) - 7, Y(c) - 7, X(raw) + 7, Y(c) + 7, `Este jugador: ${pct(raw)} en la simulación → ${pct(c)} calibrada`, c);
  }
  return Array.from({ length: 9 }, (_, i) => platt((i + 1) / 10, calAB(m)));
}
// todas las estadísticas del jugador con su p del servidor; ★ = candidata, rojo discontinuo = mínimo
function chartAll(p, s, LABEL, pmin, e = 1) {
  const P = panel("c-all"); if (!P) return;
  const [g, w, h] = P, rows = Object.entries(p.stats), rh = (h - 4) / rows.length, x0 = 110, X = (v) => x0 + v * (w - x0 - 48);
  dashed(g, X(pmin), 0, X(pmin), h, RED);
  rows.forEach(([k, v], i) => {
    const y = 2 + i * rh + rh / 2, col = PAL[i % PAL.length];
    g.fillStyle = lingrad(g, X(0), 0, X(v.p * e) + 0.01, 0, [col + "66", col]); g.beginPath(); g.roundRect(X(0), y - rh * 0.32, X(v.p * e) - X(0), rh * 0.64, 4); g.fill();
    seg(g, X(0), y - rh * 0.32, X(v.p * e) - X(0), rh * 0.64, false);
    if (k === s) { g.strokeStyle = "#eafff5"; g.lineWidth = 1.4; g.stroke(); liveVal("c-all", pct(v.p)); }
    g.fillStyle = TXT; g.font = k === s ? "700 10px ui-monospace, Menlo, Consolas, monospace" : "10px ui-monospace, Menlo, Consolas, monospace";
    g.textAlign = "left"; g.fillText(`${LABEL[k] || k} ${v.line}+`.slice(0, 17), 4, y);
    g.textAlign = "right"; g.fillText(`${v.candidate ? "★ " : ""}${pct(v.p)}`, w - 4, y);
    hit("c-all", 0, y - rh / 2, w, y + rh / 2, `${LABEL[k] || k} ${v.line}+: p ${pct(v.p)} · proyección ${v.proj}${v.candidate ? " · candidata ★" : ""}${v.validated ? "" : " · modelo no validado"}`, v.p);
  });
  return rows.map(([, v]) => v.p);
}

function drawHist() {
  const H = W.hist, P = H && panel("bot-hist");
  if (!P) return;
  const [g, w, hgt] = P;
  const keys = [...H.counts.keys()], lo = Math.min(...keys), hi = Math.max(...keys, Math.floor(H.line / H.bin));
  const max = Math.max(...H.counts.values()), bw = (w - 20) / (hi - lo + 1);
  for (let b = lo; b <= hi; b++) {
    const v = H.counts.get(b) || 0, bh = (v / max) * (hgt - 34), x = 10 + (b - lo) * bw, over = b * H.bin >= H.line - (H.bin > 1 ? 0.5 : 0);
    g.fillStyle = `hsla(${185 - ((b - lo) / Math.max(1, hi - lo)) * 45}, 100%, ${over ? 55 : 35}%, ${over ? 1 : 0.6})`; // cian → verde neón; por debajo de la línea, apagado
    g.fillRect(x, hgt - 18 - bh, Math.max(1, bw - 1), bh); if (bw > 3) seg(g, x, hgt - 18 - bh, Math.max(1, bw - 1), bh);
    if (v) hit("bot-hist", x, 0, x + bw, hgt, `${b * H.bin}${H.bin > 1 ? `–${b * H.bin + H.bin - 1}` : ""}: ${v.toLocaleString(LOC)} de ${H.n.toLocaleString(LOC)} simulaciones (${pct(v / H.n)})${over ? " · supera la línea" : ""}`, v / max);
  }
  liveVal("bot-hist", `${H.n.toLocaleString(LOC)} sim`);
  const lx = 10 + (H.line / H.bin - lo) * bw;
  g.strokeStyle = RED; g.setLineDash([4, 3]); g.beginPath(); g.moveTo(lx, 8); g.lineTo(lx, hgt - 18); g.stroke(); g.setLineDash([]);
  g.font = "600 11px ui-monospace, Menlo, Consolas, monospace"; g.fillStyle = TXT; g.textAlign = "left";
  g.fillText(`${H.n.toLocaleString(LOC)} / ${N_SIMS.toLocaleString(LOC)} simulaciones · ≥ ${H.line}: ${((H.hits / Math.max(H.n, 1)) * 100).toFixed(1)}%`, 10, 14);
  g.fillStyle = FAINT; g.fillText(`${lo * H.bin}`, 10, hgt - 4); g.textAlign = "right"; g.fillText(`${hi * H.bin}`, w - 10, hgt - 4);
}
