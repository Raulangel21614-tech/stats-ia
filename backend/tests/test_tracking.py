"""El ajuste por defensor: sin datos no cambia nada; con datos llega a la tasa y a la proyección, y siempre limitado."""
import numpy as np
import pandas as pd

from statsia import nba_model as M
from statsia import nfl_model as N
from statsia import tracking
from test_nba_model import mini_league


def _write(tmp_path, monkeypatch, name, text):
    monkeypatch.setattr(tracking, "DATA", tmp_path)
    (tmp_path / name).write_text(text, encoding="utf-8")


def test_nba_only_changes_rows_with_data(tmp_path, monkeypatch):
    monkeypatch.setattr(tracking, "DATA", tmp_path)  # carpeta vacía: igual que hoy
    f = M.features(mini_league(60))
    P = M.fit(f)
    d = f[f.played & M.eligible(f)]
    base = M.predict(d, P)
    a, b = d.iloc[-1], d.iloc[-2]
    day = lambda r: r.t.tz_convert("America/New_York").date()  # noqa: E731
    _write(tmp_path, monkeypatch, "nba_2025.csv",
           f"player_id,opponent,date,mult\n{a.player_id},{a.opp},{day(a)},0.9\n{b.player_id},{b.opp},{day(b)},5\n")
    new = M.predict(d, P)
    for col in ("rate_pts", "proj_pts", "proj_pra"):
        r = new[col] / base[col]
        assert np.isclose(r[a.name], 0.9) and np.isclose(r[b.name], 1.15)  # 5 es absurdo: se limita
        assert np.allclose(r.drop([a.name, b.name]), 1.0)


def test_bad_file_is_ignored(tmp_path, monkeypatch):
    d = pd.DataFrame({"player_id": ["nfl:x"], "opp": ["nfl:KC"], "t": pd.to_datetime(["2026-12-28T01:15:00Z"])})
    _write(tmp_path, monkeypatch, "nfl_2026.csv", "otra,cosa\n1,2\n")
    assert tracking.multiplier(d, "nfl").tolist() == [1.0]
    _write(tmp_path, monkeypatch, "nfl_2026.csv", "player_id,opponent,date,mult\nnfl:x,nfl:KC,2026-12-27,nada\n")
    assert tracking.multiplier(d, "nfl").tolist() == [1.0]
    _write(tmp_path, monkeypatch, "nfl_2026.csv", "player_id,opponent,date,mult\nnfl:x,nfl:KC,2026-12-27,1.1\n")
    assert tracking.multiplier(d, "nfl").tolist() == [1.1]  # partido de noche: cuenta el día de Nueva York


def test_nfl_efficiency_moves_projection(monkeypatch):
    d = pd.DataFrame({"team_pts": [22.0], "ew_offense_pct": [0.8]})
    P = N.Params(opp_beta={}, opp_k={}, eff_theta={"rec_yds": np.zeros(1)}, alpha={}, prior={}, league_team_pts=22.0, td_gamma=1.0)
    monkeypatch.setattr(N, "opp_mean", lambda d, o, P: pd.Series([8.0]))
    monkeypatch.setattr(N, "_eff_base", lambda d, s, P: pd.Series([0.95 if s == "rec" else 8.0]))
    monkeypatch.setattr(N, "_eff_Z", lambda d, s: np.zeros((1, 1)))
    monkeypatch.setattr(tracking, "multiplier", lambda d, lg: pd.Series([1.1]))
    assert np.isclose(N.predict(d, "rec_yds", P).proj[0], 8 * 8 * 1.1)
    assert N.predict(d, "rec", P).eff[0] == 1.0       # nadie atrapa más del 100 % de los pases
    assert N.predict(d, "pass_att", P).proj[0] == 8.0  # los intentos no dependen del defensor
