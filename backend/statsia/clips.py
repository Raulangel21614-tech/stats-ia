"""Clips reales de ESPN para la pestaña Trabajo: las jugadas destacadas que ESPN publica de cada partido (vídeo HD con
su sonido). Un clip se asigna a un jugador solo si el titular lo nombra con nombre y apellido Y el partido es de su
equipo. Además se publica un "reel" con las jugadas más recientes de la NBA y la NFL alternadas, que la app reproduce
cuando el jugador analizado no tiene clips propios (cada clip lleva el titular de ESPN, que dice de quién es).
Se refresca como mucho cada 30 min; los partidos ya leídos se guardan en clips.json y no se vuelven a pedir.
"""
from __future__ import annotations

import json
import re
import unicodedata
from datetime import datetime, timedelta

from . import espn, today
from .http import SourceError, get_json

CLIPS = today.OUT / "clips.json"
DAYS = {"nba": 10, "nfl": 21}  # partidos recientes que se miran
EVERY = timedelta(minutes=30)
PER_PLAYER = 4
SUFFIX = re.compile(r"\s+(jr\.?|sr\.?|ii|iii|iv|v)$")


def _plain(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9 ]+", " ", s).strip()


def matches(name: str, headline: str) -> bool:
    """El titular nombra al jugador (nombre y apellido; el sufijo Jr./III es opcional), como palabras completas."""
    full = _plain(name)
    base = SUFFIX.sub("", full)
    text = f" {_plain(headline)} "
    return f" {full} " in text or f" {base} " in text


def _videos(league: str, eid: str) -> list[dict]:
    d = get_json(f"{espn.BASE}/{espn.PATH[league]}/summary", {"event": eid})
    out = []
    for v in d.get("videos") or []:
        src = (v.get("links") or {}).get("source") or {}
        mp4 = (src.get("HD") or {}).get("href") or src.get("href")
        if not mp4 or not v.get("headline"):
            continue
        out.append({"t": v["headline"], "mp4": mp4, "v": ((src.get("HLS") or {}).get("9x16") or {}).get("href"),
                    "img": v.get("thumbnail"), "s": v.get("duration")})
    return out


def refresh(players: list[dict], now: datetime) -> dict:
    try:
        old = json.loads(CLIPS.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        old = {}
    if old.get("updated_at") and now - datetime.fromisoformat(old["updated_at"]) < EVERY:
        return {"skipped": "reciente"}
    seen, events = old.get("events", {}), {}
    for lg, n in DAYS.items():
        for k in range(n):
            try:
                games = espn.scoreboard(lg, today.et_today() - timedelta(days=k))
            except SourceError:
                continue
            for g in games:
                if g["state"] != "post":
                    continue
                eid = f"{lg}:{g['espn_id']}"
                if eid not in seen:
                    teams = {g["home"]["abbr"], g["away"]["abbr"]}
                    teams |= {espn.NFL_ABBR.get(t, t) for t in teams} if lg == "nfl" else set()
                    try:
                        seen[eid] = {"date": g["start_time"], "teams": sorted(t for t in teams if t), "videos": _videos(lg, g["espn_id"])}
                    except SourceError:
                        continue
                events[eid] = seen[eid]
    by = {}
    for p in players:
        found = [{**v, "date": e["date"]} for eid, e in events.items()
                 if eid.startswith(p["league"] + ":") and p["team"]["abbr"] in e["teams"]
                 for v in e["videos"] if matches(p["name"], v["t"])]
        if found:
            by[p["player_id"]] = sorted(found, key=lambda v: v["date"], reverse=True)[:PER_PLAYER]
    latest = {lg: sorted(({**v, "date": e["date"]} for eid, e in events.items() if eid.startswith(lg + ":") for v in e["videos"]),
                         key=lambda v: v["date"], reverse=True)[:30] for lg in DAYS}
    reel = [v for pair in zip(latest["nba"], latest["nfl"]) for v in pair] or latest["nba"] or latest["nfl"]  # NBA y NFL alternados
    CLIPS.write_text(json.dumps({"updated_at": now.isoformat(), "events": events, "players": by, "reel": reel}, ensure_ascii=False), encoding="utf-8")
    return {"partidos": len(events), "jugadores_con_clips": len(by), "reel": len(reel)}
