import json

from statsia import db, roster


def test_lista_completa_con_ultimos_partidos_y_equipo_actual(tmp_path):
    con, out = db.connect(tmp_path / "x.db"), tmp_path / "roster.json"
    con.execute("INSERT INTO players(id, league, name, position) VALUES ('nba:1', 'nba', 'Ana', 'G'), ('nba:2', 'nba', 'Eva', 'C'), ('nfl:3', 'nfl', 'Bo', 'QB')")
    con.execute("INSERT INTO teams(id, league, abbr) VALUES ('nba:9', 'nba', 'GS'), ('nba:6', 'nba', 'DAL')")

    def game(i, season, team, pid="nba:1", dnp=0, lg="nba", stats='{"pts": 20, "reb": 1, "ast": 2, "3pm": 0, "pra": 23}'):
        con.execute("INSERT OR IGNORE INTO games(id, league, season, start_time, box_loaded) VALUES (?, ?, ?, ?, 1)", (f"{lg}:g{i}", lg, season, f"2026-12-{i:02d}T03:00Z"))
        con.execute("INSERT INTO player_games(game_id, player_id, team, opp, dnp, minutes, stats) VALUES (?, ?, ?, 'nba:6', ?, 30, ?)", (f"{lg}:g{i}", pid, team, dnp, stats))
    for i in range(1, 13):
        game(i, 2027, "nba:6" if i < 12 else "nba:9")
    game(13, 2027, "nba:9", dnp=1)                       # no jugó: no cuenta como partido
    game(14, 2025, "nba:9", pid="nba:2")                 # hace dos temporadas: fuera
    game(15, 2026, "nfl:KC", pid="nfl:3", lg="nfl", stats='{"passing_yards": 200, "passing_tds": 1, "attempts": 30, "rushing_yards": 0, "carries": 0}')
    assert roster.build(con, out) == 2
    ana, bo = json.loads(out.read_text(encoding="utf-8"))["players"]
    assert (ana["team"], len(ana["games"]), ana["games"][0]) == ("GS", 10, ["2026-12-11", "DAL", 30.0, 20.0, 1.0, 2.0, 0.0, 23.0])
    assert "pass_yds" in bo["stats"] and "rec_yds" not in bo["stats"]
    assert roster.build(con, out) is None                # sin partidos nuevos no se rehace
