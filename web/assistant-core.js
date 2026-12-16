// Asistente de Stats IA — motor sin IA de pago. Entiende la pregunta con reglas propias, llama a herramientas
// matemáticas verificables sobre los datos reales que publica el servidor y valida el resultado antes de responder.
// Ningún número sale de aquí sin venir de los datos (players/today/form/validation/history) o de una fórmula.
import { sampler, platt, calAB } from "./work.js";

export const N_MC = 10000;
const norm = (s) => String(s || "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase().replace(/[^a-z0-9.+ ]/g, " ");

// ------------------------------------------------------------------ comprensión de la pregunta
const STATS = [ // de lo más específico a lo más general
  ["pass_tds", /\b(td|touchdowns?) de pase|pass(ing)? (td|touchdown)s?\b/], ["pass_att", /intentos de pase|pass(ing)? attempts?/],
  ["pass_yds", /yardas de pase|yardas por pase|pass(ing)? yards?|yardas aereas/], ["rush_yds", /yardas (por tierra|terrestres|de carrera)|rush(ing)? yards?/],
  ["rec_yds", /yardas (por|de) recepcion|receiving yards?|rec yards?/], ["rush_att", /acarreos|carries|rush(ing)? attempts?/],
  ["rec", /recepciones|receptions?|catches/], ["td", /touchdown|anota(ra)? (un )?td|\btd\b|anytime/],
  ["pra", /\bpra\b|puntos.{0,3}rebotes.{0,3}asistencias|points.{0,3}rebounds.{0,3}assists/],
  ["3pm", /triples?|threes?|3 ?pt|3 ?pm|tres puntos|three pointers?/], ["reb", /rebotes?|rebounds?|\breb\b/],
  ["ast", /asistencias?|assists?|\bast\b/], ["pts", /puntos|points?|\bpts\b|anota|score/],
];
const OTHER_SPORT = /\b(mlb|beisbol|baseball|pitcher|lanzador|home ?runs?|jonron|ponches|strikeouts?|futbol|soccer|premier|la ?liga|champions|goles?|goals?|ncaa|college|universitari|real madrid|barcelona|barca|manchester|liverpool|chelsea|arsenal|juventus|psg|bayern|milan|chivas|boca juniors|river plate)\b/;
const EN_WORDS = /\b(will|how many|what|who|the|tonight|today|vs|against|injur|best|points|rebounds|assists|yards|compare|games|record|why)\b/;
const ES_WORDS = /\b(cuantos|cuantas|que|quien|hoy|contra|lesion|mejores|puntos|rebotes|asistencias|yardas|compara|partidos|como|por que|hara|metera)\b/;

export function lang(text, fallback = "es") {
  const t = norm(text), en = (t.match(new RegExp(EN_WORDS, "g")) || []).length, es = (t.match(new RegExp(ES_WORDS, "g")) || []).length;
  return en > es ? "en" : es > en ? "es" : fallback;
}

// nombres: nombre completo dentro de la frase, o un apellido/nombre de 4+ letras; varios → hay que preguntar
export function findPlayers(text, players) {
  const t = ` ${norm(text)} `, full = [], part = new Map();
  for (const p of players) {
    const n = norm(p.name).trim();
    if (t.includes(` ${n} `)) { full.push(p); continue; }
    for (const w of n.split(" ")) if (w.length >= 4 && t.includes(` ${w} `)) { part.set(p.player_id, p); break; }
  }
  if (full.length) return full;
  return [...part.values()];
}
const findTeams = (text, players) => {
  const t = ` ${norm(text)} `, seen = new Map();
  for (const p of players) for (const tm of [p.team, p.opp]) {
    const words = norm(tm.name).split(" ").filter((w) => w.length >= 4);
    if (t.includes(` ${norm(tm.abbr)} `) || words.some((w) => t.includes(` ${w} `))) seen.set(tm.abbr, tm);
  }
  return [...seen.values()];
};

export function parse(text, ctx = {}, players = []) {
  const t = ` ${norm(text)} `;
  const q = { text, lang: lang(text, ctx.lang), stat: null, line: null, lineNote: "", players: [], teams: [], intent: "help" };
  q.stat = (STATS.find(([, rx]) => rx.test(t)) || [])[0] || null;
  const m = t.match(/(mas de|over|arriba de|supera(r)?|more than)\s*(\d+(\.\d+)?)/) || t.match(/(\d+(\.\d+)?)\s*(\+|o mas|or more|plus)/) || t.match(/(al menos|minimo|at least)\s*(\d+(\.\d+)?)/);
  if (m) {
    const strict = /mas de|over|arriba de|supera|more than/.test(m[1] || "");
    const v = parseFloat(m.find((x, i) => i > 0 && /^\d/.test(x || "")));
    q.line = strict ? Math.floor(v) + 1 : Math.ceil(v); // "más de 24.5" o "más de 24" = 25 o más
    q.lineNote = strict ? `${v} → ${q.line}+` : "";
  } else if (q.stat) { const n = t.match(/(?<!ultimos |last )\b(\d+(\.\d+)?)\b/); if (n) q.line = Math.ceil(parseFloat(n[1])); } // "25 puntos"

  q.players = findPlayers(text, players);
  q.teams = q.players.length ? [] : findTeams(text, players);
  const follow = !q.players.length && ctx.pid && (q.stat || q.line != null || (t.trim().split(" ").length <= 4 && /\b(y|and|el|his|sus|su|por que|why)\b/.test(t)));
  if (OTHER_SPORT.test(t)) q.intent = "other_sport";
  else if (/\b(compara|compare|versus|vs|o)\b/.test(t) && q.players.length >= 2) q.intent = "compare";
  else if (q.players.length > 1) q.intent = "ambiguous";
  else if (q.players.length === 1) { q.intent = "player"; q.pid = q.players[0].player_id; }
  else if (/lesion|injur|baja|\bout\b|disponib/.test(t)) q.intent = "injuries";
  else if (/\b(top|mejores|best|picks?|selecciones|recomienda|recommend)\b/.test(t)) q.intent = "top";
  else if (/historial|record|aciert|hit rate|como vas|como va|resultados|results/.test(t)) q.intent = "record";
  else if (/partidos|games|juegan|calendario|schedule/.test(t) && !q.stat) q.intent = "games";
  else if (q.teams.length && !q.stat) q.intent = "team";
  else if (follow) { // "¿y rebotes?" / "¿y 30?" / "¿por qué?": sigue con el mismo jugador
    q.intent = "player"; q.pid = ctx.pid;
    const same = !q.stat || q.stat === ctx.stat; q.stat ||= ctx.stat; if (q.line == null && same) q.line = ctx.line;
  }
  return q;
}

// ------------------------------------------------------------------ herramientas matemáticas
// generador con semilla: el mismo jugador, estadística y línea dan siempre la misma simulación (reproducible)
function mulberry(seed) { return () => { seed |= 0; seed = (seed + 0x6d2b79f5) | 0; let x = Math.imul(seed ^ (seed >>> 15), 1 | seed); x = (x + Math.imul(x ^ (x >>> 7), 61 | x)) ^ x; return ((x ^ (x >>> 14)) >>> 0) / 4294967296; }; }
const hash = (s) => [...String(s)].reduce((h, c) => (Math.imul(h, 31) + c.charCodeAt(0)) | 0, 7);
// shortcut: la semilla se fija cambiando Math.random mientras dura la simulación; si work.js acepta un rng, pasarlo
export function monteCarlo(m, line, seedKey, n = N_MC) {
  const orig = Math.random; Math.random = mulberry(hash(seedKey));
  try {
    const draw = sampler(m), xs = new Float64Array(n);
    for (let i = 0; i < n; i++) xs[i] = draw();
    xs.sort();
    const raw = xs.filter((x) => x >= line - 1e-9).length / n;
    const q = (f) => xs[Math.min(n - 1, Math.floor(f * n))];
    const mean = xs.reduce((a, b) => a + b, 0) / n;
    return { n, raw, p: platt(raw, calAB(m)), se: Math.sqrt(raw * (1 - raw) / n), mean, p10: q(0.1), p50: q(0.5), p90: q(0.9) };
  } finally { Math.random = orig; }
}

// Motor B, independiente del A: solo la forma reciente (sin rival, ritmo ni minutos). Conteos: binomial negativa por
// momentos (Poisson si no hay sobredispersión); yardas: normal. No se mezcla con A: solo sirve para contrastar.
const lgamma = (z) => { const c = [76.18009172947146, -86.50532032941677, 24.01409824083091, -1.231739572450155, 0.1208650973866179e-2, -0.5395239384953e-5]; let x = z, y = z, tmp = x + 5.5; tmp -= (x + 0.5) * Math.log(tmp); let s = 1.000000000190015; for (const v of c) s += v / ++y; return -tmp + Math.log(2.5066282746310005 * s / x); };
export function motorB(vals, line, continuous) {
  const v = vals.filter((x) => x != null), n = v.length;
  if (n < 5) return null;
  const mean = v.reduce((a, b) => a + b, 0) / n, sd = Math.sqrt(v.reduce((a, b) => a + (b - mean) ** 2, 0) / Math.max(1, n - 1));
  let p;
  if (continuous) { const z = (line - 0.5 - mean) / Math.max(sd, 1); p = 0.5 * (1 - erf(z / Math.SQRT2)); }
  else {
    const mu = Math.max(mean, 0.05), r = sd * sd > mu ? (mu * mu) / (sd * sd - mu) : Infinity;
    let cdf = 0;
    for (let k = 0; k < Math.ceil(line); k++) cdf += r === Infinity ? Math.exp(-mu + k * Math.log(mu) - lgamma(k + 1))
      : Math.exp(lgamma(k + r) - lgamma(k + 1) - lgamma(r) + r * Math.log(r / (r + mu)) + k * Math.log(mu / (r + mu)));
    p = 1 - Math.min(1, cdf);
  }
  return { n, mean, sd, p: Math.max(0, Math.min(1, p)), hits: v.filter((x) => x >= line).length };
}
function erf(x) { const t = 1 / (1 + 0.3275911 * Math.abs(x)), y = 1 - ((((1.061405429 * t - 1.453152073) * t + 1.421413741) * t - 0.284496736) * t + 0.254829592) * t * Math.exp(-x * x); return x >= 0 ? y : -y; }

// partidos raros en la muestra: muy pocos minutos (lesión, paliza, expulsión) o valores a más de 2,5 desviaciones
export function anomalies(games, vals, mins) {
  const out = [], v = vals.filter((x) => x != null);
  const mean = v.reduce((a, b) => a + b, 0) / (v.length || 1), sd = Math.sqrt(v.reduce((a, b) => a + (b - mean) ** 2, 0) / Math.max(1, v.length - 1));
  const med = mins?.length ? [...mins].sort((a, b) => a - b)[Math.floor(mins.length / 2)] : null;
  games.forEach((g, i) => {
    if (med && mins[i] != null && mins[i] < med * 0.5) out.push({ ...g, why: "min", value: vals[i], min: mins[i] });
    else if (sd > 0 && Math.abs(vals[i] - mean) > 2.5 * sd) out.push({ ...g, why: "z", value: vals[i] });
  });
  return out;
}

// ------------------------------------------------------------------ análisis completo de un jugador
const CONT = new Set(["pass_yds", "rush_yds", "rec_yds"]);
export function analyze(D, pid, statWanted, lineWanted, now = Date.now()) {
  const trace = [], c = D.players.find((p) => p.player_id === pid);
  trace.push("find");
  if (!c) return { error: "no_player", trace };
  const stats = Object.keys(c.stats || {});
  const stat = statWanted && c.stats[statWanted] ? statWanted : statWanted ? null : (c.best || stats[0]);
  if (!stat) return { error: "no_stat", c, statWanted, stats, trace };
  const st = c.stats[stat], m = st.math, line = lineWanted ?? st.line;
  const f = D.form?.players?.[pid], vals = f?.v?.[stat] || [], games = f?.games || [];
  trace.push("form");
  // Motor A: el modelo del servidor (el mismo del Top 5). Línea analizada → su número exacto; otra → 10 000 simulaciones
  let mc = null;
  if (m) { mc = monteCarlo(m, line, `${pid}|${stat}|${line}`); trace.push("mc"); }
  const official = st.lines?.[String(line)];
  const pA = official ?? mc?.p ?? null;
  const B = motorB(vals, line, CONT.has(stat)); trace.push("motorB");
  const rate = (arr) => (arr.length ? arr.filter((x) => x >= line).length / arr.length : null);
  const vsOpp = games.map((g, i) => [g, vals[i]]).filter(([g]) => g.opp === c.opp.abbr).map(([, v]) => v);
  const val = D.validation?.[c.league]?.stats?.[stat];
  const anom = anomalies(games, vals, f?.min);
  // validador independiente
  const checks = [];
  const add = (ok, key, extra = {}) => checks.push({ ok, key, ...extra });
  add(true, "identity", { name: c.name, team: c.team.abbr });
  add(!!c.opp?.abbr && !!c.start_time, "game", { opp: c.opp.abbr, when: c.start_time });
  add(c.game_state === "pre", "not_started", { state: c.game_state });
  add(c.availability === "available", "available", { status: c.availability, injury: c.injury?.status });
  const ageH = (now - Date.parse(D.updated_at)) / 36e5;
  add(ageH < 6, "fresh", { hours: ageH });
  add((c.games_used || 0) >= 10 && vals.length >= 5, "sample", { games: c.games_used, recent: vals.length });
  if (official != null && mc) add(Math.abs(mc.p - official) <= 3 * mc.se + 0.03, "reproduced", { server: official, mc: mc.p });
  add(!!val?.validated, "validated", { verdict: val?.verdict });
  const gap = pA != null && B ? Math.abs(pA - B.p) : null;
  if (gap != null) add(gap < 0.15, "engines_agree", { gap });
  trace.push("validate");
  // nivel de confianza: baja con cada comprobación fallida importante
  const bad = checks.filter((x) => !x.ok).map((x) => x.key);
  const width = mc ? (mc.p90 - mc.p10) / Math.max(1, mc.p50) : null;
  let conf = "high";
  if (bad.some((k) => ["not_started", "available", "reproduced"].includes(k)) || pA == null) conf = "none";
  else if (bad.length >= 2 || bad.includes("sample")) conf = "low";
  else if (bad.length === 1 || (width != null && width > 1.2)) conf = "medium";
  return { c, stat, st, line, pA, official, mc, B, l5: rate(vals.slice(-5)), l10: rate(vals), vsOpp, vsRate: rate(vsOpp), vals, games,
    anomalies: anom, val, checks, conf, trace, kalshi: st.kalshi || null, lineNote: "" };
}

// favorables y desfavorables, solo a partir de los factores numéricos que el propio modelo publica
export function factors(m) {
  if (!m || m.model !== "nba") return { pos: [], neg: [] };
  const pos = [], neg = [];
  for (const [k, key] of [["f_def", "def"], ["f_pace", "pace"], ["f_usage", "usage"], ["f_home", "home"]]) {
    if (m[k] == null) continue;
    const d = m[k] - 1;
    if (Math.abs(d) >= 0.015) (d > 0 ? pos : neg).push({ key, pct: d * 100 });
  }
  return { pos, neg };
}
