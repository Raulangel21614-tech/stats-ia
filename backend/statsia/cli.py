"""Tareas:
  sync-nba 2025 2026 2027 | sync-nfl 2023 2024 2025 2026 | summary
  validate NBA_FIT NBA_CAL NBA_TEST NFL_FIT NFL_CAL NFL_TEST   (p. ej. validate 2025 2026 2027 2024 2025 2026)
"""
from __future__ import annotations

import json
import sys

from . import db, nba, nfl, validation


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
    cmd, args = argv[0], [int(a) for a in argv[1:]]
    con = db.connect()
    if cmd == "sync-nba":
        for s in args:
            print(nba.sync_season(con, s), flush=True)
    elif cmd == "sync-nfl":
        print(nfl.sync_seasons(con, args))
    elif cmd == "validate":
        validation.run(con, *args)
    elif cmd != "summary":
        sys.exit(f"tarea desconocida: {cmd}")
    for row in summary(con):
        print(json.dumps(row))


if __name__ == "__main__":
    main(sys.argv[1:])
