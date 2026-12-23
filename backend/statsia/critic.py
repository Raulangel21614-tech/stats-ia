"""CRITIC_ENGINE: revisa cada candidato al Top 5 antes de publicarlo y busca pruebas en su contra.

Acciones: APPROVE (se publica), FLAG_UNCERTAINTY (se publica marcado y por detrás de los aprobados), REJECT (no entra).
Todo se decide con datos reales de la tarjeta (proyección, validación, últimos partidos, fuentes); si falta la
evidencia, se dice. Nunca se fuerza una selección para llenar el Top 5.
"""
from __future__ import annotations

MIN_GAMES = {"nba": 15, "nfl": 6}
MAX_P = 0.95           # más de esto en deportes es casi siempre exceso de confianza
MIN_HIT_RATE = 0.5     # si el modelo da ≥ 65 % pero el jugador superó la línea en menos de la mitad de sus últimos partidos
P_HIGH = 0.75           # confianza alta


def min_frac(league: str, p: float, quality: str | None) -> float:
    """Línea mínima respecto a la proyección, para no dar líneas regaladas. En la NBA una jugada de confianza alta puede bajar al
    70 %: medido en 2026 y 2027, el Top 5 acierta 82-83 % en vez de 79 % y sin que su precio suba más que el acierto."""
    return 0.70 if league == "nba" and p >= P_HIGH and quality == "Alta" else 0.75


ROLE_CHANGE = 0.25     # minutos proyectados ±25 % respecto a sus últimos partidos = cambio de rol
OOD_FACTOR = 1.5       # proyección por encima de 1,5 × su mejor partido reciente = fuera de lo visto


def review(c: dict, failed_sources: set[str] | None = None) -> dict:
    """c: tarjeta con c["pick"] (estadística elegida). Devuelve {"action", "checks": [...]}."""
    pk, lg, checks = c["pick"], c["league"], []

    def check(name: str, ok: bool, level: str, detail: str):
        checks.append({"name": name, "ok": ok, "level": "ok" if ok else level, "detail": detail})

    check("disponibilidad", c.get("availability") == "available", "reject", f"estado: {c.get('availability')}")
    check("validación", bool(pk.get("validated")), "reject", pk.get("validation") or "modelo no validado")
    check("calidad de datos", c.get("quality") != "Baja", "reject", f"calidad {c.get('quality')}")
    check("muestra", (c.get("games_used") or 0) >= MIN_GAMES[lg], "flag",
          f"{c.get('games_used')} partidos (mínimo {MIN_GAMES[lg]})")
    check("proyección posible", pk["proj"] >= 0 and 0 <= pk["p"] <= 1, "reject", f"proy {pk['proj']}, p {pk['p']}")
    check("exceso de confianza", pk["p"] <= MAX_P, "flag", f"p {pk['p']:.0%}")
    check("línea no regalada", pk["line"] >= min_frac(lg, pk["p"], c.get("quality")) * pk["proj"], "reject", f"línea {pk['line']} vs proyección {pk['proj']}")
    last = (c.get("detail") or {}).get("last10") or []
    vals = [g["value"] for g in last if g.get("value") is not None]
    if len(vals) >= 5:
        rate = sum(v >= pk["line"] for v in vals) / len(vals)
        check("historial del jugador", rate >= MIN_HIT_RATE, "flag",
              f"superó {pk['line']}+ en {sum(v >= pk['line'] for v in vals)} de {len(vals)} partidos recientes")
        check("dentro de lo visto", pk["proj"] <= OOD_FACTOR * max(max(vals), 1), "flag",
              f"proyección {pk['proj']} vs su máximo reciente {max(vals)}")
    else:
        check("historial del jugador", False, "flag", "menos de 5 partidos recientes para contrastar")
    mins = [g["minutes"] for g in last if g.get("minutes") is not None]
    part = (c.get("participation") or {}).get("value")
    if lg == "nba" and part and len(mins) >= 5:
        avg = sum(mins) / len(mins)
        check("rol estable", abs(part - avg) <= ROLE_CHANGE * max(avg, 1), "flag",
              f"minutos proyectados {part:.0f} vs {avg:.0f} de media reciente")
    bad = sorted(s for s in (failed_sources or set()) if c["team"]["abbr"] in s or "lesiones" in s.lower())
    check("fuentes al día", not bad, "flag", "fallaron: " + ", ".join(bad) if bad else "todas las fuentes respondieron")
    action = ("REJECT" if any(x["level"] == "reject" for x in checks)
              else "FLAG_UNCERTAINTY" if any(x["level"] == "flag" for x in checks) else "APPROVE")
    return {"action": action, "checks": checks}
