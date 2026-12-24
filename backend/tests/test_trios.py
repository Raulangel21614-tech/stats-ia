"""Comparación oculta de tríos: se congela una vez, antes del partido, no toca lo elegido y se liquida sola."""
import copy
import json
from datetime import datetime, timedelta, timezone

from statsia import db, trios

T = datetime(2026, 12, 25, 0, 0, tzinfo=timezone.utc)
iso = lambda m: (T + timedelta(minutes=m)).isoformat()  # noqa: E731
GAMES = [{"id": "nba:g", "start_time": iso(0)}, {"id": "nba:h", "start_time": iso(60)}, {"id": "nba:z", "start_time": iso(90)}]


def card(i, p, ask, easy_p=0.8, gid="nba:g", team="HOU"):
    st = {"line": 15, "p": p, "proj": 18.0, "lines": {10: 0.95, 12: easy_p, 15: p}, "kalshi_lines": [10, 12, 15], "candidate": True, "validated": True,
          "validation": "ok", "kalshi": {"found": True, "ask": ask}}
    return {"player_id": f"nba:{i}", "name": str(i), "league": "nba", "game_id": gid, "game_state": "pre", "team": {"abbr": team}, "best": "pra",
            "availability": "available", "quality": "Alta", "games_used": 30, "participation": {"value": 30}, "stats": {"pra": st}}


def test_trios_freeze_once_and_settle(tmp_path):
    con, out = db.connect(tmp_path / "h.db"), tmp_path / "trios.json"
    cards = [card(1, .74, .80), card(2, .73, .79, .90), card(3, .72, .78, team="PHI"), card(4, .66, .50, .85, "nba:h"), card(5, .99, .5, gid="nba:z"),
             {**card(6, .74, .3), "availability": "out"}]
    top = [{**c, "stat": "pra", "pick": c["stats"]["pra"]} for c in cards[:4]]
    before = copy.deepcopy((cards, top))
    run = lambda m, c=cards, t=top, cn=con: trios.track(cn, "2026-12-24", c, t, GAMES, set(), lambda c, s, line: .9, "v5", out, T + timedelta(minutes=m))  # noqa: E731
    items = lambda: json.loads(out.read_text(encoding="utf-8"))["items"]  # noqa: E731
    run(-31)
    assert items() == []                                                       # aún no es la lista final
    run(-30)
    assert (cards, top) == before                                              # no cambia nada de lo elegido
    got = {r["model"]: r for r in items()}
    names = {m: [x["name"] for x in r["legs"]] for m, r in got.items()}
    assert names == {"actual": ["1", "2", "3"], "precio": ["4", "1", "2"], "facil": ["2", "4", "1"]}   # ni el lesionado ni el de otro turno
    assert {x["line"] for x in got["facil"]["legs"]} == {12} and got["actual"]["same"] == 3 and got["precio"]["same"] == 1
    assert got["actual"]["p"] == round(.74 * .73 * .72, 4)
    assert got["actual"]["same_team"] == 1                                     # 1 y 2; el 3 es del rival
    frozen = items()
    run(-5, [], [])
    run(5)                                                                     # ni otro análisis ni el turno a medias lo reescriben
    assert items() == frozen
    con = db.connect(tmp_path / "nueva.db")                                    # base reconstruida: vuelve lo publicado
    for g in ("nba:g", "nba:h"):
        con.execute("INSERT INTO games(id, league, season, start_time, status, box_loaded) VALUES(?, 'nba', 2027, ?, 'final', 1)", (g, iso(0)))
    for i, g, v in ((1, "nba:g", 15), (2, "nba:g", 20), (3, "nba:g", 14), (4, "nba:h", 12)):
        con.execute("INSERT INTO player_games(game_id, player_id, dnp, minutes, stats) VALUES(?, ?, 0, 30, ?)", (g, f"nba:{i}", json.dumps({"pra": v})))
    run(200, cn=con)
    done = json.loads(out.read_text(encoding="utf-8"))
    assert {r["model"]: r["result"] for r in done["items"]} == {"actual": "lost", "precio": "lost", "facil": "won"}
    s = done["summary"]
    assert (s["days"], s["slots"], s["actual"]["won"], s["facil"]["won"]) == (1, 1, 0, 1)
    assert abs(s["facil"]["return"] - (1 / (.9 + .07 * .9 * .1) ** 3 - 1)) < 2e-4 and s["actual"]["return"] == -1


def test_no_trio_when_not_enough(tmp_path):
    con, out = db.connect(tmp_path / "h.db"), tmp_path / "trios.json"
    trios.track(con, "2026-12-24", [card(1, .7, .7)], [], GAMES, set(), lambda *a: None, "v5", out, T - timedelta(minutes=10))
    d = json.loads(out.read_text(encoding="utf-8"))
    assert [r["result"] for r in d["items"]] == ["none"] * 3 and d["summary"] == {"days": 0, "slots": 0}
