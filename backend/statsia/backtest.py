"""Validación fuera de muestra (sin datos futuros).

Esquema NBA (temporada ESPN = año en que termina):
  ajuste del modelo  -> temporada A
  calibración        -> temporada B (Platt por estadística: corrige exceso/defecto de confianza)
  prueba             -> temporada C (nunca vista)
Las líneas son las escaleras reales de Kalshi ("X o más"). El "modelo simple" de referencia es:
proyección = media de los últimos 10 partidos; probabilidad = % de esos 10 partidos que superaron la línea.
Todo se evalúa condicionado a que el jugador juegue (la disponibilidad se trata aparte).
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd
from scipy.optimize import minimize

from . import nba_model as M

LADDER = {"pts": [5, 10, 15, 20, 25, 30, 35, 40], "reb": [2, 4, 6, 8, 10, 12, 14, 16],
          "ast": [2, 4, 6, 8, 10, 12, 14], "3pm": [1, 2, 3, 4, 5, 6, 7],
          "pra": [10, 15, 20, 25, 30, 35, 40, 45, 50, 55]}


def _logit(p):
    p = np.clip(p, 1e-4, 1 - 1e-4)
    return np.log(p / (1 - p))


def fit_platt(p, y) -> tuple[float, float]:
    """p_cal = sigmoid(a + b·logit(p)). a=0,b=1 = sin cambios."""
    x = _logit(np.asarray(p))
    y = np.asarray(y, float)

    def nll(th):
        z = th[0] + th[1] * x
        return float(np.sum(np.logaddexp(0, z) - y * z))
    a, b = minimize(nll, np.array([0.0, 1.0]), method="L-BFGS-B", bounds=[(-2, 2), (0.3, 2)]).x
    return float(a), float(b)


def apply_platt(p, ab):
    return 1 / (1 + np.exp(-(ab[0] + ab[1] * _logit(np.asarray(p)))))


def line_rows(f: pd.DataFrame, P: M.Params) -> pd.DataFrame:
    """Una fila por (jugador-partido, estadística, línea) con probabilidad del modelo y del modelo simple."""
    d = f[f.played & M.eligible(f)]
    pred = M.predict(d, P)
    hist = f[f.played].sort_values("t")
    out = []
    for s in M.STATS:
        g = hist.groupby("player_id")[s]
        for L in LADDER[s]:
            hit10 = g.transform(lambda x: (x >= L).astype(float).shift().rolling(10, min_periods=5).sum())
            n10 = g.transform(lambda x: x.shift().rolling(10, min_periods=5).count())
            base_p = ((hit10 + 0.5) / (n10 + 1)).reindex(d.index)
            keep = base_p.between(0.05, 0.95)  # líneas que Kalshi ofrecería: ni regaladas ni imposibles
            if not keep.any():
                continue
            idx = d.index[keep]
            p = M.prob_at_least_exact(pred.loc[idx, f"rate_{s}"], pred.loc[idx, "min_proj"], pred.loc[idx, "min_sd"],
                                      P.k[s], L)
            out.append(pd.DataFrame({"row": idx, "game_id": d.loc[idx, "game_id"], "player_id": d.loc[idx, "player_id"],
                                     "season": d.loc[idx, "season"], "stat": s, "line": L, "p_model": p,
                                     "p_simple": base_p[keep].values, "y": (d.loc[idx, s] >= L).astype(int).values}))
    return pd.concat(out, ignore_index=True)


def calibration_table(p, y, bins=10) -> list[dict]:
    p, y = np.asarray(p), np.asarray(y)
    edges = np.linspace(0, 1, bins + 1)
    rows = []
    for lo, hi in zip(edges[:-1], edges[1:]):
        m = (p >= lo) & (p < hi if hi < 1 else p <= hi)
        if m.sum():
            rows.append({"bin": f"{int(lo * 100)}-{int(hi * 100)}%", "n": int(m.sum()),
                         "predicted": round(float(p[m].mean()), 3), "observed": round(float(y[m].mean()), 3)})
    return rows


def ece(p, y, bins=10) -> float:
    """Error de calibración esperado: diferencia media (ponderada) entre probabilidad y frecuencia real por tramo."""
    t = calibration_table(p, y, bins)
    n = sum(c["n"] for c in t)
    return round(sum(c["n"] * abs(c["predicted"] - c["observed"]) for c in t) / n, 4) if n else 1.0


def metrics(p, y) -> dict:
    p, y = np.clip(np.asarray(p), 1e-4, 1 - 1e-4), np.asarray(y)
    return {"n": int(len(y)), "brier": round(float(np.mean((p - y) ** 2)), 4),
            "logloss": round(float(-np.mean(y * np.log(p) + (1 - y) * np.log(1 - p))), 4),
            "hit_rate": round(float(y.mean()), 3), "mean_p": round(float(p.mean()), 3)}


def run_nba(f: pd.DataFrame, fit_season: int, cal_season: int, test_season: int,
            prior_min: float = M.PRIOR_MIN) -> tuple[dict, M.Params, dict]:
    P = M.fit(f[f.season == fit_season], prior_min)
    cal = line_rows(f[f.season <= cal_season], P)
    cal = cal[cal.season == cal_season]
    platt = {s: fit_platt(cal[cal.stat == s].p_model, cal[cal.stat == s].y) for s in M.STATS}
    return eval_nba(f, P, platt, test_season, fit_season, cal_season), P, platt


def eval_nba(f: pd.DataFrame, P: M.Params, platt: dict, test_season: int, fit_season=None, cal_season=None) -> dict:
    """Evalúa unos parámetros ya ajustados en una temporada de prueba (sirve para el campeón y para el retador)."""
    test_f = f[f.season <= test_season]
    test = line_rows(test_f, P)
    test = test[test.season == test_season].copy()
    test["p_cal"] = 0.0
    for s in M.STATS:
        m = test.stat == s
        test.loc[m, "p_cal"] = apply_platt(test.loc[m, "p_model"], platt[s])

    d = test_f[(test_f.season == test_season) & test_f.played & M.eligible(test_f)]
    pred = M.predict(d, P)
    report = {"fit_season": fit_season, "cal_season": cal_season, "test_season": test_season,
              "player_games": int(len(d)), "minutes": {
                  "mae_model": round(float(np.mean(np.abs(pred.min_proj - d["min"]))), 2),
                  "mae_simple": round(float(np.mean(np.abs(d.min_l10 - d["min"]))), 2),
                  "bias_model": round(float(np.mean(pred.min_proj - d["min"])), 2)}, "stats": {}}
    for s in M.STATS:
        t = test[test.stat == s]
        err = pred[f"proj_{s}"] - d[s]
        err_s = d[f"{s}_l10"] - d[s]
        report["stats"][s] = {
            "label": M.LABEL[s], "mae_model": round(float(err.abs().mean()), 3), "mae_simple": round(float(err_s.abs().mean()), 3),
            "rmse_model": round(float(np.sqrt((err ** 2).mean())), 3), "rmse_simple": round(float(np.sqrt((err_s ** 2).mean())), 3),
            "bias_model": round(float(err.mean()), 3),
            "lines": {"model_raw": metrics(t.p_model, t.y), "model_calibrated": metrics(t.p_cal, t.y),
                      "simple": metrics(t.p_simple, t.y)},
            "calibration": calibration_table(t.p_cal, t.y), "ece": ece(t.p_cal, t.y), "platt": platt[s]}
        # tramo que de verdad importa: lo que la app mostraría como favorito
        top = t[t.p_cal >= 0.65]
        report["stats"][s]["favorites_65"] = metrics(top.p_cal, top.y) if len(top) else None
        report["stats"][s]["robustness"] = robustness(t, test_f.loc[t.row, "t"].values, d[s].values, pred, s, P)
    return report


def interval_coverage(y, rate, min_proj, min_sd, k, level=0.8) -> float:
    """% de resultados reales dentro del intervalo central del modelo (ideal = level). PIT discreto en el punto medio."""
    y = np.asarray(y, float)
    below = 1 - M.prob_at_least_exact(rate, min_proj, min_sd, k, y)       # P(X < y)
    upto = 1 - M.prob_at_least_exact(rate, min_proj, min_sd, k, y + 1)    # P(X <= y)
    pit = (below + upto) / 2
    lo = (1 - level) / 2
    return round(float(np.mean((pit >= lo) & (pit <= 1 - lo))), 3)


def bootstrap_gain(t: pd.DataFrame, reps: int = 500, seed: int = 0) -> dict:
    """Mejora de Brier del modelo calibrado sobre el simple, remuestreando PARTIDOS enteros (las líneas de un mismo
    partido no son independientes). Intervalo del 95 %."""
    d = (t.p_simple - t.y) ** 2 - (t.p_cal - t.y) ** 2
    g = pd.DataFrame({"g": t.game_id.values, "d": d.values}).groupby("g").d.agg(["sum", "count"])
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(g), (reps, len(g)))
    boot = g["sum"].values[idx].sum(1) / g["count"].values[idx].sum(1)
    lo, hi = np.percentile(boot, [2.5, 97.5])
    return {"gain": round(float(d.mean()), 4), "ci95": [round(float(lo), 4), round(float(hi), 4)],
            "beats_simple": bool(lo > 0), "games": int(len(g))}


def monthly(t: pd.DataFrame, when) -> dict:
    """Estabilidad mes a mes en la temporada de prueba (parámetros fijos, sin reajustar)."""
    m = pd.to_datetime(when, utc=True).strftime("%Y-%m")
    rows = []
    for mon, q in t.groupby(m):
        if len(q) >= 200:
            rows.append({"month": mon, "n": int(len(q)), "brier_model": round(float(((q.p_cal - q.y) ** 2).mean()), 4),
                         "brier_simple": round(float(((q.p_simple - q.y) ** 2).mean()), 4)})
    return {"months": rows, "months_better": sum(r["brier_model"] < r["brier_simple"] for r in rows)}


def robustness(t, when, y, pred, s, P) -> dict:
    return {"interval_80": interval_coverage(y, pred[f"rate_{s}"], pred.min_proj, pred.min_sd, P.k[s]),
            "bootstrap": bootstrap_gain(t), **monthly(t, when)}


def params_dict(P: M.Params, platt: dict) -> dict:
    return {"min_coef": list(map(float, P.min_coef)), "min_resid_sd": P.min_resid_sd, "adj": P.adj, "k": P.k,
            "prior_rate": {f"{s}|{p}": v for (s, p), v in P.prior_rate.items()}, "n_train": P.n_train, "platt": platt,
            "prior_min": P.prior_min}


def save_params(P: M.Params, platt: dict, path) -> None:
    json.dump(params_dict(P, platt), open(path, "w"), indent=1)


def load_params(path) -> tuple[M.Params, dict]:
    j = json.load(open(path))
    P = M.Params(min_coef=np.array(j["min_coef"]), min_resid_sd=j["min_resid_sd"],
                 adj={k: tuple(v) for k, v in j["adj"].items()}, k=j["k"],
                 prior_rate={tuple(k.split("|")): v for k, v in j["prior_rate"].items()}, n_train=j["n_train"],
                 prior_min=j.get("prior_min", M.PRIOR_MIN))
    return P, {k: tuple(v) for k, v in j["platt"].items()}


# ----------------------------------------------------------------------------- NFL
NFL_LADDER = {"pass_yds": list(range(125, 401, 25)), "pass_tds": [1, 2, 3, 4, 5],
              "pass_att": [24, 26, 28, 30, 32, 34, 36, 38], "rush_yds": [10, 15, 20, 25, 30, 40, 50, 60, 70, 80, 90, 100, 110],
              "rush_att": [8, 10, 12, 14, 16, 18, 20, 22],
              "rec_yds": [10, 15, 20, 25, 30, 40, 50, 60, 70, 80, 90, 100, 110, 120], "rec": list(range(2, 12)),
              "td": [1, 2, 3]}


def nfl_line_rows(f: pd.DataFrame, P) -> pd.DataFrame:
    from . import nfl_model as N
    hist = f[f.played].sort_values("t")
    out = []
    for s, (opp, y, kind, pos) in N.STATS.items():
        d = f[f.played & N.eligible(f, s)]
        pred = N.predict(d, s, P)
        g = hist.groupby("player_id")[y]
        for L in NFL_LADDER[s]:
            hit = g.transform(lambda x: (x >= L).astype(float).shift().rolling(10, min_periods=3).sum())
            n = g.transform(lambda x: x.shift().rolling(10, min_periods=3).count())
            base_p = ((hit + 0.5) / (n + 1)).reindex(d.index)
            keep = base_p.between(0.05, 0.95)
            if not keep.any():
                continue
            idx = d.index[keep]
            out.append(pd.DataFrame({"row": idx, "game_id": d.loc[idx, "game_id"], "player_id": d.loc[idx, "player_id"],
                                     "season": d.loc[idx, "season"], "stat": s, "line": L,
                                     "p_model": N.prob_at_least(pred.loc[idx], s, P, L),
                                     "p_simple": base_p[keep].values, "y": (d.loc[idx, y] >= L).astype(int).values}))
    return pd.concat(out, ignore_index=True)


def run_nfl(f: pd.DataFrame, fit_season: int, cal_season: int, test_seasons: list[int]):
    from . import nfl_model as N
    P = N.fit(f[f.season == fit_season])
    cal = nfl_line_rows(f[f.season == cal_season], P)
    platt = {s: fit_platt(cal[cal.stat == s].p_model, cal[cal.stat == s].y) for s in N.STATS}
    return eval_nfl(f, P, platt, test_seasons, fit_season, cal_season), P, platt


def eval_nfl(f: pd.DataFrame, P, platt: dict, test_seasons: list[int], fit_season=None, cal_season=None) -> dict:
    """Evalúa unos parámetros NFL ya ajustados en las temporadas de prueba."""
    from . import nfl_model as N
    tf = f[f.season.isin(test_seasons)]
    test = nfl_line_rows(tf, P)
    test["p_cal"] = 0.0
    for s in N.STATS:
        m = test.stat == s
        test.loc[m, "p_cal"] = apply_platt(test.loc[m, "p_model"], platt[s])
    report = {"fit_season": fit_season, "cal_season": cal_season, "test_seasons": test_seasons, "stats": {}}
    for s, (opp, y, kind, pos) in N.STATS.items():
        d = tf[tf.played & N.eligible(tf, s)]
        pred = N.predict(d, s, P)
        simple = d[f"{y}_l10"] if f"{y}_l10" in d else d["rush_rec_tds_l10" if s == "td" else "passing_tds_l10"]
        err, err_s = pred.proj - d[y], simple - d[y]
        t = test[test.stat == s]
        top = t[t.p_cal >= 0.65]
        report["stats"][s] = {
            "label": N.LABEL[s], "player_games": int(len(d)),
            "mae_model": round(float(err.abs().mean()), 3), "mae_simple": round(float(err_s.abs().mean()), 3),
            "rmse_model": round(float(np.sqrt((err ** 2).mean())), 3), "rmse_simple": round(float(np.sqrt((err_s ** 2).mean())), 3),
            "bias_model": round(float(err.mean()), 3),
            "lines": {"model_raw": metrics(t.p_model, t.y), "model_calibrated": metrics(t.p_cal, t.y),
                      "simple": metrics(t.p_simple, t.y)},
            "calibration": calibration_table(t.p_cal, t.y), "ece": ece(t.p_cal, t.y), "platt": platt[s],
            "favorites_65": metrics(top.p_cal, top.y) if len(top) else None}
    return report
