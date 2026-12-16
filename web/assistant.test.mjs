// Pruebas del motor del Asistente (node web/assistant.test.mjs). Sin navegador: se simulan solo los globales que
// work.js e i18n.js tocan al cargarse.
import assert from "node:assert/strict";
import { readFileSync, existsSync } from "node:fs";
globalThis.localStorage = { getItem: () => null, setItem() {} };
globalThis.matchMedia = () => ({ matches: true });
globalThis.document = { addEventListener() {}, hidden: false };
globalThis.addEventListener = () => {};
globalThis.Path2D = class {};
const { parse, analyze, monteCarlo, motorB, lang } = await import("./assistant-core.js");

const mk = (id, name, extra = {}) => ({ player_id: id, name, league: "nba", game_state: "pre", availability: "available", games_used: 40,
  start_time: "2026-12-17T01:00Z", team: { abbr: "OKC", name: "Oklahoma City Thunder" }, opp: { abbr: "SAC", name: "Sacramento Kings" }, best: "pts",
  stats: { pts: { proj: 31, line: 30, p: 0.5, lines: { 30: 0.5 }, math: { model: "nba", rate: 0.9, min: 34, min_sd: 4, k: 12, platt: [0, 1] } },
    reb: { proj: 5, line: 5, p: 0.5, lines: {}, math: { model: "nba", rate: 0.15, min: 34, min_sd: 4, k: 20, platt: [0, 1] } } }, ...extra });
const P = [mk("a", "Shai Gilgeous-Alexander"), mk("b", "Kyshawn George"), mk("c", "Keyonte George")];

// comprensión
let q = parse("¿Shai Gilgeous-Alexander hará más de 24.5 puntos?", {}, P);
assert.equal(q.intent, "player"); assert.equal(q.pid, "a"); assert.equal(q.stat, "pts"); assert.equal(q.line, 25); assert.equal(q.lang, "es");
q = parse("how many rebounds will Gilgeous-Alexander get tonight", {}, P);
assert.equal(q.lang, "en"); assert.equal(q.stat, "reb"); assert.equal(q.pid, "a");
assert.equal(parse("George 20+ puntos", {}, P).intent, "ambiguous", "dos George: hay que preguntar, no adivinar");
assert.equal(parse("¿quién gana el Real Madrid hoy? goles", {}, P).intent, "other_sport");
assert.equal(parse("strikeouts del pitcher", {}, P).intent, "other_sport");
// memoria de la conversación: "¿y rebotes?" sigue con el mismo jugador; "¿y 35?" con la misma estadística
q = parse("¿y rebotes?", { pid: "a", stat: "pts", line: 30 }, P);
assert.equal(q.intent, "player"); assert.equal(q.pid, "a"); assert.equal(q.stat, "reb"); assert.equal(q.line, null);
q = parse("¿y 35+?", { pid: "a", stat: "pts", line: 30 }, P);
assert.equal(q.stat, "pts"); assert.equal(q.line, 35);
q = parse("¿por qué?", { pid: "a", stat: "pts", line: 30 }, P);
assert.equal(q.line, 30);
assert.equal(lang("will he score"), "en");

// Monte Carlo reproducible y coherente
const m = P[0].stats.pts.math;
const a1 = monteCarlo(m, 30, "x"), a2 = monteCarlo(m, 30, "x");
assert.equal(a1.raw, a2.raw, "misma semilla, misma simulación");
assert.ok(a1.p10 <= a1.p50 && a1.p50 <= a1.p90);
assert.ok(Math.abs(a1.mean - 0.9 * 34) < 1.2, "la media simulada = ritmo × minutos");
assert.ok(monteCarlo(m, 40, "x").p < a1.p, "línea más alta, menos probable");

// Motor B: Poisson de media 10 → P(X≥10) ≈ 0,542
const B = motorB([10, 10, 10, 10, 10, 10, 10, 10, 10, 10], 10, false);
assert.ok(Math.abs(B.p - 0.542) < 0.01, `motorB ${B.p}`);
assert.equal(motorB([1, 2, 3], 2, false), null, "menos de 5 partidos: no opina");

// validador: partido empezado o jugador de baja → sin predicción
const D = (pl) => ({ players: pl, form: { players: {} }, validation: {}, updated_at: new Date().toISOString() });
assert.equal(analyze(D([mk("a", "X", { game_state: "in" })]), "a", "pts", 30).conf, "none");
assert.equal(analyze(D([mk("a", "X", { availability: "out" })]), "a", "pts", 30).conf, "none");
assert.equal(analyze(D(P), "a", "ast", null).error, "no_stat", "no inventa una estadística que el motor no analizó");
assert.equal(analyze(D(P), "zzz", "pts", 30).error, "no_player");

// con los datos reales publicados (si están en disco): la simulación reproduce el número oficial del servidor
const dir = new URL("../data/out/", import.meta.url);
if (existsSync(new URL("players.json", dir))) {
  const players = JSON.parse(readFileSync(new URL("players.json", dir), "utf8"));
  const form = existsSync(new URL("form.json", dir)) ? JSON.parse(readFileSync(new URL("form.json", dir), "utf8")) : { players: {} };
  let n = 0, bad = 0;
  for (const p of players.players.slice(0, 40)) for (const [s, st] of Object.entries(p.stats || {})) {
    if (!st.math) continue;
    const r = analyze({ players: players.players, form, validation: {}, updated_at: players.updated_at }, p.player_id, s, st.line);
    const ok = Math.abs(r.mc.p - st.lines[String(st.line)]) <= 3 * r.mc.se + 0.03;
    n++; bad += !ok;
  }
  assert.ok(n > 0 && bad / n <= 0.05, `reproducción del servidor: ${bad} de ${n} fuera de tolerancia`);
  console.log(`datos reales: ${n} cálculos del servidor reproducidos, ${bad} fuera de tolerancia`);
}
console.log("assistant: todas las pruebas pasan");
// regresiones de la prueba en el navegador
{
  const ctx = { pid: "a", stat: "pts", line: 30 };
  assert.equal(parse("Will Keyonte George score 25 points?", {}, P).line, 25);
  assert.equal(parse("¿Quién gana el Real Madrid?", ctx, P).intent, "other_sport");
  assert.equal(parse("¿Cómo va el historial?", ctx, P).intent, "record", "una pregunta nueva no se pega al jugador anterior");
  assert.equal(parse("Top 5 de hoy", ctx, P).intent, "top");
  console.log("regresiones: ok");
}
