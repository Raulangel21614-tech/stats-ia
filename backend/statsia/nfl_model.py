"""Motor NFL: oportunidades esperadas × rendimiento por oportunidad × ajustes del enfrentamiento.

Oportunidad por estadística: targets (recepción), carries (carrera), intentos (pase).
- Oportunidades ~ binomial negativa. Media = ritmo reciente del jugador (media exponencial) × exp(β·[línea del partido,
  puntos esperados del equipo, cuota libre por compañeros Out, local]). β estimado con partidos históricos.
- Yardas | N oportunidades ~ Gamma(N·α, ypo/α): suma de N oportunidades (masa en cero si N = 0).
- Recepciones | targets ~ Binomial(targets, % de recepción).
- Touchdowns ~ Poisson (tasa por oportunidad muy contraída hacia la media de la posición × puntos esperados del equipo).
Solo usa partidos ANTERIORES. Probabilidades exactas (sumando sobre N), sin simulación.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from scipy.optimize import minimize
from scipy.stats import binom, gamma, nbinom, poisson

from . import tracking

HALFLIFE = 4  # partidos
MIN_GAMES = 3
# estadística -> (oportunidad, columna de resultado, tipo, posiciones elegibles)
STATS = {
    "pass_yds": ("attempts", "passing_yards", "yards", {"QB"}),
    "pass_tds": ("attempts", "passing_tds", "td", {"QB"}),
    "pass_att": ("attempts", "attempts", "count", {"QB"}),
    "rush_yds": ("carries", "rushing_yards", "yards", {"RB", "QB"}),
    "rush_att": ("carries", "carries", "count", {"RB"}),
    "rec_yds": ("targets", "receiving_yards", "yards", {"WR", "TE", "RB"}),
    "rec": ("targets", "receptions", "rec", {"WR", "TE", "RB"}),
    "td": (None, "rush_rec_tds", "anytd", {"RB", "WR", "TE"}),
}
LABEL = {"pass_yds": "Yardas de pase", "pass_tds": "Touchdowns de pase", "pass_att": "Intentos de pase",
         "rush_yds": "Yardas por tierra", "rush_att": "Acarreos", "rec_yds": "Yardas por recepción",
         "rec": "Recepciones", "td": "Touchdown (anytime)"}
OPPS = ["targets", "carries", "attempts"]
PRIOR_GAMES = 4   # contracción de eficiencia: partidos virtuales con la media de su posición
TD_PRIOR = 40     # los touchdowns son muy ruidosos: contracción fuerte
# Rol establecido (media reciente por partido). Kalshi solo ofrece mercados a estos jugadores, y mezclar
# suplentes con titulares inflaba la varianza estimada de los titulares.
ROLE_MIN = {"attempts": 15, "carries": 6, "targets": 3}


def load(con) -> pd.DataFrame:
    """Filas jugadas + filas 'no juega' para cada jugador Out/Doubtful del parte oficial de esa semana."""
    q = """SELECT {sel} g.start_time, g.season, g.week, g.season_type, g.home_team, g.away_team, g.spread_line,
                  g.total_line, g.roof, g.wind, p.name, p.position
           FROM {src} JOIN games g ON g.id = {gid} LEFT JOIN players p ON p.id = {pid}
           WHERE g.league = 'nfl' AND g.status = 'final' {extra}"""
    df = pd.read_sql(q.format(sel="pg.game_id, pg.player_id, pg.team, pg.opp, pg.is_home, pg.stats,",
                              src="player_games pg", gid="pg.game_id", pid="pg.player_id", extra=""), con)
    out = pd.read_sql(q.format(
        sel="g.id AS game_id, i.player_id, i.team, CASE WHEN g.home_team=i.team THEN g.away_team ELSE g.home_team END AS opp,"
            " CAST(g.home_team=i.team AS INT) AS is_home, NULL AS stats,",
        src="injury_reports i", gid="g.id AND g.season=i.season AND g.week=i.week AND i.team IN (g.home_team, g.away_team)",
        pid="i.player_id", extra="AND i.report_status IN ('Out','Doubtful')"), con)
    out = out[~out.set_index(["game_id", "player_id"]).index.isin(df.set_index(["game_id", "player_id"]).index)]
    return prepare(pd.concat([df.assign(played=True), out.assign(played=False)], ignore_index=True))


def prepare(df: pd.DataFrame) -> pd.DataFrame:
    """Columnas numéricas y contexto del partido. Filas con played=False: no jugó (o partido futuro)."""
    st = pd.DataFrame([json.loads(s) if isinstance(s, str) else (s or {}) for s in df.pop("stats")], index=df.index)
    cols = sorted({c for v in STATS.values() for c in v[:2] if c} | {"offense_pct", "target_share", "rush_rec_tds",
                                                                      "rushing_tds", "receiving_tds"})
    for c in cols:
        df[c] = pd.to_numeric(st.get(c), errors="coerce")
    if "played" not in df:
        df["played"] = True
    df["played"] = df.played.astype(bool)
    df.loc[df.played, [c for c in cols if c != "offense_pct"]] = df.loc[df.played, [c for c in cols if c != "offense_pct"]].fillna(0)
    if "out" not in df:  # en partidos futuros "out" viene del parte de lesiones actual
        df["out"] = ~df.played
    df["t"] = pd.to_datetime(df.start_time, utc=True)
    df["team_spread"] = np.where(df.team == df.home_team, df.spread_line, -df.spread_line)  # + = favorito
    df["team_pts"] = df.total_line / 2 + df.team_spread / 2
    # si ningún partido del día trae viento, la columna llega sin tipo numérico y el modelo fallaba entero (26-dic-2026)
    df["outdoor_wind"] = np.where(df.roof.isin(["outdoors", "open"]), pd.to_numeric(df.wind, errors="coerce").fillna(0), 0)
    return df.sort_values(["t", "game_id", "player_id"]).reset_index(drop=True)


def _team_shares(df: pd.DataFrame) -> pd.DataFrame:
    tot = df[df.played].groupby(["game_id", "team"])[["targets", "carries"]].transform("sum")
    df.loc[df.played, "tgt_share"] = df.targets / tot.targets.replace(0, np.nan)
    df.loc[df.played, "car_share"] = df.carries / tot.carries.replace(0, np.nan)
    return df


def _rolling(p: pd.DataFrame, lag: int) -> pd.DataFrame:
    sh = (lambda s: s.shift()) if lag else (lambda s: s)
    g = p.groupby("player_id")
    f = pd.DataFrame(index=p.index)
    f["n_prev"] = g.cumcount() + (1 - lag)
    ew = lambda c: g[c].transform(lambda s: sh(s).ewm(halflife=HALFLIFE).mean())
    for c in OPPS + ["passing_yards", "passing_tds", "rushing_yards", "receiving_yards", "receptions",
                     "rush_rec_tds", "rushing_tds", "receiving_tds", "tgt_share", "car_share", "offense_pct"]:
        f[f"ew_{c}"] = ew(c)
    for c in ["receiving_yards", "rushing_yards", "passing_yards", "receptions", "targets", "carries", "attempts"]:
        for n in (5, 10, 20):
            f[f"{c}_l{n}"] = g[c].transform(lambda s: sh(s).rolling(n, min_periods=1).mean())
        f[f"{c}_season"] = p.groupby(["player_id", "season"])[c].transform(lambda s: sh(s).expanding().mean())
    f["rush_rec_tds_l10"] = g.rush_rec_tds.transform(lambda s: sh(s).rolling(10, min_periods=1).mean())
    f["passing_tds_l10"] = g.passing_tds.transform(lambda s: sh(s).rolling(10, min_periods=1).mean())
    return f


def features(df: pd.DataFrame) -> pd.DataFrame:
    df = _team_shares(df.copy())
    played = df[df.played]
    pre = _rolling(played, 1)
    cols = list(pre.columns)
    df[cols] = np.nan
    df.loc[pre.index, cols] = pre.values
    if (~df.played).any():
        after = pd.concat([played[["player_id", "t"]], _rolling(played, 0)], axis=1).sort_values("t")
        left = df.loc[~df.played, ["player_id", "t"]].reset_index().sort_values("t")
        m = pd.merge_asof(left, after, on="t", by="player_id", allow_exact_matches=False).set_index("index")
        df.loc[m.index, cols] = m[cols].values

    # Cuota libre: targets/acarreos recientes de compañeros declarados Out/Doubtful esa semana.
    for c, share in (("free_tgt", "ew_tgt_share"), ("free_car", "ew_car_share")):
        df[c] = df[share].where(df.out, 0).fillna(0).groupby([df.game_id, df.team]).transform("sum").clip(0, 0.6)

    # Defensa rival: lo que concede por oportunidad a cada posición, relativo a la liga (8 partidos previos, 50 %).
    df["pos"] = df.position.fillna("")
    for opp_col, y_col, key in (("targets", "receiving_yards", "def_rec"), ("carries", "rushing_yards", "def_rush"),
                                ("attempts", "passing_yards", "def_pass")):
        agg = df.groupby(["game_id", "opp", "pos", "t"], as_index=False)[[opp_col, y_col]].sum(min_count=1).sort_values("t")
        g = agg.groupby(["opp", "pos"])
        r = g[y_col].transform(lambda s: s.shift().rolling(8, min_periods=3).sum()) / \
            g[opp_col].transform(lambda s: s.shift().rolling(8, min_periods=3).sum())
        day = agg.t.dt.tz_convert("America/New_York").dt.date
        daily = agg.assign(day=day).groupby(["pos", "day"], as_index=False)[[opp_col, y_col]].sum().sort_values("day")
        cum = daily.groupby("pos")[[opp_col, y_col]].cumsum() - daily[[opp_col, y_col]]
        daily["lg"] = cum[y_col] / cum[opp_col]
        lg = agg.assign(day=day).merge(daily[["pos", "day", "lg"]], on=["pos", "day"], how="left").lg.values
        agg[key] = (0.5 + 0.5 * r / lg).clip(0.7, 1.3)
        df = df.merge(agg[["game_id", "opp", "pos", key]], on=["game_id", "opp", "pos"], how="left")
        df[key] = df[key].fillna(1.0)
    return df


@dataclass
class Params:
    opp_beta: dict = field(default_factory=dict)    # oportunidad -> β
    opp_k: dict = field(default_factory=dict)       # oportunidad -> dispersión
    eff_theta: dict = field(default_factory=dict)   # stat -> θ de eficiencia
    alpha: dict = field(default_factory=dict)       # stat yardas -> forma por oportunidad
    prior: dict = field(default_factory=dict)       # "stat|pos" -> media por oportunidad de la posición
    league_team_pts: float = 22.0
    td_gamma: float = 1.0


def _opp_Z(d, opp):
    free = d.free_tgt if opp == "targets" else d.free_car if opp == "carries" else 0 * d.free_tgt
    return np.column_stack([d.team_spread.fillna(0) / 7, (d.team_pts.fillna(22) - 22) / 7, free, d.is_home - 0.5])


def opp_mean(d, opp, P):
    return np.maximum(d[f"ew_{opp}"].fillna(0), 0.05) * np.exp(_opp_Z(d, opp) @ P.opp_beta[opp])


def _eff_base(d, s, P):
    """Rendimiento por oportunidad contraído hacia la media de su posición."""
    opp, y, kind, _ = STATS[s]
    n = np.minimum(d.n_prev.fillna(0), 12)
    prior = d.pos.map(lambda p: P.prior.get(f"{s}|{p}", np.nan)).astype(float)
    w = TD_PRIOR if kind in ("td", "anytd") else PRIOR_GAMES
    o = d[f"ew_{opp}"].fillna(0) if opp else d.ew_targets.fillna(0) + d.ew_carries.fillna(0)
    yy = d[f"ew_{y}"].fillna(0)
    return (n * yy + w * prior * np.maximum(o, 0.5)) / (n * o + w * np.maximum(o, 0.5))


def _eff_Z(d, s):
    def_col = {"pass_yds": "def_pass", "rush_yds": "def_rush", "rec_yds": "def_rec"}.get(s)
    return np.column_stack([np.log(d[def_col]) if def_col else np.zeros(len(d)), d.outdoor_wind / 10])


def eligible(d, s):
    opp = STATS[s][0]
    role = (d[f"ew_{opp}"] >= ROLE_MIN[opp]) if opp else (d.ew_targets.fillna(0) + d.ew_carries.fillna(0) >= ROLE_MIN["targets"])
    return d.pos.isin(STATS[s][3]) & (d.n_prev >= MIN_GAMES) & d.team_pts.notna() & role


def fit(train: pd.DataFrame) -> Params:
    P = Params()
    d0 = train[train.played & (train.n_prev >= MIN_GAMES) & train.team_pts.notna()]
    P.league_team_pts = float(np.nanmean(d0.team_pts))
    for s, (opp, y, kind, pos) in STATS.items():
        for p in pos:
            q = d0[d0.pos == p]
            o = q[opp].sum() if opp else (q.targets + q.carries).sum()
            P.prior[f"{s}|{p}"] = float(q[y].sum() / max(o, 1))
    for opp in OPPS:
        pos = {"targets": {"WR", "TE", "RB"}, "carries": {"RB", "QB"}, "attempts": {"QB"}}[opp]
        d = d0[d0.pos.isin(pos) & (d0[f"ew_{opp}"] >= ROLE_MIN[opp])]
        y, Z, base = d[opp].values, _opp_Z(d, opp), np.maximum(d[f"ew_{opp}"].values, 0.05)

        def nll(b):
            mu = base * np.exp(Z @ b)
            return float(np.sum(mu - y * np.log(mu)))
        P.opp_beta[opp] = minimize(nll, np.zeros(4), method="L-BFGS-B", bounds=[(-1, 1)] * 4).x
        mu = base * np.exp(Z @ P.opp_beta[opp])
        P.opp_k[opp] = nb_k_mle(y, mu)
    for s, (opp, y, kind, pos) in STATS.items():
        if kind not in ("yards",):
            continue
        d = d0[d0.pos.isin(pos) & (d0[opp] > 0)]
        n_act = d[opp].values
        base = _eff_base(d, s, P).values * n_act  # con las oportunidades reales: mide solo la eficiencia
        Z, yy = _eff_Z(d, s), d[y].values

        def nll(th):
            mu = np.maximum(base * np.exp(Z @ th), 1e-3)
            return float(np.sum(mu - yy * np.log(np.maximum(mu, 1e-3))))
        P.eff_theta[s] = minimize(nll, np.array([1.0, 0.0]), method="L-BFGS-B", bounds=[(0, 2), (-0.5, 0.5)]).x
        ypo = base / n_act * np.exp(Z @ P.eff_theta[s])
        # Var(Y | N) = N·ypo²/α  ->  α por momentos
        P.alpha[s] = float(np.sum(n_act * ypo ** 2) / np.sum((yy - n_act * ypo) ** 2))
    td = d0[d0.pos.isin({"RB", "WR", "TE"})]
    base = _eff_base(td, "td", P) * (td.ew_targets.fillna(0) + td.ew_carries.fillna(0))
    ratio = np.log(td.team_pts / P.league_team_pts)

    def nll_td(g):
        mu = np.maximum(base * np.exp(g[0] * ratio), 1e-4)
        return float(np.sum(mu - td.rush_rec_tds * np.log(mu)))
    P.td_gamma = float(minimize(nll_td, np.array([1.0]), method="L-BFGS-B", bounds=[(0, 3)]).x[0])
    return P


def nb_k_mle(y, mu) -> float:
    """Dispersión de la binomial negativa por máxima verosimilitud (más robusta que momentos ante partidos raros)."""
    from scipy.optimize import minimize_scalar
    nll = lambda lk: -float(np.sum(nbinom.logpmf(y, np.exp(lk), np.exp(lk) / (np.exp(lk) + mu))))
    lk = minimize_scalar(nll, bounds=(np.log(0.5), np.log(1e4)), method="bounded").x
    return float(np.exp(lk)) if lk < np.log(9e3) else 1e6


def _n_grid(mu, k, nmax=80):
    n = np.arange(nmax + 1)
    pmf = nbinom.pmf(n, k, k / (k + mu[:, None])) if k < 1e5 else poisson.pmf(n, mu[:, None])
    return n, pmf / pmf.sum(1, keepdims=True)


def predict(d: pd.DataFrame, s: str, P: Params) -> pd.DataFrame:
    """Media proyectada y parámetros de la distribución para la estadística s."""
    opp, y, kind, _ = STATS[s]
    out = pd.DataFrame(index=d.index)
    if kind == "anytd":
        mu_opp = opp_mean(d, "targets", P) + opp_mean(d, "carries", P)
    else:
        mu_opp = opp_mean(d, opp, P)
    out["opp_proj"] = mu_opp
    eff = _eff_base(d, s, P)
    if kind == "yards":
        eff = eff * np.exp(_eff_Z(d, s) @ P.eff_theta[s])
    if kind in ("td", "anytd"):
        eff = eff * (d.team_pts.fillna(P.league_team_pts) / P.league_team_pts) ** P.td_gamma
    if kind != "count":  # defensor directo; 1.0 si no hay datos
        eff = eff * tracking.multiplier(d, "nfl")
        eff = eff.clip(upper=1) if kind == "rec" else eff
    out["eff"] = eff
    out["proj"] = mu_opp if kind == "count" else mu_opp * eff
    out["snap_pct"] = d.ew_offense_pct
    return out


def prob_at_least(pred: pd.DataFrame, s: str, P: Params, line: float) -> np.ndarray:
    opp, y, kind, _ = STATS[s]
    mu = pred.opp_proj.values
    if kind == "count":
        return nbinom.sf(line - 1, P.opp_k[opp], P.opp_k[opp] / (P.opp_k[opp] + mu)) if P.opp_k[opp] < 1e5 \
            else poisson.sf(line - 1, mu)
    if kind in ("td", "anytd"):
        return poisson.sf(line - 1, pred.proj.values)
    k = P.opp_k[opp]
    n, pn = _n_grid(mu, k)
    if kind == "rec":
        tail = binom.sf(line - 1, n[None, :], np.clip(pred.eff.values[:, None], 0, 1))
    else:  # yardas: Gamma(nα, ypo/α); continuidad: "X+" sobre yardas enteras -> X - 0.5
        a = P.alpha[s]
        with np.errstate(divide="ignore", invalid="ignore"):
            tail = gamma.sf(line - 0.5, np.maximum(n[None, :] * a, 1e-9), scale=pred.eff.values[:, None] / a)
        tail[:, 0] = 0.0 if line > 0 else 1.0
    return (pn * tail).sum(1)


def samples(pred_row: pd.Series, s: str, P: Params, n: int = 20_000, seed: int = 0) -> np.ndarray:
    """Muestras para la gráfica de distribución (mismo modelo que prob_at_least)."""
    rng = np.random.default_rng(seed)
    opp, y, kind, _ = STATS[s]
    if kind in ("td", "anytd"):
        return rng.poisson(pred_row.proj, n)
    k = P.opp_k[opp]
    N = rng.negative_binomial(k, k / (k + pred_row.opp_proj), n) if k < 1e5 else rng.poisson(pred_row.opp_proj, n)
    if kind == "count":
        return N
    if kind == "rec":
        return rng.binomial(N, min(max(pred_row.eff, 0), 1))
    a = P.alpha[s]
    out = np.zeros(n)
    m = N > 0
    out[m] = rng.gamma(N[m] * a, pred_row.eff / a)
    return np.round(out)
