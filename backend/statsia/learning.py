"""ERROR_ENGINE + MEMORY_ENGINE: aprende de cada resultado oficial ya liquidado.

Por cada predicción liquidada (results):
  1. recupera la versión que se liquidó (la última publicada antes del partido),
  2. calcula el error: con signo (real - proyectado), absoluto, cuadrático, el término de Brier y el error de
     participación (minutos NBA / % de snaps NFL),
  3. clasifica la causa con reglas sobre datos reales (ver classify),
  4. guarda la evaluación (tabla evaluations, una por predicción; nunca cambia la predicción original).
Después rehace la memoria por jugador y estadística (player_memory) con contracción hacia 0 (k = K_SHRINK partidos):
con pocos partidos el sesgo aprendido es pequeño; nunca se sobrerreacciona a un solo partido.
Los patrones recurrentes solo se registran con evidencia suficiente (n >= MIN_N y |t| >= T_MIN) y cada uno propone un
experimento de corrección (tabla experiments, estado "proposed": no se aplica sin validación campeón–retador).
"""
from __future__ import annotations

import json
import math

from . import db
from .today import LOG_SCHEMA

K_SHRINK = 5
MIN_N = 5
T_MIN = 2.0

SCHEMA = """
CREATE TABLE IF NOT EXISTS evaluations(
  pick_key TEXT PRIMARY KEY, prediction_id INT, day TEXT, league TEXT, player_id TEXT, player_name TEXT, stat TEXT,
  line REAL, p REAL, proj REAL, actual REAL, outcome TEXT, signed_err REAL, abs_err REAL, sq_err REAL, brier REAL,
  part_pred REAL, part_actual REAL, part_err REAL, category TEXT, detail TEXT, evaluated_at TEXT);
CREATE TABLE IF NOT EXISTS player_memory(
  player_id TEXT, stat TEXT, player_name TEXT, league TEXT, n INT, hits INT, mean_err REAL, shrunk_bias REAL,
  t_stat REAL, minutes_bias REAL, categories TEXT, updated_at TEXT, PRIMARY KEY(player_id, stat));
CREATE TABLE IF NOT EXISTS patterns(
  id TEXT PRIMARY KEY, kind TEXT, subject TEXT, stat TEXT, n INT, effect REAL, t_stat REAL, description TEXT,
  first_seen TEXT, last_seen TEXT, active INT);
CREATE TABLE IF NOT EXISTS experiments(
  id TEXT PRIMARY KEY, created_at TEXT, hypothesis TEXT, source TEXT, status TEXT, result TEXT);
"""


def classify(league: str, outcome: str, proj: float, actual: float | None, part_pred, part_actual) -> tuple[str, str]:
    """Causa principal del resultado, con datos reales (no se inventa ninguna causa sin evidencia)."""
    if outcome == "void" or actual is None:
        return "availability", "no jugó o el partido se anuló"
    hit = outcome == "won"
    if part_pred is not None and part_actual is not None:
        gap = part_actual - part_pred
        lim = max(5.0, 0.2 * part_pred) if league == "nba" else 15.0  # minutos NBA / puntos de % de snaps NFL
        if abs(gap) >= lim:
            unit = "min" if league == "nba" else "% snaps"
            return ("minutes" if league == "nba" else "snaps"), f"participación {part_pred:.0f} → {part_actual:.0f} {unit}"
    sd = math.sqrt(max(proj, 1.0))  # escala de ruido de un conteo (Poisson); evita culpar al modelo de la varianza
    z = (actual - proj) / sd
    if abs(z) <= 1.0:
        return ("success" if hit else "variance"), f"dentro de la variabilidad normal (z={z:+.1f})"
    return ("success" if hit else "efficiency"), f"producción {'por encima' if z > 0 else 'por debajo'} de lo esperado (z={z:+.1f})"


def evaluate(con) -> int:
    """Evalúa las predicciones liquidadas que aún no tienen evaluación. Devuelve cuántas nuevas."""
    con.executescript(LOG_SCHEMA)
    con.executescript(SCHEMA)
    rows = con.execute("""SELECT r.pick_key, r.result, r.actual, r.actual_participation, r.prediction_id, p.*
                          FROM results r JOIN predictions p ON p.id = r.prediction_id
                          WHERE r.pick_key NOT IN (SELECT pick_key FROM evaluations)""").fetchall()
    out = []
    for r in rows:
        actual, proj, y = r["actual"], r["proj"], 1.0 if r["result"] == "won" else 0.0
        cat, detail = classify(r["league"], r["result"], proj, actual, r["participation"], r["actual_participation"])
        err = None if actual is None else actual - proj
        out.append({"pick_key": r["pick_key"], "prediction_id": r["prediction_id"], "day": r["day"], "league": r["league"],
                    "player_id": r["player_id"], "player_name": r["player_name"], "stat": r["stat"], "line": r["line"],
                    "p": r["p"], "proj": proj, "actual": actual, "outcome": r["result"],
                    "signed_err": err, "abs_err": None if err is None else abs(err), "sq_err": None if err is None else err * err,
                    "brier": None if r["result"] == "void" else (r["p"] - y) ** 2,
                    "part_pred": r["participation"], "part_actual": r["actual_participation"],
                    "part_err": (None if r["participation"] is None or r["actual_participation"] is None
                                 else r["actual_participation"] - r["participation"]),
                    "category": cat, "detail": detail, "evaluated_at": db.now_iso()})
    db.upsert(con, "evaluations", out)
    con.commit()
    return len(out)


def remember(con) -> dict:
    """Rehace la memoria por jugador/estadística y los patrones recurrentes a partir de todas las evaluaciones."""
    con.executescript(SCHEMA)
    now = db.now_iso()
    groups: dict[tuple, list] = {}
    for e in con.execute("SELECT * FROM evaluations WHERE signed_err IS NOT NULL").fetchall():
        groups.setdefault((e["player_id"], e["stat"]), []).append(dict(e))
    mem, pats = [], []
    for (pid, stat), ev in groups.items():
        n = len(ev)
        errs = [e["signed_err"] for e in ev]
        mean = sum(errs) / n
        sd = math.sqrt(sum((x - mean) ** 2 for x in errs) / (n - 1)) if n > 1 else None
        t = mean / (sd / math.sqrt(n)) if sd else 0.0
        parts = [e["part_err"] for e in ev if e["part_err"] is not None]
        cats: dict[str, int] = {}
        for e in ev:
            cats[e["category"]] = cats.get(e["category"], 0) + 1
        mem.append({"player_id": pid, "stat": stat, "player_name": ev[-1]["player_name"], "league": ev[-1]["league"], "n": n,
                    "hits": sum(e["outcome"] == "won" for e in ev), "mean_err": round(mean, 3),
                    "shrunk_bias": round(sum(errs) / (n + K_SHRINK), 3), "t_stat": round(t, 2),
                    "minutes_bias": round(sum(parts) / (len(parts) + K_SHRINK), 2) if parts else None,
                    "categories": json.dumps(cats), "updated_at": now})
        if n >= MIN_N and abs(t) >= T_MIN:
            word = "subestima" if mean > 0 else "sobrestima"
            pats.append({"id": f"bias|{pid}|{stat}", "kind": "player_bias", "subject": ev[-1]["player_name"], "stat": stat,
                         "n": n, "effect": round(mean, 2), "t_stat": round(t, 2),
                         "description": f"El motor {word} a {ev[-1]['player_name']} en {stat}: {mean:+.1f} de media en {n} partidos",
                         "first_seen": ev[0]["day"], "last_seen": ev[-1]["day"], "active": 1})
    con.execute("DELETE FROM player_memory")
    db.upsert(con, "player_memory", mem)
    con.execute("UPDATE patterns SET active = 0")
    db.upsert(con, "patterns", pats)
    have = {r[0] for r in con.execute("SELECT id FROM experiments")}
    db.upsert(con, "experiments", [{"id": f"exp|{p['id']}", "created_at": now, "source": p["id"], "status": "proposed",
                                    "hypothesis": f"Corregir el sesgo de {p['subject']} en {p['stat']} ({p['effect']:+.1f}) mejora el error "
                                                  f"fuera de muestra sin empeorar la calibración", "result": None}
                                   for p in pats if f"exp|{p['id']}" not in have])
    con.commit()
    return {"players": len(mem), "patterns": len(pats)}


SHADOW_N = 30  # resultados mínimos antes de proponer aplicar la corrección


def shadow(con) -> dict:
    """Prueba en sombra de la memoria: ¿la proyección + el sesgo aprendido (guardado al predecir, sin mirar el
    resultado) se equivoca menos que la proyección sola? Solo con resultados reales; la app no la aplica sola."""
    from .today import migrate
    migrate(con)
    rows = con.execute("""SELECT e.actual, e.proj, p.memory_bias FROM evaluations e JOIN predictions p ON p.id = e.prediction_id
                          WHERE e.actual IS NOT NULL AND p.memory_bias IS NOT NULL""").fetchall()
    d = [abs(a - pr) - abs(a - (pr + b)) for a, pr, b in rows]  # > 0: la corrección acierta más
    n = len(d)
    if not n:
        return {"n": 0, "status": "sin datos todavía", "needed": SHADOW_N}
    mean = sum(d) / n
    se = math.sqrt(sum((x - mean) ** 2 for x in d) / (n - 1) / n) if n > 1 else float("inf")
    ok = n >= SHADOW_N and mean > 0 and mean >= 2 * se
    return {"n": n, "needed": SHADOW_N, "mae_base": round(sum(abs(a - pr) for a, pr, _ in rows) / n, 3),
            "mae_corrected": round(sum(abs(a - pr - b) for a, pr, b in rows) / n, 3), "gain": round(mean, 3),
            "status": "lista para aplicar: mejora demostrada" if ok else
                      ("en prueba: faltan resultados" if n < SHADOW_N else "en prueba: sin mejora demostrada")}


def run(con) -> dict:
    return {"evaluated": evaluate(con), **remember(con)}
