"""Pruebas de la capa de datos. Las muestras de ESPN son respuestas reales recortadas (NYK, 15 ene 2025)."""
import json
from datetime import date
from pathlib import Path

import pandas as pd

from statsia import db, nba, nfl

DATA = Path(__file__).parent / "data"


def load(name):
    return json.loads((DATA / name).read_text())


def test_parse_stats_splits_made_attempted_and_adds_pra():
    s = nba.parse_stats(["minutes", "points", "threePointFieldGoalsMade-threePointFieldGoalsAttempted", "rebounds",
                         "assists", "plusMinus"], ["45", "17", "3-10", "4", "4", "-2"])
    assert s == {"min": 45, "pts": 17, "3pm": 3, "3pa": 10, "reb": 4, "ast": 4, "pm": -2, "pra": 25}
    assert nba.num("18:34") == 18.57 and nba.num("--") is None


def test_scoreboard_and_summary_real_sample():
    games, teams = nba.parse_scoreboard(load("espn_nba_scoreboard.json"))
    assert len(games) == 1 and len(teams) == 2
    g = games[0]
    assert g["status"] == "final" and g["season"] == 2025 and g["season_type"] == "regular"
    assert g["home_score"] is not None and g["home_team"].startswith("nba:")

    pgs, tgs, players = nba.parse_summary(g, load("espn_nba_summary.json"))
    og = next(p for p in pgs if p["player_id"] == "nba:3934719")  # OG Anunoby
    assert og["stats"]["pts"] == 17 and og["stats"]["fga"] == 16 and og["minutes"] == 45 and og["starter"] == 1
    assert og["opp"] != og["team"] and og["dnp"] == 0
    dnp = [p for p in pgs if p["dnp"]]
    assert dnp and all(p["minutes"] is None and p["reason"] for p in dnp)
    assert len(tgs) == 2 and all(t["stats"].get("fga") for t in tgs)
    assert any(p["headshot"] for p in players)


def test_all_star_and_preseason_are_skipped():
    sb = load("espn_nba_scoreboard.json")
    sb["events"][0]["season"]["type"] = 1
    assert nba.parse_scoreboard(sb) == ([], [])


def test_season_days_stop_at_today():
    days = nba.season_days(2027, date(2026, 12, 14))
    assert days[0] == date(2026, 10, 1) and days[-1] == date(2026, 12, 14)


def test_nfl_games_and_player_rows():
    sched = pd.DataFrame([
        {"game_id": "2025_01_ARI_NO", "season": 2025, "game_type": "REG", "week": 1, "gameday": "2025-09-07",
         "gametime": "13:00", "away_team": "ARI", "home_team": "NO", "away_score": 20, "home_score": 13,
         "location": "Home", "stadium": "Superdome", "spread_line": -6.5, "total_line": 42.5, "roof": "dome",
         "surface": "turf", "temp": None, "wind": None, "home_rest": 7, "away_rest": 7, "espn": 401772510},
        {"game_id": "2025_01_ARI_NO", "season": 2025, "game_type": "PRE", "week": 0, "gameday": "2025-08-01",
         "gametime": None, "away_team": "X", "home_team": "Y", "away_score": None, "home_score": None,
         "location": "Home", "stadium": None, "spread_line": None, "total_line": None, "roof": None,
         "surface": None, "temp": None, "wind": None, "home_rest": None, "away_rest": None, "espn": None}])
    games = nfl.parse_games(sched, [2025])
    assert len(games) == 1  # pretemporada fuera
    g = games[0]
    assert g["start_time"] == "2025-09-07T17:00:00+00:00" and g["status"] == "final" and g["espn_id"] == "401772510"

    stats = pd.DataFrame([{"game_id": "2025_01_ARI_NO", "player_id": "00-1", "position": "WR", "team": "ARI",
                           **{c: 0 for c in nfl.STAT_COLS}, "targets": 9, "receptions": 6, "receiving_yards": 71,
                           "receiving_tds": 1},
                          {"game_id": "2025_01_ARI_NO", "player_id": "00-9", "position": "LB", "team": "NO",
                           **{c: 0 for c in nfl.STAT_COLS}}])
    snaps = pd.DataFrame([{"game_id": "2025_01_ARI_NO", "pfr_player_id": "AAA", "position": "WR", "team": "ARI",
                           "offense_snaps": 60, "offense_pct": 0.92},
                          {"game_id": "2025_01_ARI_NO", "pfr_player_id": "BBB", "position": "TE", "team": "NO",
                           "offense_snaps": 20, "offense_pct": 0.31}])
    rows = {r["player_id"]: r for r in nfl.parse_player_games(stats, snaps, {"AAA": "00-1", "BBB": "00-2"},
                                                               {g["id"]: g})}
    assert set(rows) == {"nfl:00-1", "nfl:00-2"}  # el LB queda fuera; el TE sin estadísticas sí cuenta
    wr = rows["nfl:00-1"]
    assert wr["stats"]["targets"] == 9 and wr["stats"]["offense_pct"] == 0.92 and wr["stats"]["rush_rec_tds"] == 1
    assert wr["is_home"] == 0 and wr["opp"] == "nfl:NO"
    assert rows["nfl:00-2"]["stats"]["targets"] == 0


def test_db_upsert_roundtrip(tmp_path):
    con = db.connect(tmp_path / "t.db")
    db.upsert(con, "team_games", [{"game_id": "g", "team": "a", "opp": "b", "is_home": 1, "pts_for": 1,
                                   "pts_against": 2, "stats": {"fga": 80}}])
    db.upsert(con, "team_games", [{"game_id": "g", "team": "a", "opp": "b", "is_home": 1, "pts_for": 3,
                                   "pts_against": 2, "stats": {"fga": 81}}])
    rows = con.execute("SELECT pts_for, stats FROM team_games").fetchall()
    assert len(rows) == 1 and rows[0][0] == 3 and json.loads(rows[0][1]) == {"fga": 81}


def test_prediction_log_is_append_only_and_restorable(tmp_path):
    from statsia import today
    con = db.connect(tmp_path / "t.db")
    log = tmp_path / "log.jsonl"
    card = {"league": "nba", "game_id": "nba:1", "start_time": "2099-01-01T00:00:00Z", "player_id": "nba:7",
            "name": "X", "team": {"abbr": "A"}, "opp": {"abbr": "B"}, "stat": "pts", "level": "Alta",
            "participation": {"value": 30}, "availability": "available", "injury": {}, "stats": {"pts": {"lines": {20: 0.5}}},
            "pick": {"line": 20, "p": 0.7, "proj": 24, "kalshi": {}}}
    d = date(2099, 1, 1)
    ev1 = today.record(con, d, [card], [card], log)
    assert [e["type"] for e in ev1] == ["new"]
    assert today.record(con, d, [card], [card], log) == []  # sin cambios: no se duplica
    ev3 = today.record(con, d, [], [{**card, "availability": "out", "injury": {"status": "Out", "detail": "rodilla"}}], log)
    assert ev3[0]["type"] == "replaced" and "Out" in ev3[0]["reason"]
    rows = con.execute("SELECT version, status FROM predictions ORDER BY id").fetchall()
    assert [tuple(r) for r in rows] == [(1, "active"), (2, "replaced")]  # la original sigue ahí
    # base perdida: se reconstruye desde la copia en git
    con2 = db.connect(tmp_path / "t2.db")
    assert today.restore_log(con2, log) == 2 and today.restore_log(con2, log) == 0


def test_log_recovers_versions_saved_but_not_published(tmp_path):
    from statsia import today
    con = db.connect(tmp_path / "t.db")
    log = tmp_path / "log.jsonl"
    card = {"league": "nba", "game_id": "nba:1", "start_time": "2099-01-01T00:00:00Z", "player_id": "nba:7",
            "name": "X", "team": {"abbr": "A"}, "opp": {"abbr": "B"}, "stat": "pts", "level": "Alta",
            "participation": {"value": 30}, "availability": "available", "injury": {}, "stats": {"pts": {"lines": {20: 0.5}}},
            "pick": {"line": 20, "p": 0.7, "proj": 24, "kalshi": {}}}
    today.record(con, date(2099, 1, 1), [card], [card], log)
    log.unlink()  # el ciclo guardó en la base pero el archivo nunca llegó a git
    assert today.restore_log(con, log) == 1
    assert json.loads(log.read_text(encoding="utf-8").splitlines()[0])["pick_key"].endswith("nba:7|pts")
    assert today.restore_log(con, log) == 0  # no duplica


def test_cycle_detects_injury_change(monkeypatch):
    from statsia import cycle, espn
    rep = {"nba": {"1": {"status": "Questionable"}}, "nfl": {}}
    monkeypatch.setattr(espn, "injuries", lambda lg: rep[lg])
    a = cycle.injury_fingerprint()
    assert a == cycle.injury_fingerprint()  # mismo parte: misma huella (no dispara)
    rep["nba"]["1"]["status"] = "Out"
    assert cycle.injury_fingerprint() != a  # cambia un estado: dispara un ciclo
    monkeypatch.setattr(espn, "injuries", lambda lg: (_ for _ in ()).throw(RuntimeError("caída")))
    assert cycle.injury_fingerprint() is None  # ESPN caído: no rompe nada




def test_without_injury_report_nothing_is_published(monkeypatch):
    """Sin parte de lesiones un lesionado parecería disponible: el ciclo se corta y queda lo último bueno."""
    import pytest
    from statsia import espn, today
    from statsia.http import SourceError
    game = {"espn_id": "1", "start_time": "2099-01-01T00:00:00Z", "home": {}, "away": {}}
    monkeypatch.setattr(espn, "scoreboard", lambda lg, day: [game])
    monkeypatch.setattr(espn, "injuries", lambda lg: {})
    with pytest.raises(SourceError):
        today.analyze_nba(None, date(2099, 1, 1), [], [])
    monkeypatch.setattr(espn, "injuries", lambda lg: (_ for _ in ()).throw(SourceError("caída")))
    with pytest.raises(SourceError):
        today.analyze_nba(None, date(2099, 1, 1), [], [])


def test_kalshi_price_is_shown_but_never_changes_the_pick():
    from statsia import kalshi, today
    q = lambda b, a: kalshi.mid_price({"yes_bid_dollars": b, "yes_ask_dollars": a})
    assert q("0.7500", "0.7600") == 0.755
    assert q("0.0000", "0.7600") is q("0.40", "0.70") is q(None, "0.5") is kalshi.mid_price({}) is None

    def pick(price, start="2099-01-02T00:00:00Z"):
        ev = "KXNBAPTS-99JAN01DALGSW" if start[:4] == "2099" else "KXNBAPTS-20JAN01DALGSW"
        day = date(2099 if start[:4] == "2099" else 2020, 1, 1)
        mk = [{"ticker": "T", "event_ticker": ev, "series": "KXNBAPTS", "league": "nba", "stat": "pts", "player_name": "Ana Ruiz",
               "team_code": "GSWARUIZ1", "event_teams": "DALGSW", "game_date": day, "line": L, "status": "active", "title": "x",
               "price": price} for L in (15, 20)]
        m = {"player": {"name": "Ana Ruiz"}, "team": {"abbr": "GS"}, "opp": {"abbr": "DAL"}, "game": {"start_time": start}}
        return today._choose_line("nba", "pts", 22, lambda L: 0.9 - L / 100, mk, m, None,
                                  {"validated": True, "verdict": "", "ece": 0})
    cheap, dear, none = pick(0.10), pick(0.95), pick(None)
    assert cheap["kalshi"]["edge"] == round(cheap["p"] - 0.10, 3) and none["kalshi"]["edge"] is None
    strip = lambda r: {k: v for k, v in r.items() if k != "kalshi"}
    assert strip(cheap) == strip(dear) == strip(none)
    assert pick(0.5, "2020-01-02T00:00:00Z")["kalshi"]["market_p"] is None  # partido empezado


def test_last_injury_check_removes_a_late_scratch(monkeypatch):
    """Un jugador que cae mientras se calcula no puede salir en el Top 5; si ESPN falla, vale el parte ya cargado."""
    from statsia import espn, today
    from statsia.http import SourceError

    def card(i):
        return {"league": "nba", "espn_id": i, "player_id": f"nba:{i}", "availability": "available", "quality": "Alta",
                "level": "Alta", "injury": {"status": None, "detail": None}, "best": "pts", "games_used": 40,
                "team": {"abbr": "A"}, "detail": {"last10": [{"value": 30, "minutes": 30}] * 10},
                "stats": {"pts": {"p": 0.8, "line": 25, "proj": 30, "validated": True, "kalshi": {"found": True}}}}
    cards, cov, src = [card("1"), card("2")], {"nba": {"analyzed": 2, "out": 0, "pending": 0}}, []
    monkeypatch.setattr(espn, "injuries", lambda lg: (_ for _ in ()).throw(SourceError("caída")))
    assert today._recheck_injuries(cards, cov, src) is None and not src[-1]["ok"]
    assert len(today.select(cards)[0]) == 2
    monkeypatch.setattr(espn, "injuries", lambda lg: {"1": {"status": "Out", "detail": "tobillo"}, "9": {"status": "Out"}})
    assert today._recheck_injuries(cards, cov, src)
    assert [c["espn_id"] for c in today.select(cards)[0]] == ["2"]
    assert cards[0]["injury"]["detail"] == "tobillo" and cov["nba"] == {"analyzed": 1, "out": 1, "pending": 0}


def test_no_prediction_after_start_and_versions_never_repeat(tmp_path, monkeypatch):
    """Caso real del 14-dic: una selección sustituida volvía a entrar con el partido empezado como 'versión 1' otra vez."""
    from statsia import history, today
    monkeypatch.setattr(history, "OUT", tmp_path)  # no tocar data/out real
    con = db.connect(tmp_path / "t.db")
    log = tmp_path / "log.jsonl"
    card = {"league": "nba", "game_id": "nba:1", "start_time": "2099-01-01T00:00:00Z", "player_id": "nba:7",
            "name": "X", "team": {"abbr": "A"}, "opp": {"abbr": "B"}, "stat": "pts", "level": "Alta",
            "participation": {"value": 30}, "availability": "available", "injury": {}, "stats": {"pts": {"lines": {20: 0.5}}},
            "pick": {"line": 20, "p": 0.7, "proj": 24, "kalshi": {}}}
    d = date(2099, 1, 1)
    today.record(con, d, [card], [card], log)
    today.record(con, d, [], [{**card, "availability": "out", "injury": {"status": "Out"}}], log)  # v2 sustituida
    today.record(con, d, [card], [card], log)  # vuelve antes del partido: v3, nunca otra v1
    assert [tuple(r) for r in con.execute("SELECT version, status FROM predictions ORDER BY id")] == [
        (1, "active"), (2, "replaced"), (3, "active")]
    started = {**card, "player_id": "nba:8", "start_time": "2000-01-01T00:00:00Z"}
    assert today.record(con, date(2000, 1, 1), [started], [started], log) == []  # partido ya empezado: nada nuevo
    # una versión publicada tarde (base antigua) no cuenta: se ve como anulada, no queda pendiente para siempre
    db.upsert(con, "predictions", [{**con.execute("SELECT * FROM predictions WHERE version=1").fetchone(),
                                    "id": None, "pick_key": "late", "start_time": "2000-01-01T00:00:00Z"}])
    con.commit()
    st = {i["key"]: i["status"] for i in history.build(con)["items"]}
    assert st["late"] == "void" and st[f"{d.isoformat()}|nba:7|pts"] == "pending"


def test_published_files_are_always_valid_json(tmp_path):
    """Caso real del 15-dic: filas antiguas sin las columnas nuevas daban NaN y el móvil no podía leer el historial."""
    import math
    from statsia import today
    path = tmp_path / "h.json"
    today._write(path, {"a": math.nan, "b": [1.5, float("nan")], "c": {"stage": math.nan}})
    def strict(x): raise ValueError(x)
    assert json.loads(path.read_text(encoding="utf-8"), parse_constant=strict) == {"a": None, "b": [1.5, None], "c": {"stage": None}}


def test_real_log_restores_completely_and_old_repeats_are_not_tampering(tmp_path):
    """El registro real de git (con las versiones repetidas antiguas) se restaura entero, sin perder ninguna fila,
    y la comprobación de integridad lo da por bueno; un cambio de verdad sí se detecta."""
    from statsia import history, today
    real = Path(__file__).resolve().parents[2] / "data" / "log" / "predictions.jsonl"
    log = tmp_path / "log.jsonl"
    log.write_bytes(real.read_bytes())
    n = sum(1 for l in log.read_text(encoding="utf-8").splitlines() if l.strip())
    con = db.connect(tmp_path / "t.db")
    assert today.restore_log(con, log) == n  # ninguna fila perdida al restaurar
    assert con.execute("SELECT COUNT(*) FROM predictions").fetchone()[0] == n
    # cada campo restaurado igual que en git (antes se perdían etapa, modelo y crítico de 61 filas)
    got = {(r["pick_key"], r["version"], r["published_at"]): dict(r) for r in con.execute("SELECT * FROM predictions")}
    for line in log.read_text(encoding="utf-8").splitlines():
        if line.strip():
            r = json.loads(line)
            row = got[(r["pick_key"], r["version"], r["published_at"])]
            assert all(row[k] == v for k, v in r.items()), r["pick_key"]
    assert today.restore_log(con, log) == 0
    con.execute("UPDATE predictions SET stage = NULL")  # base con los datos perdidos: se recuperan de git
    today.restore_log(con, log)
    assert con.execute("SELECT COUNT(*) FROM predictions WHERE stage IS NOT NULL").fetchone()[0] == sum(
        1 for l in log.read_text(encoding="utf-8").splitlines() if l.strip() and json.loads(l).get("stage"))
    rep = history.integrity(con, log)
    assert rep["ok"], rep["issues"]
    con.execute("UPDATE predictions SET p = 0.99 WHERE id = 1")
    assert not history.integrity(con, log)["ok"]


def test_all_touchdown_stats_get_the_strong_shrinkage():
    """'td' (anytime) recibía la contracción suave porque su tipo se llama 'anytd'."""
    import pandas as pd
    from statsia import nfl_model as N
    d = pd.DataFrame({"n_prev": [12], "pos": ["RB"], "ew_targets": [0.0], "ew_carries": [10.0], "ew_rush_rec_tds": [1.0]})
    base = float(N._eff_base(d, "td", N.Params(prior={"td|RB": 0.03})).iloc[0])
    assert abs(base - (12 * 1 + N.TD_PRIOR * 0.03 * 10) / ((12 + N.TD_PRIOR) * 10)) < 1e-9


def test_unconfirmed_absence_only_flags_regulars_until_confirmed(monkeypatch):
    import pandas as pd
    from statsia import espn, today
    # A: titular reciente; B: suplente; C: titular que lleva 12 partidos sin jugar (ya no mueve la proyección)
    rows = [{"team": "nba:1", "game_id": g, "t": g, "player_id": p, "min": m, "played": not (p == "C" and g >= 3)}
            for g in range(15) for p, m in (("A", 30), ("B", 8), ("C", 30))]
    assert today.unconfirmed_out(pd.DataFrame(rows), "nba:1", {"A": "Ana", "B": "Bea", "C": "Cai"}) == ["Ana"]
    assert today.unconfirmed_out(pd.DataFrame(rows), "nba:1", {}) == []
    # el "Out" sin confirmar de ESPN se distingue del confirmado
    inj = lambda ab: {"injuries": [{"injuries": [{"status": "Out", "details": {"fantasyStatus": {"abbreviation": ab}},
                                                   "athlete": {"links": [{"href": "x/id/7/y"}]}}]}]}
    monkeypatch.setattr(espn, "get_json", lambda *a: inj("GTD"))
    assert espn.injuries("nba")["7"]["gtd"] is True
    monkeypatch.setattr(espn, "get_json", lambda *a: inj("OUT"))
    assert espn.injuries("nba")["7"]["gtd"] is False


def test_replaced_pick_shows_its_real_value_without_counting(tmp_path, monkeypatch):
    """Una jugada que salió del Top 5 puede estar en la cesta: se ve lo que hizo, pero no entra en el acierto."""
    from statsia import history, today
    monkeypatch.setattr(history, "OUT", tmp_path)
    con = db.connect(tmp_path / "t.db"); con.executescript(history.LOG_SCHEMA)
    base = {"pick_key": "2000-01-01|nba:7|pts", "day": "2000-01-01", "league": "nba", "game_id": "nba:1", "start_time": "2000-01-01T20:00:00Z",
            "player_id": "nba:7", "player_name": "X", "team": "A", "opp": "B", "stat": "pts", "line": 20, "p": 0.7, "proj": 24, "participation": 30}
    db.upsert(con, "predictions", [{**base, "version": 1, "status": "active", "published_at": "2000-01-01T10:00:00+00:00"},
                                   {**base, "version": 2, "status": "replaced", "published_at": "2000-01-01T12:00:00+00:00"}])
    it = history.build(con)["items"][0]
    assert it["status"] == "replaced" and "real" not in it  # sin partido final no hay valor
    monkeypatch.setattr(history, "_official", lambda *a: (23.0, 31.0))
    out = history.build(con); it = out["items"][0]
    assert it["real"] == 23.0 and it["status"] == "replaced" and it["actual"] is None and out["periods"]["all"] == {"n": 0}


def test_nfl_results_are_fetched_soon_after_the_game():
    from datetime import datetime, timezone
    from statsia import db, history, nfl
    con = db.connect(":memory:")
    now = datetime(2026, 12, 25, 5, 0, tzinfo=timezone.utc)
    g = {"id": "nfl:g", "league": "nfl", "season": 2026, "start_time": "2026-12-25T01:15:00+00:00", "status": "final", "box_loaded": 1}
    db.upsert(con, "games", [g])
    assert nfl.awaiting_results(con, now)
    assert not nfl.awaiting_results(con, datetime(2026, 12, 25, 3, 0, tzinfo=timezone.utc))  # aún jugándose
    pg = {"game_id": "nfl:g", "team": "nfl:HOU", "dnp": 0}
    db.upsert(con, "player_games", [{**pg, "player_id": "nfl:a", "stats": {"receptions": 3}}])
    assert not nfl.awaiting_results(con, now)
    assert history._official(con, "nfl", "rec", "nfl:g", "nfl:a") == (3, None)
    assert history._official(con, "nfl", "rec", "nfl:g", "nfl:b") is None  # sin snaps: no se anula todavía
    db.upsert(con, "player_games", [{**pg, "player_id": "nfl:a", "stats": {"receptions": 3, "offense_pct": 0.8}}])
    assert history._official(con, "nfl", "rec", "nfl:g", "nfl:b") == (None, None)
