"""Seguimiento pasivo: apunta cambios, no toca las tarjetas, liquida las dudas y se limpia solo."""
import copy
import json
from datetime import datetime, timedelta, timezone

from statsia import db, followup, today

T0 = datetime(2026, 12, 24, 15, 0, tzinfo=timezone.utc)
GAME = {"id": "nba:9", "league": "nba", "state": "pre", "start_time": "2026-12-25T00:00Z", "home": {"id": "1"}, "away": {"id": "2"}}


def card(p=0.70, status=None, best="pts"):
    return {"player_id": "nba:5", "game_id": "nba:9", "game_state": "pre", "start_time": GAME["start_time"], "best": best,
            "stats": {"pts": {"line": 20, "p": p, "math": {"f_usage": 1.0}}}, "participation": {"value": 30.0}, "injury": {"status": status}}


def test_follow_doubts_and_cleaning(tmp_path):
    con, out = db.connect(tmp_path / "h.db"), tmp_path / "doubts.json"
    today.migrate(con)
    con.execute("INSERT INTO games(id, league, season, start_time, status) VALUES('nba:8', 'nba', 2027, '2026-12-22T00:00Z', 'final')")
    con.execute("INSERT INTO player_games(game_id, player_id, team, dnp, minutes) VALUES('nba:8', 'nba:7', 'nba:1', 0, 30)")
    run = lambda i, c, inj: followup.track(con, "2026-12-24", c, [], [GAME], inj, out, T0 + timedelta(minutes=i))  # noqa: E731
    doubt = {"7": {"status": "Questionable", "name": "X", "gtd": False}}
    c = [card()]
    before = copy.deepcopy(c)
    run(0, c, doubt)
    assert c == before                                   # no cambia nada de lo elegido
    run(1, [card(0.71)], doubt)                          # un punto no es un cambio: solo cuenta el análisis
    run(2, [card(0.60, best=None)], {})                  # ESPN sin respuesta: la duda no se da por resuelta
    rows = con.execute("SELECT n, reason FROM follow ORDER BY at").fetchall()
    assert [r["n"] for r in rows] == [2, 1] and "probabilidad 70% → 60%" in rows[1]["reason"]
    assert con.execute("SELECT status FROM doubts").fetchone()[0] == "Questionable"
    run(3, [], {"7": {"status": "Out", "name": "X"}})
    assert json.loads(out.read_text(encoding="utf-8"))["out"] == ["nba:7"]
    run(700, [card(0.9)], {"7": {"status": "Day-To-Day", "name": "X"}})  # partido empezado: ya no se toca
    assert con.execute("SELECT COUNT(*) FROM follow").fetchone()[0] == 2
    con.execute("INSERT INTO games(id, league, season, start_time, status) VALUES('nba:9', 'nba', 2027, '2026-12-25T00:00Z', 'final')")
    con.execute("INSERT INTO player_games(game_id, player_id, team, dnp, minutes) VALUES('nba:9', 'nba:6', 'nba:1', 0, 30)")
    run(900, [], {})
    d = json.loads(out.read_text(encoding="utf-8"))["items"]
    assert len(d) == 1 and (d[0]["first_status"], d[0]["status"], d[0]["played"]) == ("Questionable", "Out", 0)
    con.execute("DELETE FROM doubts")
    run(901, [], {})
    assert con.execute("SELECT played FROM doubts").fetchone()[0] == 0  # recuperado del archivo publicado
    db.upsert(con, "follow", [{"day": "2026-10-01", "player_id": x, "at": "a", "p": .7} for x in ("nba:5", "nba:6")])
    con.execute("INSERT INTO predictions(pick_key, day, player_id) VALUES('k', '2026-10-01', 'nba:6')")
    run(902, [], {})
    assert [r[0] for r in con.execute("SELECT player_id FROM follow WHERE day = '2026-10-01'")] == ["nba:6"]  # solo queda el del Top 5
