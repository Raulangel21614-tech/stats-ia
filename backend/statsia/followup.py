"""Seguimiento pasivo: cómo cambia cada candidato durante el día y qué jugadores NBA en duda acabaron jugando.

Solo apunta después de elegir el Top 5; nada de aquí vuelve al motor. `follow` guarda una fila por cambio (con cuántos análisis duró)
y se borra a los 60 días, salvo quien estuvo en el Top 5. `doubts` se conserva: sin él no se puede medir cuánto pesa un compañero en
duda, porque nadie publica los partes antiguos de la NBA."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import db

KEEP_DAYS = 60
SCHEMA = """
CREATE TABLE IF NOT EXISTS follow(day TEXT, player_id TEXT, at TEXT, last_at TEXT, n INT, game_id TEXT, stat TEXT, line INT, p REAL,
  participation REAL, status TEXT, usage REAL, rank INT, reason TEXT, PRIMARY KEY(day, player_id, at));
CREATE TABLE IF NOT EXISTS doubts(game_id TEXT, player_id TEXT, name TEXT, team TEXT, start_time TEXT, first_status TEXT, first_at TEXT,
  status TEXT, status_at TEXT, played INT, minutes REAL, PRIMARY KEY(game_id, player_id));
"""


def _ts(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def _why(old, new: dict) -> str | None:
    """Motivo del cambio, o None si no es relevante."""
    if old is None:
        return "primer análisis como candidato"
    out = []
    if old["status"] != new["status"]:
        out.append(f"estado {old['status']} → {new['status']}")
    if (old["stat"], old["line"]) != (new["stat"], new["line"]):
        out.append(f"línea {old['stat']} {old['line']} → {new['stat']} {new['line']}")
    if abs((old["usage"] or 0) - (new["usage"] or 0)) >= 0.005:
        out.append("bajas de compañeros")
    if abs((old["participation"] or 0) - (new["participation"] or 0)) >= 1:
        out.append(f"participación {old['participation']} → {new['participation']}")
    if abs(old["p"] - new["p"]) >= 0.02:
        out.append(f"probabilidad {old['p']:.0%} → {new['p']:.0%}")
    if (old["rank"] is None) != (new["rank"] is None):
        out.append("sale del Top 5" if new["rank"] is None else "entra en el Top 5")
    return "; ".join(out) or None


def follow(con, day: str, cards: list[dict], top: list[dict], now: datetime) -> None:
    at, ranks = now.isoformat(timespec="seconds"), {c["player_id"]: i for i, c in enumerate(top, 1)}
    last = {r["player_id"]: dict(r) for r in con.execute("SELECT * FROM follow WHERE day = ? ORDER BY at", (day,))}
    for c in cards:
        old = last.get(c["player_id"])
        s = c.get("best") or (old or {}).get("stat")  # quien deja de ser candidato se sigue en la misma estadística
        if s not in c["stats"] or c.get("game_state") not in (None, "pre") or _ts(c["start_time"]) <= now:
            continue
        st = c["stats"][s]
        new = {"stat": s, "line": st["line"], "p": st["p"], "participation": c["participation"].get("value"),
               "status": c["injury"].get("status") or "disponible", "usage": (st.get("math") or {}).get("f_usage"), "rank": ranks.get(c["player_id"])}
        why = _why(old, new)
        if why:
            db.upsert(con, "follow", [{"day": day, "player_id": c["player_id"], "at": at, "last_at": at, "n": 1, "game_id": c["game_id"], **new, "reason": why}])
        else:
            con.execute("UPDATE follow SET n = n + 1, last_at = ? WHERE day = ? AND player_id = ? AND at = ?", (at, day, c["player_id"], old["at"]))
    con.execute("""DELETE FROM follow WHERE day < ? AND NOT EXISTS(
                     SELECT 1 FROM predictions p WHERE p.day = follow.day AND p.player_id = follow.player_id)""",
                ((datetime.fromisoformat(day) - timedelta(days=KEEP_DAYS)).date().isoformat(),))


def doubts(con, games: list[dict], injuries: dict, now: datetime, path: Path) -> None:
    from .today import OUT_STATUSES, PENDING_STATUSES  # aquí: today importa followup
    at = now.isoformat(timespec="seconds")
    if path.exists():  # si la base se reconstruyó, recupera lo ya publicado
        for r in json.loads(path.read_text(encoding="utf-8"))["items"]:
            con.execute(f"INSERT OR IGNORE INTO doubts({','.join(r)}) VALUES({','.join('?' * len(r))})", list(r.values()))
    open_games = {f"nba:{g[side]['id']}": g for g in games for side in ("home", "away")
                  if g["league"] == "nba" and g.get("state") in (None, "pre") and _ts(g["start_time"]) > now}
    # injuries vacío = ESPN no respondió: no se interpreta como que todos se han recuperado
    for r in con.execute("SELECT * FROM doubts WHERE played IS NULL").fetchall() if injuries else []:
        st = (injuries.get(r["player_id"].split(":")[1]) or {}).get("status") or "disponible"
        if _ts(r["start_time"]) > now and st != r["status"]:
            con.execute("UPDATE doubts SET status = ?, status_at = ? WHERE game_id = ? AND player_id = ?", (st, at, r["game_id"], r["player_id"]))
    for espn_id, i in injuries.items():
        if i["status"] not in PENDING_STATUSES and not i.get("gtd"):
            continue
        pid = f"nba:{espn_id}"
        t = con.execute("SELECT pg.team FROM player_games pg JOIN games g ON g.id = pg.game_id WHERE pg.player_id = ? ORDER BY g.start_time DESC LIMIT 1", (pid,)).fetchone()
        g = open_games.get(t["team"]) if t else None
        if g:
            con.execute("INSERT OR IGNORE INTO doubts VALUES(?,?,?,?,?,?,?,?,?,NULL,NULL)",
                        (g["id"], pid, i.get("name"), t["team"], g["start_time"], i["status"], at, i["status"], at))
    # con el acta oficial ya cargada: quien no aparece en ella tampoco jugó
    con.execute("""UPDATE doubts SET
          minutes = (SELECT pg.minutes FROM player_games pg WHERE pg.game_id = doubts.game_id AND pg.player_id = doubts.player_id),
          played = EXISTS(SELECT 1 FROM player_games pg WHERE pg.game_id = doubts.game_id AND pg.player_id = doubts.player_id AND pg.dnp = 0 AND pg.minutes > 0)
        WHERE played IS NULL AND EXISTS(SELECT 1 FROM games g WHERE g.id = doubts.game_id AND g.status = 'final')
          AND EXISTS(SELECT 1 FROM player_games pg WHERE pg.game_id = doubts.game_id)""")
    rows = [dict(r) for r in con.execute("SELECT * FROM doubts ORDER BY start_time, player_id")]
    out = sorted(f"nba:{k}" for k, i in injuries.items() if i["status"] in OUT_STATUSES and not i.get("gtd"))  # bajas firmes, para avisar antes
    tmp = path.with_suffix(".tmp")  # shortcut: el archivo entero en cada ciclo; partirlo por temporada si pasa de 2 MB
    tmp.write_text(json.dumps({"updated_at": at, "out": out, "items": rows}, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def track(con, day: str, cards: list[dict], top: list[dict], games: list[dict], injuries: dict, path: Path, now: datetime | None = None) -> None:
    now = now or datetime.now(timezone.utc)
    con.executescript(SCHEMA)
    follow(con, day, cards, top, now)
    doubts(con, games, injuries, now, path)
    con.commit()
