"""roster.json: todos los jugadores con partidos en esta temporada o la anterior y sus últimos 10, para la lupa de la app.

Solo datos ya jugados: aquí no hay probabilidades ni entra nada en el motor.
"""
from __future__ import annotations

import json
from pathlib import Path

from . import db, nba_model, nfl_model
from .history import _stat_value
from .today import ET, _write

LAST = 10


def build(con, path: Path) -> int | None:
    """Solo se rehace si entró algún partido. Devuelve cuántos jugadores lleva, o None si no había nada nuevo."""
    key = con.execute("SELECT count(*) FROM player_games").fetchone()[0]
    try:
        if json.loads(path.read_text(encoding="utf-8"))["key"] == key:
            return None
    except (FileNotFoundError, ValueError, KeyError):
        pass
    import pandas as pd
    abbr = {r["id"]: r["abbr"] for r in con.execute("SELECT id, abbr FROM teams")}
    short = lambda t: abbr.get(t) or (t or "").split(":")[-1]
    out = {}
    for r in con.execute("""SELECT p.id, p.league, p.name, p.position, p.headshot, pg.team, pg.opp, pg.minutes, pg.stats, g.start_time
                            FROM player_games pg JOIN games g ON g.id = pg.game_id JOIN players p ON p.id = pg.player_id
                            WHERE COALESCE(pg.dnp, 0) = 0 AND pg.stats IS NOT NULL
                              AND g.season >= (SELECT max(season) - 1 FROM games x WHERE x.league = g.league AND x.box_loaded = 1)
                            ORDER BY g.start_time DESC"""):
        # el equipo es el de su partido más reciente
        c = out.setdefault(r["id"], {"id": r["id"], "league": r["league"], "name": r["name"], "pos": r["position"], "team": short(r["team"]),
                                     "headshot": r["headshot"], "games": []})
        if len(c["games"]) == LAST:
            continue
        s = json.loads(r["stats"])
        model = nba_model if r["league"] == "nba" else nfl_model
        c["games"].append({"date": pd.Timestamp(r["start_time"]).tz_convert(ET).date().isoformat(), "opp": short(r["opp"]), "min": r["minutes"],
                           "v": {k: _stat_value(r["league"], k, s) for k in model.STATS}})
    for c in out.values():  # en la NFL, solo lo propio de su puesto o lo que haya hecho alguna vez
        keep = [k for k in c["games"][0]["v"] if c["league"] == "nba" or c["pos"] in nfl_model.STATS[k][3] or any(g["v"][k] for g in c["games"])]
        c["stats"] = keep
        c["games"] = [[g["date"], g["opp"], g["min"], *(g["v"][k] for k in keep)] for g in c["games"]]
    _write(path, {"updated_at": db.now_iso(), "key": key, "players": sorted(out.values(), key=lambda c: c["name"] or "")})
    return len(out)
