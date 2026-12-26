"""Pruebas de STATS IA BRAIN: registro de modelos (campeón–retador y rollback)."""
import json

import pytest

from statsia import registry


def _report(briers: dict, validated: set) -> dict:
    mk = lambda lg: {"stats": {s: {"validated": s in validated, "ece": 0.01,  # noqa: E731
                                   "lines": {"model_calibrated": {"brier": b}}} for s, b in briers[lg].items()}}
    return {"nba": mk("nba"), "nfl": mk("nfl")}


BASE = {"nba": {"pts": 0.200, "reb": 0.210}, "nfl": {"rec": 0.220}}


def test_gate_rejects_lost_validation_and_degradation():
    champ = _report(BASE, {"pts", "reb"})
    ok, why = registry.gate(champ, _report(BASE, {"pts"}))
    assert not ok and any("deja de estar validada" in w for w in why)
    worse = {**BASE, "nba": {"pts": 0.200, "reb": 0.215}}
    ok, why = registry.gate(champ, _report(worse, {"pts", "reb"}))
    assert not ok and any("empeora" in w for w in why)


def test_gate_needs_measurable_gain():
    champ = _report(BASE, {"pts", "reb"})
    assert registry.gate(champ, _report(BASE, {"pts", "reb"}))[0] is False  # igual: se queda el campeón
    better = {**BASE, "nba": {"pts": 0.195, "reb": 0.205}}
    assert registry.gate(champ, _report(better, {"pts", "reb"}))[0] is True
    assert registry.gate(champ, _report(BASE, {"pts", "reb", "rec"}))[0] is True  # valida una más


def test_gate_compares_each_league_on_its_own():
    nfl = {f"s{i}": 0.2 for i in range(8)}
    val = {"pts", "reb", *nfl}
    champ = _report({"nba": {"pts": 0.2, "reb": 0.21}, "nfl": nfl}, val)
    nba = {"pts": 0.199, "reb": 0.209}  # la NBA gana 0.001; repartido entre 10 estadísticas serían 0.0002
    assert registry.gate(champ, _report({"nba": nba, "nfl": nfl}, val))[0]
    worse = {s: b + 0.0006 for s, b in nfl.items()}
    assert not registry.gate(champ, _report({"nba": nba, "nfl": worse}, val))[0]  # una liga no paga a la otra


@pytest.fixture
def models(tmp_path, monkeypatch):
    monkeypatch.setattr(registry, "DIR", tmp_path)
    for f, obj in (("nba.json", {"v": "campeon"}), ("nfl.json", {"v": "campeon"}),
                   ("validation.json", _report(BASE, {"pts", "reb"}))):
        (tmp_path / f).write_text(json.dumps(obj))
    return tmp_path


def test_rejected_challenger_never_touches_production(models):
    registry.bootstrap()
    before = {f: (models / f).read_bytes() for f in registry.FILES}
    vid = registry.store({"nba.json": {"v": "retador"}, "nfl.json": {"v": "retador"}}, _report(BASE, {"pts"}))
    ok, why = registry.gate(json.loads(before["validation.json"]), _report(BASE, {"pts"}))
    assert not ok
    registry.reject(vid, why)
    assert {f: (models / f).read_bytes() for f in registry.FILES} == before
    assert next(v for v in registry.load()["versions"] if v["id"] == vid)["status"] == "rejected"


def test_promote_and_rollback(models):
    v0 = registry.bootstrap()["champion"]
    vid = registry.store({"nba.json": {"v": "retador"}, "nfl.json": {"v": "retador"}}, _report(BASE, {"pts", "reb", "rec"}))
    registry.promote(vid, "test")
    assert json.loads((models / "nba.json").read_text()) == {"v": "retador"} and registry.load()["champion"] == vid
    assert registry.rollback() == v0
    assert json.loads((models / "nba.json").read_text()) == {"v": "campeon"} and registry.load()["champion"] == v0


def test_tampered_version_is_not_promoted(models):
    registry.bootstrap()
    vid = registry.store({"nba.json": {"v": "retador"}, "nfl.json": {"v": "retador"}}, _report(BASE, {"pts", "reb"}))
    (models / "versions" / vid / "nba.json").write_text('{"v": "alterado"}')
    with pytest.raises(RuntimeError):
        registry.promote(vid, "test")
    assert json.loads((models / "nba.json").read_text()) == {"v": "campeon"}


# ---------------------------------------------------------------- ERROR_ENGINE + MEMORY_ENGINE
from statsia import db as _db, learning  # noqa: E402
from statsia.today import LOG_SCHEMA  # noqa: E402


def test_classify_uses_real_evidence():
    assert learning.classify("nba", "void", 20, None, 30, None)[0] == "availability"
    assert learning.classify("nba", "lost", 20, 8, 32, 18)[0] == "minutes"          # jugó 14 min menos
    assert learning.classify("nfl", "lost", 50, 20, 70, 45)[0] == "snaps"
    assert learning.classify("nba", "lost", 20, 17, 32, 31)[0] == "variance"        # 3 por debajo con sd≈4.5
    assert learning.classify("nba", "lost", 20, 8, 32, 31)[0] == "efficiency"
    assert learning.classify("nba", "won", 20, 24, 32, 33)[0] == "success"
    # la misma distancia es normal en puntos y no en rebotes; 25 yardas menos es normal en la NFL
    assert learning.classify("nba", "lost", 20, 13, 32, 31, "pts")[0] == "variance"
    assert learning.classify("nba", "lost", 20, 13, 32, 31, "reb")[0] == "efficiency"
    assert learning.classify("nfl", "lost", 60, 35, 80, 78, "rec_yds")[0] == "variance"


def _con(tmp_path):
    con = _db.connect(tmp_path / "t.db")
    con.executescript(LOG_SCHEMA)
    return con


def test_recent_learning_only_counts_the_last_hours(tmp_path):
    from datetime import datetime, timedelta, timezone
    con = _con(tmp_path)
    con.executescript(learning.SCHEMA)
    assert learning.recent(con)["n"] == 0
    now = datetime.now(timezone.utc)
    for i, (h, out) in enumerate([(5, "won"), (30, "lost"), (40, "void"), (60, "won")], 1):
        con.execute("INSERT INTO predictions(id,pick_key,start_time) VALUES(?,?,?)",
                    (i, f"k{i}", (now - timedelta(hours=h)).strftime("%Y-%m-%dT%H:%MZ")))
        con.execute("INSERT INTO evaluations(pick_key,prediction_id,league,outcome,p,part_err) VALUES(?,?,'nba',?,0.7,-2)", (f"k{i}", i, out))
    r = learning.recent(con)
    assert (r["n"], r["void"], r["won"], r["promised"], r["real"], r["minutes_bias"]) == (2, 1, 1, 0.7, 0.5, -2)


def _settled(con, i, pid, actual, proj=20.0, line=15, result=None):
    con.execute("INSERT INTO predictions(id,pick_key,day,version,status,league,game_id,start_time,player_id,player_name,"
                "stat,line,p,proj,participation) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (i, f"k{i}", f"2026-12-{i:02d}", 1, "active", "nba", f"g{i}", "2026-12-01T00:00Z", pid, "Jugador", "pts",
                 line, 0.8, proj, 32.0))
    con.execute("INSERT INTO results VALUES(?,?,?,?,?,?)",
                (f"k{i}", result or ("won" if actual >= line else "lost"), actual, 32.0, "x", i))


def test_learning_is_incremental_and_never_touches_predictions(tmp_path):
    con = _con(tmp_path)
    _settled(con, 1, "p1", 25)
    before = [tuple(r) for r in con.execute("SELECT * FROM predictions")]
    assert learning.run(con)["evaluated"] == 1
    assert learning.run(con)["evaluated"] == 0  # no se reprocesa lo ya evaluado
    e = con.execute("SELECT * FROM evaluations").fetchone()
    assert (e["signed_err"], e["abs_err"], e["sq_err"]) == (5.0, 5.0, 25.0) and abs(e["brier"] - 0.04) < 1e-9
    assert [tuple(r) for r in con.execute("SELECT * FROM predictions")] == before  # predicción original intacta


def test_memory_shrinks_and_patterns_need_evidence(tmp_path):
    con = _con(tmp_path)
    _settled(con, 1, "p1", 30)  # un solo partido muy por encima
    learning.run(con)
    m = con.execute("SELECT * FROM player_memory WHERE player_id='p1'").fetchone()
    assert m["shrunk_bias"] == round(10 / (1 + learning.K_SHRINK), 3)  # sesgo contraído, no +10
    assert con.execute("SELECT COUNT(*) FROM patterns WHERE active=1").fetchone()[0] == 0  # 1 partido no es patrón
    for i, a in enumerate([27, 26, 28, 25, 27, 26], start=2):  # superávit sistemático
        _settled(con, i, "p1", a)
    learning.run(con)
    pat = con.execute("SELECT * FROM patterns WHERE active=1").fetchone()
    assert pat and pat["kind"] == "player_bias" and pat["effect"] > 0
    assert con.execute("SELECT status FROM experiments").fetchone()[0] == "proposed"  # se propone, no se aplica


# ---------------------------------------------------------------- CRITIC_ENGINE
from statsia import critic, today as _today  # noqa: E402


def _card(pid="p1", p=0.8, proj=30.0, line=25, avail="available", games=40, last=None, part=34.0, validated=True):
    last = last if last is not None else [{"value": v, "minutes": 34.0} for v in (28, 31, 26, 33, 29, 27, 35, 30, 26, 32)]
    pk = {"p": p, "proj": proj, "line": line, "validated": validated, "validation": "validada",
          "kalshi": {"found": True}}
    return {"player_id": pid, "league": "nba", "availability": avail, "quality": "Alta", "games_used": games,
            "team": {"abbr": "LAL"}, "participation": {"value": part}, "detail": {"last10": last},
            "best": "pts", "stats": {"pts": pk}, "pick": pk, "level": "Alta", "game_state": "pre"}


def test_nba_prefers_high_confidence_line_down_to_70_percent(monkeypatch):
    m = {"game": {"start_time": "2026-12-24T00:00Z"}, "player": {"name": "X"}, "team": {"abbr": "LAL"}, "opp": {"abbr": "GS"}}
    v = {"validated": True, "verdict": "", "ece": 0}
    P = {20: 0.67, 15: 0.78}
    monkeypatch.setitem(_today.RECAL, "nba", {"shift": 0.0})
    monkeypatch.setitem(_today.RECAL, "nfl", {"shift": 0.0})
    def pick(league="nba", quality="Alta", proj=21.0, stat="pra"):
        return _today._choose_line(league, stat, proj, lambda L: P.get(L, 0.8 if L < 15 else 0.3), [], m, None, v, quality)["line"]
    assert pick() == 15                       # 15/21 = 71 %: confianza alta
    assert pick(quality="Media") == 20        # sin calidad alta, la regla de siempre
    assert pick(proj=22.0) == 20              # 15/22 = 68 %: demasiado regalada
    assert critic.min_frac("nfl", 0.9, "Alta") == 0.75   # la NFL no cambia
    c = _card(line=22, p=0.78)                # tarjeta: proyección 30 -> 73 %
    c["quality"] = "Alta"
    assert critic.review(c)["action"] != "REJECT" and critic.review(_card(line=22, p=0.70))["action"] == "REJECT"


def test_contrast_uses_own_minutes_and_needs_history():
    assert critic.contrast([20] * 9, [30] * 9, 15, 1.0) is None
    strong, weak = critic.contrast([25] * 20, [30.0] * 20, 15, 1.0), critic.contrast([25] * 20, [30.0] * 10 + [15.0] * 10, 24, 1.0)
    assert strong > 0.9 and weak < strong


def test_supervisor_waits_for_sample_and_reports_price(tmp_path, monkeypatch):
    from statsia import db, learning
    con = db.connect(tmp_path / "x.db")
    con.executescript(learning.SCHEMA)
    _today.migrate(con)
    monkeypatch.setattr(_today, "_model_version", lambda: "vX")
    for i in range(10):
        con.execute("INSERT INTO predictions(id, game_id, model_version, market_p, contrast_p, stat) VALUES (?,?,?,?,?,?)", (i + 1, f"g{i % 5}", "vX", 0.85, 0.6, "reb" if i < 4 else "pra"))
        con.execute("INSERT INTO evaluations(pick_key, prediction_id, day, league, p, outcome) VALUES (?,?,?,?,?,?)",
                    (f"k{i}", i + 1, f"2026-12-{i % 2 + 1:02d}", "nba", 0.8, "won" if i < 8 else "lost"))
    s = learning.supervisor(con)["nba"]
    assert (s["n"], s["days"], s["games"], s["ready"]) == (10, 2, 5, False)
    assert s["real"] == 0.8 and s["contrast"]["disagree"] == 10
    by = {r["stat"]: r for r in learning.supervisor(con)["by_engine"]}
    assert by["reb"] == {"version": "vX", "league": "nba", "stat": "reb", "n": 4, "days": 2, "promised": 0.8, "real": 1.0} and by["pra"]["n"] == 6
    assert s["price"]["return"] < 0   # acierta el 80 % pero paga 85: pierde


def test_supervisor_measures_caution_by_version(tmp_path, monkeypatch):
    from statsia import db, learning
    con = db.connect(tmp_path / "x.db")
    con.executescript(learning.SCHEMA)
    _today.migrate(con)
    monkeypatch.setattr(_today, "_model_version", lambda: "vX")
    rows = [("vX", 0.78, -0.2, "won"), ("vX", 0.72, -0.2, "lost"), ("vX", 0.66, -0.2, "won"), ("vX", 0.80, None, "won"), ("vOLD", 0.72, -0.2, "lost")]
    for i, (v, p, sh, o) in enumerate(rows, 1):
        con.execute("INSERT INTO predictions(id, game_id, model_version, recal_shift) VALUES (?,?,?,?)", (i, "g", v, sh))
        con.execute("INSERT INTO evaluations(pick_key, prediction_id, day, league, p, outcome) VALUES (?,?,?,?,?,?)", (f"k{i}", i, "2026-12-22", "nba", p, o))
    c = learning.supervisor(con)["nba"]["caution"]
    assert c["n"] == 3   # ni la otra versión ni la que no guardó su prudencia
    assert (c["high_kept"], c["high_kept_real"], c["high_lost"], c["high_lost_real"]) == (1, 1, 1, 0)
    assert c["high_lost_promised"] > 0.75   # se compara con lo que prometían, no solo con aciertos
    assert c["promised_without"] > 0.72 and c["brier_with"] != c["brier_without"]


def test_wind_is_frozen_with_the_prediction_and_compared(tmp_path, monkeypatch):
    import json
    import pandas as pd
    from statsia import db, learning, validation
    P, platt = validation.load_nfl(_today.DATA / "models" / "nfl.json")
    assert _today._wind_shadow(None, None, None, "pass_yds", P, platt["pass_yds"], {}) == {}   # sin dato no se inventa
    d = pd.DataFrame([{"outdoor_wind": 25.0}])
    seen = []
    monkeypatch.setattr(_today.nfl_model, "predict", lambda x, s, P: seen.append(x.outdoor_wind.iloc[0]) or x)
    monkeypatch.setattr(_today.nfl_model, "prob_at_least", lambda *a: [0.8])
    w = _today._wind_shadow(25.0, "{}", d, "pass_yds", P, platt["pass_yds"], {"line": 200, "shift": 0.0})
    assert seen == [0.0] and d.outdoor_wind.iloc[0] == 25 and w["wind"] == 25 and 0 < w["p_nowind"] < 1
    con = db.connect(tmp_path / "x.db")
    con.executescript(learning.SCHEMA)
    _today.migrate(con)
    monkeypatch.setattr(_today, "_model_version", lambda: "vX")
    good = {"source": "api.weather.gov", "issued": "2026-12-24T20:00:00+00:00", "read": "2026-12-24T21:00:00+00:00", "raw": "20 mph"}
    late, no_issue = {**good, "read": "2026-12-25T02:00:00+00:00"}, {**good, "issued": None}
    for i, src in enumerate((good, late, no_issue, None), 1):
        con.execute("INSERT INTO predictions(id, game_id, model_version, wind, p_nowind, start_time, wind_src) VALUES (?,'g','vX',20,0.8,'2026-12-25T01:15:00Z',?)", (i, src and json.dumps(src)))
        con.execute("INSERT INTO evaluations(pick_key, prediction_id, day, league, p, outcome) VALUES (?,?,'2026-12-24','nfl',0.7,'lost')", (f"k{i}", i))
    s = learning.supervisor(con)["nfl"]["wind"]
    assert (s["n"], s["unproven"], s["strong"]) == (1, 3, 1) and s["brier_with"] < s["brier_without"]


def test_team_change_brake_fades_in_nba_and_stays_flat_in_nfl():
    tc = _today.team_change
    assert tc("nba", ["A"] * 30, "A") == (0.0, None) and tc("nba", [], "A") == (0.0, None)
    assert tc("nba", ["A"] * 30, "B") == (-0.5, 0)              # recién llegado: sin partidos aún con B
    assert tc("nba", ["A"] * 30 + ["B"] * 5, "B") == (-0.25, 5)
    assert tc("nba", ["A"] * 30 + ["B"] * 11, "B") == (0.0, None)
    assert tc("nfl", ["A"] * 5 + ["B"] * 8, "B") == (-0.25, 8)


def test_forecast_wind_caches_and_survives_a_failure(tmp_path, monkeypatch):
    from datetime import datetime, timedelta, timezone
    from types import SimpleNamespace
    from statsia import db, nfl
    con, now, calls = db.connect(tmp_path / "x.db"), datetime.now(timezone.utc), []
    start = now + timedelta(hours=5)
    g = SimpleNamespace(id="nfl:x", home_team="nfl:PHI", roof="outdoors", neutral=0, wind=None, start_time=start.isoformat())

    def fake(url, **k):
        calls.append(url)
        if "points" in url:
            return {"properties": {"forecastHourly": "u"}}
        return {"properties": {"updateTime": now.isoformat(), "periods": [{"startTime": (start - timedelta(minutes=30)).isoformat(),
                                            "endTime": (start + timedelta(minutes=30)).isoformat(), "windSpeed": "10 to 20 mph", "probabilityOfPrecipitation": {"value": 80}}]}}
    monkeypatch.setattr(nfl, "get_json", fake)
    assert nfl.forecast_wind(con, g) == 15 and nfl.forecast_wind(con, g) == 15 and len(calls) == 2   # la segunda, de la memoria
    assert '"raw": "10 to 20 mph", "rain": 80' in con.execute("SELECT src FROM wind_source").fetchone()[0]
    con.execute("UPDATE wind_forecast SET tried_at = ?", ((now - timedelta(hours=2)).isoformat(),))

    def boom(url, **k):
        raise nfl.SourceError("caído")
    monkeypatch.setattr(nfl, "get_json", boom)
    assert nfl.forecast_wind(con, g) == 15
    g.roof = "dome"
    assert nfl.forecast_wind(con, g) is None


def test_shared_carries_names_only_an_available_back_with_as_many():
    import pandas as pd
    row = lambda p, c, g="g2": {"game_id": g, "team": "T", "player_id": p, "played": True, "carries": c}
    hist = pd.DataFrame([row("a", 4), row("b", 5), row("c", 9), row("b", 30, "g1")])
    f = _today._shared_carries
    assert f(hist, hist.iloc[0], {"a": "A", "b": "B"}) == ("B", 5, 4)      # c es baja o ya no está: no cuenta
    assert f(hist, hist.iloc[1], {"a": "A", "b": "B"}) is None             # nadie llevó tantos como él
    assert f(hist, hist.iloc[0], {"a": "A"}) is None


def test_sync_refills_a_past_day_left_as_scheduled(tmp_path, monkeypatch):
    from datetime import date
    from statsia import db, nba
    con, asked = db.connect(tmp_path / "x.db"), []
    game = lambda i, t, s: {"id": i, "league": "nba", "season": 2027, "start_time": t, "status": s, "box_loaded": 1}
    # el 14 (hora de EE. UU.) quedó sin terminar, pero hay un final con fecha UTC del 14: el nocturno del 13
    db.upsert(con, "games", [game("a", "2026-12-14T01:00Z", "final"), game("b", "2026-12-15T00:00Z", "scheduled")])
    monkeypatch.setattr(nba, "season_days", lambda s, t: [date(2026, 12, 13), date(2026, 12, 14)])
    monkeypatch.setattr(nba, "get_json", lambda u, p=None, **k: asked.append(p["dates"]) or {"events": []})
    nba.sync_season(con, 2027, today=date(2026, 12, 23), workers=1)
    assert "20261214" in asked


def test_stats_age_keeps_last_good_time_when_a_download_fails():
    from statsia import cycle
    st = {"nfl_sync": "2026-12-23T10:00:00+00:00"}
    good = cycle.stats_age(st, {"nba_sync": {"days_failed": 0, "box_failed": 0}, "nfl_sync": {}})
    assert good["nba"]["ok"] and good["nba"]["at"]
    for bad in ("error: caído", {"days_failed": 0, "box_failed": 2}):
        r = cycle.stats_age(st, {"nba_sync": bad, "nfl_sync": "error: x"})
        assert not r["nba"]["ok"] and r["nba"]["at"] == good["nba"]["at"] and not r["nfl"]["ok"]


def test_stats_gaps_finds_a_played_game_not_counted(tmp_path):
    from datetime import datetime, timezone
    from statsia import db
    con, now = db.connect(tmp_path / "x.db"), datetime(2026, 12, 23, 17, tzinfo=timezone.utc)
    g = lambda i, t, s, a, b, lg="nba": {"id": i, "league": lg, "season": 2027, "start_time": t, "status": s, "home_team": a, "away_team": b}
    db.upsert(con, "games", [g("ok", "2026-12-22T00:00Z", "final", "nba:1", "nba:2"), g("falta", "2026-12-23T01:00Z", "scheduled", "nba:3", "nba:4"),
                             g("sin caja", "2026-12-23T02:00Z", "final", "nba:5", "nba:6"), g("en juego", "2026-12-23T15:00Z", "in_progress", "nba:7", "nba:8"),
                             g("aplazado", "2026-12-22T01:00Z", "canceled", "nba:9", "nba:10"), g("nfl", "2026-12-22T18:00Z", "scheduled", "nfl:A", "nfl:B", "nfl")])
    db.upsert(con, "player_games", [{"game_id": "ok", "player_id": "p", "team": "nba:1", "opp": "nba:2"}])
    r = _today.stats_gaps(con, now)
    assert r["nba"] == {"last_game": "2026-12-22T00:00Z", "teams": ["nba:3", "nba:4", "nba:5", "nba:6"]}
    assert r["nfl"]["teams"] == []   # dentro del margen de nflverse


def test_app_and_service_worker_share_version():
    import re
    from pathlib import Path
    web = Path(__file__).resolve().parents[2] / "web"
    v = [re.search(p, (web / f).read_text(encoding="utf-8")).group(1) for f, p in (("app.js", r'APP = "(v\d+)"'), ("sw.js", r'"statsia-(v\d+)"'))]
    assert v[0] == v[1]


def test_critic_approves_solid_and_rejects_or_flags_with_evidence():
    assert critic.review(_card())["action"] == "APPROVE"
    assert critic.review(_card(avail="out"))["action"] == "REJECT"
    assert critic.review(_card(validated=False))["action"] == "REJECT"
    assert critic.review(_card(line=15))["action"] == "REJECT"                       # línea regalada
    low = [{"value": v, "minutes": 34.0} for v in (20, 22, 18, 30, 21, 19, 26, 23, 20, 24)]
    assert critic.review(_card(last=low))["action"] == "FLAG_UNCERTAINTY"             # su historial lo contradice
    assert critic.review(_card(part=20.0))["action"] == "FLAG_UNCERTAINTY"            # cambio de rol (34 → 20 min)
    assert critic.review(_card(p=0.97))["action"] == "FLAG_UNCERTAINTY"
    r = critic.review(_card(), failed_sources={"ESPN plantilla LAL"})
    assert r["action"] == "FLAG_UNCERTAINTY"


def test_select_never_fills_top5_with_rejected_and_puts_doubts_last():
    cards = [_card("ok1"), _card("rej", avail="out"), _card("doubt", p=0.97), _card("ok2", p=0.7)]
    for c in cards:
        c.pop("pick")
    top, rest = _today.select(cards)
    ids = [c["player_id"] for c in top]
    assert "rej" not in ids and ids[-1] == "doubt" and set(ids) == {"ok1", "ok2", "doubt"}
    assert len(ids) == len(set(ids)) <= 5


# ---------------------------------------------------------------- etapas e historial inmutable
from datetime import date as _date, datetime as _dt, timedelta as _td, timezone as _tz  # noqa: E402

from statsia import history as _history  # noqa: E402


def test_stage_by_time_to_start():
    now = _dt(2026, 12, 15, 18, 0, tzinfo=_tz.utc)
    iso = lambda m: (now + _td(minutes=m)).isoformat()  # noqa: E731
    assert _today.stage_for(iso(300), now) == "PRELIMINARY"
    assert _today.stage_for(iso(60), now) == "UPDATED"
    assert _today.stage_for(iso(10), now) == "FINAL_PRE_GAME"


def test_integrity_detects_tampering(tmp_path):
    con = _db.connect(tmp_path / "t.db")
    log = tmp_path / "log.jsonl"
    card = {"league": "nba", "game_id": "nba:1", "start_time": "2099-01-01T00:00:00Z", "player_id": "nba:7",
            "name": "X", "team": {"abbr": "A"}, "opp": {"abbr": "B"}, "stat": "pts", "level": "Alta",
            "participation": {"value": 30}, "availability": "available", "injury": {}, "stats": {"pts": {"lines": {20: 0.5}}},
            "pick": {"line": 20, "p": 0.7, "proj": 24, "kalshi": {}}, "critic": {"action": "APPROVE"}}
    _today.record(con, _date(2099, 1, 1), [card], [card], log)
    r = con.execute("SELECT stage, critic FROM predictions").fetchone()
    assert r["stage"] == "PRELIMINARY" and r["critic"] == "APPROVE"
    assert _history.integrity(con, log)["ok"]
    con.execute("UPDATE predictions SET p = 0.99")  # alguien "mejora" una predicción pasada
    bad = _history.integrity(con, log)
    assert not bad["ok"] and "distinta de la copia de git" in bad["issues"][0]
    con.execute("DELETE FROM predictions")  # o la borra
    assert any("se borró" in i for i in _history.integrity(con, log)["issues"])


# ---------------------------------------------------------------- MONITOR_ENGINE
from statsia import monitor  # noqa: E402


def _ev(n, p, hits):
    return [{"outcome": "won" if i < hits else "lost", "p": p, "brier": (p - (i < hits)) ** 2, "signed_err": 1.0,
             "part_err": None, "league": "nba", "day": "2026-12-01"} for i in range(n)]


def test_drift_needs_enough_evidence():
    assert monitor.drift(_ev(10, 0.8, 4)) == []                 # 10 casos: no basta
    d = monitor.drift(_ev(60, 0.8, 36))                         # promete 80 %, acierta 60 % en 60 casos
    assert d and d[0]["kind"] == "calibration" and "exceso" in d[0]["detail"]
    assert monitor.drift(_ev(60, 0.8, 47)) == []                # 78 % vs 80 %: dentro del ruido


def test_brain_json_only_reports_real_data(tmp_path, monkeypatch):
    monkeypatch.setattr(monitor, "OUT", tmp_path)
    monkeypatch.setattr(monitor, "DATA", tmp_path)
    written = {}
    monkeypatch.setattr(monitor, "_write", lambda path, obj: written.update(obj))
    con = _db.connect(tmp_path / "t.db")
    r = monitor.build(con)
    assert r["evaluated"] == 0 and written["periods"]["all"] == {"n": 0} and written["drift"] == []
    assert written["status"]["last_run"] is None  # sin ciclo registrado: no se inventa una hora


def test_shadow_correction_needs_real_evidence_and_never_changes_predictions(tmp_path):
    from statsia import db, learning, today
    con = db.connect(tmp_path / "t.db")
    today.migrate(con)
    con.executescript(learning.SCHEMA)
    assert learning.shadow(con)["n"] == 0
    for i in range(40):  # jugador que siempre supera su proyección por ~3: la corrección +3 acierta más
        con.execute("INSERT INTO predictions(id, pick_key, version, proj, memory_bias) VALUES(?,?,1,20,3)", (i, f"k{i}"))
        con.execute("INSERT INTO evaluations(pick_key, prediction_id, proj, actual) VALUES(?,?,20,?)", (f"k{i}", i, 23 + (i % 3 - 1)))
    r = learning.shadow(con)
    assert r["n"] == 40 and r["mae_corrected"] < r["mae_base"] and r["status"].startswith("lista")
    assert [tuple(r) for r in con.execute("SELECT DISTINCT proj FROM predictions")] == [(20.0,)]  # nada se reescribe
    con.execute("DELETE FROM evaluations WHERE prediction_id >= 10")
    assert learning.shadow(con)["status"] == "en prueba: faltan resultados"


def test_professional_validation_metrics():
    import numpy as np
    import pandas as pd
    from statsia import backtest as B
    rng = np.random.default_rng(1)
    y = rng.poisson(10, 4000)
    cov = B.interval_coverage(y, np.full(4000, 0.5), np.full(4000, 20.0), np.full(4000, 1e-6), 1e6)
    assert 0.76 <= cov <= 0.84  # modelo correcto (Poisson 10): ~80 % dentro del intervalo del 80 %
    assert B.interval_coverage(y, np.full(4000, 0.25), np.full(4000, 20.0), np.full(4000, 1e-6), 1e6) < 0.5  # modelo malo (media 5 frente a 10 reales)
    p = rng.uniform(0.1, 0.9, 3000)
    yy = (rng.uniform(size=3000) < p).astype(int)
    t = pd.DataFrame({"game_id": np.repeat(np.arange(300), 10), "y": yy, "p_cal": p, "p_simple": np.full(3000, 0.5)})
    b = B.bootstrap_gain(t)
    assert b["beats_simple"] and b["ci95"][0] <= b["gain"] <= b["ci95"][1]
    assert not B.bootstrap_gain(t.assign(p_cal=0.5))["beats_simple"]  # sin mejora real no se declara victoria


def test_lab_needs_a_bigger_gain_when_testing_several_variants():
    rep = lambda b: {"nba": {"stats": {"pts": {"validated": True, "lines": {"model_calibrated": {"brier": b}}}}},  # noqa: E731
                     "nfl": {"stats": {}}}
    assert registry.gate(rep(0.1500), rep(0.1493))[0]               # una sola prueba: basta 0.0005
    assert not registry.gate(rep(0.1500), rep(0.1493), 0.0015)[0]   # tres variantes: la misma mejora no basta


def test_recalibration_learns_prudence_from_real_results_and_never_inflates(tmp_path):
    from statsia import db, learning
    con = db.connect(tmp_path / "t.db")
    con.executescript(learning.SCHEMA)
    from statsia import today
    today.migrate(con)
    assert learning.recalibration(con)["shift"] == 0.0  # sin resultados no se toca nada
    add = lambda n, p, out: [con.execute("INSERT INTO evaluations(pick_key, p, outcome) VALUES(?,?,?)",  # noqa: E731
                                         (f"{out}{p}{i}{n}", p, out)) for i in range(n)]
    add(11, 0.75, "won"); add(8, 0.75, "lost")  # caso real: 75 % prometido, 58 % real
    r19 = learning.recalibration(con)
    assert r19["shift"] < 0 and 0.70 < learning.apply_recal(0.75, r19["shift"]) < 0.75  # baja, pero con prudencia
    add(110, 0.75, "won"); add(80, 0.75, "lost")  # con muchos más casos la corrección pesa más
    r = learning.recalibration(con)
    assert r["shift"] < r19["shift"] and abs(learning.apply_recal(0.75, r["shift"]) - 0.58) < 0.06
    con.execute("DELETE FROM evaluations"); add(30, 0.7, "won")  # acierta más de lo prometido: no se infla
    assert learning.recalibration(con)["shift"] == 0.0


def test_recalibration_does_not_undo_itself(tmp_path):
    """Lo publicado ya va corregido: la corrección se aprende sobre la probabilidad original, así que se mantiene."""
    from statsia import db, learning, today
    con = db.connect(tmp_path / "t.db")
    con.executescript(learning.SCHEMA)
    today.migrate(con)
    for i in range(100):  # el modelo dice 75 %, se publicó 70 % (corregido con -0.25) y se cumple el 58 %
        con.execute("INSERT INTO predictions(id, pick_key, version, recal_shift) VALUES(?,?,1,-0.25)", (i, f"k{i}"))
        con.execute("INSERT INTO evaluations(pick_key, prediction_id, p, outcome) VALUES(?,?,?,?)",
                    (f"k{i}", i, round(learning.apply_recal(0.75, -0.25), 4), "won" if i < 58 else "lost"))
    r = learning.recalibration(con)
    assert r["promised"] > 0.74 and r["shift"] < -0.25  # sigue viendo el 75 % original y mantiene (o refuerza) la corrección


def test_fix_nfl_participation_only_touches_fake_zero():
    import sqlite3
    from statsia import history
    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE results(pick_key TEXT, actual REAL, actual_participation REAL)")
    con.execute("CREATE TABLE evaluations(pick_key TEXT)")
    rows = [("d|nfl:1|pass_yds", 391.0, 0.0), ("d|nfl:2|rec", None, 0.0), ("d|nfl:3|rec", 50.0, 80.0), ("d|nba:4|pts", 10.0, 0.0)]
    con.executemany("INSERT INTO results VALUES (?,?,?)", rows)
    con.executemany("INSERT INTO evaluations VALUES (?)", [(r[0],) for r in rows])
    assert history.fix_nfl_participation(con) == 1
    got = dict(con.execute("SELECT pick_key, actual_participation FROM results"))
    assert got == {"d|nfl:1|pass_yds": None, "d|nfl:2|rec": 0.0, "d|nfl:3|rec": 80.0, "d|nba:4|pts": 0.0}
    assert {r[0] for r in con.execute("SELECT pick_key FROM evaluations")} == {r[0] for r in rows} - {"d|nfl:1|pass_yds"}


def test_recalibration_is_per_league(tmp_path):
    """Los errores de la NBA no bajan las probabilidades de la NFL: cada liga aprende solo de sus resultados."""
    from statsia import db, learning, today
    con = db.connect(tmp_path / "t.db")
    con.executescript(learning.SCHEMA)
    today.migrate(con)
    rows = [(f"nba{i}", "nba", 0.75, "won" if i < 58 else "lost") for i in range(100)]
    rows += [(f"nfl{i}", "nfl", 0.75, "won") for i in range(3)]
    con.executemany("INSERT INTO evaluations(pick_key, league, p, outcome) VALUES(?,?,?,?)", rows)
    assert learning.recalibration(con, "nba")["shift"] < -0.2 and learning.recalibration(con, "nba")["n"] == 100
    assert learning.recalibration(con, "nfl") == {"n": 3, "shift": 0.0, "weight": round(3 / 53, 3), "promised": 0.75, "real": 1.0}
    assert learning.recalibration(con)["n"] == 103  # sin liga: todas (compatibilidad)


def _worth_card(pid="nba:1", p=0.70, ask=0.60, **k):
    st = {"line": 15, "p": p, "proj": 18.0, "candidate": True, "validated": True, "validation": "", "kalshi": {"found": True, "ask": ask}}
    return {"player_id": pid, "name": pid, "league": "nba", "game_id": "nba:g", "game_state": "pre", "start_time": "2099-01-01T00:00:00Z", "best": "pra",
            "availability": "available", "quality": "Alta", "games_used": 60, "team": {"abbr": "GS"}, "opp": {"abbr": "LAC"}, "stats": {"pra": st}, **k}


def test_value_view_ranks_by_net_and_never_fills():
    from statsia import value
    a, b = _worth_card("nba:1", 0.80, 0.77), _worth_card("nba:2", 0.68, 0.55)
    got = value.picks([a, b])
    assert [v["player_id"] for v in got] == ["nba:2"]   # la menos probable gana: ordena el valor neto, no la probabilidad
    assert got[0]["net"] == round(0.68 - 0.55 - 0.07 * 0.55 * 0.45, 4)
    assert b["stats"]["pra"]["p"] == 0.68               # el precio no toca la probabilidad
    empty = [_worth_card(ask=None), _worth_card(p=0.70, ask=0.69), _worth_card(start_time="2020-01-01T00:00:00Z"), _worth_card(game_state="in"),
             _worth_card(availability="pending"), _worth_card(quality="Baja")]
    assert value.picks(empty) == []                     # sin precio, cara al sumar la comisión, empezada, en duda o con pocos datos


def test_value_log_freezes_what_was_shown_and_grades_it(tmp_path):
    from statsia import db, value
    con = db.connect(tmp_path / "x.db")
    shown = value.picks([_worth_card()])
    assert value.track(con, "2026-12-23", shown, "vX", "t1")["n"] == 0
    shown[0]["ask"] = 0.10                              # el precio cambia después: lo apuntado no
    value.track(con, "2026-12-23", shown, "vY", "t2")
    r = dict(con.execute("SELECT * FROM value_log").fetchone())
    assert (r["line"], r["p"], r["ask"], r["fee"], r["price_at"], r["model_version"], r["result"]) == (15, 0.70, 0.60, 0.0168, "t1", "vX", None)
    con.execute("INSERT INTO games(id, league, season, start_time, status, box_loaded) VALUES ('nba:g', 'nba', 2027, '2026-12-24T00:00:00Z', 'final', 1)")
    con.execute("INSERT INTO player_games(game_id, player_id, dnp, minutes, stats) VALUES ('nba:g', 'nba:1', 0, 30, '{\"pra\": 16}')")
    s = value.track(con, "2026-12-24", [], "vY")
    assert (s["n"], s["won"], s["pending"]) == (1, 1, 0) and s["return"] == round(1 / 0.6168 - 1, 4)


def test_nfl_reserve_flag_and_more_options(monkeypatch):
    from datetime import datetime, timedelta, timezone
    from statsia import espn
    ir = [{"status": "Injured Reserve"}]
    monkeypatch.setattr(espn, "get_json", lambda *a, **k: {"athletes": [
        {"position": "offense", "items": [{"id": "1", "injuries": ir}]},   # ya activado, con la nota vieja
        {"position": "injuredReserveOrOut", "items": [{"id": "2", "injuries": ir}, {"id": "3", "injuries": [{"status": "Out"}]}]}]})
    assert {a["espn_id"]: a["ir"] for a in espn.roster("nfl", "34")} == {"1": False, "2": True, "3": False}
    start = (datetime.now(timezone.utc) + timedelta(hours=5)).isoformat()
    st = lambda lines, proj, k: {"validated": True, "proj": proj, "lines": lines, "kalshi_lines": k}
    c = lambda pid, stats, **x: {"player_id": pid, "name": pid, "league": "nfl", "position": "WR", "team": {"abbr": "HOU"}, "opp": {"abbr": "PHI"},
                                 "availability": "available", "quality": "Alta", "game_state": "pre", "start_time": start, "stats": stats, **x}
    monkeypatch.setattr(_today.kalshi, "match", lambda m, **k: {"found": True, "market": {"ask": 0.8}, "url": "u"})
    rec = {"rec": st({2: 0.78, 3: 0.66, 4: 0.5}, 4.1, [2, 3, 4])}
    cards = [c("a", rec), c("fuera", rec, availability="out"), c("facil", {"rec": st({1: 0.99}, 4.0, [1])}), c("sinmercado", {"rec": st({3: 0.7}, 4.0, [])}),
             c("elegido", rec, best="rec"), c("qb", {}, position="QB", quality="Media")]
    out = _today.more_options(cards, [{"player_id": "x"}], [])
    assert [(o["player_id"], o["line"], o["new_qb"]) for o in out] == [("a", 3, "qb")]   # la menos fácil que llega al 65 %
    assert _today.more_options(cards, [{"player_id": str(i)} for i in range(5)], []) == []


def test_nfl_roster_failure_keeps_last_good(tmp_path, monkeypatch):
    from datetime import datetime, timedelta, timezone
    from statsia import db, espn
    from statsia.http import SourceError
    now, src, good = datetime(2026, 12, 24, 15, tzinfo=timezone.utc), [], [{"espn_id": "2", "ir": True}]
    ask = lambda tid="34", team="HOU", h=0: _today._nfl_roster(db.connect(tmp_path / "r.db"), tid, team, src, now + timedelta(hours=h))  # noqa: E731

    def fail(*a):
        raise SourceError("HTTP 404")
    monkeypatch.setattr(espn, "roster", fail)
    assert ask() == []                                      # sin ninguna buena no se inventa: el equipo no se analiza
    monkeypatch.setattr(espn, "roster", lambda *a: good)
    assert ask() == good
    monkeypatch.setattr(espn, "roster", fail)
    assert ask(h=23) == good and not src[-1]["ok"]          # otro proceso, misma base; el fallo se sigue anotando
    assert ask(tid=None, h=1) == good                       # tampoco respondió el calendario
    assert ask(h=25) == [] and ask("21", "PHI") == []       # ni una de hace más de un día ni la de otro equipo


def test_nfl_day_without_any_wind_still_has_numeric_wind():
    import numpy as np
    import pandas as pd
    from statsia import nfl_model
    row = {"stats": None, "start_time": "2026-12-26T18:00:00Z", "team": "nfl:IND", "home_team": "nfl:IND", "spread_line": 3.0,
           "total_line": 44.0, "wind": None, "game_id": "g", "played": False, "out": False}
    d = nfl_model.prepare(pd.DataFrame([{**row, "player_id": p, "roof": r} for p, r in (("a", None), ("b", "outdoors"))]))
    assert d.outdoor_wind.dtype == float and (np.exp(d.outdoor_wind / 10) == 1).all()
