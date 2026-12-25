"""Liquidación, historial y seguimiento en vivo.

- Se liquida la ÚLTIMA versión publicada antes del inicio del partido (la que vio el usuario).
  Las versiones anteriores y las sustituidas se conservan y se muestran; nada se borra ni se cambia.
- Resultado: ganada (>= línea), perdida, o anulada (no jugó / partido cancelado; Kalshi liquida a precio justo).
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd

from . import db, espn, nba_model, nfl_model
from .http import SourceError
from .today import LOG_SCHEMA, OUT, _write

log = logging.getLogger(__name__)


def _stat_value(league: str, stat: str, stats: dict) -> float | None:
    key = stat if league == "nba" else nfl_model.STATS[stat][1]
    v = stats.get(key)
    return None if v is None else float(v)


def fix_nfl_participation(con) -> int:
    """Repara resultados NFL guardados con 0 % de snaps sin dato real (un jugador con estadística jugó snaps).
    Solo cambia la participación medida y borra su evaluación para que se reevalúe; predicción y resultado intactos."""
    keys = [r[0] for r in con.execute("""SELECT pick_key FROM results WHERE pick_key LIKE '%|nfl:%'
                                         AND actual IS NOT NULL AND actual_participation = 0""")]
    for k in keys:
        con.execute("UPDATE results SET actual_participation = NULL WHERE pick_key = ?", (k,))
        if con.execute("SELECT name FROM sqlite_master WHERE name = 'evaluations'").fetchone():
            con.execute("DELETE FROM evaluations WHERE pick_key = ?", (k,))
    con.commit()
    return len(keys)


def _official(con, league: str, stat: str, game_id: str, player_id: str) -> tuple[float | None, float | None] | None:
    """(valor, participación) oficiales; valor None = no jugó o partido cancelado. None = aún no hay resultado."""
    game = con.execute("SELECT status, box_loaded FROM games WHERE id=?", (game_id,)).fetchone()
    if not game:
        return None
    if game["status"] == "canceled":
        return None, None
    if game["status"] != "final" or not game["box_loaded"]:
        return None
    if not con.execute("SELECT 1 FROM player_games WHERE game_id=? LIMIT 1", (game_id,)).fetchone():
        return None  # nflverse aún no publicó el partido
    row = con.execute("SELECT dnp, minutes, stats FROM player_games WHERE game_id=? AND player_id=?", (game_id, player_id)).fetchone()
    if league == "nfl" and not row and not con.execute(
            "SELECT 1 FROM player_games WHERE game_id=? AND stats LIKE '%offense_pct%' LIMIT 1", (game_id,)).fetchone():
        return None  # sin snaps publicados no se sabe si no jugó o si jugó y acabó a cero
    stats = json.loads(row["stats"]) if row and row["stats"] else {}
    actual = _stat_value(league, stat, stats) if row and not row["dnp"] else None
    if actual is None:
        return None, None
    # sin % de snaps publicado (nflverse lo sube más tarde) queda "sin dato", nunca 0 inventado
    pct = stats.get("offense_pct")
    return actual, row["minutes"] if league == "nba" else (pct * 100 if pct is not None else None)


def settle(con) -> int:
    con.executescript(LOG_SCHEMA)
    fix_nfl_participation(con)
    preds = pd.read_sql("SELECT * FROM predictions ORDER BY id", con)
    if preds.empty:
        return 0
    done = {r[0] for r in con.execute("SELECT pick_key FROM results")}
    now = datetime.now(timezone.utc)
    n = 0
    for key, g in preds.groupby("pick_key"):
        if key in done:
            continue
        start = datetime.fromisoformat(g.start_time.iloc[0].replace("Z", "+00:00"))
        before = g[pd.to_datetime(g.published_at, utc=True) <= start]
        if before.empty or start > now:
            continue
        final = before.iloc[-1]
        if final.status != "active":
            continue  # sustituida antes del partido: se muestra, no se liquida
        end = _official(con, final.league, final.stat, final.game_id, final.player_id)
        if end is None:
            continue
        actual, part = end
        res = "void" if actual is None else "won" if actual >= final.line else "lost"
        db.upsert(con, "results", [{"pick_key": key, "result": res, "actual": actual, "actual_participation": part,
                                    "settled_at": db.now_iso(), "prediction_id": int(final.id)}])
        n += 1
    con.commit()
    return n


def integrity(con, log_path) -> dict:
    """Detecta manipulación del historial: cada versión de la base debe coincidir con su copia en git
    (data/log/predictions.jsonl) y las versiones de cada predicción deben ser consecutivas desde 1."""
    con.executescript(LOG_SCHEMA)
    logged = {}
    if log_path.exists():
        for line in log_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                r = json.loads(line)
                logged[(r["pick_key"], r["version"], r["published_at"])] = r
    issues = []
    rows = [dict(r) for r in con.execute("SELECT * FROM predictions ORDER BY pick_key, id")]
    for r in rows:
        g = logged.get((r["pick_key"], r["version"], r["published_at"]))
        if g is None:
            issues.append(f"{r['pick_key']} v{r['version']}: no está en la copia de git")
        elif any(g.get(k) != r.get(k) for k in ("line", "p", "proj", "rank", "status", "stat", "player_id")):
            issues.append(f"{r['pick_key']} v{r['version']}: distinta de la copia de git")
    keys = {}
    for r in rows:
        keys.setdefault(r["pick_key"], []).append(r["version"])
    repeated = []  # error ya corregido (16-dic): una selección sustituida que volvía empezaba otra vez en v1
    for k, vs in keys.items():
        if len(set(vs)) < len(vs):
            repeated.append(k)
        elif vs != list(range(1, len(vs) + 1)):
            issues.append(f"{k}: faltan versiones {sorted(set(range(1, max(vs) + 1)) - set(vs))}")
    missing = set(logged) - {(r["pick_key"], r["version"], r["published_at"]) for r in rows}
    issues += [f"{k} v{v} ({t}): está en git pero se borró de la base" for k, v, t in sorted(missing)]
    return {"ok": not issues, "checked": len(rows), "issues": issues[:20], "repeated_versions": repeated}


def build(con) -> dict:
    """history.json para la app: lista completa con versiones y resúmenes de precisión."""
    con.executescript(LOG_SCHEMA)
    preds = pd.read_sql("SELECT * FROM predictions ORDER BY id", con)
    res = pd.read_sql("SELECT * FROM results", con)
    items, now = [], datetime.now(timezone.utc)
    for key, g in preds.groupby("pick_key", sort=False):
        r = res[res.pick_key == key]
        versions = g.drop(columns=["id"]).to_dict("records")
        final = r.iloc[0].to_dict() if len(r) else None
        start = pd.to_datetime(g.start_time.iloc[0], utc=True)
        pre = g[pd.to_datetime(g.published_at, utc=True) <= start]  # lo publicado después del inicio no cuenta
        begun = start <= now
        last = (pre if begun and len(pre) else g).drop(columns=["id"]).to_dict("records")[-1]
        graded = g[g.id == final["prediction_id"]].iloc[0].to_dict() if final else last
        items.append({"key": key, "day": graded["day"], "league": graded["league"], "player": graded["player_name"],
                      "team": graded["team"], "opp": graded["opp"], "stat": graded["stat"], "line": graded["line"],
                      "p": graded["p"], "proj": graded["proj"], "participation": graded["participation"],
                      "first_published": versions[0]["published_at"], "start_time": graded["start_time"],
                      "status": (final["result"] if final else "void" if begun and pre.empty
                                 else "replaced" if last["status"] == "replaced" else "pending"),
                      "actual": final["actual"] if final else None,
                      "actual_participation": final["actual_participation"] if final else None,
                      "versions": versions})
        if items[-1]["status"] == "replaced" and begun:  # salió del Top 5, pero puede estar en la cesta de alguien; no cuenta en el acierto
            end = _official(con, last["league"], last["stat"], last["game_id"], last["player_id"])
            if end:
                items[-1]["real"] = end[0]
    items.sort(key=lambda x: (x["day"], x["first_published"]), reverse=True)
    graded = [i for i in items if i["status"] in ("won", "lost")]
    today = datetime.now(timezone.utc).date()

    def summary(sel):
        n = len(sel)
        if not n:
            return {"n": 0}
        y = np.array([i["status"] == "won" for i in sel], float)
        p = np.array([i["p"] for i in sel])
        err = [abs(i["proj"] - i["actual"]) for i in sel if i["actual"] is not None]
        perr = [abs(i["participation"] - i["actual_participation"]) for i in sel
                if i["participation"] is not None and i["actual_participation"] is not None and i["league"] == "nba"]
        return {"n": n, "won": int(y.sum()), "lost": int(n - y.sum()), "hit_rate": round(float(y.mean()), 3),
                "mean_p": round(float(p.mean()), 3), "brier": round(float(np.mean((p - y) ** 2)), 4),
                "proj_mae": round(float(np.mean(err)), 2) if err else None,
                "minutes_mae": round(float(np.mean(perr)), 2) if perr else None}

    by_period = {f"last_{d}": summary([i for i in graded if (today - datetime.fromisoformat(i["day"]).date()).days < d])
                 for d in (7, 14, 30)}
    by_period["all"] = summary(graded)
    calib = []
    for lo in (0.65, 0.70, 0.75, 0.80, 0.85, 0.90):
        sel = [i for i in graded if lo <= i["p"] < lo + 0.05]
        if sel:
            calib.append({"bin": f"{int(lo * 100)}-{int(lo * 100) + 5}%", "n": len(sel),
                          "predicted": round(float(np.mean([i["p"] for i in sel])), 3),
                          "observed": round(float(np.mean([i["status"] == "won" for i in sel])), 3)})
    out = {"updated_at": db.now_iso(), "items": items, "periods": by_period,
           "by_league": {lg: summary([i for i in graded if i["league"] == lg]) for lg in ("nba", "nfl")},
           "by_stat": {s: summary([i for i in graded if i["stat"] == s]) for s in sorted({i["stat"] for i in graded})},
           "counts": {k: sum(i["status"] == k for i in items) for k in ("won", "lost", "void", "replaced", "pending")},
           "calibration": calib}
    _write(OUT / "history.json", out)
    return out


def last_night(con, today: dict) -> dict | None:
    """Partidos de la jornada anterior que siguen sin resultado pasada la medianoche: {"day", "box"}.
    Aparte de `box` porque un jugador puede jugar dos noches seguidas y sus datos no se deben mezclar."""
    now = datetime.now(timezone.utc)
    day = (datetime.fromisoformat(today["day"]) - timedelta(days=1)).date()
    games = con.execute("""SELECT DISTINCT g.league, g.espn_id FROM predictions p JOIN games g ON g.id = p.game_id
                           WHERE p.day = ? AND datetime(p.start_time) BETWEEN datetime(?) AND datetime(?) AND g.espn_id IS NOT NULL
                           AND p.status != 'replaced' AND p.id = (SELECT max(id) FROM predictions q WHERE q.pick_key = p.pick_key
                                                                          AND datetime(q.published_at) <= datetime(q.start_time))
                           AND NOT EXISTS (SELECT 1 FROM results r WHERE r.pick_key = p.pick_key)""",
                        (day.isoformat(), (now - timedelta(hours=8)).isoformat(), now.isoformat())).fetchall()
    if not games:
        return None
    box = {}
    for lg in {g["league"] for g in games}:
        try:
            states = {g["espn_id"]: g for g in espn.scoreboard(lg, day)}
        except SourceError:
            continue
        ids = {r["espn_id"]: r["id"] for r in con.execute("SELECT id, espn_id FROM players WHERE league = ? AND espn_id IS NOT NULL", (lg,))}
        # todos los partidos empezados de esa liga, no solo los pendientes: la lista de la noche se conserva entera
        for eid, st in states.items():
            if st["state"] not in ("in", "post"):
                continue
            try:
                stats = espn.live_box(lg, eid)
            except SourceError:
                continue
            for pid, s in stats.items():
                if pid in ids:
                    v = {k: _stat_value(lg, k, s) for k in (nba_model if lg == "nba" else nfl_model).STATS}
                    box[ids[pid]] = {"state": st["state"], "detail": st["detail"], "min": s.get("min") if lg == "nba" else None,
                                     "v": {k: x for k, x in v.items() if x is not None}}
    return {"day": day.isoformat(), "box": box}


def live(today: dict, con=None) -> dict:
    """Valor actual de cada selección del día cuyo partido está en juego o terminado."""
    picks = today.get("top", []) + today.get("others", [])
    games = {g["id"]: g for g in today.get("games", [])}
    boxes, rows = {}, []
    states = {}
    for lg in ("nba", "nfl"):
        try:
            for g in espn.scoreboard(lg, datetime.fromisoformat(today["day"]).date()):
                states[g["espn_id"]] = g
        except SourceError:
            pass
    for c in picks:
        g = games.get(c["game_id"]) or {}
        eid = g.get("espn_id")
        st = states.get(eid, {})
        row = {"player_id": c["player_id"], "name": c["name"], "league": c["league"], "stat": c["stat"],
               "line": c["pick"]["line"], "proj": c["pick"]["proj"], "state": st.get("state", g.get("state")),
               "detail": st.get("detail"), "value": None, "top": c in today.get("top", [])}
        if eid and st.get("state") in ("in", "post"):
            if eid not in boxes:
                try:
                    boxes[eid] = espn.live_box(c["league"], eid)
                except SourceError:
                    boxes[eid] = {}
            pid = c["player_id"].split(":")[1] if c["league"] == "nba" else (c.get("espn_id") or "")
            stats = boxes[eid].get(pid, {})
            row["value"] = _stat_value(c["league"], c["stat"], stats) if stats else 0.0
            row["minutes"] = stats.get("min") if c["league"] == "nba" else None
        rows.append(row)
    # en vivo de TODOS los jugadores analizados cuyo partido está en juego o terminado: cada estadística analizada
    box = {}
    try:
        players = json.loads((OUT / "players.json").read_text(encoding="utf-8"))["players"]
    except (FileNotFoundError, ValueError, KeyError):
        players = []
    for c in players:
        eid = (games.get(c["game_id"]) or {}).get("espn_id")
        st = states.get(eid, {})
        if not eid or st.get("state") not in ("in", "post"):
            continue
        if eid not in boxes:
            try:
                boxes[eid] = espn.live_box(c["league"], eid)
            except SourceError:
                boxes[eid] = {}
        pid = c["player_id"].split(":")[1] if c["league"] == "nba" else (c.get("espn_id") or "")
        stats = boxes[eid].get(pid, {})
        box[c["player_id"]] = {"state": st.get("state"), "detail": st.get("detail"),
                               "min": stats.get("min") if c["league"] == "nba" else None,
                               "v": {s: (_stat_value(c["league"], s, stats) if stats else 0.0) for s in c.get("stats", {})}}
    out = {"updated_at": db.now_iso(), "rows": rows, "box": box}
    try:
        prev = last_night(con, today) if con else None
    except Exception as e:  # es solo seguimiento: un fallo aquí no puede parar el análisis del día
        prev = None
        log.warning("Partidos de anoche: %s", e)
    if prev:
        out["prev"] = prev
    _write(OUT / "live.json", out)
    return out
