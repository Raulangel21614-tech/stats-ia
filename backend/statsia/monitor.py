"""MONITOR_ENGINE: indicadores reales del cerebro (brain.json) y detección de deterioro.

Todo sale de datos guardados: estado del ciclo, registro de modelos, evaluaciones de resultados oficiales, memoria,
patrones, experimentos e integridad del historial. Si no hay datos suficientes para una cifra, se publica null y no
se inventa nada. Los avisos de deriva solo se emiten con evidencia (muestra mínima y diferencia significativa).
"""
from __future__ import annotations

import json
import math
from datetime import datetime, timedelta, timezone

from . import db, history, learning
from .today import DATA, LOG_SCHEMA, OUT, _write

WINDOWS = (7, 30, 90, 180)
DRIFT_MIN_N = 30   # predicciones evaluadas para hablar de deriva de calibración
DRIFT_Z = 2.0
WHOLE = "Análisis completo"  # lo que se corta entero, por ejemplo sin parte de lesiones
OUTAGES = """
CREATE TABLE IF NOT EXISTS source_ok(name TEXT PRIMARY KEY, at TEXT);
CREATE TABLE IF NOT EXISTS outages(name TEXT, since TEXT, last TEXT, until TEXT, data_at TEXT, teams TEXT, error TEXT, effect TEXT, PRIMARY KEY(name, since));
"""


def _teams(name: str, games: list[dict]) -> list[str]:
    """Equipos a los que toca una fuente: el que lleva en el nombre o todos los que juegan hoy en su liga."""
    if name.startswith(("ESPN plantilla ", "ESPN depth chart ")):
        return [name.split()[-1]]
    if "incompletas: " in name:
        return name.split("incompletas: ")[1].split(", ")
    league = next((lg for lg in ("nba", "nfl") if lg.upper() in name), None)
    return sorted({g[s]["abbr"] for g in games if league in (None, g["league"]) for s in ("home", "away") if (g.get(s) or {}).get("abbr")})


def track_sources(con, sources: list[dict], games: list[dict], now: datetime | None = None) -> None:
    """Alerta interna: abre una caída por cada fuente que falla y la cierra cuando vuelve. `data_at` es la última lectura buena."""
    at = (now or datetime.now(timezone.utc)).isoformat(timespec="seconds")
    con.executescript(OUTAGES)
    bad = {s["name"]: s for s in sources if not s.get("ok")}
    good = {s["name"] for s in sources} - set(bad)
    for r in con.execute("SELECT name, since, last FROM outages WHERE until IS NULL").fetchall():
        if r["name"] not in bad:  # sin consultar ya (acabó la jornada): duró hasta la última vez que falló
            con.execute("UPDATE outages SET until = ? WHERE name = ? AND since = ?", (at if r["name"] in good else r["last"], r["name"], r["since"]))
    for n, s in bad.items():
        if not con.execute("UPDATE outages SET last = ?, error = ?, effect = ? WHERE name = ? AND until IS NULL", (at, s.get("error"), s.get("effect"), n)).rowcount:
            ok = con.execute("SELECT at FROM source_ok WHERE name = ?", (n,)).fetchone()
            con.execute("INSERT OR REPLACE INTO outages VALUES(?,?,?,NULL,?,?,?,?)", (n, at, at, ok and ok["at"], json.dumps(_teams(n, games)), s.get("error"), s.get("effect")))
    con.executemany("INSERT OR REPLACE INTO source_ok VALUES(?, ?)", [(n, at) for n in good])
    con.execute("DELETE FROM outages WHERE until < ?", ((datetime.fromisoformat(at) - timedelta(days=30)).isoformat(),))
    con.commit()


def outages(con, now: datetime) -> list[dict]:
    con.executescript(OUTAGES)
    mins = lambda a, b: round((b - datetime.fromisoformat(a)).total_seconds() / 60) if a else None  # noqa: E731
    out = []
    for r in con.execute("SELECT * FROM outages ORDER BY until IS NOT NULL, since DESC LIMIT 50"):
        end = datetime.fromisoformat(r["until"]) if r["until"] else now
        out.append({**dict(r), "teams": json.loads(r["teams"]), "open": r["until"] is None, "minutes": mins(r["since"], end), "data_age_minutes": mins(r["data_at"], end)})
    return out


def _period(ev: list[dict]) -> dict:
    graded = [e for e in ev if e["outcome"] in ("won", "lost")]
    n = len(graded)
    if not n:
        return {"n": 0}
    y = [e["outcome"] == "won" for e in graded]
    errs = [e["signed_err"] for e in graded if e["signed_err"] is not None]
    parts = [e["part_err"] for e in graded if e["part_err"] is not None and e["league"] == "nba"]
    return {"n": n, "hit_rate": round(sum(y) / n, 3), "mean_p": round(sum(e["p"] for e in graded) / n, 3),
            "brier": round(sum(e["brier"] for e in graded) / n, 4),
            "mae": round(sum(abs(x) for x in errs) / len(errs), 2) if errs else None,
            "rmse": round(math.sqrt(sum(x * x for x in errs) / len(errs)), 2) if errs else None,
            "bias": round(sum(errs) / len(errs), 2) if errs else None,
            "minutes_mae": round(sum(abs(x) for x in parts) / len(parts), 2) if parts else None,
            "minutes_bias": round(sum(parts) / len(parts), 2) if parts else None}


def drift(ev: list[dict]) -> list[dict]:
    """Deriva de calibración y de minutos en los últimos 30 días, solo si es estadísticamente clara."""
    out = []
    p = _period(ev)
    if p["n"] >= DRIFT_MIN_N:
        gap = p["mean_p"] - p["hit_rate"]
        se = math.sqrt(p["mean_p"] * (1 - p["mean_p"]) / p["n"])
        if se and abs(gap) / se >= DRIFT_Z:
            out.append({"kind": "calibration", "severity": "high" if abs(gap) > 0.1 else "medium",
                        "detail": f"promete {p['mean_p']:.0%} y acierta {p['hit_rate']:.0%} en {p['n']} predicciones "
                                  f"({'exceso' if gap > 0 else 'defecto'} de confianza)"})
    if p.get("minutes_bias") is not None and p["n"] >= DRIFT_MIN_N and abs(p["minutes_bias"]) >= 3:
        out.append({"kind": "minutes", "severity": "medium",
                    "detail": f"los minutos reales se desvían {p['minutes_bias']:+.1f} de lo proyectado de media"})
    return out


def build(con) -> dict:
    con.executescript(LOG_SCHEMA)
    con.executescript(learning.SCHEMA)
    now = datetime.now(timezone.utc)
    ev = [dict(r) for r in con.execute("SELECT * FROM evaluations ORDER BY day")]

    def since(days):
        lim = (now - timedelta(days=days)).date().isoformat()
        return [e for e in ev if e["day"] >= lim]

    try:
        state = json.loads((OUT / "state.json").read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        state = {}
    try:
        reg = json.loads((DATA / "models" / "registry.json").read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        reg = {"champion": None, "versions": [], "events": []}
    try:
        t = json.loads((OUT / "today.json").read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        t = {}
    daily = {}
    for e in ev:
        if e["outcome"] in ("won", "lost"):
            daily.setdefault(e["day"], []).append(e)
    cats: dict[str, int] = {}
    for e in ev:
        cats[e["category"]] = cats.get(e["category"], 0) + 1
    exps = [dict(r) for r in con.execute("SELECT status, COUNT(*) n FROM experiments GROUP BY status")]
    last = state.get("last_run")
    out = {
        "updated_at": db.now_iso(),
        "status": {"last_run": last, "seconds_since": round((now - datetime.fromisoformat(last)).total_seconds()) if last else None,
                   "mode": "ciclo continuo en GitHub Actions: el siguiente análisis empieza al terminar el actual",
                   "sources_failed": [s["name"] for s in t.get("sources", []) if not s.get("ok")],
                   "coverage": t.get("coverage")},
        "model": {"champion": reg.get("champion"),
                  "versions": [{k: v.get(k) for k in ("id", "created_at", "status")} for v in reg.get("versions", [])][-10:],
                  "events": reg.get("events", [])[-10:],
                  "promoted": sum(e["kind"] == "promote" for e in reg.get("events", [])),
                  "rejected": sum(e["kind"] == "reject" for e in reg.get("events", []))},
        "learning": {"evaluated": len(ev), "categories": cats,
                     "patterns": [dict(r) for r in con.execute("SELECT * FROM patterns WHERE active=1 ORDER BY abs(t_stat) DESC LIMIT 10")],
                     "players_in_memory": con.execute("SELECT COUNT(*) FROM player_memory").fetchone()[0],
                     "experiments": {r["status"]: r["n"] for r in exps}, "shadow": learning.shadow(con), "supervisor": learning.supervisor(con),
                     "recent": learning.recent(con)},
        "periods": {f"last_{d}": _period(since(d)) for d in WINDOWS} | {"all": _period(ev)},
        "daily": [{"day": d, **_period(es)} for d, es in sorted(daily.items())][-180:],
        "calibration": _calibration(ev),
        "drift": drift(since(30)),
        "outages": outages(con, now),
        "integrity": history.integrity(con, DATA / "log" / "predictions.jsonl"),
        "lab": _lab(),
        "recalibration": {"nba": learning.recalibration(con), "nfl": learning.recalibration(con, "nfl")},  # igual que today.run
        "top5": {"published": len(t.get("top", [])), "critic": {c["name"]: (c.get("critic") or {}).get("action") for c in t.get("top", [])}},
    }
    _write(OUT / "brain.json", out)
    return {"evaluated": len(ev), "drift": len(out["drift"]), "integrity_ok": out["integrity"]["ok"]}


def _lab() -> dict | None:
    try:
        return json.load(open(DATA / "models" / "lab.json", encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return None


def _calibration(ev: list[dict]) -> list[dict]:
    rows = []
    for lo in (0.65, 0.70, 0.75, 0.80, 0.85, 0.90):
        sel = [e for e in ev if e["outcome"] in ("won", "lost") and lo <= e["p"] < lo + 0.05]
        if sel:
            rows.append({"bin": f"{int(lo * 100)}-{int(lo * 100) + 5}%", "n": len(sel),
                         "predicted": round(sum(e["p"] for e in sel) / len(sel), 3),
                         "observed": round(sum(e["outcome"] == "won" for e in sel) / len(sel), 3)})
    return rows

