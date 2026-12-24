from datetime import datetime, timedelta, timezone

from statsia import db, history
from statsia.today import LOG_SCHEMA


def test_los_partidos_de_anoche_siguen_en_vivo_hasta_tener_resultado(tmp_path, monkeypatch):
    con = db.connect(tmp_path / "x.db")
    con.executescript(LOG_SCHEMA)
    now = datetime.now(timezone.utc)
    iso = lambda h: (now + timedelta(hours=h)).isoformat()
    today, last = "2026-12-24", "2026-12-23"
    con.execute("INSERT INTO games(id, league, season, start_time, espn_id) VALUES ('nba:9', 'nba', 2027, ?, '9')", (iso(-2),))
    con.execute("INSERT INTO players(id, league, name, espn_id) VALUES ('nba:1', 'nba', 'Ana', '1')")

    def pick(key, status, at):
        db.upsert(con, "predictions", [{"pick_key": key, "day": last, "version": 1, "status": status, "published_at": iso(at), "league": "nba",
                                        "game_id": "nba:9", "start_time": iso(-2), "player_id": "nba:1", "player_name": "Ana", "stat": "pra", "line": 20}])
    monkeypatch.setattr(history.espn, "scoreboard", lambda lg, d: [{"espn_id": "9", "state": "in", "detail": "4th"}, {"espn_id": "8", "state": "pre", "detail": ""}])
    monkeypatch.setattr(history.espn, "live_box", lambda lg, e: {"1": {"min": 30, "pts": 12, "reb": 5, "ast": 4, "3pm": 1, "pra": 21}, "77": {"pts": 1}})
    pick("a", "active", -5)
    pick("a", "replaced", -4)                                   # sustituida antes de empezar: no obliga a seguir la noche
    assert history.last_night(con, {"day": today}) is None
    pick("b", "active", -3)
    got = history.last_night(con, {"day": today})
    assert got["day"] == last and list(got["box"]) == ["nba:1"]  # quien no está en la base no se inventa
    assert got["box"]["nba:1"]["v"]["pra"] == 21 and got["box"]["nba:1"]["state"] == "in"
    db.upsert(con, "results", [{"pick_key": "b", "result": "won", "actual": 21}])
    assert history.last_night(con, {"day": today}) is None       # todo con resultado: pasa al Historial
