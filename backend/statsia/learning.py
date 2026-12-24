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
from datetime import datetime

from . import db
from .critic import P_HIGH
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


# Cuánto varía de verdad cada estadística frente a raíz(proyección), medido en las temporadas 2025-2027 (NBA 37.000 y NFL 1.000-6.000
# partidos-jugador por estadística). Con raíz sola, lo normal en puntos o yardas parecía un error del motor. Solo etiqueta: no toca cálculos.
SPREAD = {"pts": 1.8, "reb": 1.2, "ast": 1.1, "3pm": 1.1, "pra": 1.8, "pass_yds": 5.9, "pass_att": 2.0, "rush_yds": 4.5,
          "rush_att": 1.5, "rec_yds": 4.7, "rec": 1.1}


def classify(league: str, outcome: str, proj: float, actual: float | None, part_pred, part_actual, stat: str | None = None) -> tuple[str, str]:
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
    sd = SPREAD.get(stat, 1.0) * math.sqrt(max(proj, 1.0))
    z = (actual - proj) / sd
    if abs(z) <= 1.0:
        return ("success" if hit else "variance"), f"dentro de la variabilidad normal (z={z:+.1f})"
    return ("success" if hit else "efficiency"), f"producción {'por encima' if z > 0 else 'por debajo'} de lo esperado (z={z:+.1f})"


def evaluate(con) -> int:
    """Evalúa las predicciones liquidadas que aún no tienen evaluación. Devuelve cuántas nuevas."""
    con.executescript(LOG_SCHEMA)
    con.executescript(SCHEMA)
    for e in con.execute("SELECT * FROM evaluations").fetchall():  # las ya guardadas, con el criterio de hoy (resultado y predicción intactos)
        new = classify(e["league"], e["outcome"], e["proj"], e["actual"], e["part_pred"], e["part_actual"], e["stat"])
        if new != (e["category"], e["detail"]):
            con.execute("UPDATE evaluations SET category = ?, detail = ? WHERE pick_key = ?", (*new, e["pick_key"]))
    rows = con.execute("""SELECT r.pick_key, r.result, r.actual, r.actual_participation, r.prediction_id, p.*
                          FROM results r JOIN predictions p ON p.id = r.prediction_id
                          WHERE r.pick_key NOT IN (SELECT pick_key FROM evaluations)""").fetchall()
    out = []
    for r in rows:
        actual, proj, y = r["actual"], r["proj"], 1.0 if r["result"] == "won" else 0.0
        cat, detail = classify(r["league"], r["result"], proj, actual, r["participation"], r["actual_participation"], r["stat"])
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


K_RECAL = 50  # resultados "virtuales" que pesan a favor de la validación: con n reales, la corrección pesa n / (n + K)


def _logit(p):
    p = min(max(p, 1e-4), 1 - 1e-4)
    return math.log(p / (1 - p))


def recalibration(con, league: str | None = None) -> dict:
    """Prudencia aprendida de los resultados reales de esa liga (cada liga aprende solo de sus errores): si las selecciones publicadas se cumplen menos de lo prometido,
    todas las probabilidades bajan (desplazamiento en escala logit). Nunca sube nada: sin pruebas no se promete más."""
    try:  # se aprende sobre la probabilidad SIN corregir (si no, la propia corrección se borraría sola y oscilaría)
        rows = con.execute("""SELECT e.p, e.outcome, p.recal_shift FROM evaluations e LEFT JOIN predictions p ON p.id = e.prediction_id
                              WHERE e.outcome IN ('won', 'lost') AND e.p IS NOT NULL AND (? IS NULL OR e.league = ?)""",
                           (league, league)).fetchall()
    except Exception:  # base sin tablas de aprendizaje o sin la columna todavía
        rows = []
    n = len(rows)
    if not n:
        return {"n": 0, "shift": 0.0, "weight": 0.0, "promised": None, "real": None}
    ps, won = [apply_recal(r[0], -(r[2] or 0.0)) for r in rows], sum(r[1] == "won" for r in rows)
    real = (won + 1) / (n + 2)  # suavizado: con pocos casos no se exagera
    mean = lambda a: sum(1 / (1 + math.exp(-(_logit(p) + a))) for p in ps) / n  # noqa: E731
    lo, hi = -2.0, 0.0
    if mean(0.0) <= real:
        a = 0.0  # acierta lo prometido o más: no se toca
    else:
        for _ in range(40):  # desplazamiento que haría que lo prometido coincida con lo real
            mid = (lo + hi) / 2
            lo, hi = (lo, mid) if mean(mid) > real else (mid, hi)  # mean baja al bajar a
        a = (lo + hi) / 2
    w = n / (n + K_RECAL)
    return {"n": n, "shift": round(a * w, 4), "weight": round(w, 3), "promised": round(sum(ps) / n, 3), "real": round(won / n, 3)}


def apply_recal(p: float, shift: float) -> float:
    return p if not shift else 1 / (1 + math.exp(-(_logit(p) + shift)))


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


SUPERVISOR = {"n": 300, "days": 21}  # antes de esto no se cambia nada: una buena racha no es una mejora


def _wind_proven(r) -> bool:
    """Solo cuenta si consta fuente, valor original y hora de emisión y de lectura, las dos antes del partido (la versión ya se filtra)."""
    try:
        s, start = json.loads(r["wind_src"]), datetime.fromisoformat(r["start_time"].replace("Z", "+00:00"))
        return bool(s["source"] and s["raw"]) and all(datetime.fromisoformat(s[k]) < start for k in ("issued", "read"))
    except (TypeError, KeyError, ValueError, AttributeError):
        return False


def supervisor(con) -> dict:
    """Examen de la versión actual con resultados reales, por liga: Brier, log loss, la segunda opinión sobre las mismas jugadas y,
    aparte, qué habría dejado comprar cada una al precio de Kalshi al publicarla. Solo informa: no promueve ni cambia nada."""
    from .today import _model_version, migrate
    migrate(con)
    out = {"needed": SUPERVISOR, "current": _model_version(), "by_engine": [dict(r) for r in con.execute(
        """SELECT p.model_version AS version, e.league, p.stat, COUNT(*) AS n, COUNT(DISTINCT e.day) AS days, ROUND(AVG(e.p), 4) AS promised,
                  ROUND(AVG(e.outcome = 'won'), 4) AS real FROM evaluations e JOIN predictions p ON p.id = e.prediction_id
           WHERE e.outcome IN ('won', 'lost') GROUP BY 1, 2, 3 ORDER BY MAX(e.day) DESC, e.league, n DESC""")]}
    for lg in ("nba", "nfl"):
        rows = [dict(r) for r in con.execute("""SELECT e.p, e.outcome = 'won' AS y, e.day, p.game_id, p.market_p, p.contrast_p, p.recal_shift, p.wind, p.p_nowind, p.wind_src, p.start_time FROM evaluations e
            JOIN predictions p ON p.id = e.prediction_id WHERE e.league = ? AND e.outcome IN ('won', 'lost') AND p.model_version = ?""",
                                                 (lg, _model_version()))]
        if not rows:
            out[lg] = {"n": 0, "days": 0, "ready": False}
            continue
        mean = lambda xs: round(sum(xs) / len(xs), 4)
        days = len({r["day"] for r in rows})
        out[lg] = d = {"n": len(rows), "days": days, "games": len({r["game_id"] for r in rows}), "promised": mean([r["p"] for r in rows]),
                       "real": mean([r["y"] for r in rows]), "brier": mean([(r["p"] - r["y"]) ** 2 for r in rows]),
                       "logloss": mean([-math.log(min(max(r["p"] if r["y"] else 1 - r["p"], 1e-4), 1)) for r in rows]),
                       "ready": len(rows) >= SUPERVISOR["n"] and days >= SUPERVISOR["days"]}
        c = [r for r in rows if r["recal_shift"] is not None]
        if c:  # política en docs/PRUDENCIA.md: la prudencia sigue activa y "no penalizar" va en sombra, versión a versión
            raw = [apply_recal(r["p"], -r["recal_shift"]) for r in c]
            kept = [r["y"] for r in c if r["p"] >= P_HIGH]
            lost = [(r["y"], q) for r, q in zip(c, raw) if q >= P_HIGH > r["p"]]  # si cumplieran lo prometido sin prudencia, el filtro sobraría
            d["caution"] = {"n": len(c), "brier_with": mean([(r["p"] - r["y"]) ** 2 for r in c]), "brier_without": mean([(q - r["y"]) ** 2 for r, q in zip(c, raw)]),
                            "promised_without": mean(raw), "high_kept": len(kept), "high_kept_real": mean(kept) if kept else None,
                            "high_lost": len(lost), "high_lost_real": mean([y for y, _ in lost]) if lost else None,
                            "high_lost_promised": mean([q for _, q in lost]) if lost else None}
        c = [r for r in rows if r["contrast_p"] is not None]
        if c:
            off = [r["y"] for r in c if r["p"] - r["contrast_p"] > 0.10]
            d["contrast"] = {"n": len(c), "brier_engine": mean([(r["p"] - r["y"]) ** 2 for r in c]),
                             "brier_contrast": mean([(r["contrast_p"] - r["y"]) ** 2 for r in c]),
                             "disagree": len(off), "disagree_real": mean(off) if off else None}
        w = [r for r in rows if r["p_nowind"] is not None]
        c = [r for r in w if _wind_proven(r)]
        if w:  # viento previsto antes del partido contra no contarlo, sobre las mismas jugadas
            d["wind"] = {"n": len(c), "unproven": len(w) - len(c), "strong": sum(r["wind"] >= 15 for r in c), "games": len({r["game_id"] for r in c}),
                         "brier_with": mean([(r["p"] - r["y"]) ** 2 for r in c]) if c else None,
                         "brier_without": mean([(r["p_nowind"] - r["y"]) ** 2 for r in c]) if c else None}
        k = [r for r in rows if r["market_p"]]
        if k:  # 7 % de p·(1-p): comisión de Kalshi
            cost = [r["market_p"] + 0.07 * r["market_p"] * (1 - r["market_p"]) for r in k]
            d["price"] = {"n": len(k), "paid": mean(cost), "real": mean([r["y"] for r in k]),
                          "return": round(sum(r["y"] for r in k) / sum(cost) - 1, 4)}
    return out


def recent(con, hours: int = 48) -> dict:
    """Lo aprendido de los partidos de las últimas horas: solo un resumen; evaluate() y remember() ya han aprendido de ellos."""
    rows = con.execute("""SELECT e.outcome, e.p, e.part_err, e.league FROM evaluations e JOIN predictions p ON p.id = e.prediction_id
                          WHERE datetime(p.start_time) > datetime('now', ?)""", (f"-{hours} hours",)).fetchall()
    graded = [r for r in rows if r["outcome"] in ("won", "lost")]
    n, mins = len(graded), [r["part_err"] for r in graded if r["league"] == "nba" and r["part_err"] is not None]
    return {"hours": hours, "n": n, "void": len(rows) - n, "won": sum(r["outcome"] == "won" for r in graded),
            "promised": round(sum(r["p"] for r in graded) / n, 3) if n else None,
            "real": round(sum(r["outcome"] == "won" for r in graded) / n, 3) if n else None,
            "minutes_bias": round(sum(mins) / len(mins), 2) if mins else None}


def run(con) -> dict:
    return {"evaluated": evaluate(con), **remember(con), "recent": recent(con)}
