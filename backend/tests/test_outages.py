"""Alerta interna de fuentes caídas: duración, equipos afectados y antigüedad de los datos."""
from datetime import datetime, timedelta, timezone

import pytest

from statsia import cycle, db, monitor
from statsia.http import SourceError

T = datetime(2026, 12, 24, 15, 0, tzinfo=timezone.utc)
GAMES = [{"league": "nfl", "home": {"abbr": "PHI"}, "away": {"abbr": "HOU"}}, {"league": "nba", "home": {"abbr": "LAL"}, "away": {"abbr": "BOS"}}]
HOU, INJ = "ESPN plantilla HOU", "ESPN revisión final NFL"


def test_outage_opens_lasts_and_closes(tmp_path):
    con = db.connect(tmp_path / "o.db")
    run = lambda m, **ok: monitor.track_sources(con, [{"name": n, "ok": v, "error": None if v else "HTTP 404"} for n, v in ((HOU, ok.get("hou")), (INJ, ok.get("inj"))) if v is not None],  # noqa: E731
                                                GAMES, T + timedelta(minutes=m))
    see = lambda m: monitor.outages(con, T + timedelta(minutes=m))  # noqa: E731
    run(0, hou=True, inj=True)
    assert see(0) == []
    run(2, hou=False, inj=False)
    run(4, hou=False, inj=True)
    a = {o["name"]: o for o in see(10)}
    assert (a[HOU]["open"], a[HOU]["minutes"], a[HOU]["data_age_minutes"], a[HOU]["teams"], a[HOU]["error"]) == (True, 8, 10, ["HOU"], "HTTP 404")
    assert (a[INJ]["open"], a[INJ]["minutes"], a[INJ]["teams"]) == (False, 2, ["HOU", "PHI"])     # solo los de su liga
    run(60, inj=True)                                                                            # ya no se consulta
    assert [o["minutes"] for o in see(90) if o["name"] == HOU] == [2]
    run(91, hou=False)
    assert len(see(91)) == 3 and see(91)[0]["open"]                                               # otra caída, aparte
    run(60 * 24 * 40, hou=True)
    assert [o["name"] for o in see(60 * 24 * 40)] == [HOU]                                        # las viejas se limpian solas


def test_stopped_analysis_is_logged_and_still_fails(tmp_path, monkeypatch):
    con = db.connect(tmp_path / "o.db")

    def stop(*a):
        raise SourceError("ESPN lesiones NFL: parte vacío")
    monkeypatch.setattr(cycle, "STATE", tmp_path / "state.json")
    monkeypatch.setattr(cycle, "injury_fingerprint", lambda: None)
    monkeypatch.setattr(cycle.nba, "sync_season", lambda *a, **k: 0)
    monkeypatch.setattr(cycle.nfl, "sync_seasons", lambda *a, **k: 0)
    monkeypatch.setattr(cycle.history, "settle", lambda c: 0)
    monkeypatch.setattr(cycle.learning, "run", lambda c: 0)
    monkeypatch.setattr(cycle.today, "run", stop)
    with pytest.raises(SourceError):
        cycle.run(con, force=True)
    o = monitor.outages(con, datetime.now(timezone.utc))
    assert [(x["name"], x["open"], x["error"]) for x in o] == [(monitor.WHOLE, True, "ESPN lesiones NFL: parte vacío")]


def _day_with_a_broken_league(tmp_path, monkeypatch, age_min, held=False):
    """today.run con la NFL rota y la NBA sana (sin jugadores); solo importa qué se publica."""
    import json
    from datetime import date, datetime, timedelta, timezone
    from statsia import db, today
    day, now = date(2099, 1, 1), datetime.now(timezone.utc)
    game = {"id": "nfl:g", "league": "nfl", "start_time": "2099-01-01T18:00:00+00:00", "espn_id": "9"}
    monkeypatch.setattr(today, "OUT", tmp_path)
    (tmp_path / "today.json").write_text(json.dumps({"day": day.isoformat(), "updated_at": (now - timedelta(minutes=age_min)).isoformat(), "games": [game],
        "sources": [{"name": "Análisis NFL", "ok": False}] if held else []}), encoding="utf-8")
    monkeypatch.setattr(today, "analyze_nfl", lambda *a: (_ for _ in ()).throw(TypeError("dato raro")))
    monkeypatch.setattr(today, "analyze_nba", lambda *a: ([], {"games": 1, "analyzed": 0, "identified": 0, "pending": 0, "out": 0}, [{"id": "nba:g", "league": "nba"}]))
    monkeypatch.setattr(today.kalshi, "open_markets", lambda: ([], []))
    monkeypatch.setattr(today.espn, "injuries", lambda lg: {})
    seen = {}
    monkeypatch.setattr(today, "record", lambda con, d, top, cards, log, broken=frozenset(): seen.update(broken=broken) or [])
    return today.run(db.connect(tmp_path / "h.db"), day), seen["broken"]


def test_a_broken_league_does_not_stop_the_other(tmp_path, monkeypatch):
    res, broken = _day_with_a_broken_league(tmp_path, monkeypatch, 25)
    assert broken == {"nfl"} and [g["id"] for g in res["games"]] == ["nba:g", "nfl:g"]  # sus partidos no desaparecen
    assert "Análisis NFL" in [s["name"] for s in res["sources"] if not s["ok"]]
    assert _day_with_a_broken_league(tmp_path, monkeypatch, 1, held=True)[1] == {"nfl"}  # ya separada: sigue sin parones


def test_a_momentary_failure_keeps_the_last_good_analysis(tmp_path, monkeypatch):
    import pytest
    with pytest.raises(TypeError):
        _day_with_a_broken_league(tmp_path, monkeypatch, 5)


def test_picks_of_a_broken_league_are_not_replaced(tmp_path):
    from datetime import date
    from statsia import db, today
    con, log = db.connect(tmp_path / "h.db"), tmp_path / "p.jsonl"
    today.migrate(con)
    base = {"day": "2099-01-01", "version": 1, "status": "active", "published_at": "x", "start_time": "2099-01-01T18:00:00Z", "stat": "pra", "line": 10, "p": 0.7, "rank": 1}
    db.upsert(con, "predictions", [{**base, "pick_key": f"k{lg}", "league": lg, "player_id": f"{lg}:1", "player_name": lg, "game_id": lg} for lg in ("nba", "nfl")])
    assert [e["player"] for e in today.record(con, date(2099, 1, 1), [], [], log, {"nfl"})] == ["nba"]


def test_rehearsal_warns_about_tomorrow_without_stopping(tmp_path, monkeypatch):
    from datetime import date
    from statsia import cycle, db
    sent = []
    monkeypatch.setattr(cycle, "_send", lambda *a: sent.append(a) or True)
    monkeypatch.setattr(cycle.today, "analyze_nba", lambda *a: ([1, 2], {}, []))
    monkeypatch.setattr(cycle.today, "analyze_nfl", lambda *a: (_ for _ in ()).throw(TypeError("dato raro")))
    out = cycle.rehearse(db.connect(tmp_path / "h.db"), date(2099, 1, 2))
    assert out["nba"] == 2 and out["nfl"].startswith("error: TypeError") and len(sent) == 1
