"""Motor NBA.

Proyección = tasa por minuto reciente × minutos proyectados × ajuste defensivo × ajuste de ritmo × ajuste de protagonismo.
- Todos los rasgos de un partido salen SOLO de partidos anteriores (shift) -> sin filtración de datos futuros.
- Los coeficientes (minutos y ajustes) se estiman con partidos históricos (`fit`), no se fijan a mano.
- Distribución: minutos ~ Normal(proyección, sd) recortada a [0, 48]; estadística | minutos ~ binomial negativa.
  Probabilidad de cada línea por Monte Carlo (20 000 simulaciones).
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from scipy.optimize import minimize

from . import tracking

STATS = ["pts", "reb", "ast", "3pm", "pra"]
LABEL = {"pts": "Puntos", "reb": "Rebotes", "ast": "Asistencias", "3pm": "Triples", "pra": "Pts+Reb+Ast"}
RAW = ["min", "pts", "reb", "ast", "3pm", "pra", "fga", "fta", "tov", "oreb"]
PRIOR_MIN = 60.0     # minutos "virtuales" de la media de su posición que se suman a la tasa del jugador
HALFLIFE = 10        # partidos: vida media del peso de la tasa reciente
ABSENCE_GAMES = 10  # partidos del equipo durante los que una baja sigue liberando protagonismo
MIN_GAMES = 5        # partidos jugados mínimos para proyectar
N_SIMS = 20_000


def pos_group(p) -> str:
    p = (p or "").upper()
    return "C" if "C" in p else "F" if "F" in p else "G"


# ----------------------------------------------------------------------------- datos
def load(con) -> pd.DataFrame:
    """Una fila por jugador y partido (también DNP), ordenada por fecha."""
    df = pd.read_sql("""
        SELECT pg.game_id, pg.player_id, pg.team, pg.opp, pg.is_home, pg.starter, pg.dnp, pg.reason, pg.minutes,
               pg.stats, g.start_time, g.season, g.season_type, p.name, p.position
        FROM player_games pg JOIN games g ON g.id = pg.game_id LEFT JOIN players p ON p.id = pg.player_id
        WHERE g.league = 'nba' AND g.status = 'final'""", con)
    return prepare(df)


def prepare(df: pd.DataFrame) -> pd.DataFrame:
    st = pd.DataFrame([json.loads(s) if isinstance(s, str) else (s or {}) for s in df.pop("stats")], index=df.index)
    for c in RAW:
        df[c] = pd.to_numeric(st.get(c), errors="coerce")
    df["played"] = (df.dnp == 0) & (df["min"] > 0)
    df.loc[~df.played, RAW] = np.nan
    df["t"] = pd.to_datetime(df.start_time, utc=True)
    df["pos"] = df.position.map(pos_group)
    df["injured"] = (df.dnp == 1) & ~df.reason.fillna("").str.upper().str.contains("COACH")
    return df.sort_values(["t", "game_id", "player_id"]).reset_index(drop=True)


# ----------------------------------------------------------------------------- rasgos
def _before_day(frame: pd.DataFrame, keys: list[str], cols: list[str]) -> pd.DataFrame:
    """Sumas acumuladas de `cols` por `keys` usando solo días ANTERIORES (otros partidos del mismo día no cuentan)."""
    day = frame.t.dt.tz_convert("America/New_York").dt.date
    daily = frame.assign(day=day).groupby(keys + ["day"], as_index=False)[cols].sum().sort_values("day")
    cum = daily.groupby(keys)[cols].cumsum() - daily[cols]
    out = frame.assign(day=day)[keys + ["day"]].merge(pd.concat([daily[keys + ["day"]], cum], axis=1),
                                                      on=keys + ["day"], how="left")
    out.index = frame.index
    return out[cols]


def _team_context(df: pd.DataFrame) -> pd.DataFrame:
    """Por equipo y partido: posesiones, valoración neta y descanso, todo con partidos ANTERIORES."""
    # Todos los partidos (también futuros, con NaN): así el descanso y el ritmo previo también existen para ellos.
    tg = df.groupby(["game_id", "team", "opp", "t"], as_index=False)[["fga", "fta", "tov", "oreb", "pts"]].sum(min_count=1)
    tg["poss"] = tg.fga + 0.44 * tg.fta - tg.oreb + tg.tov
    opp_pts = tg[["game_id", "team", "pts"]].rename(columns={"team": "opp", "pts": "pts_against"})
    tg = tg.merge(opp_pts, on=["game_id", "opp"], how="left").sort_values("t")
    tg["net100"] = (tg.pts - tg.pts_against) / tg.poss * 100
    g = tg.groupby("team")
    tg["pace_pre"] = g.poss.transform(lambda s: s.shift().rolling(20, min_periods=3).mean())
    tg["net_pre"] = g.net100.transform(lambda s: s.shift().rolling(20, min_periods=3).mean())
    tg["day"] = pd.to_datetime(tg.t.dt.tz_convert("America/New_York").dt.date)
    tg["rest"] = tg.groupby("team").day.diff().dt.days.clip(upper=4)  # días de calendario (hora del Este)
    tg["one"] = 1.0
    tg["k"] = 0
    lg = _before_day(tg, ["k"], ["poss", "one"])
    tg["league_pace"] = (lg.poss / lg.one).where(lg.one > 0)  # media de liga hasta el día anterior
    return tg[["game_id", "team", "pace_pre", "net_pre", "rest", "league_pace"]]


def _defense(df: pd.DataFrame) -> pd.DataFrame:
    """Lo que concede cada defensa por minuto a cada posición, relativo a la liga (últimos 20 partidos previos)."""
    agg = df.groupby(["game_id", "opp", "pos", "t"], as_index=False)[["min"] + STATS].sum(min_count=1).sort_values("t")
    out = agg[["game_id", "opp", "pos"]].copy()
    g = agg.groupby(["opp", "pos"])
    roll = lambda c: g[c].transform(lambda s: s.shift().rolling(20, min_periods=5).sum())
    m = roll("min")
    lg = _before_day(agg, ["pos"], ["min"] + STATS)
    for s in STATS:
        lg_rate = lg[s] / lg["min"]
        # regresión al 50 % hacia 1: 20 partidos de un rival siguen siendo ruidosos
        out[f"def_{s}"] = 0.5 + 0.5 * (roll(s) / m) / lg_rate
    return out.rename(columns={"opp": "team_def"})


def _rolling(played: pd.DataFrame, lag: int) -> pd.DataFrame:
    """Rasgos por jugador. lag=1: antes del partido (excluye ese partido). lag=0: estado justo después."""
    sh = (lambda s: s.shift()) if lag else (lambda s: s)
    g = played.groupby("player_id")
    gs = played.groupby(["player_id", "season"])
    f = pd.DataFrame(index=played.index)
    for n in (5, 10, 20):
        f[f"min_l{n}"] = g["min"].transform(lambda s: sh(s).rolling(n, min_periods=1).mean())
    f["min_sd"] = g["min"].transform(lambda s: sh(s).rolling(15, min_periods=3).std())
    f["min_season"] = gs["min"].transform(lambda s: sh(s).expanding().mean())
    f["n_prev"] = g.cumcount() + (1 - lag)
    f["starter_last"] = g.starter.shift() if lag else played.starter
    f["usage_l10"] = g.usage_share.transform(lambda s: sh(s).rolling(10, min_periods=3).mean())
    f["ew_min"] = g["min"].transform(lambda s: sh(s).ewm(halflife=HALFLIFE).mean())
    for s in STATS:
        f[f"ew_{s}"] = g[s].transform(lambda x: sh(x).ewm(halflife=HALFLIFE).mean())
        for n in (5, 10, 20):
            f[f"{s}_l{n}"] = g[s].transform(lambda x: sh(x).rolling(n, min_periods=1).mean())
        f[f"{s}_season"] = gs[s].transform(lambda x: sh(x).expanding().mean())
    return f


def _missing_usage(df: pd.DataFrame, played: pd.DataFrame, post: pd.DataFrame) -> np.ndarray:
    """Protagonismo libre: cuota de uso de los habituales (>=20 min) que faltan y jugaron alguno de los ABSENCE_GAMES partidos
    anteriores del equipo. Se deduce de quién jugó, porque los box scores casi no listan a los lesionados; en un partido por
    jugar solo cuentan las bajas del parte. Más atrás no: esa baja ya está en los minutos recientes de los demás."""
    tg = df[["team", "season", "game_id", "t"]].drop_duplicates(["team", "game_id"]).sort_values(["team", "t"])
    tg["i"] = tg.groupby(["team", "season"]).cumcount()
    reg = played[["player_id", "team", "season", "game_id"]].assign(u=post.usage_l10, m=post.min_l10).merge(
        tg[["team", "game_id", "i"]], on=["team", "game_id"])
    reg["next"] = reg.groupby(["player_id", "team", "season"]).i.shift(-1).fillna(np.inf)
    reg = reg[reg.m >= 20].drop(columns="game_id")
    gone = pd.concat([reg[reg.i + k < reg.next].assign(i=lambda r: r.i + k) for k in range(1, ABSENCE_GAMES + 1)])
    gone = gone.merge(tg, on=["team", "season", "i"])
    hurt = pd.MultiIndex.from_frame(df.loc[df.injured, ["game_id", "player_id"]])
    gone = gone[gone.game_id.isin(played.game_id) | pd.MultiIndex.from_frame(gone[["game_id", "player_id"]]).isin(hurt)]
    return gone.groupby(["game_id", "team"]).u.sum().reindex(pd.MultiIndex.from_frame(df[["game_id", "team"]])).fillna(0).to_numpy()


def features(df: pd.DataFrame) -> pd.DataFrame:
    """Añade a cada fila los rasgos previos al partido. Las filas sin jugar (DNP o partidos futuros) reciben
    el estado tras el último partido jugado antes de esa fecha."""
    df = df.copy()
    played = df[df.played].copy()
    played["usage"] = played.fga + 0.44 * played.fta + played.tov
    played["usage_share"] = played.usage / played.groupby(["game_id", "team"]).usage.transform("sum")
    pre = _rolling(played, 1)
    cols = list(pre.columns)
    df[cols] = np.nan
    df.loc[pre.index, cols] = pre.values
    post = _rolling(played, 0)
    if (~df.played).any():
        after = pd.concat([played[["player_id", "t", "season"]].rename(columns={"season": "season_last"}), post], axis=1).sort_values("t")
        left = df.loc[~df.played, ["player_id", "t", "season"]].reset_index().sort_values("t")
        m = pd.merge_asof(left, after, on="t", by="player_id", allow_exact_matches=False).set_index("index")
        m.loc[m.season != m.season_last, [c for c in cols if c.endswith("_season")]] = np.nan
        df.loc[m.index, cols] = m[cols].values

    # Partidos seguidos perdidos justo antes (regreso de lesión).
    df["missed_before"] = df.groupby("player_id").played.transform(
        lambda s: (~s).astype(int).groupby(s.cumsum()).cumsum().shift().fillna(0))

    df["missing_usage"] = _missing_usage(df, played, post)

    tc = _team_context(df)
    df = df.merge(tc, on=["game_id", "team"], how="left")
    oc = tc.rename(columns={"team": "opp", "pace_pre": "opp_pace", "net_pre": "opp_net"})[["game_id", "opp", "opp_pace", "opp_net"]]
    df = df.merge(oc, on=["game_id", "opp"], how="left")
    df["pace_factor"] = ((df.pace_pre + df.opp_pace - df.league_pace) / df.pace_pre).clip(0.85, 1.15).fillna(1.0)
    known = df.pace_pre.notna() & df.opp_pace.notna()
    df["exp_margin"] = np.where(known, (df.net_pre - df.opp_net) * df.league_pace / 100, 0) + np.where(df.is_home == 1, 2.0, -2.0)
    df["b2b"] = (df.rest == 1).astype(int)
    d = _defense(df)
    df = df.merge(d, left_on=["game_id", "opp", "pos"], right_on=["game_id", "team_def", "pos"], how="left").drop(columns="team_def")
    for s in STATS:
        df[f"def_{s}_known"] = df[f"def_{s}"].notna()
        df[f"def_{s}"] = df[f"def_{s}"].clip(0.75, 1.25).fillna(1.0)
    return df


# ----------------------------------------------------------------------------- modelo
@dataclass
class Params:
    min_coef: np.ndarray = field(default_factory=lambda: np.zeros(0))
    min_resid_sd: float = 5.0
    adj: dict = field(default_factory=dict)      # stat -> (a_def, b_pace, c_usage, d_home)
    k: dict = field(default_factory=dict)        # stat -> dispersión binomial negativa
    prior_rate: dict = field(default_factory=dict)  # (stat, pos) -> tasa por minuto de liga
    n_train: int = 0
    prior_min: float = PRIOR_MIN  # ajustable por el laboratorio (solo cambia si gana la validación)


def minutes_X(d: pd.DataFrame) -> np.ndarray:
    m10 = d.min_l10.fillna(d.min_l20)
    seas = d.min_season.fillna(m10)
    blow = np.clip(np.abs(d.exp_margin) - 6, 0, None) * (m10 / 36)  # paliza esperada: menos minutos a los habituales
    return np.column_stack([np.ones(len(d)), d.min_l5.fillna(m10), m10, d.min_l20.fillna(m10), seas,
                            d.starter_last.fillna(0), d.b2b, (d.missed_before > 0).astype(float),
                            d.missing_usage.fillna(0) * 10, blow])


def project_minutes(d: pd.DataFrame, P: Params) -> np.ndarray:
    return np.clip(minutes_X(d) @ P.min_coef, 0, 44)


def rate(d: pd.DataFrame, s: str, P: Params) -> np.ndarray:
    """Tasa por minuto: media exponencial reciente contraída hacia la media de su posición (PRIOR_MIN minutos)."""
    n = np.minimum(d.n_prev.fillna(0), 25)
    prior = d.pos.map(lambda p: P.prior_rate.get((s, p), 0.0)).astype(float)
    return (n * d[f"ew_{s}"].fillna(0) + prior * P.prior_min) / (n * d.ew_min.fillna(0) + P.prior_min)


def multiplier(d: pd.DataFrame, s: str, P: Params) -> np.ndarray:
    a, b, c, h = P.adj.get(s, (1.0, 1.0, 0.0, 0.0))
    return (d[f"def_{s}"] ** a) * (d.pace_factor ** b) * np.exp(c * d.missing_usage.fillna(0) + h * (d.is_home - 0.5))


def eligible(d: pd.DataFrame) -> pd.Series:
    return (d.n_prev >= MIN_GAMES) & d.min_l10.notna()


def fit(train: pd.DataFrame, prior_min: float = PRIOR_MIN) -> Params:
    """Estima todo con partidos jugados del conjunto de entrenamiento (que ya trae rasgos previos)."""
    d = train[train.played & eligible(train)]
    P = Params(n_train=len(d), prior_min=prior_min)
    for s in STATS:
        for p in ("G", "F", "C"):
            q = d[d.pos == p]
            P.prior_rate[(s, p)] = float(q[s].sum() / q["min"].sum())
    X = minutes_X(d)
    P.min_coef, *_ = np.linalg.lstsq(X, d["min"].values, rcond=None)
    P.min_resid_sd = float(np.std(d["min"].values - X @ P.min_coef))
    for s in STATS:
        y = d[s].values
        base = rate(d, s, P) * d["min"].values  # con los minutos reales: los ajustes miden la tasa, no los minutos
        Z = np.column_stack([np.log(d[f"def_{s}"]), np.log(d.pace_factor), d.missing_usage.fillna(0), d.is_home - 0.5])

        def nll(th):
            mu = np.maximum(base * np.exp(Z @ th), 1e-6)
            return float(np.sum(mu - y * np.log(mu)))  # Poisson: estimador robusto de la media
        th = minimize(nll, np.array([1.0, 1.0, 0.0, 0.0]), method="L-BFGS-B",
                      bounds=[(0, 2), (0, 2), (-2, 5), (-0.2, 0.2)]).x
        P.adj[s] = tuple(float(v) for v in th)
        mu = np.maximum(base * np.exp(Z @ th), 1e-6)
        excess = np.sum((y - mu) ** 2 - mu)
        P.k[s] = float(np.sum(mu ** 2) / excess) if excess > 0 else 1e6  # casi Poisson si no hay sobredispersión
    return P


def predict(d: pd.DataFrame, P: Params) -> pd.DataFrame:
    """Media proyectada de minutos y de cada estadística (sin simular)."""
    out = d[["game_id", "player_id"]].copy()
    out["min_proj"] = project_minutes(d, P)
    sd_p = d.min_sd.fillna(P.min_resid_sd)
    out["min_sd"] = np.sqrt((np.minimum(d.n_prev.fillna(0), 15) * sd_p ** 2 + 5 * P.min_resid_sd ** 2)
                            / (np.minimum(d.n_prev.fillna(0), 15) + 5))
    track = tracking.multiplier(d, "nba")  # defensor directo; 1.0 si no hay datos
    for s in STATS:
        out[f"rate_{s}"] = rate(d, s, P) * multiplier(d, s, P) * track
        out[f"proj_{s}"] = out[f"rate_{s}"] * out.min_proj
    return out


def simulate(rate_adj: float, min_proj: float, min_sd: float, k: float, n: int = N_SIMS, seed: int = 0) -> np.ndarray:
    """Muestras de la estadística: minutos inciertos × conteo binomial negativo."""
    rng = np.random.default_rng(seed)
    m = np.clip(rng.normal(min_proj, min_sd, n), 0, 48)
    mu = np.maximum(rate_adj * m, 1e-9)
    return rng.negative_binomial(k, k / (k + mu)) if k < 1e5 else rng.poisson(mu)


def prob_at_least(samples: np.ndarray, line: float) -> float:
    """Kalshi 'X+' = al menos X."""
    return float(np.mean(samples >= line))


_GH_X, _GH_W = np.polynomial.hermite_e.hermegauss(21)
_GH_W = _GH_W / _GH_W.sum()


def prob_at_least_exact(rate_adj, min_proj, min_sd, k, line) -> np.ndarray:
    """Igual que simulate+prob_at_least pero exacto y vectorizado (para backtests de miles de filas):
    se integra sobre los minutos (Gauss-Hermite, recortados a [0, 48] como en la simulación)."""
    from scipy.stats import nbinom, poisson
    r, mp, sd, kk, L = (np.asarray(v, float)[..., None] for v in (rate_adj, min_proj, min_sd, k, line))
    m = np.clip(mp + sd * _GH_X, 0, 48)
    mu = np.maximum(r * m, 1e-9)
    tail = np.where(kk < 1e5, nbinom.sf(L - 1, kk, kk / (kk + mu)), poisson.sf(L - 1, mu))
    return (tail * _GH_W).sum(-1)


def prob_at_least_capped(rate_adj, min_proj, min_sd, k, line, cap) -> float:
    """Counterfactual scenario: same distribution with a hard maximum of minutes.

    This is NOT a calibrated new model and must be labeled as a scenario.
    Identical quadrature to baseline makes a cap monotonically non-increasing.
    """
    from scipy.stats import nbinom, poisson
    if not 0 < cap <= 48:
        raise ValueError("minutes cap outside 1–48")
    m = np.clip(min_proj + min_sd * _GH_X, 0, cap)
    mu = np.maximum(rate_adj * m, 1e-9)
    tail = nbinom.sf(line - 1, k, k / (k + mu)) if k < 1e5 else poisson.sf(line - 1, mu)
    return float((tail * _GH_W).sum())
