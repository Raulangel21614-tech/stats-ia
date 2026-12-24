"""ESPN en vivo (NBA y NFL): calendario del día, plantillas, lesiones y box score en directo.
JSON público no oficial: puede cambiar sin aviso. Kalshi usa ESPN como fuente de liquidación de estos mercados.
"""
from __future__ import annotations

import re
from datetime import date

from .http import get_json

BASE = "https://site.api.espn.com/apis/site/v2/sports"
PATH = {"nba": "basketball/nba", "nfl": "football/nfl"}
# ESPN NFL -> nflverse (el resto coincide)
NFL_ABBR = {"WSH": "WAS", "LAR": "LA"}


def scoreboard(league: str, day: date) -> list[dict]:
    data = get_json(f"{BASE}/{PATH[league]}/scoreboard", {"dates": day.strftime("%Y%m%d"), "limit": 100})
    out = []
    for ev in data.get("events", []):
        comp = (ev.get("competitions") or [{}])[0]
        st = (comp.get("status") or {}).get("type") or {}
        sides = {c.get("homeAway"): c for c in comp.get("competitors", [])}
        if len(sides) != 2:
            continue
        out.append({"espn_id": ev["id"], "start_time": ev.get("date"), "state": st.get("state"),
                    "detail": st.get("shortDetail") or st.get("detail"), "name": st.get("name", ""),
                    "home": _team(sides["home"]), "away": _team(sides["away"]),
                    "clock": (comp.get("status") or {}).get("displayClock"),
                    "period": (comp.get("status") or {}).get("period")})
    return out


def _team(c: dict) -> dict:
    t = c.get("team") or {}
    return {"id": t.get("id"), "abbr": t.get("abbreviation"), "name": t.get("displayName"), "logo": t.get("logo"),
            "color": f"#{t['color']}" if t.get("color") else None,
            "score": c.get("score")}


def roster(league: str, team_id: str) -> list[dict]:
    data = get_json(f"{BASE}/{PATH[league]}/teams/{team_id}/roster")
    groups = data.get("athletes", [])
    # NFL: el grupo de reserva mezcla lesionados de larga duración con bajas de esta semana; solo los primeros llevan "ir"
    flat = [{**a, "ir": g.get("position") == "injuredReserveOrOut" and any(i.get("status") == "Injured Reserve" for i in a.get("injuries") or [])}
            for g in groups for a in g.get("items", [])] if groups and "items" in groups[0] else groups
    return [{"espn_id": a["id"], "name": a.get("displayName"), "jersey": a.get("jersey"),
             "position": (a.get("position") or {}).get("abbreviation"),
             "headshot": (a.get("headshot") or {}).get("href"),
             "status": (a.get("status") or {}).get("name"), "ir": a.get("ir", False)} for a in flat if a.get("id")]


def injuries(league: str) -> dict[str, dict]:
    """espn_id -> {status, detail, date}. Estados ESPN: Out, Day-To-Day, Questionable, Doubtful, Injured Reserve..."""
    data = get_json(f"{BASE}/{PATH[league]}/injuries")
    out = {}
    for team in data.get("injuries", []):
        for i in team.get("injuries", []):
            ath = i.get("athlete") or {}
            pid = next((m.group(1) for l in ath.get("links", []) or []
                        if (m := re.search(r"/id/(\d+)", l.get("href", "")))), None)
            if pid:
                out[pid] = {"status": i.get("status"), "detail": i.get("shortComment") or i.get("longComment") or "",
                            "date": i.get("date"), "name": ath.get("displayName"),
                            # "se decide a última hora": a veces acompaña a un "Out" que aún no es firme
                            "gtd": ((i.get("details") or {}).get("fantasyStatus") or {}).get("abbreviation") == "GTD"}
    return out


def live_box(league: str, espn_id: str) -> dict[str, dict]:
    """espn_id del jugador -> estadísticas actuales del partido (en directo o final)."""
    from .nba import parse_stats
    data = get_json(f"{BASE}/{PATH[league]}/summary", {"event": espn_id})
    out: dict[str, dict] = {}
    for block in (data.get("boxscore") or {}).get("players", []):
        for cat in block.get("statistics", []):
            for a in cat.get("athletes", []):
                pid = (a.get("athlete") or {}).get("id")
                if not pid or not a.get("stats"):
                    continue
                row = out.setdefault(pid, {})
                if league == "nba":
                    row.update(parse_stats(cat.get("keys") or [], a["stats"]))
                else:
                    row.update(_nfl_stats(cat.get("name"), cat.get("keys") or [], a["stats"]))
    for row in out.values():
        if league == "nfl":
            row["rush_rec_tds"] = row.get("rushing_tds", 0) + row.get("receiving_tds", 0)
    return out


_NFL_KEYS = {("passing", "passingYards"): "passing_yards", ("passing", "passingTouchdowns"): "passing_tds",
             ("passing", "completions/passingAttempts"): "completions/attempts",
             ("rushing", "rushingAttempts"): "carries", ("rushing", "rushingYards"): "rushing_yards",
             ("rushing", "rushingTouchdowns"): "rushing_tds", ("receiving", "receptions"): "receptions",
             ("receiving", "receivingYards"): "receiving_yards", ("receiving", "receivingTouchdowns"): "receiving_tds",
             ("receiving", "receivingTargets"): "targets"}


def _nfl_stats(cat: str, keys: list[str], values: list) -> dict:
    out = {}
    for k, v in zip(keys, values):
        name = _NFL_KEYS.get((cat, k))
        if name == "completions/attempts":
            parts = str(v).split("/")
            if len(parts) == 2:
                out["completions"], out["attempts"] = float(parts[0]), float(parts[1])
        elif name:
            try:
                out[name] = float(str(v).replace(",", ""))
            except ValueError:
                pass
    return out


def depth_chart(season: int, team_id: str) -> dict[str, list[str]]:
    """NFL: orden de la plantilla ofensiva (posición -> ids ESPN, el primero es el titular)."""
    data = get_json(f"https://sports.core.api.espn.com/v2/sports/football/leagues/nfl/seasons/{season}/teams/{team_id}/depthcharts")
    for it in data.get("items", []):
        pos = it.get("positions") or {}
        if "qb" in pos:
            return {p: [a["athlete"]["$ref"].split("/athletes/")[1].split("?")[0] for a in v.get("athletes", [])]
                    for p, v in pos.items() if p in ("qb", "rb", "wr", "te", "fb")}
    return {}
