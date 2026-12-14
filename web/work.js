// Pestaña "Trabajo": un bot con tentáculos repite en vivo, jugador por jugador, los cálculos REALES del último
// análisis del servidor. Usa los parámetros exactos que publica el servidor (stats[s].math) y las mismas fórmulas
// que el motor de Python (nba_model.simulate / nfl_model.samples): 20 000 simulaciones por jugador, en el teléfono.
// No cambia ninguna probabilidad: muestra la del servidor y la recalculada aquí, una al lado de la otra.

const NODES = ["DATOS", "MINUTOS", "TASA", "AJUSTES", "MONTE CARLO", "CALIBRACIÓN", "VALIDACIÓN", "KALSHI"];
const N_SIMS = 20000;
const W = { run: 0 }; // estado de la ejecución visible (una a la vez)

export function work(state, h) {
  const t = state.today, pl = state.players?.players;
  if (!t || !pl) return `<h1>Trabajo</h1><div class="empty">Esperando el análisis del servidor para poder repetir sus cálculos.</div>`;
  if (!queue(state).length) return `<h1>Trabajo</h1><div class="empty">El servidor aún no ha publicado los cálculos detallados.
    Aparecerán solos tras su próximo análisis (en menos de 15 minutos).</div>`;
  requestAnimationFrame(() => start(state, h));
  return `<h1>Trabajo</h1>
  <p class="sub">El motor repite aquí, en vivo, los cálculos reales del análisis publicado ${h.ago(t.updated_at)}: los mismos
  datos, los mismos parámetros y 20 000 simulaciones por jugador. Primero el Top 5, después por hora de partido.</p>
  <section class="bot" id="bot">
    <canvas id="bot-canvas" aria-hidden="true"></canvas>
    <img id="bot-face" alt="">
  </section>
  <div class="bot-now" id="bot-now">Iniciando…</div>
  <div class="bot-stats" id="bot-stats"></div>
  <canvas class="bot-hist" id="bot-hist" aria-label="Distribución simulada"></canvas>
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
export const platt = (p, ab) => 1 / (1 + Math.exp(-(ab[0] + ab[1] * logit(Math.min(Math.max(p, 1e-6), 1 - 1e-6)))));

// ------------------------------------------------------------------ bucle visible
const frame = () => new Promise((r) => requestAnimationFrame(r));
const wait = (ms) => new Promise((r) => setTimeout(r, ms));

function start(state, h) {
  const term = document.getElementById("term");
  if (!term) return;
  const run = ++W.run;
  const alive = () => run === W.run && term.isConnected;
  Object.assign(W, { active: 0, pulse: 0, hist: null, line: null, done: 0, cands: 0, sims: 0, tint: "#39ff9f" });
  drawBot(alive);
  analyzeAll(state, h, term, alive);
}

async function analyzeAll(state, h, term, alive) {
  const q = queue(state), f = h.num;
  const say = async (txt, cls = "") => {
    const el = document.createElement("span"); if (cls) el.className = cls;
    term.append(el, "\n");
    for (let i = 0; i < txt.length; i += 3) { if (!alive()) return; el.textContent = txt.slice(0, i + 3); if (i % 12 === 0) await frame(); }
    while (term.childNodes.length > 160) term.firstChild.remove();
    term.scrollTop = term.scrollHeight;
  };
  const step = async (i) => { W.active = i; W.pulse = performance.now(); await wait(180); };
  for (let round = 1; alive(); round++) {
    for (const [idx, p] of q.entries()) {
      if (!alive()) return;
      const s = mainStat(p, state), st = p.stats[s], m = st.math, L = st.line, lab = h.LABEL[s] || s;
      const vs = p.is_home ? "vs" : "@", topN = (state.today.top || []).findIndex((c) => c.player_id === p.player_id && c.stat === s);
      W.tint = bright(p.team.color) ? p.team.color : "#39ff9f"; // colores muy oscuros no se verían sobre el fondo negro
      W.hist = null; const hc = document.getElementById("bot-hist"); if (hc) fit(hc)[0].clearRect(0, 0, hc.width, hc.height);
      const face = document.getElementById("bot-face"); if (face) { face.src = p.headshot || ""; face.style.visibility = p.headshot ? "visible" : "hidden"; }
      setNow(`${p.name} · ${lab} ${L}+ · ${idx + 1}/${q.length}`);
      await say(`\n▸ [${idx + 1}/${q.length}] ${p.name} (${p.team.abbr} ${vs} ${p.opp.abbr}) · ${p.league.toUpperCase()} · ${lab}`, "hd");

      await step(0);
      await say(`  [datos] ${p.games_used} partidos previos · calidad ${p.quality} · ${p.availability === "available" ? "disponible" : p.availability === "pending" ? "pendiente de confirmar" : p.availability}${p.injury?.status ? ` · parte: ${p.injury.status}` : ""}`);
      if (m.model === "nba") {
        await step(1);
        await say(`  [minutos] M ~ Normal(μ=${f(m.min, 2)}, σ=${f(m.min_sd, 2)}) recortada a [0, 48]`);
        await step(2);
        await say(`  [tasa] (n·media_reciente + media_posición·${m.prior_min}) / (n·min_recientes + ${m.prior_min})`);
        await say(`         = (${f(m.n, 1)}·${f(m.ew_stat, 2)} + ${f(m.prior, 4)}·${m.prior_min}) / (${f(m.n, 1)}·${f(m.ew_min, 1)} + ${m.prior_min}) = ${f(m.base_rate, 4)} por minuto`);
        await step(3);
        await say(`  [ajustes] defensa ${p.opp.abbr} ×${f(m.f_def, 3)} · ritmo ×${f(m.f_pace, 3)} · bajas en su equipo ×${f(m.f_usage, 3)} · ${p.is_home ? "local" : "visitante"} ×${f(m.f_home, 3)}`);
        await say(`         tasa = ${f(m.base_rate, 4)} × ${f(m.f_def * m.f_pace * m.f_usage * m.f_home, 4)} = ${f(m.rate, 4)} por minuto`);
        await say(`  [proyección] ${f(m.rate, 4)} × ${f(m.min, 2)} min = ${f(st.proj, 2)} ${lab}`, "hi");
        await step(4);
        await say(`  [monte carlo] ${N_SIMS.toLocaleString("es")} partidos: minutos ~ Normal → ${lab} | minutos ~ Binomial negativa(k=${m.k >= 1e5 ? "∞, Poisson" : f(m.k, 2)})`);
      } else {
        const opp = { targets: "targets", carries: "acarreos", attempts: "intentos de pase", "targets+carries": "toques (targets + acarreos)" }[m.opp] || m.opp;
        await step(1);
        await say(`  [oportunidades] ${opp} esperados μ=${f(m.opp_mu, 2)}${m.opp_k ? ` · dispersión k=${m.opp_k >= 1e5 ? "∞" : f(m.opp_k, 2)}` : ""}`);
        await step(2);
        await say(m.model === "count" ? `  [tasa] cuenta directa de ${opp}` : `  [eficiencia] ${m.model === "rec" ? "recepción por target" : m.model === "yards" ? "yardas por oportunidad" : "touchdowns por oportunidad"} = ${f(m.eff, 4)}`);
        await step(3);
        await say(`  [proyección] ${m.model === "count" ? f(m.opp_mu, 2) : `${f(m.opp_mu, 2)} × ${f(m.eff, 4)}`} = ${f(st.proj, 2)} ${lab}`, "hi");
        await step(4);
        await say(`  [monte carlo] ${N_SIMS.toLocaleString("es")} partidos: ${{ td: "TD ~ Poisson(λ)", anytd: "TD ~ Poisson(λ)", count: "N ~ Binomial negativa", rec: "N ~ Binomial negativa → recepciones ~ Binomial(N, eff)", yards: `N ~ Binomial negativa → yardas ~ Gamma(N·${f(m.alpha, 2)}, eff/${f(m.alpha, 2)})` }[m.model]}`);
      }
      // simulación real, en trozos para que se vea crecer la distribución
      const draw = sampler(m), thr = m.model === "yards" ? L - 0.5 : L, bin = m.model === "yards" ? 10 : 1;
      const counts = new Map(); let hits = 0;
      for (let n = 0; n < N_SIMS;) {
        if (!alive()) return;
        for (const end = Math.min(N_SIMS, n + 700); n < end; n++) {
          const x = draw(); if (x >= thr) hits++;
          const b = Math.floor(x / bin); counts.set(b, (counts.get(b) || 0) + 1);
        }
        W.hist = { counts, bin, line: L, n, hits }; drawHist();
        await frame();
      }
      W.simsTotal = (W.simsTotal || 0) + N_SIMS;
      const raw = hits / N_SIMS, cal = platt(raw, m.platt);
      await say(`  [resultado] ${hits.toLocaleString("es")} de ${N_SIMS.toLocaleString("es")} simulaciones ≥ ${L} → p bruta = ${(raw * 100).toFixed(1)}%`);
      await step(5);
      await say(`  [calibración] p = 1 / (1 + e^−(${f(m.platt[0], 3)} + ${f(m.platt[1], 3)}·logit ${(raw * 100).toFixed(1)}%)) = ${(cal * 100).toFixed(1)}%`);
      await say(`         servidor: ${(st.p * 100).toFixed(1)}% · aquí: ${(cal * 100).toFixed(1)}% · diferencia ${Math.abs(cal - st.p) * 100 < 1.5 ? "solo por azar de la simulación ✓" : `${(Math.abs(cal - st.p) * 100).toFixed(1)} pts`}`, "ok");
      await step(6);
      await say(`  [validación] ${st.validation}${st.ece != null ? ` · error de calibración ${(st.ece * 100).toFixed(1)}%` : ""}`);
      await step(7);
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
    if (el) el.innerHTML = `<span><b>${W.done}</b> jugadores repasados</span><span><b>${W.cands}</b> candidatos</span><span><b>${(W.simsTotal || 0).toLocaleString("es")}</b> simulaciones</span>${round > 1 ? `<span>vuelta ${round}</span>` : ""}`;
  }
}

// ------------------------------------------------------------------ dibujo: bot con tentáculos
function bright(hex) {
  if (!/^#[0-9a-f]{6}$/i.test(hex || "")) return false;
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
  return 0.299 * r + 0.587 * g + 0.114 * b > 70;
}
function fit(c) {
  const r = c.getBoundingClientRect(), d = Math.min(devicePixelRatio || 1, 3);
  if (c.width !== Math.round(r.width * d)) { c.width = Math.round(r.width * d); c.height = Math.round(r.height * d); }
  const g = c.getContext("2d"); g.setTransform(d, 0, 0, d, 0, 0); return [g, r.width, r.height];
}
const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;

function drawBot(alive) {
  const c = document.getElementById("bot-canvas");
  const loop = (now) => {
    if (!alive() || !c.isConnected) return;
    const [g, w, hgt] = fit(c), cx = w / 2, cy = hgt / 2, t = calm ? 0 : now / 1000;
    g.clearRect(0, 0, w, hgt);
    const nodes = NODES.map((_, i) => { const a = -Math.PI / 2 + (i * 2 * Math.PI) / NODES.length; return [cx + Math.cos(a) * (w / 2 - 46), cy + Math.sin(a) * (hgt / 2 - 22), a]; });
    nodes.forEach(([nx, ny, a], i) => {
      const on = i === W.active, glow = on ? Math.max(0, 1 - (now - W.pulse) / 900) : 0;
      const segs = 26, len = Math.hypot(nx - cx, ny - cy), px = -(ny - cy) / len, py = (nx - cx) / len;
      const reach = on ? 1 : 0.62 + 0.05 * Math.sin(t * 1.3 + i);
      const pts = [];
      for (let k = 0; k <= segs; k++) {
        const s = k / segs, env = Math.sin(Math.PI * s) * (1 - s * 0.3);
        const wig = (on ? 9 : 6) * env * Math.sin(t * (on ? 3.2 : 1.6) + s * 7 + i * 1.7);
        pts.push([cx + (nx - cx) * s * reach + px * wig, cy + (ny - cy) * s * reach + py * wig]);
      }
      for (let k = 0; k < segs; k++) { // tentáculo que se afina hacia la punta
        g.beginPath(); g.moveTo(...pts[k]); g.lineTo(...pts[k + 1]);
        g.lineWidth = (on ? 7 : 5) * (1 - k / segs) + 1;
        g.strokeStyle = on ? W.tint : "rgba(120, 220, 180, .35)";
        g.shadowColor = on ? W.tint : "transparent"; g.shadowBlur = on ? 10 + glow * 14 : 0;
        g.stroke();
      }
      g.shadowBlur = 0;
      if (on) for (let d = 0; d < 3; d++) { // datos que viajan por el tentáculo hacia el núcleo
        const q = pts[Math.floor(((1 - ((t * 0.9 + d / 3) % 1)) * segs))];
        g.fillStyle = "#eafff5"; g.beginPath(); g.arc(q[0], q[1], 2.4, 0, 7); g.fill();
      }
      g.font = `${on ? 700 : 500} 10px ui-monospace, Menlo, Consolas, monospace`;
      g.textAlign = Math.abs(Math.cos(a)) < 0.3 ? "center" : Math.cos(a) > 0 ? "right" : "left";
      g.fillStyle = on ? "#eafff5" : "rgba(150, 230, 200, .55)";
      g.fillText(NODES[i], nx + (g.textAlign === "left" ? -30 : g.textAlign === "right" ? 30 : 0), ny + (Math.sin(a) > 0.3 ? 14 : Math.sin(a) < -0.3 ? -6 : 4));
    });
    const r = 34 + (calm ? 0 : 2 * Math.sin(t * 2)); // núcleo
    const grd = g.createRadialGradient(cx, cy, 4, cx, cy, r + 14);
    grd.addColorStop(0, "rgba(234, 255, 245, .9)"); grd.addColorStop(0.55, W.tint); grd.addColorStop(1, "rgba(0, 0, 0, 0)");
    g.fillStyle = grd; g.beginPath(); g.arc(cx, cy, r + 14, 0, 7); g.fill();
    requestAnimationFrame(loop);
  };
  requestAnimationFrame(loop);
}

function drawHist() {
  const c = document.getElementById("bot-hist"), H = W.hist;
  if (!c || !H) return;
  const [g, w, hgt] = fit(c);
  g.clearRect(0, 0, w, hgt);
  const keys = [...H.counts.keys()], lo = Math.min(...keys), hi = Math.max(...keys, Math.floor(H.line / H.bin));
  const max = Math.max(...H.counts.values()), bw = (w - 20) / (hi - lo + 1);
  for (let b = lo; b <= hi; b++) {
    const v = H.counts.get(b) || 0, bh = (v / max) * (hgt - 34);
    g.fillStyle = b * H.bin >= H.line - (H.bin > 1 ? 0.5 : 0) ? W.tint : "rgba(150, 230, 200, .35)";
    g.fillRect(10 + (b - lo) * bw, hgt - 18 - bh, Math.max(1, bw - 1), bh);
  }
  const lx = 10 + (H.line / H.bin - lo) * bw;
  g.strokeStyle = "#eafff5"; g.setLineDash([4, 3]); g.beginPath(); g.moveTo(lx, 8); g.lineTo(lx, hgt - 18); g.stroke(); g.setLineDash([]);
  g.font = "600 11px ui-monospace, Menlo, Consolas, monospace"; g.fillStyle = "#eafff5"; g.textAlign = "left";
  g.fillText(`${H.n.toLocaleString("es")} / ${N_SIMS.toLocaleString("es")} simulaciones · ≥ ${H.line}: ${((H.hits / Math.max(H.n, 1)) * 100).toFixed(1)}%`, 10, 14);
  g.fillStyle = "rgba(150, 230, 200, .7)"; g.fillText(`${lo * H.bin}`, 10, hgt - 4); g.textAlign = "right"; g.fillText(`${hi * H.bin}`, w - 10, hgt - 4);
}
