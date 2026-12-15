"""Tareas:
  sync-nba 2025 2026 2027 | sync-nfl 2023 2024 2025 2026 | summary
  cycle            ciclo completo (datos recientes, liquidación, análisis del día, en vivo, historial)
  bootstrap        descarga inicial automática (NBA: 4 temporadas, NFL: 4 temporadas)
  validate-auto    validación con temporadas elegidas solas (ajuste, calibración, prueba = las 3 más recientes con datos)
  models           registro de modelos (campeón, retadores, historial)
  rollback [ID]    vuelve al modelo campeón anterior (o a la versión ID)
  validate NBA_FIT NBA_CAL NBA_TEST NFL_FIT NFL_CAL NFL_TEST   (p. ej. validate 2025 2026 2027 2024 2025 2026)
"""
from __future__ import annotations

import json
import sys

from . import cycle, db, nba, nfl, today, validation


def summary(con) -> list[dict]:
    """Cuánto hay en la base por liga y temporada (para comprobar la descarga, sin adornos)."""
    return [dict(r) for r in con.execute("""
      SELECT g.league, g.season, COUNT(*) games, SUM(g.status='final') final, SUM(g.box_loaded) with_box,
             (SELECT COUNT(*) FROM player_games pg JOIN games g2 ON g2.id=pg.game_id
               WHERE g2.league=g.league AND g2.season=g.season AND pg.dnp=0) player_rows,
             (SELECT COUNT(DISTINCT pg.player_id) FROM player_games pg JOIN games g2 ON g2.id=pg.game_id
               WHERE g2.league=g.league AND g2.season=g.season AND pg.dnp=0) players,
             MIN(substr(g.start_time,1,10)) first, MAX(substr(g.start_time,1,10)) last
      FROM games g GROUP BY g.league, g.season ORDER BY g.league, g.season""")]


def main(argv: list[str]) -> None:
    cmd, args = argv[0], [int(a) for a in argv[1:] if a.lstrip("-").isdigit()]
    con = db.connect()
    if cmd == "sync-nba":
        for s in args:
            print(nba.sync_season(con, s), flush=True)
    elif cmd == "sync-nfl":
        print(nfl.sync_seasons(con, args))
    elif cmd == "bootstrap":
        d = today.et_today()
        nba_cur, nfl_cur = today.season_of("nba", d), today.season_of("nfl", d)
        for s in range(nba_cur - 3, nba_cur + 1):
            print(nba.sync_season(con, s), flush=True)
        print(nfl.sync_seasons(con, list(range(nfl_cur - 3, nfl_cur + 1))), flush=True)
    elif cmd == "validate-auto":
        d = today.et_today()
        seasons = []
        for lg, need in (("nba", 150), ("nfl", 100)):
            cur = today.season_of(lg, d)
            n = con.execute("SELECT COUNT(*) FROM games WHERE league=? AND season=? AND status='final'", (lg, cur)).fetchone()[0]
            cur = cur if n >= need else cur - 1  # temporada recién empezada: se prueba con la anterior completa
            seasons += [cur - 2, cur - 1, cur]
        print("temporadas", seasons, flush=True)
        validation.run(con, *seasons)
    elif cmd == "validate":
        validation.run(con, *args)
    elif cmd == "models":  # registro de modelos: campeón, retadores y su historial
        from . import registry
        print(json.dumps(registry.bootstrap(), ensure_ascii=False, indent=1))
    elif cmd == "rollback":  # vuelve al campeón anterior (o a la versión indicada)
        from . import registry
        print("restaurado", registry.rollback(argv[1] if len(argv) > 1 else None))
    elif cmd == "cycle":
        sys.stdout.reconfigure(encoding="utf-8")
        print(json.dumps(cycle.run(con), ensure_ascii=False, indent=1))
        return
    elif cmd == "run":
        r = today.run(con)
        sys.stdout.reconfigure(encoding="utf-8")
        print(json.dumps({"coverage": r["coverage"], "top": [(c["name"], c["stat"], c["pick"]["line"], c["pick"]["p"],
                          c["level"], c["pick"]["kalshi"]["found"]) for c in r["top"]],
                          "sources": [s for s in r["sources"] if not s["ok"]], "events": len(r["events"])},
                         ensure_ascii=False, indent=1))
        return
    elif cmd != "summary":
        sys.exit(f"tarea desconocida: {cmd}")
    for row in summary(con):
        print(json.dumps(row))


if __name__ == "__main__":
    main(sys.argv[1:])
