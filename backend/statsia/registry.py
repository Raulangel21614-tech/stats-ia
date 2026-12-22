"""MODEL_REGISTRY: versiones inmutables de los modelos y promoción campeón–retador.

- Cada reentrenamiento se guarda como versión nueva en data/models/versions/<id>/ (con su huella sha256) y NO toca
  producción. Los archivos de producción (data/models/nba.json, nfl.json, validation.json) son siempre los del campeón.
- El retador solo se promueve si, evaluado en la MISMA prueba que el campeón:
    * no deja de validar ninguna estadística que el campeón validaba,
    * no empeora el Brier calibrado de ninguna estadística más de TOL (degradación por subgrupo), y
    * no empeora el Brier medio de ninguna liga, y
    * mejora de forma medible: valida más estadísticas o baja el Brier medio de las validadas de una liga.
- Todo cambio queda en el historial del registro y se puede deshacer con rollback().
"""
from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

from . import db

DIR = Path(__file__).resolve().parents[2] / "data" / "models"
FILES = ("nba.json", "nfl.json", "validation.json")
TOL = 0.002        # empeoramiento máximo de Brier admitido en una estadística
MIN_GAIN = 0.0005  # mejora mínima del Brier medio para considerar que el retador es mejor


def _reg_path() -> Path:
    return DIR / "registry.json"


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load() -> dict:
    try:
        return json.loads(_reg_path().read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return {"champion": None, "versions": [], "events": []}


def _save(reg: dict) -> None:
    _reg_path().write_text(json.dumps(reg, ensure_ascii=False, indent=1), encoding="utf-8")


def _event(reg: dict, kind: str, version: str | None, detail: str) -> None:
    reg["events"].append({"at": db.now_iso(), "kind": kind, "version": version, "detail": detail})


def bootstrap() -> dict:
    """Si aún no hay registro, los archivos de producción actuales pasan a ser la versión campeona v0."""
    reg = load()
    if reg["champion"] or not all((DIR / f).exists() for f in FILES):
        return reg
    vid = "v0-" + _sha(DIR / "nba.json")[:8]
    vdir = DIR / "versions" / vid
    vdir.mkdir(parents=True, exist_ok=True)
    for f in FILES:
        shutil.copy2(DIR / f, vdir / f)
    reg["versions"].append({"id": vid, "created_at": db.now_iso(), "status": "champion",
                            "files": {f: _sha(vdir / f) for f in FILES}, "summary": summary(json.load(open(DIR / "validation.json")))})
    reg["champion"] = vid
    _event(reg, "bootstrap", vid, "modelos de producción existentes registrados como campeón")
    _save(reg)
    return reg


def store(artifacts: dict[str, dict], report: dict) -> str:
    """Guarda un retador como versión inmutable (no toca producción). Devuelve su id."""
    reg = load()
    vid = f"v{len(reg['versions'])}-" + hashlib.sha256(json.dumps(artifacts, sort_keys=True).encode()).hexdigest()[:8]
    vdir = DIR / "versions" / vid
    vdir.mkdir(parents=True, exist_ok=True)
    for name, obj in {**artifacts, "validation.json": report}.items():
        (vdir / name).write_text(json.dumps(obj, indent=1), encoding="utf-8")
    reg["versions"].append({"id": vid, "created_at": db.now_iso(), "status": "challenger",
                            "files": {f: _sha(vdir / f) for f in FILES}, "summary": summary(report)})
    _event(reg, "challenger", vid, "nuevo retador entrenado")
    _save(reg)
    return vid


def summary(report: dict) -> dict:
    out = {}
    for lg in ("nba", "nfl"):
        st = (report.get(lg) or {}).get("stats", {})
        out[lg] = {s: {"validated": bool(v.get("validated")), "brier": v["lines"]["model_calibrated"]["brier"],
                       "ece": v.get("ece")} for s, v in st.items()}
    return out


def gate(champion: dict, challenger: dict, min_gain: float = MIN_GAIN) -> tuple[bool, list[str]]:
    """Compara dos informes (validation.json) calculados en la misma prueba. (promover?, motivos)."""
    c, n = summary(champion), summary(challenger)
    bad, gains = [], []
    for lg in ("nba", "nfl"):
        for s, cv in c[lg].items():
            nv = n[lg].get(s)
            if nv is None:
                bad.append(f"{lg}.{s}: el retador no la evalúa")
                continue
            if cv["validated"] and not nv["validated"]:
                bad.append(f"{lg}.{s}: deja de estar validada")
            if nv["brier"] > cv["brier"] + TOL:
                bad.append(f"{lg}.{s}: empeora el Brier {cv['brier']:.4f} → {nv['brier']:.4f}")
    if bad:
        return False, bad
    nval = sum(v["validated"] for lg in n for v in n[lg].values())
    cval = sum(v["validated"] for lg in c for v in c[lg].values())
    if nval > cval:
        gains.append(f"valida {nval} estadísticas (antes {cval})")
    # liga por liga: cada una tiene su modelo, y promediarlas escondía la mejora (o el empeoramiento) de una sola
    for lg in n:
        keys = [s for s, v in n[lg].items() if s in c[lg] and (v["validated"] or c[lg][s]["validated"])]
        if not keys:
            continue
        was, now = (sum(d[lg][s]["brier"] for s in keys) / len(keys) for d in (c, n))
        if was - now >= min_gain:
            gains.append(f"{lg.upper()}: Brier medio {was:.4f} → {now:.4f}")
        elif now - was >= min_gain:
            bad.append(f"{lg.upper()}: empeora el Brier medio {was:.4f} → {now:.4f}")
    if bad:
        return False, bad
    return (True, gains) if gains else (False, ["sin mejora medible: se mantiene el campeón"])


def promote(vid: str, reason: str) -> None:
    reg = load()
    v = next(x for x in reg["versions"] if x["id"] == vid)
    vdir = DIR / "versions" / vid
    for f in FILES:
        if _sha(vdir / f) != v["files"][f]:
            raise RuntimeError(f"{vid}/{f} no coincide con su huella: versión alterada, no se promueve")
    for f in FILES:
        shutil.copy2(vdir / f, DIR / f)
    for x in reg["versions"]:
        if x["id"] == reg["champion"]:
            x["status"] = "retired"
    v["status"] = "champion"
    reg["champion"] = vid
    _event(reg, "promote", vid, reason)
    _save(reg)


def reject(vid: str, reasons: list[str]) -> None:
    reg = load()
    next(x for x in reg["versions"] if x["id"] == vid)["status"] = "rejected"
    _event(reg, "reject", vid, "; ".join(reasons))
    _save(reg)


def rollback(to: str | None = None) -> str:
    """Vuelve al campeón anterior (o a la versión indicada)."""
    reg = load()
    retired = [x for x in reg["versions"] if x["status"] == "retired"]
    target = next((x for x in reg["versions"] if x["id"] == to), None) if to else (retired[-1] if retired else None)
    if not target:
        raise RuntimeError("no hay una versión anterior a la que volver")
    promote(target["id"], f"rollback desde {reg['champion']}")
    reg = load()
    _event(reg, "rollback", target["id"], "restaurado el modelo anterior")
    _save(reg)
    return target["id"]
