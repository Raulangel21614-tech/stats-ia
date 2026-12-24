"""Kalshi: solo lectura de la API pública oficial (sin clave). Nunca compra ni apuesta.

El precio de Kalshi NO entra en la probabilidad ni en la selección: solo se muestra al lado, como información.
Un mercado se vincula a una predicción solo si coinciden: jugador, equipo, fecha del partido, rival,
estadística, línea exacta y el mercado está activo.
"""
from __future__ import annotations

import re
import unicodedata
from datetime import date

from .http import SourceError, get_json

API = "https://api.elections.kalshi.com/trade-api/v2"
# serie -> (liga, estadística del motor). Verificado en vivo el 14 dic 2026.
SERIES = {"KXNBAPTS": ("nba", "pts"), "KXNBAREB": ("nba", "reb"), "KXNBAAST": ("nba", "ast"),
          "KXNBA3PT": ("nba", "3pm"), "KXNBAPRA": ("nba", "pra"),
          "KXNFLPASSYDS": ("nfl", "pass_yds"), "KXNFLPASSTDS": ("nfl", "pass_tds"), "KXNFLPASSATT": ("nfl", "pass_att"),
          "KXNFLRSHYDS": ("nfl", "rush_yds"), "KXNFLRSHATT": ("nfl", "rush_att"), "KXNFLRECYDS": ("nfl", "rec_yds"),
          "KXNFLREC": ("nfl", "rec"), "KXNFLTD": ("nfl", "td")}
# abreviatura de nuestras fuentes (ESPN NBA / nflverse NFL) -> abreviatura de Kalshi; el resto coincide
TO_KALSHI = {"nba": {"GS": "GSW", "NO": "NOP", "NY": "NYK", "SA": "SAS", "UTAH": "UTA", "WSH": "WAS"},
             "nfl": {"JAX": "JAC", "LA": "LAR"}}
MAX_SPREAD = 0.101  # con más de 10 centavos entre compra y venta el punto medio no dice nada
MONTHS = {m: i + 1 for i, m in enumerate("JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split())}
_EVENT = re.compile(r"-(\d{2})([A-Z]{3})(\d{2})")


def kalshi_abbr(league: str, abbr: str) -> str:
    return TO_KALSHI[league].get(abbr, abbr)


def norm_name(s: str) -> str:
    s = unicodedata.normalize("NFD", s or "").encode("ascii", "ignore").decode().lower()
    s = re.sub(r"\b(jr|sr|ii|iii|iv|v)\b\.?", "", s)
    return re.sub(r"[^a-z]", "", s)


def event_date(ticker: str) -> date | None:
    m = _EVENT.search(ticker or "")
    if not m or m.group(2) not in MONTHS:
        return None
    return date(2000 + int(m.group(1)), MONTHS[m.group(2)], int(m.group(3)))


def mid_price(m: dict) -> float | None:
    """Probabilidad implícita: punto medio entre compra y venta del Sí. None sin las dos ofertas o si están muy separadas."""
    try:
        bid, ask = float(m["yes_bid_dollars"]), float(m["yes_ask_dollars"])
    except (KeyError, TypeError, ValueError):
        return None
    return round((bid + ask) / 2, 3) if 0 < bid <= ask < 1 and ask - bid <= MAX_SPREAD else None


def parse_market(m: dict, series: str) -> dict | None:
    """Mercado de Kalshi -> campos verificables. None si no es un mercado 'jugador: X+'."""
    league, stat = SERIES[series]
    title = m.get("title") or ""
    if ":" not in title or m.get("strike_type") != "greater" or m.get("floor_strike") is None:
        return None
    ev = m.get("event_ticker") or ""
    teams = ev.split("-")[1][7:] if ev.count("-") >= 1 and len(ev.split("-")[1]) > 7 else ""
    code = m["ticker"].split("-")[2] if m["ticker"].count("-") >= 3 else ""
    return {"ticker": m["ticker"], "event_ticker": ev, "series": series, "league": league, "stat": stat,
            "player_name": title.split(":")[0].strip(), "team_code": code, "event_teams": teams,
            "game_date": event_date(ev), "line": int(round(float(m["floor_strike"]) + 0.5)),  # 19.5 -> "20+"
            "status": m.get("status"), "title": title, "close_time": m.get("close_time"),
            "price": (mid := mid_price(m)), "ask": float(m["yes_ask_dollars"]) if mid is not None else None}


def open_markets(series_list=None) -> tuple[list[dict], list[str]]:
    """Todos los mercados abiertos de las series soportadas. Devuelve (mercados, errores)."""
    out, errors = [], []
    for s in series_list or SERIES:
        cursor = None
        try:
            while True:
                params = {"series_ticker": s, "status": "open", "limit": 1000}
                if cursor:
                    params["cursor"] = cursor
                data = get_json(f"{API}/markets", params)
                out += [p for p in (parse_market(m, s) for m in data.get("markets", [])) if p]
                cursor = data.get("cursor")
                if not cursor or not data.get("markets"):
                    break
        except SourceError as e:
            errors.append(f"{s}: {e}")
    return out, errors


def event_url(series: str, event_ticker: str, title: str) -> str:
    """Página exacta del evento (formato comprobado en Parley): /markets/{serie}/{texto}/{evento}."""
    plain = unicodedata.normalize("NFD", title).encode("ascii", "ignore").decode().lower()
    slug = re.sub(r"[^a-z0-9]+", "-", plain).strip("-")[:80] or "evento"
    return f"https://kalshi.com/markets/{series.lower()}/{slug}/{event_ticker.lower()}"


def match(markets: list[dict], *, league: str, stat: str, player_name: str, team_abbr: str, opp_abbr: str,
          game_date: date, line: int) -> dict:
    """Busca el mercado exacto. Devuelve {"found": bool, "reason": ..., "market": ..., "url": ...}."""
    me, them = kalshi_abbr(league, team_abbr), kalshi_abbr(league, opp_abbr)
    cands = [m for m in markets if m["league"] == league and m["stat"] == stat
             and norm_name(m["player_name"]) == norm_name(player_name)]
    if not cands:
        return {"found": False, "reason": "Kalshi no tiene mercado de este jugador y estadística"}
    cands = [m for m in cands if m["game_date"] == game_date and {me, them} == _teams(m["event_teams"], me, them)]
    if not cands:
        return {"found": False, "reason": "Hay mercado del jugador, pero no para este partido o fecha"}
    cands = [m for m in cands if m["team_code"].startswith(me)]
    if not cands:
        return {"found": False, "reason": "El equipo del mercado no coincide con el del jugador"}
    exact = [m for m in cands if m["line"] == line]
    if not exact:
        return {"found": False, "reason": f"Kalshi no ofrece la línea {line}+ para este jugador",
                "lines": sorted({m["line"] for m in cands})}
    m = exact[0]
    if m["status"] != "active":
        return {"found": False, "reason": f"Mercado no activo ({m['status']})", "market": m}
    return {"found": True, "market": m, "url": event_url(m["series"], m["event_ticker"], m["title"])}


def _teams(event_teams: str, a: str, b: str) -> set:
    """'GSWMEM' -> {'GSW','MEM'} si se puede partir con las dos abreviaturas esperadas."""
    if event_teams in (a + b, b + a):
        return {a, b}
    return set()
