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
