"""Ciclo automático (corre sin pausas en GitHub Actions; aquí se decide si toca trabajar).

Frecuencia: análisis continuo de todo el mercado; un ciclo empieza en cuanto pasan 10 s desde el anterior (en la
práctica, nada más acabar el anterior, porque un análisis completo tarda más de 10 s).
  - primer ciclo del día (hora del Este): análisis completo con descarga de datos NFL.
Cada ciclo que trabaja recalcula TODO (lesiones, plantillas, minutos, probabilidades), así que un cambio de
lesión o de alineación se refleja en el siguiente ciclo y la selección afectada se sustituye con su motivo.
Notificaciones (ntfy.sh, tres temas independientes; cada uno se activa o desactiva por separado en el móvil).
"""
from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime, timedelta, timezone

from . import db, espn, history, learning, monitor, nba, nfl, today
from .http import SourceError, session

STATE = today.OUT / "state.json"
TOPICS = {"top5": "Top 5 del día", "changes": "Cambios y lesiones", "final": "Verificación final"}


def _state() -> dict:
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return {}


def due(state: dict, now: datetime, force: bool = False) -> tuple[bool, str]:
    if force or not state.get("last_run"):
        return True, "primer ciclo"
    last = datetime.fromisoformat(state["last_run"])
    if today.datetime.now(today.ET).date().isoformat() != state.get("day"):
        return True, "nuevo día: análisis completo"
    if now - last >= timedelta(seconds=10):
        return True, "análisis continuo (cada 10 s o al acabar el anterior)"
    return False, "no toca todavía"


def injury_fingerprint() -> str | None:
    """Huella del parte de lesiones (solo jugador y estado): cambia en cuanto ESPN cambia un estado."""
    try:
        sig = {lg: sorted((k, v["status"] or "") for k, v in espn.injuries(lg).items()) for lg in ("nba", "nfl")}
    except Exception:
        return None  # sin respuesta: no se dispara nada, el ciclo normal sigue
    return hashlib.sha1(json.dumps(sig).encode()).hexdigest()


def run(con, force: bool = False) -> dict:
    now = datetime.now(timezone.utc)
    st = _state()
    ok, why = due(st, now, force or os.environ.get("STATSIA_FORCE") == "1")
    inj = injury_fingerprint()
    if not ok and inj and st.get("injuries") and inj != st["injuries"]:
        ok, why = True, "cambio en el parte de lesiones"
    if not ok:
        return {"skipped": why}
    if inj:
        st["injuries"] = inj
    day = today.et_today()
    new_day = st.get("day") != day.isoformat()
    log = {"reason": why}
    try:
        log["nba_sync"] = nba.sync_season(con, today.season_of("nba", day), workers=4)
    except SourceError as e:
        log["nba_sync"] = f"error: {e}"
    last_nfl = st.get("nfl_sync")
    if new_day or not last_nfl or now - datetime.fromisoformat(last_nfl) >= timedelta(hours=6):
        try:
            s = today.season_of("nfl", day)
            log["nfl_sync"] = nfl.sync_seasons(con, [s])
            st["nfl_sync"] = now.isoformat()
        except (SourceError, Exception) as e:  # nflverse puede fallar sin romper el ciclo: se usa lo que hay
            log["nfl_sync"] = f"error: {e}"
    log["settled"] = history.settle(con)
    try:  # aprender de los resultados oficiales ya liquidados (errores, memoria por jugador, patrones)
        log["learning"] = learning.run(con)
    except Exception as e:
        log["learning"] = f"error: {e}"
    result = today.run(con, day)
    log["live"] = len(history.live(result)["rows"])
    history.build(con)
    st.update({"last_run": now.isoformat(), "day": day.isoformat(),
               "starts": sorted({g["start_time"].replace("Z", "+00:00") for g in result["games"] if g.get("start_time")})})
    log["notifications"] = notify(result, st, new_day)
    STATE.write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8")
    try:  # indicadores reales del cerebro (brain.json): estado, modelos, aprendizaje, error, deriva e integridad
        log["brain"] = monitor.build(con)
    except Exception as e:
        log["brain"] = f"error: {e}"
    log.update({"top": [(c["name"], c["stat"], c["pick"]["line"], c["pick"]["p"]) for c in result["top"]],
                "coverage": result["coverage"], "events": result["events"]})
    db.log(con, "cycle", json.dumps({k: log[k] for k in ("reason", "settled")}, ensure_ascii=False))
    return log


# ----------------------------------------------------------------------------- notificaciones
def _send(topic_key: str, title: str, body: str, url: str | None = None) -> bool:
    prefix = os.environ.get("NTFY_PREFIX")
    if not prefix:
        return False  # sin configurar: no se envía nada
    headers = {"Title": title.encode("utf-8"), "Tags": "basketball"}
    if url:
        headers["Click"] = url
    try:
        r = session().post(f"https://ntfy.sh/{prefix}-{topic_key}", data=body.encode("utf-8"), headers=headers, timeout=15)
        return r.status_code < 300
    except Exception:
        return False


def notify(result: dict, st: dict, new_day: bool) -> list[str]:
    sent = st.setdefault("sent", {})
    day = result["day"]
    if sent.get("day") != day:
        sent.clear()
        sent["day"] = day
    app = os.environ.get("STATSIA_APP_URL")
    out = []
    top = result["top"]
    if top and not sent.get("top5"):
        body = "\n".join(f"{i}. {c['name']} · {c['stat_label']} {c['pick']['line']}+ · {c['pick']['p']:.0%}"
                         for i, c in enumerate(_labels(top), 1))
        if _send("top5", f"Top {len(top)} del día", body, app):
            sent["top5"] = True
            out.append("top5")
    for e in result["events"]:
        if e["type"] == "replaced" or (e["type"] == "update" and "línea" in e["reason"]):
            if _send("changes", f"Cambio: {e['player']}", f"{e['stat']} {e['line']}+ — {e['reason']}", app):
                out.append(f"change:{e['key']}")
    now = datetime.now(timezone.utc)
    for c in top:
        start = datetime.fromisoformat(c["start_time"].replace("Z", "+00:00"))
        key = f"final:{c['player_id']}:{c['stat']}"
        if timedelta(0) <= start - now <= timedelta(minutes=20) and not sent.get(key):
            avail = {"available": "disponible", "pending": "en duda"}.get(c["availability"], c["availability"])
            body = (f"{c['name']} ({avail}) · {c['pick']['line']}+ · {c['pick']['p']:.0%} · "
                    f"{c['participation']['label'].lower()}: {c['participation'].get('value')}")
            if _send("final", f"Verificación final: {c['name']}", body, app):
                sent[key] = True
                out.append(key)
    return out


def _labels(cards):
    from .nba_model import LABEL as NBA
    from .nfl_model import LABEL as NFL
    return [{**c, "stat_label": (NBA if c["league"] == "nba" else NFL)[c["stat"]]} for c in cards]
