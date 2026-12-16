// Pestaña "Asistente": chat que contesta con el motor de Stats IA (assistant-core.js). Sin IA de pago ni claves:
// todo lo que dice sale de los JSON reales del servidor o de fórmulas que se pueden repetir.
import { parse, analyze, factors, N_MC } from "./assistant-core.js";
import { LANG } from "./i18n.js";

const HKEY = "asis-hist";
const S = { msgs: [], ctx: { lang: LANG }, busy: false };
const T = {
  es: { hello: "¿Qué quieres saber hoy de deporte?", ph: "Pregunta por un jugador, una estadística o el Top 5…", send: "Enviar", mic: "Hablar",
    find: "Buscando al jugador en los datos de hoy", form: "Leyendo sus últimos partidos reales", mc: `Motor A: ${N_MC.toLocaleString("es-ES")} simulaciones`,
    motorB: "Motor B: modelo independiente de forma reciente", validate: "Validador independiente", recent: "Consultas recientes" },
  en: { hello: "What do you want to know about sports today?", ph: "Ask about a player, a stat or the Top 5…", send: "Send", mic: "Speak",
    find: "Finding the player in today's data", form: "Reading their latest real games", mc: `Engine A: ${N_MC.toLocaleString("en-US")} simulations`,
    motorB: "Engine B: independent recent-form model", validate: "Independent validator", recent: "Recent questions" },
};
const L = (k, lg = LANG) => T[lg][k];
const EX = { es: ["¿Shai Gilgeous-Alexander hará 30 puntos?", "Top 5 de hoy", "¿Qué partidos hay hoy?", "¿Cómo va el historial?"],
  en: ["Will Shai Gilgeous-Alexander score 30 points?", "Today's top 5", "What games are on today?", "How is the record going?"] };

export function assistant(state, h) {
  requestAnimationFrame(() => bindChat(state, h));
  const recent = JSON.parse(localStorage.getItem(HKEY) || "[]");
  return `<h1>Asistente</h1>
  <p class="sub">${LANG === "en" ? "Answers only with real data and Stats IA's own engine. It never invents numbers and does not guarantee results."
    : "Responde solo con datos reales y el motor propio de Stats IA. Nunca inventa números ni garantiza resultados."}</p>
  <div class="chat" id="chat" aria-live="polite">
    <div class="msg bot"><div class="bubble">${L("hello")}</div>
      <div class="ex">${EX[LANG].map((x) => `<button type="button" class="chip" data-ask="${h.esc(x)}">${h.esc(x)}</button>`).join("")}</div></div>
    ${S.msgs.join("")}
  </div>
  ${recent.length ? `<details class="recent"><summary>${L("recent")}</summary>${recent.slice(0, 15).map((x) => `<button type="button" class="chip" data-ask="${h.esc(x)}">${h.esc(x)}</button>`).join("")}</details>` : ""}
  <form class="ask" id="ask" autocomplete="off">
    <input id="ask-in" type="text" enterkeyhint="send" placeholder="${L("ph")}" aria-label="${L("ph")}">
    ${SR ? `<button type="button" class="icon-btn" id="mic" aria-label="${L("mic")}" aria-pressed="false"><svg viewBox="0 0 24 24" width="20" height="20"><path fill="currentColor" d="M12 14a3 3 0 0 0 3-3V5a3 3 0 0 0-6 0v6a3 3 0 0 0 3 3Zm5-3a5 5 0 0 1-10 0H5a7 7 0 0 0 6 6.9V21h2v-3.1A7 7 0 0 0 19 11Z"/></svg></button>` : ""}
    <button class="send" type="submit">${L("send")}</button>
  </form>`;
}
const SR = window.SpeechRecognition || window.webkitSpeechRecognition;

function bindChat(state, h) {
  const form = document.getElementById("ask"), input = document.getElementById("ask-in"), chat = document.getElementById("chat");
  if (!form || form.dataset.bound) return;
  form.dataset.bound = 1;
  chat.lastElementChild?.scrollIntoView({ block: "end" });
  h.chartDrag(chat);
  form.addEventListener("submit", (e) => { e.preventDefault(); const q = input.value.trim(); if (q) { input.value = ""; ask(q, state, h); } });
  document.querySelectorAll("[data-ask]").forEach((b) => b.addEventListener("click", () => ask(b.dataset.ask, state, h)));
  chat.addEventListener("click", (e) => { const o = e.target.closest("[data-open]"); if (o) h.openDetail(o.dataset.open, o.dataset.stat || undefined); });
  const mic = document.getElementById("mic");
  if (mic) mic.addEventListener("click", () => {
    const r = new SR(); r.lang = LANG === "en" ? "en-US" : "es-ES"; r.interimResults = false;
    mic.setAttribute("aria-pressed", "true");
    r.onresult = (e) => { const q = e.results[0][0].transcript; ask(q, state, h); };
    r.onend = r.onerror = () => mic.setAttribute("aria-pressed", "false");
    r.start();
  });
}

const wait = (ms) => new Promise((r) => setTimeout(r, ms));
async function ask(text, state, h) {
  if (S.busy) return;
  S.busy = true;
  const chat = document.getElementById("chat");
  const recent = [text, ...JSON.parse(localStorage.getItem(HKEY) || "[]").filter((x) => x !== text)].slice(0, 30);
  localStorage.setItem(HKEY, JSON.stringify(recent));
  const user = `<div class="msg me"><div class="bubble">${h.esc(text)}</div></div>`;
  S.msgs.push(user); chat.insertAdjacentHTML("beforeend", user);
  const work = document.createElement("div"); work.className = "msg bot"; work.innerHTML = `<div class="steps"></div>`; chat.append(work);
  work.scrollIntoView({ block: "end", behavior: "smooth" });
  if (!state.form) state.form = await h.load("form.json");
  let out;
  try { out = answer(text, state, h); } catch (e) { out = { lg: S.ctx.lang, html: `<div class="bubble">${S.ctx.lang === "en" ? "Something failed while computing; nothing was invented." : "Algo falló al calcular; no se inventa nada."} <small class="muted">${h.esc(e.message)}</small></div>`, trace: [] }; }
  // indicador de proceso: muestra los pasos que de verdad se ejecutaron
  const steps = work.querySelector(".steps");
  for (const k of out.trace) { steps.insertAdjacentHTML("beforeend", `<div class="step">✓ ${L(k, out.lg)}</div>`); await wait(170); }
  work.innerHTML = out.html;
  S.msgs.push(work.outerHTML);
  h.chartDrag(work);
  work.scrollIntoView({ block: "start", behavior: "smooth" });
  S.busy = false;
}

// ------------------------------------------------------------------ respuestas
function answer(text, state, h) {
  const P = state.players?.players || [], lg0 = S.ctx.lang;
  const q = parse(text, S.ctx, P), lg = q.lang, es = lg === "es";
  S.ctx.lang = lg;
  const D = { players: P, form: state.form, validation: state.validation, updated_at: state.players?.updated_at };
  const bub = (s) => `<div class="bubble">${s}</div>`;
  const src = (extra = "") => `<p class="src">${es ? "Fuentes" : "Sources"}: ESPN${extra}; ${es ? "motor propio de Stats IA" : "Stats IA's own engine"} · ${es ? "datos del" : "data from"} ${h.dayTime(state.players?.updated_at)}</p>`;
  if (!P.length) return { lg, trace: [], html: bub(es ? "Todavía no hay datos del servidor. Prueba en unos minutos." : "There is no server data yet. Try again in a few minutes.") };
  const row = (c, s = Object.keys(c.stats || {})[0]) => !c.stats?.[s] ? "" : `<button type="button" class="arow" data-open="${h.esc(c.player_id)}" data-stat="${h.esc(s)}">${h.img(c.headshot, "photo sm", c.name)}<span><b>${h.esc(c.name)}</b><small>${h.esc(c.team.abbr)} ${c.is_home ? "vs" : "@"} ${h.esc(c.opp.abbr)} · ${h.dayTime(c.start_time)}</small></span>
    <span class="r"><b>${h.esc(h.LABEL[s] || s)} ${c.stats[s].line}+</b><small>${h.pct(c.stats[s].p)}</small></span></button>`;

  if (q.intent === "other_sport") return { lg, trace: [], html: bub(es
    ? "Stats IA todavía no tiene datos ni modelos de MLB, fútbol ni fútbol universitario: hoy solo analiza NBA y NFL. No voy a inventar una respuesta; cuando esos deportes tengan datos reales y un modelo validado, podré contestarte."
    : "Stats IA doesn't have data or models for MLB, soccer or college football yet: today it only analyzes the NBA and NFL. I won't invent an answer; once those sports have real data and a validated model I can answer you.") };
  if (q.intent === "ambiguous") return { lg, trace: ["find"], html: bub(es ? "Encontré varios jugadores con ese nombre. ¿Cuál quieres?" : "I found several players with that name. Which one?")
    + `<div class="alist">${q.players.slice(0, 6).map((c) => row(c, c.best || undefined)).join("")}</div>` };
  if (q.intent === "compare") {
    const rs = q.players.slice(0, 4).map((c) => analyze(D, c.player_id, q.stat && c.stats[q.stat] ? q.stat : null, q.line));
    const ok = rs.filter((r) => !r.error);
    return { lg, trace: ["find", "form", "mc", "motorB", "validate"], html: bub(es ? "Comparación con el mismo motor y la misma validación:" : "Comparison with the same engine and validation:")
      + `<table class="t"><tr><th></th><th>${es ? "Línea" : "Line"}</th><th>${es ? "Proy." : "Proj."}</th><th>${es ? "Motor" : "Engine"} A</th><th>${es ? "Motor" : "Engine"} B</th><th>L10</th><th>${es ? "Confianza" : "Confidence"}</th></tr>
      ${ok.map((r) => `<tr><td><b>${h.esc(r.c.name)}</b><br><small>${h.esc(h.LABEL[r.stat] || r.stat)}</small></td><td>${r.line}+</td><td>${h.num(r.st.proj)}</td><td>${h.pct(r.pA)}</td><td>${r.B ? h.pct(r.B.p) : "—"}</td><td>${h.pct(r.l10)}</td><td>${confLabel(r.conf, es)}</td></tr>`).join("")}</table>` + src() };
  }
  if (q.intent === "player") {
    const r = analyze(D, q.pid, q.stat, q.line);
    if (r.error === "no_stat") {
      return { lg, trace: r.trace, html: bub(es ? `Para ${h.esc(r.c.name)} el motor no analizó ${h.esc(h.LABEL[r.statWanted] || r.statWanted)} hoy. Sí tengo: ${r.stats.map((s) => h.esc(h.LABEL[s] || s)).join(", ")}.`
        : `For ${h.esc(r.c.name)} the engine did not analyze ${h.esc(h.LABEL[r.statWanted] || r.statWanted)} today. I do have: ${r.stats.map((s) => h.esc(h.LABEL[s] || s)).join(", ")}.`) };
    }
    if (r.error) return { lg, trace: r.trace, html: bub(es ? "Ese jugador no aparece en los partidos que el motor analizó hoy." : "That player isn't in the games the engine analyzed today.") };
    Object.assign(S.ctx, { pid: r.c.player_id, stat: r.stat, line: r.line });
    return { lg, trace: r.trace, html: playerAnswer(r, q, es, h, src) };
  }
  if (q.intent === "top") {
    const top = state.today?.top || [];
    return { lg, trace: [], html: bub(top.length ? (es ? `El Top ${top.length} de hoy, elegido por el motor (probabilidad propia, ya con la prudencia aprendida):` : `Today's top ${top.length}, chosen by the engine (own probability, with the learned caution applied):`)
      : (es ? "Hoy ningún jugador cumple los requisitos de fiabilidad. No se inventan selecciones." : "No player meets the reliability requirements today. Picks are never made up."))
      + `<div class="alist">${top.map((c) => { const p = P.find((x) => x.player_id === c.player_id) || c; return p.stats?.[c.stat] ? row(p, c.stat) : ""; }).join("")}</div>` + src() };
  }
  if (q.intent === "games") {
    const g = new Map(); P.forEach((c) => { const k = c.game_id; if (!g.has(k)) g.set(k, c); });
    return { lg, trace: [], html: bub(es ? `Partidos con jugadores analizados (${g.size}):` : `Games with analyzed players (${g.size}):`)
      + `<table class="t">${[...g.values()].sort((a, b) => String(a.start_time).localeCompare(b.start_time)).map((c) => `<tr><td>${h.img(c.team.logo, "logo")}${h.esc(c.team.abbr)} ${c.is_home ? "vs" : "@"} ${h.img(c.opp.logo, "logo")}${h.esc(c.opp.abbr)}</td><td>${c.league.toUpperCase()}</td><td>${h.dayTime(c.start_time)}</td></tr>`).join("")}</table>` + src() };
  }
  if (q.intent === "injuries" || q.intent === "team") {
    const abbr = new Set(q.teams.map((t) => t.abbr)), list = P.filter((c) => (!abbr.size || abbr.has(c.team.abbr)) && (q.intent === "team" || c.availability !== "available"));
    if (!list.length) return { lg, trace: [], html: bub(es ? "No hay bajas ni dudas registradas en los datos de hoy para eso." : "No absences or doubts are recorded in today's data for that.") + src(" (parte de lesiones)") };
    return { lg, trace: [], html: bub(q.intent === "team" ? (es ? "Jugadores analizados de ese equipo:" : "Analyzed players from that team:") : (es ? "Bajas y dudas según el parte de lesiones de ESPN:" : "Absences and doubts per ESPN's injury report:"))
      + `<table class="t">${list.slice(0, 25).map((c) => `<tr><td><button type="button" class="lnk" data-open="${h.esc(c.player_id)}">${h.esc(c.name)}</button></td><td>${h.esc(c.team.abbr)}</td><td>${h.esc(c.injury?.status || (c.availability === "available" ? (es ? "Disponible" : "Available") : c.availability))}</td></tr>`).join("")}</table>` + src(" (parte de lesiones)") };
  }
  if (q.intent === "record") {
    const items = state.history?.items || [], won = items.filter((i) => i.status === "won").length, lost = items.filter((i) => i.status === "lost").length;
    return { lg, trace: [], html: bub(won + lost ? (es ? `Resultados reales registrados: <b>${won} acertadas</b> y <b>${lost} perdidas</b> (${h.pct(won / (won + lost))}). Nada se borra: las perdidas se quedan en el historial.`
      : `Real recorded results: <b>${won} won</b> and <b>${lost} lost</b> (${h.pct(won / (won + lost))}). Nothing is deleted: losses stay in the record.`)
      : (es ? "Aún no hay resultados evaluados en el historial." : "There are no evaluated results in the record yet.")) };
  }
  S.ctx.lang = lg0 && q.lang === lg0 ? lg0 : q.lang;
  return { lg, trace: [], html: bub(es ? "Puedo analizar a cualquier jugador de NBA o NFL que juegue hoy (por ejemplo: «¿Jokić hará 10 rebotes?»), comparar jugadores, darte el Top 5, los partidos, las bajas o el historial."
    : "I can analyze any NBA or NFL player playing today (e.g. “Will Jokić get 10 rebounds?”), compare players, give you the Top 5, the games, injuries or the record.")
    + `<div class="ex">${EX[lg].map((x) => `<button type="button" class="chip" data-ask="${h.esc(x)}">${h.esc(x)}</button>`).join("")}</div>` };
}

const confLabel = (c, es) => ({ high: es ? "Alta" : "High", medium: es ? "Media" : "Medium", low: es ? "Baja" : "Low", none: es ? "Sin predicción" : "No prediction" })[c];
const CHECK = {
  identity: ["Jugador y equipo identificados", "Player and team identified"], game: ["Rival y fecha del partido", "Opponent and game date"],
  not_started: ["El partido no ha empezado", "The game hasn't started"], available: ["Disponible según el parte", "Available per the report"],
  fresh: ["Datos de menos de 6 horas", "Data less than 6 hours old"], sample: ["Muestra suficiente (≥10 partidos)", "Enough sample (≥10 games)"],
  reproduced: ["Simulación reproduce el número del servidor", "Simulation reproduces the server number"],
  validated: ["Estadística validada en temporadas pasadas", "Stat validated on past seasons"], engines_agree: ["Motores A y B coinciden (<15 puntos)", "Engines A and B agree (<15 points)"],
};
const FACT = { def: ["defensa rival", "opponent defense"], pace: ["ritmo del partido", "game pace"], usage: ["uso por bajas de compañeros", "usage from teammates out"], home: ["localía", "home court"] };

function playerAnswer(r, q, es, h, src) {
  const { c, stat, st, line, pA, mc, B } = r, lab = h.LABEL[stat] || stat, i = es ? 0 : 1;
  const team = (t) => `${h.img(t.logo, "logo")}${h.esc(t.abbr)}`;
  const head = `<div class="ahead">${h.img(c.headshot, "photo", c.name)}<div><b>${h.esc(c.name)}</b><div class="match">${team(c.team)} ${c.is_home ? "vs" : "@"} ${team(c.opp)} · ${h.dayTime(c.start_time)}</div></div></div>`;
  if (pA == null || r.conf === "none") {
    const why = r.checks.filter((x) => !x.ok).map((x) => CHECK[x.key][i]).join(" · ");
    return `<div class="bubble">${head}${es ? "No doy una predicción para esto: no pasa la validación" : "I won't give a prediction for this: it fails validation"} (${h.esc(why || (es ? "sin modelo para esta línea" : "no model for this line"))}).</div>${checks(r, es, h)}${src()}`;
  }
  const verdict = pA >= 0.6 ? (es ? "es más probable que sí" : "it's more likely yes") : pA >= 0.45 ? (es ? "está muy parejo" : "it's a toss-up") : (es ? "es más probable que no" : "it's more likely no");
  const f = factors(st.math), unit = es ? "pts" : "pts";
  const chartGames = r.games.map((g, k) => ({ opp: g.opp, logo: h.teamLogo(c.league, g.opp), date: g.date ? `${+g.date.slice(8)}/${+g.date.slice(5, 7)}` : "", value: r.vals[k] ?? 0, hit: (r.vals[k] ?? 0) >= line }));
  const avg = r.vals.length ? r.vals.reduce((a, b) => a + b, 0) / r.vals.length : null;
  const full = /predic|analiz|analy|proba|chance|hara|will|full|complet|por que|why/.test(q.text.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase());
  return `<div class="bubble">${head}
    <p class="concl"><b>${h.esc(lab)} ${line}+</b>: ${verdict} — <b>${h.pct(pA)}</b> ${es ? "según nuestro motor" : "per our engine"} · ${es ? "fiabilidad del cálculo" : "calculation reliability"} <b>${confLabel(r.conf, es)}</b>.</p>
    ${q.lineNote ? `<p class="muted small">${es ? "Interpreto la línea como" : "I read the line as"} ${h.esc(q.lineNote)}.</p>` : ""}
    <div class="kpis"><div class="kpi"><div class="k">${es ? "Proyección" : "Projection"}</div><div class="v">${h.num(st.proj)}</div></div>
      <div class="kpi"><div class="k">${es ? "Rango 80 %" : "80% range"}</div><div class="v">${mc ? `${h.num(mc.p10, 0)}–${h.num(mc.p90, 0)}` : "—"}</div></div>
      <div class="kpi"><div class="k">L10</div><div class="v">${h.pct(r.l10)}</div></div></div>
  </div>
  <details class="more"${full ? " open" : ""}><summary>${es ? "Análisis completo" : "Full analysis"}</summary>
    <h3>${es ? "Proyección matemática" : "Mathematical projection"}</h3>
    <table class="t"><tr><td>${es ? "Motor" : "Engine"} A (${es ? "modelo del servidor, el mismo del Top 5" : "server model, same as the Top 5"})</td><td><b>${h.pct(pA)}</b>${r.official != null ? (es ? " · número oficial" : " · official number") : ""}</td></tr>
      ${mc ? `<tr><td>${N_MC.toLocaleString(es ? "es-ES" : "en-US")} ${es ? "simulaciones Monte Carlo (calibradas)" : "Monte Carlo simulations (calibrated)"}</td><td>${h.pct(mc.p)} ± ${h.num(mc.se * 100 * 2, 1)} pp</td></tr>
      <tr><td>${es ? "Mediana · media simulada" : "Simulated median · mean"}</td><td>${h.num(mc.p50, 0)} · ${h.num(mc.mean)}</td></tr>` : ""}
      <tr><td>${es ? "Motor" : "Engine"} B (${es ? "solo forma reciente, independiente" : "recent form only, independent"})</td><td>${B ? `${h.pct(B.p)} <small>(${es ? "media" : "mean"} ${h.num(B.mean)}, ${es ? "desv." : "sd"} ${h.num(B.sd)}, n=${B.n})` : "—"}</small></td></tr>
      <tr><td>${es ? "Mercado (Kalshi)" : "Market (Kalshi)"}</td><td>${r.kalshi?.found ? `<a href="${h.esc(r.kalshi.url)}" target="_blank" rel="noopener">${es ? "ver mercado" : "see market"}</a> <small>${es ? "solo referencia; su precio no se usa" : "reference only; its price isn't used"}</small>` : `<small>${es ? "sin mercado; no se usa para calcular" : "no market; never used to compute"}</small>`}</td></tr></table>
    ${r.val?.verdict ? `<p class="muted small">${es ? "Calibración" : "Calibration"}: ${h.esc(r.val.verdict)}${st.math?.recal ? ` · ${es ? "prudencia aprendida aplicada" : "learned caution applied"} (${h.num(st.math.recal, 2)})` : ""}.</p>` : ""}
    <h3>${es ? "Últimos partidos" : "Recent games"}</h3>
    ${chartGames.length ? h.barChart(chartGames, line, avg, st.proj, st.lines || {}, `${c.player_id}|${stat}`, st, true) : `<p class="muted">${es ? "Sin partidos recientes en los datos." : "No recent games in the data."}</p>`}
    <div class="hrs"><span class="hr"><b>L5</b> ${h.pct(r.l5)}</span><span class="hr"><b>L10</b> ${h.pct(r.l10)}</span><span class="hr"><b>vs ${h.esc(c.opp.abbr)}</b> ${h.pct(r.vsRate)} <small>(${r.vsOpp.length})</small></span></div>
    <h3>${es ? "Rival y contexto" : "Opponent and context"}</h3>
    <div class="factors">${f.pos.map((x) => `<div class="factor pos">+${h.num(x.pct, 1)}% · ${FACT[x.key][i]}</div>`).join("")}${f.neg.map((x) => `<div class="factor neg">${h.num(x.pct, 1)}% · ${FACT[x.key][i]}</div>`).join("")}
      ${!f.pos.length && !f.neg.length ? `<p class="muted small">${es ? "El modelo no publica factores de contexto relevantes para esta estadística." : "The model publishes no relevant context factors for this stat."}</p>` : ""}</div>
    <h3>${es ? "Escenarios de riesgo" : "Risk scenarios"}</h3>
    <ul class="risk">${mc ? `<li>${es ? "Escenario malo (1 de cada 10)" : "Bad scenario (1 in 10)"}: ${h.num(mc.p10, 0)} · ${es ? "bueno" : "good"}: ${h.num(mc.p90, 0)}</li>` : ""}
      ${c.participation?.sd ? `<li>${es ? "Minutos/participación inciertos" : "Uncertain minutes/participation"}: ${h.num(c.participation.value)} ± ${h.num(c.participation.sd)}</li>` : ""}
      ${c.injury?.status ? `<li>${h.esc(c.injury.status)}</li>` : ""}
      ${r.anomalies.map((a) => `<li>${es ? "Partido raro" : "Unusual game"} ${h.esc(a.date || "")} vs ${h.esc(a.opp)}: ${h.num(a.value, 0)}${a.why === "min" ? ` (${h.num(a.min, 0)} min)` : ""}</li>`).join("")}</ul>
    <h3>${es ? "Por qué" : "Why"}</h3>
    <p>${es ? `El motor A proyecta ${h.num(st.proj)} de ${h.esc(lab.toLowerCase())} combinando su ritmo por minuto, los minutos esperados y el rival; simula el partido ${N_MC.toLocaleString("es-ES")} veces y calibra el resultado con lo que se cumplió en temporadas pasadas. El motor B, que solo mira sus últimos ${B?.n || 0} partidos, ${B ? (Math.abs(pA - B.p) < 0.15 ? "llega a una cifra parecida, lo que da más confianza" : "da una cifra bastante distinta, así que la confianza baja") : "no tiene muestra suficiente"}. Nunca es un resultado garantizado.`
      : `Engine A projects ${h.num(st.proj)} ${h.esc(lab.toLowerCase())} from his per-minute rate, expected minutes and the opponent; it simulates the game ${N_MC.toLocaleString("en-US")} times and calibrates the result with what came true in past seasons. Engine B, which only looks at his last ${B?.n || 0} games, ${B ? (Math.abs(pA - B.p) < 0.15 ? "reaches a similar figure, which adds confidence" : "gives a quite different figure, so confidence drops") : "doesn't have enough sample"}. It is never a guaranteed result.`}</p>
    ${checks(r, es, h)}
    <button type="button" class="chip" data-open="${h.esc(c.player_id)}" data-stat="${h.esc(stat)}">${es ? "Abrir ficha completa" : "Open full sheet"}</button>
  </details>${src(c.league === "nfl" ? ", nflverse" : "")}`;
}
function checks(r, es, h) {
  return `<details class="checks"><summary>${es ? "Validación independiente" : "Independent validation"} · ${r.checks.filter((x) => x.ok).length}/${r.checks.length}</summary>
    <ul>${r.checks.map((x) => `<li class="${x.ok ? "ok" : "ko"}">${x.ok ? "✓" : "✗"} ${CHECK[x.key][es ? 0 : 1]}${x.key === "reproduced" ? ` (${h.pct(x.server)} vs ${h.pct(x.mc)})` : ""}${x.key === "engines_agree" ? ` (${h.num(x.gap * 100, 0)} pp)` : ""}</li>`).join("")}</ul></details>`;
}
