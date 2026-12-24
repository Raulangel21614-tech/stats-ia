"""Comparación oculta de tres formas de elegir un trío. Solo apunta: nada de aquí vuelve al motor ni sale en pantalla.

  actual  las tres de más probabilidad del Top 5
  precio  las tres que más dan por lo que cuestan (probabilidad / coste con comisión)
  facil   las tres de más probabilidad con líneas desde el 60 % de la proyección

Las tres se guardan a la vez, una sola vez por turno, en la media hora antes de su primer partido. Lo guardado no se cambia: después
solo se le añade el resultado. La probabilidad conjunta es el producto: medido en 2026 y 2027, dos jugadas del mismo partido no salen
juntas más ni menos que las de partidos distintos (correlación +0,03 y -0,02, ambas compatibles con cero). `same` cuenta las parejas
del mismo partido y `same_team` las del mismo equipo, para volver a medirlo con lo real."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from math import prod
from pathlib import Path

from . import critic, db
from .value import cost

MODELS = ("actual", "precio", "facil")
EASY = 0.60
SCHEMA = """CREATE TABLE IF NOT EXISTS trios(day TEXT, slot TEXT, model TEXT, at TEXT, version TEXT, p REAL, same INT, same_team INT, cost REAL, legs TEXT,
  results TEXT, result TEXT, PRIMARY KEY(day, slot, model));"""


def _ts(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def slots(games: list[dict]) -> list[list[dict]]:
    """Turnos como en la app (una hora o menos desde el primero), con los ya empezados para que el turno no cambie a medias."""
    out: list[list[dict]] = []
    for g in sorted((g for g in games if g.get("start_time")), key=lambda g: _ts(g["start_time"])):
        if out and _ts(g["start_time"]) - _ts(out[-1][0]["start_time"]) <= timedelta(hours=1):
            out[-1].append(g)
        else:
            out.append([g])
    return out


def _leg(c: dict, s: str, line: int, p: float, ask: float | None) -> dict:
    return {"player_id": c["player_id"], "name": c["name"], "team": c["team"]["abbr"], "league": c["league"], "game_id": c["game_id"], "stat": s, "line": line, "p": p, "ask": ask}


def _valid(c: dict, s: str, pick: dict, failed: set[str]) -> bool:
    """Las mismas razones de rechazo que el Top 5, menos la de línea fácil, que es justo lo que se compara."""
    v = {**c, "pick": pick, "detail": c.get("detail") if s == c.get("best") else None}
    return all(x["level"] != "reject" or x["name"] == "línea no regalada" for x in critic.review(v, failed)["checks"])


def choose(cards: list[dict], top: list[dict], failed: set[str], ask_for) -> dict[str, list[dict]]:
    """cards y top: solo los del turno, sin empezar. ask_for(c, stat, line) -> precio de compra, o None si Kalshi no la tiene."""
    from .today import P_MIN  # aquí: today importa trios
    price, easy = [], []
    for c in cards:
        for s, st in c["stats"].items():
            if st["candidate"] and st["kalshi"].get("ask") and _valid(c, s, st, failed):
                price.append(_leg(c, s, st["line"], st["p"], st["kalshi"]["ask"]))
            ok = [(L, p) for L, p in st["lines"].items() if L in st["kalshi_lines"] and p >= P_MIN and L >= EASY * st["proj"]]
            high = [x for x in ok if c["quality"] == "Alta" and x[1] >= critic.P_HIGH]
            if ok:
                L, p = max(high or ok)
                if _valid(c, s, {**st, "line": L, "p": p}, failed):
                    easy.append(_leg(c, s, L, p, None))

    def three(legs, key):
        seen: set[str] = set()
        best = [x for x in sorted(legs, key=key, reverse=True) if not (x["player_id"] in seen or seen.add(x["player_id"]))][:3]
        return best if len(best) == 3 else []  # sin tres válidas no hay trío: no se rellena

    out = {"actual": three([_leg(c, c["stat"], c["pick"]["line"], c["pick"]["p"], c["pick"]["kalshi"].get("ask")) for c in top], lambda x: x["p"]),
           "precio": three(price, lambda x: x["p"] / cost(x["ask"])),
           "facil": three(easy, lambda x: x["p"])}
    by_id = {c["player_id"]: c for c in cards}
    for x in out["facil"]:
        x["ask"] = ask_for(by_id[x["player_id"]], x["stat"], x["line"])
    return out


def _settle(con) -> None:
    from .history import _official  # aquí: history importa today
    for r in con.execute("SELECT * FROM trios WHERE result IS NULL").fetchall():
        res = []
        for x in json.loads(r["legs"]):
            end = _official(con, x["league"], x["stat"], x["game_id"], x["player_id"])
            res.append(None if end is None else "void" if end[0] is None else "won" if end[0] >= x["line"] else "lost")
        if None not in res:
            con.execute("UPDATE trios SET results = ?, result = ? WHERE day = ? AND slot = ? AND model = ?",
                        (json.dumps(res), "lost" if "lost" in res else "void" if "void" in res else "won", r["day"], r["slot"], r["model"]))


def summary(rows: list[dict]) -> dict:
    """Por modelo, solo con los turnos en que los tres tenían trío y ya se resolvieron: así se comparan en los mismos partidos."""
    by: dict = {}
    for r in rows:
        if r["result"] in ("won", "lost"):
            by.setdefault((r["day"], r["slot"]), {})[r["model"]] = r
    full = [g for g in by.values() if len(g) == len(MODELS)]
    out = {"days": len({g["actual"]["day"] for g in full}), "slots": len(full)}
    for m in MODELS if full else ():
        rs = [g[m] for g in full]
        paid = [r for r in rs if r["cost"]]
        out[m] = {"won": sum(r["result"] == "won" for r in rs), "expected": round(sum(r["p"] for r in rs), 2), "priced": len(paid),
                  "return": round(sum((r["result"] == "won") / r["cost"] for r in paid) / len(paid) - 1, 4) if paid else None}  # misma cantidad en cada trío
    return out


def track(con, day: str, cards: list[dict], top: list[dict], games: list[dict], failed: set[str], ask_for, version: str | None,
          path: Path, now: datetime | None = None) -> None:
    now = now or datetime.now(timezone.utc)
    con.executescript(SCHEMA)
    if path.exists():  # si la base se reconstruyó, recupera lo ya publicado
        for r in json.loads(path.read_text(encoding="utf-8"))["items"]:
            r = {**r, "legs": json.dumps(r["legs"], ensure_ascii=False), "results": r["results"] and json.dumps(r["results"])}
            con.execute(f"INSERT OR IGNORE INTO trios({','.join(r)}) VALUES({','.join('?' * len(r))})", list(r.values()))
    for g in slots(games):
        start, ids = _ts(g[0]["start_time"]), {x["id"] for x in g}
        if not start - timedelta(minutes=30) <= now < start or con.execute("SELECT 1 FROM trios WHERE day = ? AND slot = ?", (day, g[0]["start_time"])).fetchone():
            continue
        mine = lambda l: [c for c in l if c["game_id"] in ids and c.get("game_state") in (None, "pre")]  # noqa: E731
        for m, legs in choose(mine(cards), mine(top), failed, ask_for).items():
            asks, pairs = [x["ask"] for x in legs], [(a, b) for i, a in enumerate(legs) for b in legs[i + 1:]]
            con.execute("INSERT INTO trios VALUES(?,?,?,?,?,?,?,?,?,?,NULL,?)", (
                day, g[0]["start_time"], m, now.isoformat(timespec="seconds"), version, round(prod(x["p"] for x in legs), 4) if legs else None,
                sum(a["game_id"] == b["game_id"] for a, b in pairs), sum((a["league"], a["team"]) == (b["league"], b["team"]) for a, b in pairs),
                round(prod(cost(a) for a in asks), 4) if legs and all(asks) else None,  # estimado: Kalshi puede cobrar otra cosa por el combo
                json.dumps(legs, ensure_ascii=False), None if legs else "none"))
    _settle(con)
    con.commit()
    rows = [{**dict(r), "legs": json.loads(r["legs"]), "results": r["results"] and json.loads(r["results"])}
            for r in con.execute("SELECT * FROM trios ORDER BY day, slot, model")]
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"summary": summary(rows), "items": rows}, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)
