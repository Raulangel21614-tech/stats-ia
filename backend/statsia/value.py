"""Vista "Con valor": jugadas de todos los analizados cuya probabilidad supera lo que cuesta comprarlas, comisión incluida.

No es otro motor: la probabilidad y la línea ya vienen decididas y el precio nunca las cambia. Si ninguna compensa, la lista
queda vacía (no se rellena). Cada jugada mostrada se apunta la primera vez y se comprueba con el resultado oficial."""
from __future__ import annotations

from datetime import datetime, timezone

from . import critic, db

MIN_NET = 0.02  # por debajo, un movimiento normal del precio borra la ventaja
SHOW = 5
SCHEMA = """CREATE TABLE IF NOT EXISTS value_log(key TEXT PRIMARY KEY, day TEXT, league TEXT, game_id TEXT, player_id TEXT, stat TEXT,
  line INT, p REAL, ask REAL, fee REAL, net REAL, price_at TEXT, start_time TEXT, seen_at TEXT, model_version TEXT, result TEXT);"""


def cost(ask: float) -> float:
    """Lo que se paga por contrato: precio de compra más la comisión de Kalshi, 7 % de p·(1-p), sin su redondeo al centavo."""
    return ask + 0.07 * ask * (1 - ask)


def picks(cards: list[dict], failed_sources: set[str] | None = None) -> list[dict]:
    """La mejor de cada jugador, por ventaja neta. Mismas exigencias que el Top 5: disponible, línea válida y crítico."""
    from .today import level  # aquí: today importa value
    now, out = datetime.now(timezone.utc), []
    for c in cards:
        if c.get("game_state") not in (None, "pre") or datetime.fromisoformat(c["start_time"].replace("Z", "+00:00")) <= now:
            continue
        for s, st in c["stats"].items():
            ask = st["kalshi"].get("ask")
            if not st["candidate"] or not st["kalshi"]["found"] or ask is None or st["p"] - cost(ask) < MIN_NET:
                continue
            # los últimos partidos de la tarjeta son de su estadística principal: para otra no sirven de contraste
            v = {**c, "stat": s, "pick": st, "level": level(st["p"], c["quality"], c["availability"]), "detail": c.get("detail") if s == c.get("best") else None}
            if v["level"] == "Baja" or critic.review(v, failed_sources)["action"] == "REJECT":
                continue
            out.append({**{k: x for k, x in v.items() if k not in ("detail", "stats", "pregame")}, "ask": ask, "net": round(st["p"] - cost(ask), 4),
                        "pregame": {"lineup": (c.get("pregame") or {}).get("lineup")}})
    out.sort(key=lambda v: -v["net"])
    seen: set[str] = set()
    return [v for v in out if not (v["player_id"] in seen or seen.add(v["player_id"]))][:SHOW]


def track(con, day: str, shown: list[dict], version: str | None, price_at: str | None = None) -> dict:
    """Apunta las mostradas (tal como estaban la primera vez) y liquida las terminadas. Devuelve qué habrían dejado a ese precio."""
    from .history import _official  # aquí: history importa today
    con.executescript(SCHEMA)
    for v in shown:
        con.execute("INSERT OR IGNORE INTO value_log VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,NULL)", (
            f"{day}|{v['player_id']}|{v['stat']}|{v['pick']['line']}", day, v["league"], v["game_id"], v["player_id"], v["stat"], v["pick"]["line"],
            v["pick"]["p"], v["ask"], round(cost(v["ask"]) - v["ask"], 4), v["net"], price_at, v["start_time"], db.now_iso(), version))
    for r in con.execute("SELECT * FROM value_log WHERE result IS NULL").fetchall():
        end = _official(con, r["league"], r["stat"], r["game_id"], r["player_id"])
        if end is not None:
            con.execute("UPDATE value_log SET result = ? WHERE key = ?", ("void" if end[0] is None else "won" if end[0] >= r["line"] else "lost", r["key"]))
    con.commit()
    done = con.execute("SELECT ask, fee, result = 'won' AS y FROM value_log WHERE result IN ('won', 'lost')").fetchall()
    paid = sum(r["ask"] + r["fee"] for r in done)
    return {"n": len(done), "pending": con.execute("SELECT COUNT(*) FROM value_log WHERE result IS NULL").fetchone()[0],
            "won": sum(r["y"] for r in done), "return": round(sum(r["y"] for r in done) / paid - 1, 4) if done else None}
