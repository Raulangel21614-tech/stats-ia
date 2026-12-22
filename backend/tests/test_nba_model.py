"""Pruebas del motor NBA con una mini liga sintética (solo para probar la lógica, nunca se muestra en la app)."""
import json

import numpy as np
import pandas as pd

from statsia import nba_model as M


def mini_league(n_games=30, seed=1):
    rng = np.random.default_rng(seed)
    rows = []
    teams = ["A", "B", "C", "D"]
    for gi in range(n_games):
        home, away = teams[gi % 4], teams[(gi + 1 + gi // 4) % 4]
        if home == away:
            away = teams[(gi + 2) % 4]
        t = pd.Timestamp("2025-01-01", tz="UTC") + pd.Timedelta(days=gi)
        for team, opp in ((home, away), (away, home)):
            for k in range(8):
                pid = f"{team}{k}"
                mins = 34 - 3 * k + rng.normal(0, 2)
                pts = rng.poisson(0.5 * mins) if k else rng.poisson(0.8 * mins)
                st = {"min": mins, "pts": pts, "reb": rng.poisson(0.2 * mins), "ast": rng.poisson(0.15 * mins),
                      "3pm": rng.poisson(0.05 * mins), "fga": rng.poisson(0.4 * mins), "fta": 2, "tov": 1, "oreb": 1}
                st["pra"] = st["pts"] + st["reb"] + st["ast"]
                rows.append({"game_id": f"g{gi}", "player_id": pid, "team": team, "opp": opp,
                             "is_home": int(team == home), "starter": int(k < 5), "dnp": 0, "reason": None,
                             "minutes": mins, "stats": json.dumps(st), "start_time": t.isoformat(), "season": 2025,
                             "season_type": "regular", "name": pid, "position": "G" if k < 3 else "F" if k < 6 else "C"})
    return M.prepare(pd.DataFrame(rows))


def test_no_future_leakage():
    df = mini_league()
    f1 = M.features(df)
    later = df.copy()
    cut = later.t >= later.t.iloc[len(later) // 2]
    later.loc[cut, ["pts", "min"]] = 99  # cambiar el futuro (incluido el propio partido)
    f2 = M.features(later)
    target = f1.t == f1.t[cut].min()
    cols = ["min_l5", "min_l10", "ew_pts", "pts_l10", "def_pts", "pace_factor", "usage_l10"]
    pd.testing.assert_frame_equal(f1.loc[target, cols].reset_index(drop=True), f2.loc[target, cols].reset_index(drop=True))


def test_fit_and_projection_are_sane():
    f = M.features(mini_league(60))
    P = M.fit(f)
    pred = M.predict(f[f.played & M.eligible(f)], P)
    d = f.loc[pred.index]
    assert abs((pred.min_proj - d["min"]).mean()) < 1.5      # sin sesgo de minutos
    assert abs(pred.proj_pts.mean() - d.pts.mean()) / d.pts.mean() < 0.08
    star = pred[d.player_id.str.endswith("0")].proj_pts.mean()
    bench = pred[d.player_id.str.endswith("7")].proj_pts.mean()
    assert star > 2 * bench


def test_dnp_row_gets_state_after_last_game():
    df = mini_league(12)
    last_t = df.t.max() + pd.Timedelta(days=1)
    future = df[df.game_id == "g0"].copy()
    future["game_id"], future["t"], future[["dnp"]] = "future", last_t, 1
    future["played"] = False
    future[M.RAW] = np.nan
    f = M.features(pd.concat([df, future], ignore_index=True))
    row = f[(f.game_id == "future") & (f.player_id == "A0")].iloc[0]
    hist = df[(df.player_id == "A0") & df.played]
    assert row.n_prev == len(hist)
    assert np.isclose(row.min_l5, hist["min"].tail(5).mean())


def test_absences_free_up_usage_for_ten_games_live_and_history_alike():
    """La baja cuenta 10 partidos del equipo, esté o no en el box score; en un partido futuro, solo si sale en el parte."""
    df = mini_league(48)
    games = df[df.team == "A"].game_id.drop_duplicates().tolist()[-12:]
    df = df[~(df.game_id.isin(games) & (df.player_id == "A0"))].reset_index(drop=True)  # ni siquiera aparece
    mu = lambda f, g: f[(f.game_id == g) & (f.team == "A")].missing_usage.iloc[0]
    f = M.features(df)
    assert all(mu(f, g) > 0.05 for g in games[:10]) and [mu(f, g) for g in games[10:]] == [0, 0]
    past = df[df.t < df.t[df.game_id == games[3]].min()]
    fut = mini_league(48).query("game_id == @games[3]").assign(dnp=0, played=False, injured=False)
    fut[M.RAW] = np.nan
    assert mu(M.features(pd.concat([past, fut], ignore_index=True)), games[3]) == 0  # nadie en el parte
    fut.loc[fut.player_id == "A0", ["dnp", "injured"]] = [1, True]
    assert np.isclose(mu(M.features(pd.concat([past, fut], ignore_index=True)), games[3]), mu(f, games[3]))


def test_simulation_matches_known_distribution():
    s = M.simulate(rate_adj=0.75, min_proj=32, min_sd=0.0001, k=1e6, n=200_000)  # ~Poisson(24)
    assert abs(s.mean() - 24) < 0.1
    assert abs(M.prob_at_least(s, 25) - 0.4471) < 0.01  # P(Poisson(24) >= 25) = 0.4471
    wide = M.simulate(0.75, 32, 6, k=8)
    assert wide.std() > s.std()  # minutos inciertos + sobredispersión -> más varianza


def test_exact_probability_matches_monte_carlo():
    s = M.simulate(0.8, 30, 5, k=6, n=200_000, seed=3)
    for line in (15, 24, 30):
        assert abs(M.prob_at_least(s, line) - M.prob_at_least_exact(0.8, 30, 5, 6, line)) < 0.006


def test_rest_counts_calendar_days_not_24h_blocks():
    df = mini_league(8)
    # A juega el día 1 a las 02:30 UTC (noche del día 0 en Nueva York) y el día 2 a las 02:00 UTC: 1 día libre real.
    t = {"g0": "2025-01-01T02:30:00+00:00", "g4": "2025-01-03T02:00:00+00:00"}
    for g, ts in t.items():
        df.loc[df.game_id == g, "t"] = pd.Timestamp(ts)
    df = df.sort_values("t").reset_index(drop=True)
    f = M.features(df)
    row = f[(f.game_id == "g4") & (f.team == "A")]
    if len(row):
        assert (row.b2b == 0).all()
