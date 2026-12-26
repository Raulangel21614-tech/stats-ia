"""Análisis del día: todos los partidos, todos los jugadores, Top 5 y registro inmutable.

Flujo de un ciclo:
  1. Partidos del día (hora del Este) de NBA y NFL, plantillas completas y partes de lesiones.
  2. Cada jugador pasa por el mismo motor (sin excepciones por fama).
  3. Por cada estadística VALIDADA se elige la línea más alta (de las que ofrece Kalshi, o de su escalera si Kalshi
     no tiene mercado) con probabilidad calibrada >= P_MIN y que no sea regalada (>= 75 % de la proyección). En la NBA,
     si alguna llega a confianza alta con >= 70 % de la proyección, se elige esa.
  4. Top 5 de jugadores distintos; si no hay 5 fiables, se muestran menos y el resto queda como "menor confianza".
  5. Registro: cada cambio se guarda como nueva versión con su motivo; nada se borra.
"""
from __future__ import annotations

import json
import logging
import os
import sqlite3
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from . import backtest as B
from . import critic, followup, pregame, trios, value
from . import db, espn, kalshi, nba_model, nfl, nfl_model, validation
from .http import SourceError

ET = ZoneInfo("America/New_York")
DATA = Path(__file__).resolve().parents[2] / "data"
OUT = DATA / "out"
P_MIN = 0.65
OUT_STATUSES = {"Out", "Injured Reserve", "Suspension", "Doubtful", "Not Active", "Physically Unable to Perform"}
ABBR: dict[str, str] = {}  # id de equipo -> abreviatura (se carga en run)
PENDING_STATUSES = {"Questionable", "Day-To-Day", "Game Time Decision", "Probable"}


def et_today() -> date:
    return datetime.now(ET).date()


def season_of(league: str, day: date) -> int:
    if league == "nba":
        return day.year + 1 if day.month >= 8 else day.year
    return day.year if day.month >= 6 else day.year - 1


def availability(status: str | None) -> str:
    if not status:
        return "available"
    if status in OUT_STATUSES:
        return "out"
    return "pending" if status in PENDING_STATUSES else "available"


def data_quality(n_prev: float, cv: float | None) -> str:
    cv = 0.0 if cv is None or np.isnan(cv) else cv
    if n_prev >= 20 and cv <= 0.20:
        return "Alta"
    if n_prev >= 10 and cv <= 0.35:
        return "Media"
    return "Baja"


def level(p: float, quality: str, avail: str) -> str:
    if avail != "available" or quality == "Baja" or p < P_MIN:
        return "Baja"
    return "Alta" if p >= critic.P_HIGH and quality == "Alta" else "Media"


# ----------------------------------------------------------------------------- NBA
def analyze_nba(con, day: date, markets: list[dict], sources: list[dict]) -> tuple[list[dict], dict, list[dict]]:
    games = espn.scoreboard("nba", day)
    cov = {"games": len(games), "teams": 0, "identified": 0, "analyzed": 0, "out": 0, "pending": 0, "insufficient": 0}
    if not games:
        return [], cov, []
    inj = _injuries("nba", sources)
    try:
        news, verified, scan_at = pregame.collect(games, sources)
    except Exception as exc:
        sources.append({"pregame":True, "name":"Intel previa NBA", "ok":False,"at":db.now_iso(),"error":type(exc).__name__})
        news, verified, scan_at = {}, [], datetime.now(timezone.utc)
    P, platt = B.load_params(DATA / "models" / "nba.json")
    val = json.load(open(DATA / "models" / "validation.json"))["nba"]["stats"]
    hist = nba_model.load(con)
    season = season_of("nba", day)
    rows, meta, game_info = [], {}, []
    for g in games:
        gid = f"nba:{g['espn_id']}"
        game_info.append(_game_card("nba", gid, g))
        for side, other, home in (("home", "away", 1), ("away", "home", 0)):
            t, o = g[side], g[other]
            cov["teams"] += 1
            ros = _safe(lambda: espn.roster("nba", t["id"]), sources, f"ESPN plantilla {t['abbr']}", [])
            for a in ros:
                pid = f"nba:{a['espn_id']}"
                st = inj.get(a["espn_id"], {})
                ctx, merged = pregame.context(a, t, g, news.get(t["id"], {}), verified, scan_at, st)
                if pregame.mode() == "enforce":
                    st = merged
                av = availability(st.get("status"))
                rows.append({"game_id": gid, "player_id": pid, "team": f"nba:{t['id']}", "opp": f"nba:{o['id']}",
                             "is_home": home, "starter": np.nan, "dnp": int(av == "out"),
                             "reason": st.get("detail") if av == "out" else None, "minutes": None, "stats": None,
                             "start_time": g["start_time"], "season": season, "season_type": "regular",
                             "name": a["name"], "position": a["position"]})
                meta[(gid, pid)] = {"player": a, "team": t, "opp": o, "game": g, "status": st, "avail": av, "pregame": ctx, "pregame_avail": availability(merged.get("status"))}
    cov["identified"] = len(rows)
    if not rows:
        return [], cov, game_info
    fut = nba_model.prepare(pd.DataFrame(rows))
    hist = hist[hist.t < fut.t.min()]
    f = nba_model.features(pd.concat([hist, fut], ignore_index=True))
    f = f[f.game_id.isin(fut.game_id.unique()) & ~f.played & f.t.ge(fut.t.min())]
    pred = nba_model.predict(f, P)
    waiting = {t: unconfirmed_out(hist, t, {p: m["player"]["name"] for (_, p), m in meta.items()
                                            if f"nba:{m['team']['id']}" == t and m["avail"] == "out" and m["status"].get("gtd")})
               for t in fut.team.unique()}
    out = []
    for i, r in f.iterrows():
        m = meta[(r.game_id, r.player_id)]
        if m["avail"] == "out":
            cov["out"] += 1
            continue
        if not bool(nba_model.eligible(f.loc[[i]]).iloc[0]):
            cov["insufficient"] += 1
            continue
        cov["analyzed"] += 1
        cov["pending"] += m["avail"] == "pending"
        pr = pred.loc[i]
        cv = pr.min_sd / pr.min_proj if pr.min_proj > 0 else np.nan
        stats = {}
        m["team_shift"], m["team_games"] = team_change("nba", hist[(hist.player_id == r.player_id) & hist.played].sort_values("t").team.tolist(), r.team)
        shift = RECAL["nba"]["shift"] + m["team_shift"]
        ctx = m["pregame"]
        h20 = hist[(hist.player_id == r.player_id) & hist.played].sort_values("t").tail(20)
        h = h20.tail(10)
        team_after = hist[(hist.team == r.team) & (hist.t > h.t.max()) & (hist.t < r.t)] if not h.empty else hist.iloc[:0]
        recent_return = bool(r.missed_before > 0 or not team_after.empty)
        if len(h)>=2:
            recent_return = recent_return or bool((hist[(hist.team == r.team) & (hist.t > h.t.iloc[-2]) & (hist.t < h.t.iloc[-1])]).game_id.nunique())
        strict = {}
        scenarios = {}
        for s in nba_model.STATS:
            pf = lambda L: float(B.apply_platt(nba_model.prob_at_least_exact(pr[f"rate_{s}"], pr.min_proj, pr.min_sd,
                                                                               P.k[s], L), platt[s]))
            stats[s] = _choose_line("nba", s, pr[f"proj_{s}"], pf, markets, m, day, val[s], data_quality(float(r.n_prev or 0), cv))
            stats[s]["math"] = {**_nba_math(f.loc[i], s, pr, P, platt[s]), "recal": shift}
            stats[s]["contrast_p"] = critic.contrast(h20[s].tolist(), h20["min"].tolist(), stats[s]["line"], float(r[f"def_{s}"]))
            # Full independent ladder: price never enters the model or strict ranking.
            from .learning import apply_recal
            ladder = sorted(set(B.LADDER[s]) | set(stats[s]["lines"]))
            raw = nba_model.prob_at_least_exact(pr[f"rate_{s}"], pr.min_proj, pr.min_sd, P.k[s], np.asarray(ladder))
            calibrated = B.apply_platt(raw, platt[s])
            lines = {int(L): apply_recal(float(p), shift) for L,p in zip(ladder, calibrated)}
            def cap_prob(L, cap):
                raw = nba_model.prob_at_least_capped(pr[f"rate_{s}"], pr.min_proj, pr.min_sd, P.k[s], L, cap)
                return apply_recal(float(B.apply_platt(raw, platt[s])), shift)
            checks = pregame.strict_stat(s, h[s].tolist(), lines, ctx["restriction"], cap_prob)
            for L, check in checks.items():
                blockers = pregame.health_checks(ctx, m["pregame_avail"], recent_return, float(pr.min_proj),
                    h["min"].tolist(), float(r[f"def_{s}"]), check["base_p"])
                if int(L) < critic.min_frac("nba", check["base_p"], data_quality(float(r.n_prev or 0), cv)) * float(pr[f"proj_{s}"]):
                    blockers.append("Línea demasiado baja para su proyección")
                if not val[s]["validated"]:
                    blockers.append("Estadística no validada")
                if not check["eligible"]:
                    blockers.append(check["reason"])
                if not r.get(f"def_{s}_known",False) or not np.isfinite(r[f"def_{s}"]):
                    blockers.append("Ajuste defensivo no disponible")
                check["blockers"] = blockers
                if not blockers:
                    candidate = {"stat": s, "line": int(L), "p": round(check["base_p"],4),
                        "hits": check["hits"], "worst_miss": check["worst_miss"], "projection": round(float(pr[f"proj_{s}"]),2)}
                    # Choose one line per stat by probability and threshold; independent of market price.
                    if s not in strict or (candidate["p"], candidate["line"]) > (strict[s]["p"], strict[s]["line"]):
                        strict[s] = candidate
            # al móvil solo van las líneas que ya muestra la ficha, y los motivos solo de la elegida y la que pasa el filtro
            # (con todo, players.json pasaba de 2 a 8 MB); la probabilidad de las demás ya va en "lines"
            why = {int(stats[s]["line"]), strict.get(s, {}).get("line")}
            scenarios[s] = {L: {k: c[k] for k in ("hits", "worst_miss", "cap_p") if k in c}
                            | ({"base_p": round(c["base_p"], 4), "blockers": c["blockers"]} if int(L) in why else {})
                            for L, c in checks.items() if int(L) in why | {int(x) for x in stats[s]["lines"]}}
        card = _player_card("nba", r, m, pr, stats, cv, hist, day,
                                participation={"label": "Minutos proyectados", "value": round(float(pr.min_proj), 1),
                                               "sd": round(float(pr.min_sd), 1)}, P=P)
        card["waiting"] = waiting[r.team]
        card["pregame"] = {**ctx, "recent_return": recent_return, "strict": strict, "scenarios": scenarios}
        out.append(card)
    return out, cov, game_info


# ----------------------------------------------------------------------------- NFL
def analyze_nfl(con, day: date, markets: list[dict], sources: list[dict]) -> tuple[list[dict], dict, list[dict]]:
    sb = {g["espn_id"]: g for g in _safe(lambda: espn.scoreboard("nfl", day), sources, "ESPN calendario NFL", [])}
    games = pd.read_sql("SELECT * FROM games WHERE league='nfl'", con)
    games["day"] = pd.to_datetime(games.start_time, utc=True).dt.tz_convert(ET).dt.date
    today = games[games.day == day]
    cov = {"games": len(today), "teams": 0, "identified": 0, "analyzed": 0, "out": 0, "pending": 0, "insufficient": 0}
    if today.empty:
        return [], cov, []
    inj = _injuries("nfl", sources)
    P, platt = validation.load_nfl(DATA / "models" / "nfl.json")
    val = json.load(open(DATA / "models" / "validation.json"))["nfl"]["stats"]
    hist = nfl_model.load(con)
    hist = hist[hist.t < pd.Timestamp(datetime.combine(day, datetime.min.time()), tz=ET).tz_convert("UTC")]
    players = pd.read_sql("SELECT id, name, position, espn_id FROM players WHERE league='nfl'", con).set_index("id")
    week_inj = pd.read_sql("SELECT player_id, report_status, injury FROM injury_reports WHERE league='nfl' "
                           "AND season=? AND week=?", con, params=(int(today.season.iloc[0]), int(today.week.iloc[0])))
    week_inj = week_inj.set_index("player_id").to_dict("index")
    rows, meta, game_info = [], {}, []
    winds = {g.id: nfl.forecast_wind(con, g) for g in today.itertuples()}
    srcs = {r["game_id"]: r["src"] for r in con.execute("SELECT game_id, src FROM wind_source")}
    if (today.roof == "outdoors").any():  # informativo: un fallo del tiempo no puede apartar a nadie del Top 5
        missing = [g.home_team[4:] for g in today.itertuples() if g.roof == "outdoors" and not g.neutral and winds[g.id] is None]
        sources.append({"pregame": True, "name": "Viento previsto NFL", "ok": not missing, "at": db.now_iso(),
                        "error": f"sin dato en {', '.join(missing)}" if missing else None})
    for g in today.itertuples():
        e = sb.get(g.espn_id) or {}
        card = _game_card("nfl", g.id, e or {"start_time": g.start_time, "state": "pre",
                                              "home": {"abbr": g.home_team[4:]}, "away": {"abbr": g.away_team[4:]}})
        game_info.append(card)
        for team, opp, home in ((g.home_team, g.away_team, 1), (g.away_team, g.home_team, 0)):
            cov["teams"] += 1
            # Plantilla ofensiva: quien jugó con el equipo en sus 3 últimos partidos, filtrado por la plantilla actual
            # de ESPN y su depth chart (solo el QB titular recibe proyecciones de pase).
            last = hist[(hist.team == team) & hist.played].game_id.drop_duplicates().tail(3)
            ids = list(hist[hist.game_id.isin(last) & (hist.team == team) & hist.played].player_id.unique())
            tid = next((e[sd]["id"] for sd in ("home", "away") if (e.get(sd) or {}).get("abbr")
                        and espn.NFL_ABBR.get(e[sd]["abbr"], e[sd]["abbr"]) == team[4:]), None)
            # en reserva por lesión y sin aparecer en el parte: no juega. Los que sí salen en el parte ya se cuentan como baja
            ros = {a["espn_id"] for a in _nfl_roster(con, tid, team[4:], sources) if not a["ir"] or a["espn_id"] in inj}
            if not ros:
                continue  # sin plantilla fiable podría colarse un lesionado: mejor no analizar a este equipo
            depth = _safe(lambda: espn.depth_chart(int(g.season), tid), sources, f"ESPN depth chart {team[4:]}", {}) if tid else {}
            qb1 = (depth.get("qb") or [None])[0]
            by_espn = {str(v): k for k, v in players.espn_id.items() if v}
            if qb1 and by_espn.get(qb1) and by_espn[qb1] not in ids:
                ids.append(by_espn[qb1])
            for pid in ids:
                pl = players.loc[pid] if pid in players.index else None
                ej = str(pl.espn_id) if pl is not None and pl.espn_id else None
                if ej and ej not in ros:
                    continue  # ya no está en la plantilla (cortado, traspasado o en reserva)
                if qb1 and pl is not None and pl.position == "QB" and ej != qb1:
                    cov["backup_qb"] = cov.get("backup_qb", 0) + 1
                    continue  # QB suplente según el depth chart de ESPN
                st = inj.get(ej, {}) if ej else {}
                wk = week_inj.get(pid, {})
                status = st.get("status") or wk.get("report_status")
                av = availability(status)
                rows.append({"game_id": g.id, "player_id": pid, "team": team, "opp": opp, "is_home": home,
                             "stats": None, "start_time": g.start_time, "season": g.season, "week": g.week,
                             "season_type": g.season_type, "home_team": g.home_team, "away_team": g.away_team,
                             "spread_line": g.spread_line, "total_line": g.total_line, "roof": g.roof, "wind": winds[g.id],
                             "name": pl["name"] if pl is not None else pid, "position": pl.position if pl is not None else None,
                             "played": False, "out": av == "out"})
                tinfo = {"abbr": team[4:], "logo": _nfl_logo(team[4:]), "name": team[4:]}
                oinfo = {"abbr": opp[4:], "logo": _nfl_logo(opp[4:]), "name": opp[4:]}
                for side in ("home", "away"):
                    if (e.get(side) or {}).get("abbr") and espn.NFL_ABBR.get(e[side]["abbr"], e[side]["abbr"]) == team[4:]:
                        tinfo = e[side]
                    elif (e.get(side) or {}).get("abbr"):
                        oinfo = e[side]
                meta[(g.id, pid)] = {"player": {"name": pl["name"] if pl is not None else pid, "espn_id": ej,
                                                "headshot": f"https://a.espncdn.com/i/headshots/nfl/players/full/{ej}.png" if ej else None,
                                                "position": pl.position if pl is not None else None},
                                     "team": tinfo, "opp": oinfo, "game": {**e, "start_time": g.start_time,
                                                                            "state": e.get("state", "pre")},
                                     "status": st or ({"status": wk.get("report_status"), "detail": wk.get("injury") or ""} if wk else {}),
                                     "avail": av}
    for (gid, _), m in meta.items():  # solo para los avisos de la ficha: no entran en el cálculo
        m["rain"] = json.loads(srcs.get(gid) or "{}").get("rain")
        m["backs"] = {p: x["player"]["name"] for (g2, p), x in meta.items()
                      if g2 == gid and x["team"]["abbr"] == m["team"]["abbr"] and x["player"]["position"] == "RB" and x["avail"] != "out"}
    cov["identified"] = len(rows)
    if not rows:
        return [], cov, game_info
    fut = nfl_model.prepare(pd.DataFrame(rows))
    f = nfl_model.features(pd.concat([hist, fut], ignore_index=True))
    f = f[f.game_id.isin(fut.game_id.unique()) & ~f.played & f.t.ge(fut.t.min())]
    out = []
    for i, r in f.iterrows():
        m = meta[(r.game_id, r.player_id)]
        if m["avail"] == "out":
            cov["out"] += 1
            continue
        d = f.loc[[i]]
        ok = [s for s in nfl_model.STATS if bool(nfl_model.eligible(d, s).iloc[0])]
        if not ok:
            cov["insufficient"] += 1
            continue
        cov["analyzed"] += 1
        cov["pending"] += m["avail"] == "pending"
        stats = {}
        m["team_shift"], m["team_games"] = team_change("nfl", hist[(hist.player_id == r.player_id) & hist.played].sort_values("t").team.tolist(), r.team)
        for s in ok:
            pr = nfl_model.predict(d, s, P)
            pf = lambda L, s=s, pr=pr: float(B.apply_platt(nfl_model.prob_at_least(pr, s, P, L)[0], platt[s]))
            stats[s] = _choose_line("nfl", s, float(pr.proj.iloc[0]), pf, markets, m, day, val[s])
            stats[s]["opp_proj"] = round(float(pr.opp_proj.iloc[0]), 1)
            stats[s].update(_wind_shadow(winds[r.game_id], srcs.get(r.game_id), d, s, P, platt[s], stats[s]))
            stats[s]["math"] = {**_nfl_math(s, pr.iloc[0], P, platt[s]), "recal": RECAL["nfl"]["shift"] + m["team_shift"]}
        snap = r.ew_offense_pct
        out.append(_player_card("nfl", r, m, None, stats, None, hist, day, participation={
            "label": "Participación proyectada",
            "value": round(float(snap) * 100) if pd.notna(snap) else None, "unit": "% de snaps",
            "opportunities": {s: v["opp_proj"] for s, v in stats.items()}}, P=P))
    return out, cov, game_info


# ----------------------------------------------------------------------------- cálculos visibles
# Los parámetros exactos del modelo para cada jugador y estadística: la pestaña "Trabajo" de la app repite con
# ellos la simulación real (mismas fórmulas) y muestra cada paso. No cambian ninguna probabilidad.
def _r(x, n=4):
    return round(float(x), n)


def _nba_math(r, s, pr, P, ab) -> dict:
    a, b, c, h = P.adj.get(s, (1.0, 1.0, 0.0, 0.0))
    n = min(float(r.n_prev or 0), 25)
    fd, fp = float(r[f"def_{s}"]) ** a, float(r.pace_factor) ** b
    fu, fh = float(np.exp(c * (0 if pd.isna(r.missing_usage) else r.missing_usage))), float(np.exp(h * (r.is_home - 0.5)))
    return {"model": "nba", "n": _r(n, 1), "ew_stat": _r(r[f"ew_{s}"]), "ew_min": _r(r.ew_min),
            "prior": _r(P.prior_rate.get((s, r.pos), 0.0)), "prior_min": P.prior_min,
            "f_def": _r(fd), "f_pace": _r(fp), "f_usage": _r(fu), "f_home": _r(fh),
            "base_rate": _r(pr[f"rate_{s}"] / (fd * fp * fu * fh)),  # tasa antes de los ajustes (rate = base × ajustes)
            "rate": _r(pr[f"rate_{s}"]), "min": _r(pr.min_proj, 2), "min_sd": _r(pr.min_sd, 2),
            "k": _r(min(P.k[s], 1e6), 3), "platt": [_r(ab[0]), _r(ab[1])]}


def _wind_shadow(wind, src, d, s, P, ab, st) -> dict:
    """La misma línea calculada sin viento, para comparar después. Se guarda con cada pronóstico: así queda fijo qué se sabía antes."""
    if wind is None:
        return {}
    from .learning import apply_recal  # aquí: learning importa today
    dry = nfl_model.predict(d.assign(outdoor_wind=0.0), s, P)
    p = float(B.apply_platt(nfl_model.prob_at_least(dry, s, P, st["line"])[0], ab))
    return {"wind": wind, "wind_src": src, "p_nowind": round(apply_recal(p, st["shift"]), 4)}


def _nfl_math(s, pr, P, ab) -> dict:
    opp, _, kind, _ = nfl_model.STATS[s]
    k = P.opp_k[opp] if opp else None
    return {"model": kind, "opp": opp or "targets+carries", "opp_mu": _r(pr.opp_proj), "opp_k": _r(k, 3) if k else None,
            "eff": _r(pr.eff), "alpha": _r(P.alpha[s]) if kind == "yards" else None, "proj": _r(pr.proj),
            "platt": [_r(ab[0]), _r(ab[1])]}


# ----------------------------------------------------------------------------- elección de línea
def _choose_line(league, s, proj, pfun, markets, m, day, val_s, quality=None) -> dict:
    ladder = (B.LADDER if league == "nba" else B.NFL_LADDER)[s]
    gday = datetime.fromisoformat(m["game"]["start_time"].replace("Z", "+00:00")).astimezone(ET).date()
    mine = [x for x in markets if x["league"] == league and x["stat"] == s
            and kalshi.norm_name(x["player_name"]) == kalshi.norm_name(m["player"]["name"]) and x["game_date"] == gday]
    k_lines = sorted({x["line"] for x in mine})
    lines = k_lines or ladder
    from .learning import apply_recal  # aquí: learning importa today
    shift = RECAL[league]["shift"] + m.get("team_shift", 0.0)
    probs = {L: apply_recal(pfun(L), shift) for L in lines}
    ok = [L for L in lines if probs[L] >= P_MIN and L >= critic.min_frac(league, probs[L], quality) * proj]
    high = [L for L in ok if league == "nba" and quality == "Alta" and probs[L] >= critic.P_HIGH]
    line = max(high or ok) if ok else max(lines, key=lambda L: (probs[L] >= 0.5, -abs(probs[L] - 0.5)))
    res = {"proj": round(float(proj), 2), "line": int(line), "p": round(probs[line], 4),
           "lines": {int(L): round(p, 4) for L, p in probs.items()}, "candidate": bool(ok) and val_s["validated"],
           "validated": val_s["validated"], "validation": val_s["verdict"], "ece": val_s["ece"],
           "kalshi_lines": k_lines, "shift": round(shift, 4)}
    km = kalshi.match(markets, league=league, stat=s, player_name=m["player"]["name"],
                      team_abbr=_src_abbr(league, m["team"]["abbr"]), opp_abbr=_src_abbr(league, m["opp"]["abbr"]),
                      game_date=gday, line=int(line))
    res["kalshi"] = {"found": km["found"], "reason": km.get("reason"), "url": km.get("url"),
                     "ticker": (km.get("market") or {}).get("ticker"), "status": (km.get("market") or {}).get("status")}
    # Solo informativo, con la línea y la probabilidad ya decididas. Con el partido empezado el precio ya mira el marcador.
    before = datetime.fromisoformat(m["game"]["start_time"].replace("Z", "+00:00")) > datetime.now(timezone.utc)
    market_p = km["market"].get("price") if km["found"] and before else None
    res["kalshi"].update(market_p=market_p, ask=km["market"].get("ask") if market_p is not None else None, edge=round(res["p"] - market_p, 3) if market_p is not None else None)
    return res


def _src_abbr(league, abbr):
    return espn.NFL_ABBR.get(abbr, abbr) if league == "nfl" else abbr


# ----------------------------------------------------------------------------- tarjetas
def _game_card(league, gid, g) -> dict:
    return {"id": gid, "league": league, "start_time": g.get("start_time"), "state": g.get("state"),
            "detail": g.get("detail"), "home": g.get("home"), "away": g.get("away"), "espn_id": g.get("espn_id")}


def _nfl_logo(abbr):
    e = {v: k for k, v in espn.NFL_ABBR.items()}.get(abbr, abbr).lower()
    return f"https://a.espncdn.com/i/teamlogos/nfl/500/{e}.png"


def _player_card(league, r, m, pr, stats, cv, hist, day, participation, P) -> dict:
    n_prev = float(r.n_prev or 0)
    quality = data_quality(n_prev, cv)
    best = max((s for s in stats if stats[s]["candidate"]), key=lambda s: stats[s]["p"], default=None)
    card = {"league": league, "game_id": r.game_id, "player_id": r.player_id, "name": m["player"]["name"],
            "headshot": m["player"].get("headshot"), "position": m["player"].get("position"),
            "espn_id": m["player"].get("espn_id") or r.player_id.split(":")[1],
            "team": {k: m["team"].get(k) for k in ("abbr", "name", "logo", "color")},
            "opp": {k: m["opp"].get(k) for k in ("abbr", "name", "logo", "color")}, "is_home": int(r.is_home),
            "start_time": m["game"]["start_time"], "game_state": m["game"].get("state"),
            "availability": m["avail"], "injury": {"status": m["status"].get("status"), "detail": m["status"].get("detail")},
            "participation": participation, "quality": quality, "games_used": int(n_prev), "stats": stats,
            "best": best, "form": _form(league, r, stats, hist)}
    if best:
        st = stats[best]
        card["level"] = level(st["p"], quality, m["avail"])
        card["detail"] = _detail(league, r, best, st, hist, m, pr, P)
    return card


def _form(league, r, stats, hist) -> dict:
    """Desempeño reciente en cada estadística analizada: valores reales de sus últimos 10 partidos jugados."""
    h = hist[(hist.player_id == r.player_id) & hist.played].sort_values("t").tail(10)
    out = {"games": [{"date": x.t.tz_convert(ET).date().isoformat(), "opp": ABBR.get(x.opp, x.opp.split(":")[1])}
                     for _, x in h.iterrows()], "v": {}}
    for s in stats:
        col = s if league == "nba" else nfl_model.STATS[s][1]
        if col in h.columns:
            out["v"][s] = [round(float(v), 1) if pd.notna(v) else None for v in h[col]]
    if league == "nba" and "min" in h.columns:
        out["min"] = [round(float(v), 1) if pd.notna(v) else None for v in h["min"]]
    return out


def _shared_carries(hist, last, backs) -> tuple | None:
    """Corredor disponible hoy que en el último partido del jugador llevó el balón tanto o más que él: (nombre, suyos, del jugador)."""
    x = hist[(hist.game_id == last.game_id) & (hist.team == last.team) & hist.player_id.isin(set(backs) - {last.player_id}) & hist.played]
    x = x.sort_values("carries").tail(1)
    return (backs[x.player_id.iloc[0]], int(x.carries.iloc[0]), int(last.carries)) if len(x) and x.carries.iloc[0] >= last.carries else None


def _detail(league, r, s, st, hist, m, pr, P) -> dict:
    """Datos del panel: últimos 10, historial contra el rival, factores, distribución y explicación."""
    ycol = s if league == "nba" else nfl_model.STATS[s][1]
    h = hist[(hist.player_id == r.player_id) & hist.played].sort_values("t")
    last = h.tail(10)
    vs = h[h.opp == r.opp].tail(5)
    games = [{"date": x.t.tz_convert(ET).date().isoformat(), "opp": ABBR.get(x.opp, x.opp.split(":")[1]), "value": float(x[ycol]),
              "hit": bool(x[ycol] >= st["line"]),
              "minutes": round(float(x["min"]), 1) if league == "nba" else None} for _, x in last.iterrows()]
    vs_opp = [{"date": x.t.tz_convert(ET).date().isoformat(), "value": float(x[ycol])} for _, x in vs.iterrows()]
    pos, neg = [], []
    if m.get("team_games") is not None:
        neg.append(f"Equipo nuevo, partidos jugados con él: {m['team_games']}. Probabilidad rebajada por prudencia")
    if league == "nba":
        dfac, pace = float(r[f"def_{s}"]), float(r.pace_factor)
        (pos if dfac > 1.03 else neg if dfac < 0.97 else []).append(
            f"El rival concede {abs(dfac - 1):.0%} {'más' if dfac > 1 else 'menos'} de lo normal en esta estadística a su posición")
        (pos if pace > 1.01 else neg if pace < 0.99 else []).append(
            f"Ritmo esperado {'más rápido' if pace > 1 else 'más lento'} de lo habitual ({pace - 1:+.0%} posesiones)")
        if r.missing_usage > 0.05:
            pos.append(f"Faltan compañeros importantes: queda libre un {r.missing_usage:.0%} del uso ofensivo del equipo")
        if r.b2b:
            neg.append("Segundo partido en dos noches (fatiga)")
        if r.missed_before > 0:
            neg.append(f"Vuelve tras perderse {int(r.missed_before)} partido(s): sus minutos pueden estar limitados")
        if abs(r.exp_margin) > 10:
            neg.append(f"Posible paliza (diferencia esperada {abs(r.exp_margin):.0f} pts): menos minutos al final")
        trend = (r.min_l5 or 0) - (r.min_l20 or 0)
        if abs(trend) >= 2:
            (pos if trend > 0 else neg).append(f"Minutos recientes {'al alza' if trend > 0 else 'a la baja'} ({trend:+.1f} min, últimos 5 vs 20)")
        samples = nba_model.simulate(float(pr[f"rate_{s}"]), float(pr.min_proj), float(pr.min_sd), P.k[s])
        expl = (f"Proyección de {st['proj']:.1f}: produce {pr[f'rate_{s}']:.2f} por minuto (ponderado reciente y ajustado "
                f"por rival y ritmo) × {pr.min_proj:.1f} minutos estimados.")
    else:
        dcol = {"pass_yds": "def_pass", "rush_yds": "def_rush", "rec_yds": "def_rec"}.get(s)
        if dcol:
            dfac = float(r[dcol])
            (pos if dfac > 1.03 else neg if dfac < 0.97 else []).append(
                f"La defensa rival concede {abs(dfac - 1):.0%} {'más' if dfac > 1 else 'menos'} yardas por jugada a su posición")
        if dcol and s != "rush_yds" and r.outdoor_wind >= 15:
            neg.append(f"Viento fuerte: {r.outdoor_wind:.0f} mph. Resta yardas por el aire")
        if (m.get("rain") or 0) >= 50:
            neg.append(f"Lluvia prevista ({m['rain']:.0f} %): el cálculo no la cuenta")
        if s in ("rush_yds", "rush_att") and len(h) and r.pos == "RB":
            mate = _shared_carries(hist, h.iloc[-1], m.get("backs", {}))
            if mate:
                neg.append(f"Acarreos repartidos: en su último partido {mate[0]} llevó {mate[1]} y él {mate[2]}")
        if pd.notna(r.team_spread) and abs(r.team_spread) >= 6:
            (pos if (r.team_spread > 0) == (s in ("rush_yds", "rush_att")) else neg).append(
                f"Marcador esperado: su equipo {'favorito' if r.team_spread > 0 else 'no favorito'} por {abs(r.team_spread):.1f}")
        free = r.free_tgt if nfl_model.STATS[s][0] == "targets" else r.free_car
        if free and free > 0.05:
            pos.append(f"Compañeros fuera: queda libre un {free:.0%} de las oportunidades")
        if pd.notna(r.team_pts):
            (pos if r.team_pts > 24 else neg if r.team_pts < 19 else []).append(
                f"Puntos esperados de su equipo: {r.team_pts:.1f}")
        d = pd.DataFrame([r])
        prn = nfl_model.predict(d, s, P).iloc[0]
        samples = nfl_model.samples(prn, s, P)
        expl = (f"Proyección de {st['proj']:.1f}: {prn.opp_proj:.1f} oportunidades esperadas × rendimiento por oportunidad "
                f"de {prn.eff:.2f}, ajustado por la defensa rival y el marcador esperado.")
    hits = sum(g["hit"] for g in games)
    expl += (f" Superó {st['line']}+ en {hits} de sus últimos {len(games)} partidos. Probabilidad calibrada "
             f"{st['p']:.0%} (motor propio, sin usar precios de Kalshi).")
    step = 1 if samples.max() <= 40 else 5 if samples.max() <= 150 else 10 if samples.max() <= 400 else 25
    bins = np.arange(0, samples.max() + 2 * step, step)
    hist_counts, edges = np.histogram(samples, bins=bins)
    return {"last10": games, "avg10": round(float(np.mean([g["value"] for g in games])), 2) if games else None,
            "vs_opp": vs_opp, "positives": pos, "negatives": neg, "explanation": expl,
            "distribution": {"start": edges[:-1].astype(float).tolist(), "step": step,
                             "p": (hist_counts / hist_counts.sum()).round(4).tolist()}}


def _injuries(league: str, sources: list[dict]) -> dict:
    """Parte de lesiones, imprescindible: sin él todos parecerían disponibles y podría recomendarse a un lesionado. Si falla o
    llega vacío (en temporada siempre hay bajas) se corta el ciclo: queda publicado lo último bueno y se reintenta enseguida."""
    inj = espn.injuries(league)
    if not inj:
        raise SourceError(f"ESPN lesiones {league.upper()}: parte vacío")
    sources.append({"name": f"ESPN lesiones {league.upper()}", "ok": True, "at": db.now_iso(),
                    "news": max((v["date"] for v in inj.values() if v.get("date")), default=None)})  # última novedad real, no la consulta
    return inj


def unconfirmed_out(hist: pd.DataFrame, team: str, doubts: dict[str, str]) -> list[str]:
    """Compañeros dados por baja sin confirmar que de verdad mueven la proyección (mismo criterio que nba_model._missing_usage:
    20 minutos o más de media y algún partido entre los últimos del equipo). doubts: jugador -> nombre."""
    recent = hist[hist.team == team].sort_values("t").game_id.unique()[-nba_model.ABSENCE_GAMES:]
    out = []
    for pid, name in doubts.items():
        h = hist[(hist.player_id == pid) & hist.played].sort_values("t")
        if h.game_id.isin(recent).any() and h["min"].tail(10).mean() >= 20:
            out.append(name)
    return out


def stats_gaps(con, now: datetime | None = None) -> dict:
    """Partidos ya jugados que aún no están contados, por liga: el dato real de si las estadísticas están al día (consultar no
    las hace nuevas). Se da margen a que se publiquen: NBA 5 h desde el inicio; NFL 36 h, porque nflverse publica una vez al día."""
    now, out = now or datetime.now(timezone.utc), {}
    for lg, hours in (("nba", 5), ("nfl", 36)):
        rows = con.execute("""SELECT g.start_time, g.home_team, g.away_team, g.status = 'final' AND EXISTS(
                                SELECT 1 FROM player_games p WHERE p.game_id = g.id) AS counted
                              FROM games g WHERE g.league = ? AND g.status <> 'canceled' AND g.start_time > ? AND g.start_time < ?""",
                           (lg, (now - timedelta(days=30)).isoformat(), (now - timedelta(hours=hours)).isoformat())).fetchall()
        out[lg] = {"last_game": max((r["start_time"] for r in rows if r["counted"]), default=None),
                   "teams": sorted({t for r in rows if not r["counted"] for t in (r["home_team"], r["away_team"])})}
    return out


def _recheck_injuries(cards: list[dict], cov: dict, sources: list[dict]) -> str | None:
    """Última mirada al parte justo antes de elegir: quien cambió de estado durante los cálculos se actualiza (una baja ya no
    puede entrar en el Top 5). El efecto en sus compañeros lo recalcula el ciclo siguiente. Devuelve la hora de la revisión,
    o None si ESPN no respondió: entonces vale el parte cargado al empezar."""
    at = None
    for league in {c["league"] for c in cards}:
        inj = _safe(lambda: espn.injuries(league), sources, f"ESPN revisión final {league.upper()}", {})
        if not inj:
            return None
        for c in cards:
            st = inj.get(c["espn_id"], {})
            # sin parte nuevo no se da por recuperado a nadie aquí (la NFL usa además su parte oficial)
            if c["league"] != league or not st or st.get("status") == c["injury"]["status"]:
                continue
            if pregame.mode() == "enforce" and any(v["status"] == "confirmed_out" for v in c.get("pregame", {}).get("verified", [])):
                continue
            was, c["availability"] = c["availability"], availability(st["status"])
            c["injury"] = {"status": st["status"], "detail": st.get("detail")}
            if c.get("best"):
                c["level"] = level(c["stats"][c["best"]]["p"], c["quality"], c["availability"])
            cov[league]["pending"] += (c["availability"] == "pending") - (was == "pending")
            if c["availability"] == "out":
                cov[league]["analyzed"] -= 1
                cov[league]["out"] += 1
        at = db.now_iso()
    return at


def _nfl_roster(con, tid: str | None, team: str, sources: list[dict], now: datetime | None = None) -> list[dict]:
    """Plantilla de ESPN; si falla, la última buena de hace menos de un día (en la base: cada ciclo es un proceso nuevo).
    Vacía = no se sabe quién está en reserva, y entonces ese equipo no se analiza."""
    now = now or datetime.now(timezone.utc)
    con.execute("CREATE TABLE IF NOT EXISTS nfl_rosters(team TEXT PRIMARY KEY, at TEXT, players TEXT)")
    ros = _safe(lambda: espn.roster("nfl", tid), sources, f"ESPN plantilla {team}", []) if tid else []
    if ros:
        con.execute("INSERT OR REPLACE INTO nfl_rosters VALUES(?, ?, ?)", (team, now.isoformat(), json.dumps(ros)))
        con.commit()
        return ros
    old = con.execute("SELECT at, players FROM nfl_rosters WHERE team = ?", (team,)).fetchone()
    ros = json.loads(old["players"]) if old and now - datetime.fromisoformat(old["at"]) < timedelta(days=1) else []
    if tid:  # para la alerta interna
        sources[-1]["effect"] = "se usa la última plantilla buena" if ros else "equipo sin analizar"
    return ros


def _safe(fn, sources, name, default):
    try:
        v = fn()
        sources.append({"name": name, "ok": True, "at": db.now_iso()})
        return v
    except SourceError as e:
        sources.append({"name": name, "ok": False, "at": db.now_iso(), "error": str(e)})
        return default


# ----------------------------------------------------------------------------- selección
def select(cards: list[dict], failed_sources: set[str] | None = None) -> tuple[list[dict], list[dict]]:
    """Top 5 (jugadores distintos) y lista de menor confianza / pendientes. Antes de publicar, el crítico revisa cada
    candidato: los rechazados no entran; los dudosos van detrás de los aprobados y marcados. Prioriza los que tienen
    mercado en Kalshi (que exista, para enlazarlo: su precio nunca entra ni en la probabilidad ni en el orden)."""
    def pick(c):
        s = c["best"]
        return {**c, "stat": s, "pick": c["stats"][s]}
    cands = [pick(c) for c in cards if c.get("best") and c.get("game_state") in (None, "pre")]
    for c in cands:
        c["critic"] = critic.review(c, failed_sources)
    strong = [c for c in cands if c["level"] in ("Alta", "Media") and c["critic"]["action"] != "REJECT"]
    if pregame.mode() == "enforce":
        strong = [c for c in strong if c["league"] != "nba" or (
            pregame.fresh(c.get("pregame", {})) and
            c.get("pregame", {}).get("scenarios", {}).get(c["stat"], {}).get(str(c["pick"]["line"]), {}).get("blockers") == []
        )]
    strong.sort(key=lambda c: (c["critic"]["action"] != "APPROVE", not c["pick"]["kalshi"]["found"], -c["pick"]["p"]))
    top = strong[:5]
    rest = [c for c in cands if c not in top]
    rest.sort(key=lambda c: -c["pick"]["p"])
    return top, rest[:5]


def more_options(cards: list[dict], top: list[dict], markets: list[dict]) -> list[dict]:
    """Con menos de 5 en el Top: la jugada menos fácil que llegue a P_MIN de cada uno de los demás, con precio en Kalshi. Son líneas
    que el Top 5 rechaza por fáciles: se enseñan aparte, sin entrar en el registro ni en los resultados."""
    if len(top) >= 5:
        return []
    taken, out = {c["player_id"] for c in top}, []
    now = datetime.now(timezone.utc)
    for c in cards:
        start = datetime.fromisoformat(c["start_time"].replace("Z", "+00:00"))
        if (c["player_id"] in taken or c.get("best") or c["availability"] != "available" or c["quality"] != "Alta"
                or c.get("game_state") not in (None, "pre") or start <= now):
            continue
        opts = [(L / v["proj"], s, L, p) for s, v in c["stats"].items() if v["validated"] and v["proj"] > 0
                for L, p in v["lines"].items() if L in v["kalshi_lines"] and p >= P_MIN and L >= 0.5 * v["proj"]]
        for _, s, L, p in sorted(opts, reverse=True):
            km = kalshi.match(markets, league=c["league"], stat=s, player_name=c["name"], team_abbr=_src_abbr(c["league"], c["team"]["abbr"]),
                              opp_abbr=_src_abbr(c["league"], c["opp"]["abbr"]), game_date=start.astimezone(ET).date(), line=L)
            if km["found"]:
                qb = next((x for x in cards if x["position"] == "QB" and x["team"]["abbr"] == c["team"]["abbr"]), None) if s.startswith("rec") else None
                out.append({"player_id": c["player_id"], "name": c["name"], "team": c["team"]["abbr"], "opp": c["opp"]["abbr"], "stat": s,
                            "line": L, "p": p, "proj": c["stats"][s]["proj"], "ask": km["market"].get("ask"), "url": km["url"], "start_time": c["start_time"],
                            "new_qb": qb["name"] if qb and qb["quality"] != "Alta" else None})
                break
    return sorted(out, key=lambda x: -x["p"])[:5]


# ----------------------------------------------------------------------------- registro inmutable
LOG_SCHEMA = """
CREATE TABLE IF NOT EXISTS predictions(
  id INTEGER PRIMARY KEY AUTOINCREMENT, pick_key TEXT, day TEXT, version INT, status TEXT, reason TEXT,
  published_at TEXT, league TEXT, game_id TEXT, start_time TEXT, player_id TEXT, player_name TEXT, team TEXT, opp TEXT,
  stat TEXT, line INT, p REAL, proj REAL, participation REAL, level TEXT, rank INT, kalshi_ticker TEXT, kalshi_url TEXT);
CREATE TABLE IF NOT EXISTS results(pick_key TEXT PRIMARY KEY, result TEXT, actual REAL, actual_participation REAL,
  settled_at TEXT, prediction_id INT);
"""


NEW_COLS = {"stage": "TEXT", "model_version": "TEXT", "critic": "TEXT", "memory_bias": "REAL", "recal_shift": "REAL",
            "market_p": "REAL", "contrast_p": "REAL", "wind": "REAL", "p_nowind": "REAL", "wind_src": "TEXT"}  # solo para el supervisor: no entran en la predicción
RECAL = {lg: {"n": 0, "shift": 0.0} for lg in ("nba", "nfl")}  # prudencia aprendida por liga (learning.recalibration), se pone al día en run()  # añadidas después: migración compatible


def team_change(league: str, teams: list, team: str) -> tuple[float, int | None]:
    """Freno a quien acaba de cambiar de equipo: su historial es de otro papel y acertaba menos de lo prometido (temporadas
    2025-2027). NBA: gradual, se retira partido a partido. NFL: fijo, porque ahí el fallo no se va en los primeros partidos.
    Devuelve (desplazamiento logit, partidos con el equipo nuevo); (0, None) si no ha cambiado o ya pasaron 10."""
    n = next((i for i, x in enumerate(reversed(teams)) if x != team), None)
    if n is None or n > 10:
        return 0.0, None
    return (-0.5 * (1 - n / 10) if league == "nba" else -0.25), n


def migrate(con) -> None:
    con.executescript(LOG_SCHEMA)
    have = {r[1] for r in con.execute("PRAGMA table_info(predictions)")}
    for col, typ in NEW_COLS.items():
        if col not in have:
            con.execute(f"ALTER TABLE predictions ADD COLUMN {col} {typ}")
    con.commit()


def stage_for(start_iso: str, now: datetime) -> str:
    """PRELIMINARY (> 2 h antes), UPDATED, FINAL_PRE_GAME (≤ 15 min antes del partido)."""
    mins = (datetime.fromisoformat(start_iso.replace("Z", "+00:00")) - now).total_seconds() / 60
    return "PRELIMINARY" if mins > 120 else "FINAL_PRE_GAME" if mins <= 15 else "UPDATED"


def _latest(con, day: str) -> dict:
    rows = con.execute("SELECT * FROM predictions WHERE day=? ORDER BY id", (day,)).fetchall()
    last = {}
    for r in rows:
        last[r["pick_key"]] = dict(r)
    return last


def restore_log(con, log_path: Path) -> int:
    """Sincroniza la base y la copia en git en los dos sentidos, solo añadiendo (nunca borra ni modifica):
    a la base van las versiones que solo están en git (base reconstruida o caché antigua) y al archivo
    las que solo están en la base (un ciclo que guardó pero no llegó a publicar)."""
    migrate(con)  # columnas nuevas antes de restaurar (bases antiguas o vacías)
    rows = ([json.loads(l) for l in log_path.read_text(encoding="utf-8").splitlines() if l.strip()]
            if log_path.exists() else [])
    # identidad = selección + versión + hora: hay versiones repetidas antiguas (error corregido el 16-dic)
    have = {tuple(r) for r in con.execute("SELECT pick_key, version, published_at FROM predictions")}
    missing = [r for r in rows if (r["pick_key"], r["version"], r["published_at"]) not in have]
    db.upsert(con, "predictions", missing)
    for r in rows:  # recupera etapa / modelo / crítico perdidos en restauraciones antiguas (solo rellena vacíos)
        for col in NEW_COLS:
            if r.get(col) is not None:
                con.execute(f"UPDATE predictions SET {col}=? WHERE pick_key=? AND version=? AND published_at=? AND {col} IS NULL",
                            (r[col], r["pick_key"], r["version"], r["published_at"]))
    con.commit()
    in_file = {(r["pick_key"], r["version"], r["published_at"]) for r in rows}
    cur = con.execute("SELECT * FROM predictions ORDER BY id")
    cols = [d[0] for d in cur.description]
    lost = [r for r in (dict(zip(cols, x)) for x in cur) if (r["pick_key"], r["version"], r["published_at"]) not in in_file]
    if lost:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with open(log_path, "a", encoding="utf-8") as fh:
            for r in lost:
                r.pop("id", None)
                fh.write(json.dumps(_clean(r), ensure_ascii=False) + "\n")
    return len(missing) + len(lost)


def record(con, day: date, top: list[dict], cards: list[dict], log_path: Path, broken=frozenset()) -> list[dict]:
    """Guarda solo cambios (nueva selección, actualización o sustitución) con su motivo. Devuelve eventos."""
    restore_log(con, log_path)
    migrate(con)
    dkey, now = day.isoformat(), db.now_iso()
    latest = _latest(con, dkey)  # última versión de cada selección, también las sustituidas
    prev = {k: v for k, v in latest.items() if v["status"] == "active"}
    try:  # corrección aprendida de cada jugador: se guarda para probarla en sombra, NO cambia la predicción
        mem = {(r[0], r[1]): r[2] for r in con.execute("SELECT player_id, stat, shrunk_bias FROM player_memory")}
    except sqlite3.OperationalError:
        mem = {}
    by_player = {(c["player_id"]): c for c in cards}
    events, new_rows = [], []
    now_ts = datetime.now(timezone.utc)

    def started(st):
        return datetime.fromisoformat(st.replace("Z", "+00:00")) <= now_ts

    cur = {}
    for rank, c in enumerate(top, 1):
        key = f"{dkey}|{c['player_id']}|{c['stat']}"
        cur[key] = (rank, c)
    for key, (rank, c) in cur.items():
        pk, old = c["pick"], prev.get(key)
        if started(c["start_time"]) or (old and started(old["start_time"])):
            continue  # con el partido empezado ya no se crea ni cambia nada (no se puede predecir lo ya visto)
        stage = stage_for(c["start_time"], now_ts)
        if (old and old["line"] == pk["line"] and abs(old["p"] - pk["p"]) < 0.02 and old["rank"] == rank
                and old.get("stage") == stage):
            continue
        if old:
            reason = (f"línea {old['line']}+ → {pk['line']}+" if old["line"] != pk["line"]
                      else f"probabilidad {old['p']:.0%} → {pk['p']:.0%}" if abs(old["p"] - pk["p"]) >= 0.02
                      else f"puesto {old['rank']} → {rank}" if old["rank"] != rank
                      else f"revisión {stage}")
            kind = "update"
        else:
            reason, kind = "nueva selección", "new"
        new_rows.append({**_row(key, dkey, latest.get(key, {}).get("version", 0) + 1, "active", reason, now, c, rank),
                         "memory_bias": mem.get((c["player_id"], c["stat"]))})
        events.append({"type": kind, "key": key, "player": c["name"], "stat": c["stat"], "line": pk["line"],
                       "p": pk["p"], "reason": reason, "at": now})
    for key, old in prev.items():
        if key in cur or started(old["start_time"]) or old["league"] in broken:  # liga sin analizar: no se sabe nada nuevo de ella
            continue
        c = by_player.get(old["player_id"])
        if c is None:
            reason = "ya no aparece en el análisis (sin datos o fuera de la plantilla)"
        elif c["availability"] == "out":
            reason = f"baja: {c['injury'].get('status')} — {c['injury'].get('detail') or ''}".strip(" —")
        elif c["availability"] == "pending":
            reason = f"duda de última hora ({c['injury'].get('status')})"
        else:
            s = c["stats"].get(old["stat"], {})
            p_now = s.get("lines", {}).get(old["line"]) if s else None
            reason = (f"su probabilidad bajó a {p_now:.0%}" if p_now is not None and p_now < P_MIN
                      else "superado por un candidato con mejor probabilidad")
        new_rows.append({**{k: old[k] for k in old if k not in ("id",)}, "version": old["version"] + 1,
                         "status": "replaced", "reason": reason, "published_at": now})
        events.append({"type": "replaced", "key": key, "player": old["player_name"], "stat": old["stat"],
                       "line": old["line"], "reason": reason, "at": now})
    if new_rows:
        db.upsert(con, "predictions", new_rows)
        con.commit()
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with open(log_path, "a", encoding="utf-8") as fh:  # copia legible y versionada en git
            for r in new_rows:
                fh.write(json.dumps(_clean(r), ensure_ascii=False) + "\n")
    return events


def _row(key, dkey, version, status, reason, now, c, rank) -> dict:
    pk = c["pick"]
    part = c["participation"].get("value")
    return {"pick_key": key, "day": dkey, "version": version, "status": status, "reason": reason, "published_at": now,
            "league": c["league"], "game_id": c["game_id"], "start_time": c["start_time"], "player_id": c["player_id"],
            "player_name": c["name"], "team": c["team"]["abbr"], "opp": c["opp"]["abbr"], "stat": c["stat"],
            "line": pk["line"], "p": pk["p"], "proj": pk["proj"], "participation": part, "level": c["level"],
            "rank": rank, "kalshi_ticker": pk["kalshi"].get("ticker"), "kalshi_url": pk["kalshi"].get("url"),
            "stage": stage_for(c["start_time"], datetime.now(timezone.utc)), "model_version": _model_version(),
            "critic": (c.get("critic") or {}).get("action"), "recal_shift": pk.get("shift", RECAL[c["league"]]["shift"]),
            "market_p": pk["kalshi"].get("market_p"), "contrast_p": pk.get("contrast_p"),
            "wind": pk.get("wind"), "p_nowind": pk.get("p_nowind"), "wind_src": pk.get("wind_src")}


def _model_version() -> str | None:
    try:
        return json.load(open(DATA / "models" / "registry.json")).get("champion")
    except (FileNotFoundError, ValueError):
        return None


# ----------------------------------------------------------------------------- ciclo
def _published() -> dict:
    try:
        return json.loads((OUT / "today.json").read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return {}


def _isolated(con, lg: str, analyze, day: date, markets: list[dict], sources: list[dict], old: dict) -> tuple:
    """Un fallo en una liga no puede parar la otra (26-dic-2026: la NFL dejó la app 12 h sin NBA). Con lo publicado aún reciente se
    corta y se reintenta, como siempre: un fallo de un momento no cambia nada. Pasados 20 min se sigue solo con la otra liga."""
    name = f"Análisis {lg.upper()}"
    try:
        return analyze(con, day, markets, sources)
    except Exception as e:
        con.rollback()
        held = any(x["name"] == name and not x["ok"] for x in old.get("sources", []))
        if not held and old.get("updated_at") and datetime.now(timezone.utc) - datetime.fromisoformat(old["updated_at"]) < timedelta(minutes=20):
            raise
        logging.getLogger(__name__).exception("%s", name)
        sources.append({"pregame": True, "name": name, "ok": False, "at": db.now_iso(), "error": f"{type(e).__name__}: {e}"[:200],
                        "effect": "liga sin analizar; la otra sigue"})
        games = [g for g in old.get("games", []) if g.get("league") == lg] if old.get("day") == day.isoformat() else []
        return [], {"games": len(games), "teams": 0, "identified": 0, "analyzed": 0, "out": 0, "pending": 0, "insufficient": 0}, games


def run(con, day: date | None = None, stats_age: dict | None = None) -> dict:
    day = day or et_today()
    ABBR.update({r[0]: r[1] for r in con.execute("SELECT id, abbr FROM teams")})
    sources: list[dict] = []
    from .learning import recalibration
    # NBA: la misma prudencia de siempre (da buenos resultados, no se toca); NFL: solo sus propios resultados, para que los
    # errores de la NBA no la castiguen. shortcut: la NBA aún incluye los pocos resultados NFL; pasarla a solo NBA si la NFL
    # llega a ~30 resultados y su acierto se aleja del de la NBA.
    RECAL.update({"nba": recalibration(con), "nfl": recalibration(con, "nfl")})
    prices_at = db.now_iso()
    markets, kerr = kalshi.open_markets()
    sources.append({"name": "Kalshi mercados", "ok": not kerr, "at": db.now_iso(),
                    "error": "; ".join(kerr) or None, "count": len(markets)})
    old = _published()
    nba_cards, nba_cov, nba_games = _isolated(con, "nba", analyze_nba, day, markets, sources, old)
    nfl_cards, nfl_cov, nfl_games = _isolated(con, "nfl", analyze_nfl, day, markets, sources, old)
    broken = {lg for lg in ("nba", "nfl") if any(x["name"] == f"Análisis {lg.upper()}" for x in sources)}
    if len(broken) == 2:  # sin ninguna liga no hay nada nuevo que publicar: se conserva lo anterior, marcado como viejo
        raise SourceError("; ".join(x["error"] for x in sources if x["name"] in ("Análisis NBA", "Análisis NFL")))
    cards = nba_cards + nfl_cards
    cov = {"nba": nba_cov, "nfl": nfl_cov}
    rechecked = _recheck_injuries(cards, cov, sources)
    gaps = stats_gaps(con)
    for lg, g in gaps.items():
        if g["teams"] and cov[lg]["games"]:  # el crítico ve el equipo en el nombre y manda a sus jugadores detrás de los aprobados
            sources.append({"name": f"Estadísticas {lg.upper()} incompletas: {', '.join(ABBR.get(t, t.split(':')[1]) for t in g['teams'])}",
                            "ok": False, "at": db.now_iso(), "error": "falta contar algún partido ya jugado"})
        for c in cards:
            if c["league"] == lg and c.get("level") == "Alta" and f"{lg}:{c['team'].get('id') or c['team']['abbr']}" in g["teams"]:
                c["level"] = "Media"  # sin su último partido no se promete confianza alta
    forms = {c["player_id"]: c.pop("form") for c in cards if "form" in c}  # aparte: la app lo pide al abrir un jugador
    # un fallo de las noticias previas no puede marcar a nadie en el Top 5 (el crítico mira el nombre del equipo en la fuente)
    top, rest = select(cards, {x["name"] for x in sources if not x["ok"] and not x.get("pregame")})
    strict_rows = []
    for c in cards:
        if c["league"] != "nba" or c["availability"] != "available" or c.get("game_state") not in (None, "pre"):
            continue
        if not pregame.fresh(c.get("pregame", {})) or pregame.stamp(c["start_time"]) <= datetime.now(timezone.utc):
            continue
        qualified = list(c.get("pregame", {}).get("strict", {}).values())
        if qualified:
            best = max(qualified, key=lambda x: (x["p"], x["hits"], x["line"]))
            strict_rows.append({"name": c["name"], "player_id": c["player_id"], "team": c["team"]["abbr"],
                "opp": c["opp"]["abbr"], "start_time": c["start_time"], **best})
    strict_rows.sort(key=lambda x: (-x["p"], -x["hits"], x["player_id"]))
    events = record(con, day, top, cards, DATA / "log" / "predictions.jsonl", broken)
    for c in cov.values():
        c["coverage_pct"] = round(100 * c["analyzed"] / c["identified"], 1) if c["identified"] else None
    try:
        shadow_report = pregame.evaluate_shadow(con, cards, day)
    except Exception as exc:
        shadow_report = {"error":type(exc).__name__}
        sources.append({"name":"Evaluación paralela NBA","ok":False,"at":db.now_iso(),"error":type(exc).__name__})
    worth, worth_log = [], None
    try:  # si falla esta vista, el Top 5 sigue igual
        worth = [] if kerr else value.picks(cards, {x["name"] for x in sources if not x["ok"] and not x.get("pregame")})
        worth_log = value.track(con, day.isoformat(), worth, _model_version(), prices_at)
    except Exception as exc:
        sources.append({"pregame": True, "name": "Vista con valor", "ok": False, "at": db.now_iso(), "error": type(exc).__name__})
    try:  # informativo: si falla, el Top 5 sigue igual
        more = [] if kerr else more_options(cards, top, markets)
    except Exception as exc:
        more = []
        sources.append({"pregame": True, "name": "Más opciones", "ok": False, "at": db.now_iso(), "error": type(exc).__name__})
    try:  # solo apunta, con todo ya elegido: si falla, el análisis sale igual
        OUT.mkdir(parents=True, exist_ok=True)
        if "nba" not in broken:
            followup.track(con, day.isoformat(), cards, top, nba_games, espn.injuries("nba") if nba_games else {}, OUT / "doubts.json")
    except Exception as exc:
        con.rollback()
        sources.append({"pregame": True, "name": "Seguimiento diario", "ok": False, "at": db.now_iso(), "error": type(exc).__name__})
    try:  # comparación oculta de tríos: igual, solo apunta (sin precios espera al ciclo siguiente)
        def ask_for(c, s, line):
            km = kalshi.match(markets, league=c["league"], stat=s, player_name=c["name"], team_abbr=_src_abbr(c["league"], c["team"]["abbr"]),
                              opp_abbr=_src_abbr(c["league"], c["opp"]["abbr"]), game_date=datetime.fromisoformat(c["start_time"].replace("Z", "+00:00")).astimezone(ET).date(), line=line)
            return km["market"].get("ask") if km["found"] else None
        trios.track(con, day.isoformat(), cards, top, [] if kerr or broken else nba_games + nfl_games, {x["name"] for x in sources if not x["ok"] and not x.get("pregame")},
                    ask_for, _model_version(), OUT / "trios.json")
    except Exception as exc:
        con.rollback()
        sources.append({"pregame": True, "name": "Comparación de tríos", "ok": False, "at": db.now_iso(), "error": type(exc).__name__})
    result = {"updated_at": db.now_iso(), "day": day.isoformat(), "top": top, "others": rest, "coverage": cov,
              "value": worth, "value_log": worth_log, "more": more,
              "games": nba_games + nfl_games, "sources": sources, "events": events,
              "injury_refreshed_at": rechecked,
              # cada fuente con su hora: que el análisis sea nuevo no garantiza que todo lo que usa lo sea
              "freshness": {"stats": {lg: {**(stats_age or {}).get(lg, {}), **g} for lg, g in gaps.items()},
                            "injuries_news": max((x["news"] for x in sources if x.get("news")), default=None), "prices": None if kerr else prices_at,
                            "injuries": rechecked or min((x["at"] for x in sources if x["name"].startswith("ESPN lesiones")), default=None)},
              "engine": {"code": (os.environ.get("GITHUB_SHA") or "")[:7] or None, "model": _model_version()},
              "pregame": {"mode": pregame.mode(), "strict": strict_rows[:5], "qualified_count": len(strict_rows),
                  "alerts": pregame.alerts(cards), "shadow": shadow_report},
              "p_min": P_MIN, "recalibration": dict(RECAL), "note": "Probabilidades del motor propio. Los precios de Kalshi no se usan para calcularlas."}
    OUT.mkdir(parents=True, exist_ok=True)
    _write(OUT / "today.json", result)
    _write(OUT / "validation.json", json.load(open(DATA / "models" / "validation.json")))
    _write(OUT / "form.json", {"updated_at": result["updated_at"], "players": forms})
    _write(OUT / "players.json", {"updated_at": result["updated_at"], "day": result["day"],
                                  "players": [{k: v for k, v in c.items() if k != "detail"} for c in cards],
                                  "games": result["games"]})
    return result


def _clean(o):
    """NaN (huecos de columnas nuevas en filas antiguas) → null: NaN no es JSON válido y el móvil no lo puede leer."""
    if isinstance(o, float) and o != o:
        return None
    if isinstance(o, dict):
        return {k: _clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_clean(v) for v in o]
    return o


def _write(path: Path, obj) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(_clean(obj), ensure_ascii=False, default=_jsonable, allow_nan=False), encoding="utf-8")
    tmp.replace(path)


def _jsonable(o):
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating,)):
        return None if np.isnan(o) else float(o)
    if isinstance(o, (date, datetime)):
        return o.isoformat()
    if isinstance(o, np.bool_):
        return bool(o)
    return str(o)
