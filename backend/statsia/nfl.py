"""NFL desde nflverse (datos abiertos con atribución: github.com/nflverse/nflverse-data).

Archivos verificados el 14 dic 2026 (se actualizan ~1 vez al día, no en vivo):
  schedules/games.csv                 calendario, marcador, línea de apuestas de cierre, techo, clima, descanso
  stats_player/stats_player_week_Y.csv estadísticas por jugador y partido (targets, carries, intentos...)
  snap_counts/snap_counts_Y.csv       snaps ofensivos y % (origen: Pro Football Reference)
  players/players.csv                 ids cruzados (gsis, pfr, espn) y fotos
  injuries/injuries_Y.csv             parte oficial de lesiones semanal de la NFL
"""
from __future__ import annotations

import io
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pandas as pd

from . import db
from .http import SourceError, get, get_json

REL = "https://github.com/nflverse/nflverse-data/releases/download"
OFFENSE = {"QB", "RB", "FB", "WR", "TE"}
GAME_TYPES = {"REG": "regular", "WC": "playoffs", "DIV": "playoffs", "CON": "playoffs", "SB": "playoffs"}
STAT_COLS = ["attempts", "completions", "passing_yards", "passing_tds", "passing_interceptions", "sacks_suffered",
             "passing_air_yards", "carries", "rushing_yards", "rushing_tds", "receptions", "targets",
             "receiving_yards", "receiving_tds", "receiving_air_yards", "target_share", "air_yards_share",
             "special_teams_tds"]
ET = ZoneInfo("America/New_York")
# Estadios al aire libre (los techados y los de techo móvil no llevan viento en el modelo). Los partidos en campo neutral, tampoco.
STADIUM = {"BAL": (39.278, -76.623), "BUF": (42.774, -78.787), "CAR": (35.226, -80.853), "CHI": (41.862, -87.617),
           "CIN": (39.095, -84.516), "CLE": (41.506, -81.700), "DEN": (39.744, -105.020), "GB": (44.501, -88.062),
           "JAX": (30.324, -81.637), "KC": (39.049, -94.484), "MIA": (25.958, -80.239), "NE": (42.091, -71.264),
           "NYG": (40.813, -74.074), "NYJ": (40.813, -74.074), "PHI": (39.901, -75.168), "PIT": (40.447, -80.016),
           "SEA": (47.595, -122.332), "SF": (37.403, -121.970), "TB": (27.976, -82.503), "TEN": (36.166, -86.771),
           "WAS": (38.908, -76.864)}


def csv(path: str) -> pd.DataFrame:
    return pd.read_csv(io.StringIO(get(f"{REL}/{path}", timeout=120).text), low_memory=False)


def forecast_wind(con, g) -> float | None:
    """Viento previsto (mph) a la hora del partido, del servicio meteorológico público de EE. UU. nflverse solo lo publica al
    terminar, y el modelo lo aprendió: sin esto se calculaba como si nunca soplara. Se consulta cada 30 min; si falla, vale el último."""
    if g.wind == g.wind and g.wind is not None:
        return float(g.wind)
    at = STADIUM.get(g.home_team[4:])
    if g.roof != "outdoors" or g.neutral or not at:
        return None
    now, start = datetime.now(timezone.utc), datetime.fromisoformat(g.start_time)
    old = con.execute("SELECT wind, tried_at FROM wind_forecast WHERE game_id = ?", (g.id,)).fetchone()
    wind = old["wind"] if old else None
    if start <= now or (old and now - datetime.fromisoformat(old["tried_at"]) < timedelta(minutes=30)):
        return wind
    try:
        url = get_json(f"https://api.weather.gov/points/{at[0]},{at[1]}", timeout=10)["properties"]["forecastHourly"]
        fc = get_json(url, timeout=10)["properties"]
        for h in fc["periods"]:
            if datetime.fromisoformat(h["startTime"]) <= start < datetime.fromisoformat(h["endTime"]):
                nums = [float(x) for x in h["windSpeed"].split() if x.isdigit()]  # "10 mph" o "10 to 15 mph"
                if nums:
                    wind = sum(nums) / len(nums)
                    db.upsert(con, "wind_source", [{"game_id": g.id, "src": {"source": "api.weather.gov", "issued": fc.get("updateTime"),
                                                                             "read": now.isoformat(timespec="seconds"), "raw": h["windSpeed"],
                                                                             "rain": (h.get("probabilityOfPrecipitation") or {}).get("value")}}])
    except (SourceError, KeyError, ValueError, TypeError):
        pass
    db.upsert(con, "wind_forecast", [{"game_id": g.id, "wind": wind, "tried_at": now.isoformat()}])
    con.commit()
    return wind


def _v(x):
    """NaN -> None y numpy -> tipos de Python (para SQLite/JSON)."""
    if x is None or (isinstance(x, float) and x != x) or x is pd.NA:
        return None
    return x.item() if hasattr(x, "item") else x


def kickoff_utc(gameday: str, gametime) -> str | None:
    if not isinstance(gameday, str):
        return None
    t = gametime if isinstance(gametime, str) and ":" in gametime else "13:00"  # sin hora publicada
    return datetime.fromisoformat(f"{gameday}T{t}").replace(tzinfo=ET).astimezone(ZoneInfo("UTC")).isoformat()


def parse_games(df: pd.DataFrame, seasons: list[int]) -> list[dict]:
    out = []
    for r in df[df.season.isin(seasons) & df.game_type.isin(GAME_TYPES)].itertuples():
        final = _v(r.home_score) is not None
        out.append({"id": f"nfl:{r.game_id}", "league": "nfl", "season": int(r.season),
                    "season_type": GAME_TYPES[r.game_type], "week": int(r.week),
                    "start_time": kickoff_utc(r.gameday, r.gametime), "status": "final" if final else "scheduled",
                    "home_team": f"nfl:{r.home_team}", "away_team": f"nfl:{r.away_team}",
                    "home_score": int(r.home_score) if final else None, "away_score": int(r.away_score) if final else None,
                    "venue": _v(r.stadium), "neutral": int(r.location == "Neutral"),
                    # spread_line de nflverse: positivo = favorito el local
                    "spread_line": _v(r.spread_line), "total_line": _v(r.total_line), "roof": _v(r.roof),
                    "surface": _v(r.surface), "temp": _v(r.temp), "wind": _v(r.wind),
                    "home_rest": _v(r.home_rest), "away_rest": _v(r.away_rest),
                    "espn_id": str(int(r.espn)) if _v(r.espn) is not None else None, "box_loaded": int(final),
                    "source": "nflverse schedules", "updated_at": db.now_iso()})
    return out


def parse_player_games(stats: pd.DataFrame, snaps: pd.DataFrame, pfr_to_gsis: dict, games: dict) -> list[dict]:
    """Une estadísticas y snaps por (partido, jugador). Incluye jugadores con snaps y 0 estadísticas:
    un partido sin targets también es un dato."""
    rows: dict[tuple, dict] = {}
    st = stats[stats.position.isin(OFFENSE)]
    for r in st.itertuples():
        gid = f"nfl:{r.game_id}"
        if gid not in games:
            continue
        rows[(gid, r.player_id)] = {"team": r.team, "stats": {c: _v(getattr(r, c)) or 0 for c in STAT_COLS}}
    for r in snaps[snaps.position.isin(OFFENSE)].itertuples():
        gid, pid = f"nfl:{r.game_id}", pfr_to_gsis.get(r.pfr_player_id)
        if gid not in games or not pid or not (_v(r.offense_snaps) or 0) > 0:
            continue
        row = rows.setdefault((gid, pid), {"team": r.team, "stats": {c: 0 for c in STAT_COLS}})
        row["stats"].update({"offense_snaps": _v(r.offense_snaps), "offense_pct": _v(r.offense_pct)})
    out = []
    for (gid, pid), row in rows.items():
        g = games[gid]
        team = f"nfl:{row['team']}"
        s = row["stats"]
        s["rush_rec_tds"] = (s.get("rushing_tds") or 0) + (s.get("receiving_tds") or 0)
        out.append({"game_id": gid, "player_id": f"nfl:{pid}", "team": team,
                    "opp": g["away_team"] if team == g["home_team"] else g["home_team"],
                    "is_home": int(team == g["home_team"]), "starter": None, "dnp": 0, "reason": None,
                    "minutes": None, "stats": s})
    return out


def awaiting_results(con, now: datetime) -> bool:
    """¿Hay partidos ya jugados cuyas estadísticas aún no tenemos? Entonces no se esperan las 6 h de la descarga normal."""
    lo, hi = ((now - timedelta(hours=h)).isoformat(timespec="seconds") for h in (36, 3))
    return con.execute("""SELECT 1 FROM games g WHERE league='nfl' AND start_time BETWEEN ? AND ? AND status != 'canceled'
                          AND NOT EXISTS (SELECT 1 FROM player_games p WHERE p.game_id = g.id) LIMIT 1""", (lo, hi)).fetchone() is not None


def sync_seasons(con, seasons: list[int]) -> dict:
    sched = csv("schedules/games.csv")
    games = parse_games(sched, seasons)
    db.upsert(con, "games", games)
    teams = {t for g in games for t in (g["home_team"], g["away_team"])}
    db.upsert(con, "teams", [{"id": t, "league": "nfl", "abbr": t[4:], "name": None, "logo": None} for t in teams])

    pl = csv("players/players.csv")
    pfr_to_gsis = {r.pfr_id: r.gsis_id for r in pl.itertuples() if isinstance(r.pfr_id, str) and isinstance(r.gsis_id, str)}
    db.upsert(con, "players", [{"id": f"nfl:{r.gsis_id}", "league": "nfl", "name": r.display_name,
                                "position": _v(r.position), "headshot": _v(r.headshot),
                                "espn_id": str(int(r.espn_id)) if _v(r.espn_id) is not None else None,
                                "updated_at": db.now_iso()}
                               for r in pl.itertuples() if isinstance(r.gsis_id, str) and r.position in OFFENSE])
    gmap = {g["id"]: g for g in games}
    result = {"games": len(games)}
    for y in seasons:
        pgs = parse_player_games(csv(f"stats_player/stats_player_week_{y}.csv"), csv(f"snap_counts/snap_counts_{y}.csv"),
                                 pfr_to_gsis, gmap)
        db.upsert(con, "player_games", pgs)
        try:
            inj = csv(f"injuries/injuries_{y}.csv")
            db.upsert(con, "injury_reports", [
                {"league": "nfl", "season": int(r.season), "week": int(r.week), "team": f"nfl:{r.team}",
                 "player_id": f"nfl:{r.gsis_id}", "name": r.full_name, "report_status": _v(r.report_status),
                 "practice_status": _v(r.practice_status), "injury": _v(r.report_primary_injury),
                 "source": "NFL injury report vía nflverse"} for r in inj.itertuples() if r.position in OFFENSE])
            n_inj = len(inj)
        except Exception as e:  # el archivo del año en curso puede no existir aún
            db.log(con, "nflverse injuries", f"{y}: {e}", False)
            n_inj = 0
        result[y] = {"player_games": len(pgs), "injury_rows": n_inj}
    con.commit()
    db.log(con, "nflverse", f"temporadas {seasons}: {result}")
    return result
