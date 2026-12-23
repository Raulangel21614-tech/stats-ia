"""NBA desde ESPN (JSON público, no oficial: puede cambiar sin aviso).

Endpoints verificados el 14 dic 2026:
  /basketball/nba/scoreboard?dates=YYYYMMDD   partidos del día
  /basketball/nba/summary?event=ID            box score por jugador (minutos, titular, motivo de no jugar)
Temporada ESPN = año en que termina (2025 = 2024-25).
"""
from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

from . import db
from .http import SourceError, get_json

BASE = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba"
SEASON_TYPES = {2: "regular", 3: "playoffs", 5: "playin"}  # 1 pretemporada y 4 All-Star se ignoran
NBA_TEAM_IDS = set(range(1, 31))  # las selecciones del All-Star usan otros ids

# Columnas ESPN -> claves cortas del motor
KEYMAP = {"minutes": "min", "points": "pts", "fieldGoalsMade": "fgm", "fieldGoalsAttempted": "fga",
          "threePointFieldGoalsMade": "3pm", "threePointFieldGoalsAttempted": "3pa", "freeThrowsMade": "ftm",
          "freeThrowsAttempted": "fta", "rebounds": "reb", "totalRebounds": "reb", "assists": "ast",
          "turnovers": "tov", "totalTurnovers": "tov", "steals": "stl", "blocks": "blk",
          "offensiveRebounds": "oreb", "defensiveRebounds": "dreb", "fouls": "pf", "plusMinus": "pm"}


def num(v) -> float | None:
    s = str(v).strip() if v is not None else ""
    if s in ("", "--", "-"):
        return None
    if re.fullmatch(r"\d+:\d{2}", s):  # "18:34"
        m, sec = s.split(":")
        return round(int(m) + int(sec) / 60, 2)
    try:
        return float(s.replace("+", ""))
    except ValueError:
        return None


def parse_stats(keys: list[str], values: list) -> dict:
    """['fieldGoalsMade-fieldGoalsAttempted'] + ['6-16'] -> {'fgm': 6, 'fga': 16}."""
    out = {}
    for k, v in zip(keys, values):
        ks = k.split("-")
        vs = str(v).split("-") if len(ks) > 1 else [v]
        for kk, vv in zip(ks, vs):
            if kk in KEYMAP:
                out[KEYMAP[kk]] = num(vv)
    if all(out.get(k) is not None for k in ("pts", "reb", "ast")):
        out["pra"] = out["pts"] + out["reb"] + out["ast"]
    return out


def parse_scoreboard(data: dict) -> tuple[list[dict], list[dict]]:
    games, teams = [], {}
    for ev in data.get("events", []):
        season = ev.get("season") or {}
        stype = SEASON_TYPES.get(season.get("type"))
        comp = (ev.get("competitions") or [{}])[0]
        sides = {}
        for c in comp.get("competitors", []):
            t = c.get("team") or {}
            sides[c.get("homeAway")] = (t, num(c.get("score")))
        if not stype or len(sides) != 2 or not all(int(s[0].get("id", 0)) in NBA_TEAM_IDS for s in sides.values()):
            continue
        for t, _ in sides.values():
            teams[t["id"]] = {"id": f"nba:{t['id']}", "league": "nba", "abbr": t.get("abbreviation"),
                              "name": t.get("displayName"), "logo": t.get("logo")}
        st = (comp.get("status") or {}).get("type") or {}
        status = "final" if st.get("state") == "post" else "in_progress" if st.get("state") == "in" else "scheduled"
        if "POSTPONED" in st.get("name", "") or "CANCEL" in st.get("name", ""):
            status = "canceled"
        final = status in ("final", "in_progress")
        (h, hs), (a, as_) = sides["home"], sides["away"]
        games.append({"id": f"nba:{ev['id']}", "league": "nba", "season": season.get("year"), "season_type": stype,
                      "week": None, "start_time": ev.get("date"), "status": status,
                      "home_team": f"nba:{h['id']}", "away_team": f"nba:{a['id']}",
                      "home_score": int(hs) if final and hs is not None else None,
                      "away_score": int(as_) if final and as_ is not None else None,
                      "venue": (comp.get("venue") or {}).get("fullName"), "neutral": int(bool(comp.get("neutralSite"))),
                      "espn_id": ev["id"], "source": "ESPN scoreboard", "updated_at": db.now_iso()})
    return games, list(teams.values())


def parse_summary(game: dict, data: dict) -> tuple[list[dict], list[dict], list[dict]]:
    """(player_games, team_games, players) de un partido terminado."""
    box = data.get("boxscore") or {}
    opp = {game["home_team"]: game["away_team"], game["away_team"]: game["home_team"]}
    pgs, players = [], []
    for block in box.get("players", []):
        team = f"nba:{(block.get('team') or {}).get('id')}"
        for cat in block.get("statistics", [])[:1]:  # NBA trae una sola categoría
            for a in cat.get("athletes", []):
                ath = a.get("athlete") or {}
                if not ath.get("id"):
                    continue
                stats = parse_stats(cat.get("keys") or [], a.get("stats") or [])
                dnp = bool(a.get("didNotPlay")) or not stats or not stats.get("min")
                pid = f"nba:{ath['id']}"
                pgs.append({"game_id": game["id"], "player_id": pid, "team": team, "opp": opp.get(team),
                            "is_home": int(team == game["home_team"]), "starter": int(bool(a.get("starter"))),
                            "dnp": int(dnp), "reason": a.get("reason") if dnp else None,
                            "minutes": None if dnp else stats.get("min"), "stats": stats})
                players.append({"id": pid, "league": "nba", "name": ath.get("displayName"),
                                "position": (ath.get("position") or {}).get("abbreviation"),
                                "headshot": (ath.get("headshot") or {}).get("href"), "espn_id": ath["id"],
                                "updated_at": db.now_iso()})
    tgs = []
    for tb in box.get("teams", []):
        team = f"nba:{(tb.get('team') or {}).get('id')}"
        st = parse_stats([s.get("name", "") for s in tb.get("statistics", [])],
                         [s.get("displayValue") for s in tb.get("statistics", [])])
        home = team == game["home_team"]
        tgs.append({"game_id": game["id"], "team": team, "opp": opp.get(team), "is_home": int(home),
                    "pts_for": game["home_score"] if home else game["away_score"],
                    "pts_against": game["away_score"] if home else game["home_score"], "stats": st})
    return pgs, tgs, players


def season_days(season: int, today: date) -> list[date]:
    start, end = date(season - 1, 10, 1), min(date(season, 6, 30), today)
    return [start + timedelta(d) for d in range((end - start).days + 1)]


def sync_season(con, season: int, today: date | None = None, workers: int = 4) -> dict:
    """Descarga calendario + box scores que falten. Reanudable: no repite lo ya cargado."""
    today = today or date.today()
    days = season_days(season, today)
    known = {r[0] for r in con.execute("SELECT DISTINCT substr(start_time,1,10) FROM games "
                                       "WHERE league='nba' AND season=? AND status='final'", (season,))}

    def fetch_day(d):
        try:
            return parse_scoreboard(get_json(f"{BASE}/scoreboard", {"dates": d.strftime("%Y%m%d"), "limit": 100})), None
        except SourceError as e:
            return ([], []), f"{d}: {e}"

    # Días pasados ya completos no se vuelven a pedir; los de los últimos 2 días sí (horas UTC).
    # shortcut: un día con un partido aplazado y otro final cuenta como completo; suficiente para el histórico.
    # Tampoco está completo un día pasado con partidos aún "programados": la fecha UTC de los nocturnos es la del día siguiente, y
    # tras una parada de más de 2 días ese hueco se quedaba para siempre.
    stuck = {r[0] for r in con.execute("SELECT DISTINCT date(start_time, '-5 hours') FROM games WHERE league='nba' AND season=? "
                                       "AND status IN ('scheduled', 'in_progress')", (season,))}
    todo = [d for d in days if d.isoformat() not in known or d.isoformat() in stuck or d >= today - timedelta(2)]
    day_failed = 0
    with ThreadPoolExecutor(workers) as ex:
        for (games, teams), err in ex.map(fetch_day, todo):
            if err:
                day_failed += 1
                db.log(con, "espn nba scoreboard", err, False)
            db.upsert(con, "teams", teams)
            for g in games:  # no pisar box_loaded de partidos ya cargados
                old = con.execute("SELECT box_loaded FROM games WHERE id=?", (g["id"],)).fetchone()
                g["box_loaded"] = old[0] if old and g["status"] == "final" else 0
            db.upsert(con, "games", games)
    con.commit()

    pending = [dict(r) for r in con.execute("SELECT * FROM games WHERE league='nba' AND season=? AND status='final' "
                                            "AND box_loaded=0", (season,))]

    def fetch_box(g):
        try:
            return g, parse_summary(g, get_json(f"{BASE}/summary", {"event": g["espn_id"]})), None
        except SourceError as e:
            return g, None, str(e)

    loaded = failed = 0
    with ThreadPoolExecutor(workers) as ex:
        for g, res, err in ex.map(fetch_box, pending):
            if res is None or not res[0]:
                failed += 1
                db.log(con, "espn nba summary", f"{g['id']}: {err or 'sin box score'}", False)
                continue
            pgs, tgs, players = res
            db.upsert(con, "players", players)
            db.upsert(con, "player_games", pgs)
            db.upsert(con, "team_games", tgs)
            con.execute("UPDATE games SET box_loaded=1 WHERE id=?", (g["id"],))
            loaded += 1
            if loaded % 50 == 0:
                con.commit()
    con.commit()
    db.log(con, "espn nba", f"temporada {season}: {loaded} box scores nuevos, {failed} fallidos")
    return {"season": season, "days": len(todo), "days_failed": day_failed, "box_loaded": loaded, "box_failed": failed}
