// Pestaña "Trabajo": el robot de tres patas (imagen del usuario) atrapa con sus tentáculos cada dato que analiza y repite en vivo, jugador por jugador, los cálculos REALES del último
// análisis del servidor. Usa los parámetros exactos que publica el servidor (stats[s].math) y las mismas fórmulas
// que el motor de Python (nba_model.simulate / nfl_model.samples): 20 000 simulaciones por jugador, en el teléfono.
// No cambia ninguna probabilidad: muestra la del servidor y la recalculada aquí, una al lado de la otra.

const N_SIMS = 20000;
const W = { run: 0 }; // estado de la ejecución visible (una a la vez)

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
  Object.assign(W, { hist: null, done: 0, cands: 0, simsTotal: 0, tint: "#39ff9f", chips: [], arms: [{}, {}, {}], flash: 0 });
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
  // cada dato real que se calcula aparece en la ventana y un tentáculo lo atrapa
  const step = async (...chips) => { chips.forEach(catchData); await wait(260); };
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
        await say(`  [monte carlo] ${N_SIMS.toLocaleString("es")} partidos: minutos ~ Normal → ${lab} | minutos ~ Binomial negativa(k=${m.k >= 1e5 ? "∞, Poisson" : f(m.k, 2)})`);
      } else {
        const opp = { targets: "targets", carries: "acarreos", attempts: "intentos de pase", "targets+carries": "toques (targets + acarreos)" }[m.opp] || m.opp;
        await step(`μ ${f(m.opp_mu, 2)}`);
        await say(`  [oportunidades] ${opp} esperados μ=${f(m.opp_mu, 2)}${m.opp_k ? ` · dispersión k=${m.opp_k >= 1e5 ? "∞" : f(m.opp_k, 2)}` : ""}`);
        await step(m.model === "count" ? `${opp}` : `eff ${f(m.eff, 4)}`);
        await say(m.model === "count" ? `  [tasa] cuenta directa de ${opp}` : `  [eficiencia] ${m.model === "rec" ? "recepción por target" : m.model === "yards" ? "yardas por oportunidad" : "touchdowns por oportunidad"} = ${f(m.eff, 4)}`);
        await step(`proy ${f(st.proj, 2)}`);
        await say(`  [proyección] ${m.model === "count" ? f(m.opp_mu, 2) : `${f(m.opp_mu, 2)} × ${f(m.eff, 4)}`} = ${f(st.proj, 2)} ${lab}`, "hi");
        await step(`20 000 simulaciones`);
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
      await step(`${hits.toLocaleString("es")} ≥ ${L}`, `p ${(cal * 100).toFixed(1)}%`);
      await say(`  [calibración] p = 1 / (1 + e^−(${f(m.platt[0], 3)} + ${f(m.platt[1], 3)}·logit ${(raw * 100).toFixed(1)}%)) = ${(cal * 100).toFixed(1)}%`);
      await say(`         servidor: ${(st.p * 100).toFixed(1)}% · aquí: ${(cal * 100).toFixed(1)}% · diferencia ${Math.abs(cal - st.p) * 100 < 1.5 ? "solo por azar de la simulación ✓" : `${(Math.abs(cal - st.p) * 100).toFixed(1)} pts`}`, "ok");
      await step(st.ece != null ? `ECE ${(st.ece * 100).toFixed(1)}%` : "validación");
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
    if (el) el.innerHTML = `<span><b>${W.done}</b> jugadores repasados</span><span><b>${W.cands}</b> candidatos</span><span><b>${(W.simsTotal || 0).toLocaleString("es")}</b> simulaciones</span>${round > 1 ? `<span>vuelta ${round}</span>` : ""}`;
  }
}

// ------------------------------------------------------------------ dibujo: robot de tres patas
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

// ------------------------------------------------------------------ sonido (sintetizado aquí, sin archivos)
// Música "hacker" original: bajo en la menor a 118 ppm, bombo, charles y arpegio; y ruidos metálicos del robot.
const SND = { ctx: null, on: false, out: null, timer: 0, next: 0, step: 0 };
function soundState(btn, alive) {
  btn.textContent = SND.on ? "🔊 Sonido" : "🔈 Sonido"; btn.setAttribute("aria-pressed", SND.on);
  clearInterval(SND.timer);
  if (!SND.on) { if (SND.out) SND.out.gain.setTargetAtTime(0, SND.ctx.currentTime, 0.05); return; }
  if (!SND.ctx) { SND.ctx = new AudioContext(); SND.out = SND.ctx.createGain(); SND.out.connect(SND.ctx.destination); }
  const c = SND.ctx; c.resume(); SND.out.gain.setTargetAtTime(0.22, c.currentTime, 0.05);
  const resume = () => c.resume(); addEventListener("pointerdown", resume, { once: true }); // móvil: necesita un toque
  SND.next = c.currentTime + 0.05;
  SND.timer = setInterval(() => { // programador con margen: el ritmo no depende de la pantalla
    if (!alive()) { clearInterval(SND.timer); SND.out.gain.setTargetAtTime(0, c.currentTime, 0.05); return; }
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

// Robot: la imagen enviada por el usuario montada como un robot de verdad: cuerpo con cabeza, manojo de tentáculos
// y tres patas de dos piezas rígidas (muslo y espinilla) que solo giran en la cadera y en la rodilla, así nunca
// pierden la forma. Los pies se quedan en el suelo mientras el cuerpo se mueve (cinemática inversa), dan pasos y
// cada pata va a por un dato real, lo atrapa con el pie y lo sube a la cabeza.
const IW = 1024, IH = 1536, SRC = 768 / 1024; // coordenadas de la imagen original; las capas están a 768 px
const ROBOT = { body: new Image(), tent: new Image(), legs: new Image() };
ROBOT.body.src = "img/robot-body.webp"; ROBOT.tent.src = "img/robot-tent.webp"; ROBOT.legs.src = "img/robot-legs.webp";
// Cadera, rodilla y pie de cada pata (izquierda, delantera, derecha) y sus piezas en robot-legs.webp:
// [x, y, ancho, alto] dentro de esa imagen y [x, y] de la esquina de la pieza en la imagen original.
const LEGS = [
  { hip: [300, 580], knee: [90, 960], foot: [95, 1240], a: [0, 0, 223, 353, 62, 610], b: [227, 0, 141, 334, 12, 959] },
  { hip: [270, 610], knee: [420, 1110], foot: [400, 1500], a: [372, 0, 195, 470, 263, 644], b: [571, 0, 198, 424, 289, 1109] },
  { hip: [455, 520], knee: [840, 1090], foot: [930, 1330], a: [773, 0, 433, 535, 426, 559], b: [1210, 0, 179, 301, 831, 1083] },
];
const FEET = LEGS.map((L) => L.foot), NECK = [470, 330], EYE = [640, 105], FLOOR = 1150; // bajo FLOOR solo hay sombras
const dir = (p, q) => Math.atan2(q[1] - p[1], q[0] - p[0]), wrap = (a) => Math.atan2(Math.sin(a), Math.cos(a));
for (const L of LEGS) {
  L.l1 = Math.hypot(L.knee[0] - L.hip[0], L.knee[1] - L.hip[1]); L.l2 = Math.hypot(L.foot[0] - L.knee[0], L.foot[1] - L.knee[1]);
  L.t1 = dir(L.hip, L.knee); L.t2 = dir(L.knee, L.foot); L.bend = Math.sign(wrap(L.t1 - dir(L.hip, L.foot)));
}
// Dos huesos: con la cadera en H y el pie buscando T, giro del muslo (r1) y de la espinilla (r2), rodilla K y pie F.
function ik(L, H, T) {
  const dx = T[0] - H[0], dy = T[1] - H[1], d = Math.hypot(dx, dy) || 1;
  const dc = Math.min(Math.max(d, Math.abs(L.l1 - L.l2) + 1), (L.l1 + L.l2) * 0.999); // la pata no da más de sí
  const f1 = Math.atan2(dy, dx) + L.bend * Math.acos((L.l1 ** 2 + dc ** 2 - L.l2 ** 2) / (2 * L.l1 * dc));
  const K = [H[0] + L.l1 * Math.cos(f1), H[1] + L.l1 * Math.sin(f1)], F = [H[0] + (dx * dc) / d, H[1] + (dy * dc) / d];
  return { r1: wrap(f1 - L.t1), r2: wrap(dir(K, F) - L.t2), K, F };
}
console.assert(LEGS.every((L) => { const r = ik(L, L.hip, L.foot); return Math.abs(r.r1) + Math.abs(r.r2) < 1e-6; }), "ik: en reposo la pata no gira");

function catchData(text) {
  let best = null, far = -1; // de 12 sitios al azar, el más alejado de las demás etiquetas: no se amontonan
  for (let i = 0; i < 12; i++) {
    const x = 0.08 + Math.random() * 0.84, y = 0.56 + Math.random() * 0.36; // abajo: al alcance de las patas
    const d = Math.min(9, ...W.chips.map((c) => Math.hypot((c.x - x) * 2.2, c.y - y)));
    if (d > far) { far = d; best = { x, y }; }
  }
  W.chips.push({ text, ...best, born: performance.now(), arm: -1 });
  if (W.chips.length > 9) W.chips.shift();
}
const lerp = (a, b, k) => a + (b - a) * k;
const ease = (k) => (k < 0.5 ? 2 * k * k : 1 - (-2 * k + 2) ** 2 / 2);

const rnd = (n) => { const s = Math.sin(n * 12.9898) * 43758.5453; return s - Math.floor(s); };
function pose(now, t) {
  const seg = Math.floor(t / 1.1), e = ease(Math.min(1, (t % 1.1) / 0.32)); // giro de servo y parada
  const scan = lerp(rnd(seg - 1) - 0.5, rnd(seg) - 0.5, e) * 0.16;
  const target = W.arms.find((a) => a.chip)?.chip, focus = target ? Math.min(1, (now - (W.arms.find((a) => a.chip).start)) / 350) : 0;
  W.focus = lerp(W.focus || 0, focus, 0.12);
  const lean = target ? (target.x - 0.5) : 0;
  const moving = e < 1 ? 0.8 : 0;
  if (seg !== W.seg) { W.seg = seg; servo(); }
  W.pose = {
    angle: lerp(scan, lean * 0.22 + (target ? 0.05 : 0), W.focus), // cabeza: escanea o mira el dato
    sway: lerp(22 * Math.sin(t * 1.4), lean * 70, W.focus),           // cuerpo: se inclina hacia el dato
    bob: 14 * Math.abs(Math.sin(t * 2.2)) ** 3,                        // pistón al marchar
    buzz: moving * Math.sin(now * 0.09),                               // vibración del motor
  };
}
function lifts(t) { // marcha en el sitio: cada pata se levanta por turnos y aterriza con un golpe seco
  return FEET.map((_, i) => {
    const ph = (t * 0.9 + i / 3) % 1;
    if (ph < 0.28) return Math.sin((ph / 0.28) * Math.PI) ** 0.7;
    if (ph < 0.34) return -0.12 * Math.sin(((ph - 0.28) / 0.06) * Math.PI); // golpe al aterrizar
    return 0;
  });
}

function drawBot(alive) {
  const c = document.getElementById("bot-canvas");
  const loop = (now) => {
    if (!alive() || !c.isConnected) return;
    const [g, w, hgt] = fit(c), t = calm ? 0 : now / 1000;
    g.clearRect(0, 0, w, hgt);
    if (![ROBOT.body, ROBOT.tent, ROBOT.legs].every((im) => im.complete)) { requestAnimationFrame(loop); return; }
    const k = (hgt - 16) / IH, ox = (w - IW * k) / 2, oy = 8; // escala de imagen → pantalla
    const P = (x, y) => [ox + x * k, oy + y * k];
    pose(now, t); W.lifts = lifts(t);
    const B = [W.pose.sway + W.pose.buzz, W.pose.bob]; // el cuerpo entero se mueve como una pieza
    const ca = Math.cos(W.pose.angle), sa = Math.sin(W.pose.angle), ex = EYE[0] - NECK[0], ey = EYE[1] - NECK[1];
    const head = P(NECK[0] + B[0] + ex * ca - ey * sa, NECK[1] + B[1] + ex * sa + ey * ca); // cabina: allí acaban los datos
    // cada dato nuevo lo atrapa la pata libre que tenga el pie más cerca
    for (const ch of W.chips.filter((c) => c.arm < 0 && now - c.born > 250)) {
      const idle = [0, 1, 2].filter((i) => !W.arms[i].chip);
      if (!idle.length) break;
      const cx = (ch.x * w - ox) / k, cy = (ch.y * hgt - oy) / k;
      const i = idle.sort((a, b) => Math.hypot(FEET[a][0] - cx, FEET[a][1] - cy) - Math.hypot(FEET[b][0] - cx, FEET[b][1] - cy))[0];
      ch.arm = i; Object.assign(W.arms[i], { chip: ch, start: now, from: [cx, cy] }); servo();
    }
    // adónde va cada pie: marcha en el sitio o el ciclo atrapar → levantar → lanzar a la cabeza
    const rig = LEGS.map((L, i) => {
      const a = W.arms[i], [fx, fy] = L.foot, H = [L.hip[0] + B[0], L.hip[1] + B[1]];
      if (!a.chip) { const l = W.lifts[i]; return ik(L, H, [fx + 16 * l * (i === 0 ? -1 : 1), fy - 52 * l]); }
      const ch = a.chip, q = (now - a.start) / 1600, up = [fx, fy - 170];
      let T, hold = true;
      if (q < 0.35) { const e = ease(q / 0.35); T = [lerp(fx, a.from[0], e), lerp(fy, a.from[1], e) - 50 * Math.sin(Math.PI * e)]; hold = false; }
      else if (q < 0.5) { T = a.from; if (!a.got) { a.got = true; clank(); } } // lo atrapa: golpe metálico
      else if (q < 0.78) { const e = ease((q - 0.5) / 0.28); T = [lerp(a.from[0], up[0], e), lerp(a.from[1], up[1], e)]; }
      else if (q < 1) { // lo lanza a la cabeza y el pie vuelve al suelo
        const e = ease((q - 0.78) / 0.22); T = [fx, lerp(up[1], fy, e)]; hold = false;
        a.toss ||= [ch.x * w, ch.y * hgt]; ch.x = lerp(a.toss[0], head[0], e) / w; ch.y = lerp(a.toss[1], head[1], e) / hgt;
      } else { W.chips.splice(W.chips.indexOf(ch), 1); Object.assign(a, { chip: null, got: false, toss: null }); W.flash = now; chomp(); T = L.foot; hold = false; }
      const r = ik(L, H, T);
      if (hold && a.got) { const [px, py] = P(r.F[0], r.F[1] - 25); ch.x = px / w; ch.y = py / hgt; ch.held = true; } // va pegado al pie
      return r;
    });
    W.lifts.forEach((l, i) => { if (!W.arms[i].chip && l < 0 && !(W.land?.[i])) clank(); (W.land ||= [])[i] = l < 0; }); // golpe al pisar
    // sombras del suelo (quietas), patas, cuerpo, tentáculos y cabeza
    g.drawImage(ROBOT.body, 0, FLOOR * SRC, IW * SRC, (IH - FLOOR) * SRC, ox, oy + FLOOR * k, IW * k, (IH - FLOOR) * k);
    const piece = (r, at, rot, pivot) => {
      g.save(); g.translate(...P(...at)); g.rotate(rot);
      g.drawImage(ROBOT.legs, r[0] * SRC, r[1] * SRC, r[2] * SRC, r[3] * SRC, (r[4] - pivot[0]) * k, (r[5] - pivot[1]) * k, r[2] * k, r[3] * k);
      g.restore();
    };
    for (const i of [2, 0, 1]) { // la derecha queda detrás y la delantera delante
      const L = LEGS[i], R = rig[i];
      piece(L.b, R.K, R.r1 + R.r2, L.knee); // espinilla, gira en la rodilla
      piece(L.a, [L.hip[0] + B[0], L.hip[1] + B[1]], R.r1, L.hip); // muslo, gira en la cadera
    }
    g.drawImage(ROBOT.body, 0, 336 * SRC, IW * SRC, (FLOOR - 336) * SRC, ...P(B[0], 336 + B[1]), IW * k, (FLOOR - 336) * k);
    for (let x = 575; x < IW; x += 8) { // tentáculos: tiras que ondean desde el cuello
      const p = (x - 575) / 450, ax = p * 10 * Math.sin(t * 1.6 + p * 4), ay = p * 18 * Math.sin(t * 2.3 + p * 6);
      g.drawImage(ROBOT.tent, x * SRC, 380 * SRC, 9 * SRC, 530 * SRC, ...P(x + B[0] + ax, 380 + B[1] + ay), 9 * k + 0.6, 530 * k);
    }
    g.save(); g.translate(...P(NECK[0] + B[0], NECK[1] + B[1])); g.rotate(W.pose.angle); // cabeza: gira como un servo
    g.drawImage(ROBOT.body, 0, 0, IW * SRC, 346 * SRC, -NECK[0] * k, -NECK[1] * k, IW * k, 346 * k);
    g.restore();
    // destello en la cabina al tragarse un dato
    const glow = Math.max(0, 1 - (now - W.flash) / 700);
    if (glow > 0) {
      const r = g.createRadialGradient(head[0], head[1], 0, head[0], head[1], 46 * k * 8);
      r.addColorStop(0, W.tint); r.addColorStop(1, "transparent");
      g.globalAlpha = glow * 0.8; g.fillStyle = r; g.beginPath(); g.arc(head[0], head[1], 46 * k * 8, 0, 7); g.fill(); g.globalAlpha = 1;
    }
    // etiquetas con los datos reales que está analizando
    g.font = "700 11px ui-monospace, Menlo, Consolas, monospace"; g.textAlign = "center"; g.textBaseline = "middle";
    for (const ch of W.chips) {
      const x = ch.x * w, y = ch.y * hgt + (ch.held ? 0 : 3 * Math.sin(t * 2 + ch.x * 9)), tw = g.measureText(ch.text).width + 14;
      g.globalAlpha = Math.min(1, (now - ch.born) / 250) * (ch.held ? 0.9 : 1);
      g.fillStyle = "rgba(10, 14, 20, .86)"; g.strokeStyle = W.tint; g.lineWidth = 1.2;
      g.beginPath(); g.roundRect(x - tw / 2, y - 10, tw, 20, 10); g.fill(); g.stroke();
      g.fillStyle = "#eafff5"; g.fillText(ch.text, x, y + 0.5);
      g.globalAlpha = 1;
    }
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
