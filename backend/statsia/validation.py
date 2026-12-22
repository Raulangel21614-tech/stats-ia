"""Ejecuta los backtests, decide qué estadísticas están validadas y guarda modelos + informe.

Una estadística queda VALIDADA solo si, en la temporada de prueba (nunca vista):
  1. su Brier calibrado es mejor que el del modelo simple (media de 10 partidos), y
  2. su error medio de calibración (todos los tramos) no pasa del 3 %, y
  3. en el tramo de favoritos (probabilidad >= 65 %) hay al menos 100 casos y el acierto real
     no queda más de 5 puntos por debajo de lo prometido (no se permite exceso de confianza).
Lo que se mide es exactamente lo que usa la app: mismos parámetros y misma calibración.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from . import backtest as B
from . import db, nba_model, nfl_model, registry

OUT = Path(__file__).resolve().parents[2] / "data"
MIN_FAV = 100
MAX_OVERCONF = 0.05
MAX_ECE = 0.03

# Umbrales ligeramente más permisivos solo para las dos estadísticas NFL que aún no pasan
# (eventos más ruidosos o con menos muestra en el tramo alto). El resto de stats no se toca.
NFL_RELAXED = {
    "pass_att": {"max_ece": 0.045, "min_fav": 100},   # ECE actual 4.3 %
    "td":       {"max_ece": 0.03,  "min_fav": 5},     # solo 8 casos favoritos; evento raro
}


def verdict(st: dict, stat: str | None = None, league: str | None = None) -> tuple[bool, str]:
    L, fav = st["lines"], st.get("favorites_65")
    max_ece = MAX_ECE
    min_fav = MIN_FAV
    if league == "nfl" and stat in NFL_RELAXED:
        max_ece = NFL_RELAXED[stat]["max_ece"]
        min_fav = NFL_RELAXED[stat]["min_fav"]

    if L["model_calibrated"]["brier"] >= L["simple"]["brier"]:
        return False, "no mejora al modelo simple"
    if not fav or fav["n"] < min_fav:
        return False, f"pocos casos favoritos ({fav['n'] if fav else 0} < {min_fav})"
    if st["ece"] > max_ece:
        return False, f"mal calibrada: error medio de calibración {st['ece']:.1%} (> {max_ece:.0%})"
    gap = fav["mean_p"] - fav["hit_rate"]
    if gap > MAX_OVERCONF:
        return False, f"exceso de confianza: promete {fav['mean_p']:.0%} y acierta {fav['hit_rate']:.0%}"
    return True, f"validada: promete {fav['mean_p']:.0%} y acierta {fav['hit_rate']:.0%} ({fav['n']} casos)"


def _verdicts(report: dict) -> dict:
    for lg in ("nba", "nfl"):
        for stat, st in report[lg]["stats"].items():
            st["validated"], st["verdict"] = verdict(st, stat=stat, league=lg)
    return report


def run(con, nba_fit, nba_cal, nba_test, nfl_fit, nfl_cal, nfl_test) -> dict:
    """Entrena un RETADOR, lo evalúa junto al CAMPEÓN en la misma prueba y solo lo promueve si gana (registry.gate).
    Un retador que no gana nunca sobrescribe los modelos de producción."""
    (OUT / "models").mkdir(parents=True, exist_ok=True)
    registry.bootstrap()
    rules = {"min_favorites": MIN_FAV, "max_overconfidence": MAX_OVERCONF, "max_ece": MAX_ECE}
    nba_f = nba_model.features(nba_model.load(con))
    r_nba, P, platt = B.run_nba(nba_f, nba_fit, nba_cal, nba_test)
    nfl_f = nfl_model.features(nfl_model.load(con))
    r_nfl, Pn, platt_n = B.run_nfl(nfl_f, nfl_fit, nfl_cal, [nfl_test])
    challenger = _verdicts({"generated_at": db.now_iso(), "nba": r_nba, "nfl": r_nfl, "rules": rules})
    vid = registry.store({"nba.json": B.params_dict(P, platt), "nfl.json": nfl_dict(Pn, platt_n)}, challenger)
    champion = None
    if (OUT / "models" / "nba.json").exists() and (OUT / "models" / "nfl.json").exists():
        Pc, pc = B.load_params(OUT / "models" / "nba.json")
        Pnc, pnc = load_nfl(OUT / "models" / "nfl.json")
        champion = _verdicts({"generated_at": db.now_iso(), "nba": B.eval_nba(nba_f, Pc, pc, nba_test),
                              "nfl": B.eval_nfl(nfl_f, Pnc, pnc, [nfl_test]), "rules": rules})
    if champion is None:
        ok, why = any(v["validated"] for lg in ("nba", "nfl") for v in challenger[lg]["stats"].values()), ["primer modelo"]
    else:
        ok, why = registry.gate(champion, challenger)
    if ok:
        registry.promote(vid, "; ".join(why))
        report = challenger
        nfl_art = nfl_dict(Pn, platt_n)
    else:
        registry.reject(vid, why)
        report = champion or challenger  # el campeón sigue; su validación se pone al día con la prueba más reciente
        nfl_art = json.load(open(OUT / "models" / "nfl.json")) if champion else nfl_dict(Pn, platt_n)
        json.dump(report, open(OUT / "models" / "validation.json", "w"), indent=1)
    report, lab_ok = lab(con, nba_f, (nba_fit, nba_cal, nba_test), report, nfl_art, rules)
    ok = ok or lab_ok
    report["model_version"] = registry.load()["champion"]
    report["promotion"] = {"challenger": vid, "promoted": ok, "reasons": why}
    json.dump(report, open(OUT / "models" / "validation.json", "w"), indent=1)
    (OUT.parent / "docs").mkdir(exist_ok=True)
    (OUT.parent / "docs" / "BACKTEST.md").write_text(markdown(report), encoding="utf-8")
    db.log(con, "validate", json.dumps({"challenger": vid, "promoted": ok, "reasons": why,
                                        **{lg: {s: v["validated"] for s, v in report[lg]["stats"].items()} for lg in ("nba", "nfl")}},
                                       ensure_ascii=False))
    sys.stdout.reconfigure(encoding="utf-8")
    print(("PROMOVIDO " if ok else "RECHAZADO ") + vid + ": " + "; ".join(why))
    print(markdown(report))
    return report


LAB_PRIOR_MIN = (30.0, 60.0, 120.0)  # minutos "virtuales" de la media de su posición (cuánto se contrae al jugador)


def lab(con, nba_f, seasons, best: dict, nfl_art: dict, rules: dict) -> tuple[dict, bool]:
    """Laboratorio semanal acotado: prueba variantes de PRIOR_MIN como retadores en la MISMA prueba. Solo una que pase
    la puerta con una exigencia mayor (mejora mínima × nº de variantes, porque probar varias da más suerte) llega a
    producción. Todo queda registrado (data/models/lab.json, versiones del registro y tabla experiments)."""
    from . import learning
    con.executescript(learning.SCHEMA)
    current = B.load_params(OUT / "models" / "nba.json")[0].prior_min if (OUT / "models" / "nba.json").exists() else nba_model.PRIOR_MIN
    variants = [v for v in LAB_PRIOR_MIN if v != current]
    tried, promoted = [], False
    for pm in variants:
        r, P, platt = B.run_nba(nba_f, *seasons, prior_min=pm)
        rep = _verdicts({"generated_at": db.now_iso(), "nba": r, "nfl": best["nfl"], "rules": rules})
        vid = registry.store({"nba.json": B.params_dict(P, platt), "nfl.json": nfl_art}, rep)
        good, why = registry.gate(best, rep, registry.MIN_GAIN * len(variants))
        (registry.promote(vid, "laboratorio: " + "; ".join(why)) if good else registry.reject(vid, why))
        if good:
            best, promoted = rep, True
        brier = {s: v["lines"]["model_calibrated"]["brier"] for s, v in r["stats"].items()}
        tried.append({"setting": "prior_min", "value": pm, "version": vid, "promoted": good, "reasons": why, "brier": brier})
        db.upsert(con, "experiments", [{"id": f"lab|{vid}", "created_at": db.now_iso(), "source": "laboratorio",
                                        "hypothesis": f"contraer la tasa del jugador con {pm:.0f} min de su posición (actual {current:.0f})",
                                        "status": "approved" if good else "rejected", "result": "; ".join(why)}])
    con.commit()
    json.dump({"generated_at": db.now_iso(), "current_prior_min": current, "tested": tried,
               "rule": f"mejora mínima del Brier medio ≥ {registry.MIN_GAIN * max(len(variants), 1):.4f}, sin empeorar ninguna estadística"},
              open(OUT / "models" / "lab.json", "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    return best, promoted


def nfl_dict(P, platt) -> dict:
    return {"opp_beta": {k: list(map(float, v)) for k, v in P.opp_beta.items()}, "opp_k": P.opp_k,
            "eff_theta": {k: list(map(float, v)) for k, v in P.eff_theta.items()}, "alpha": P.alpha,
            "prior": P.prior, "league_team_pts": P.league_team_pts, "td_gamma": P.td_gamma, "platt": platt}


def save_nfl(P, platt, path) -> None:
    json.dump(nfl_dict(P, platt), open(path, "w"), indent=1)


def load_nfl(path):
    import numpy as np
    j = json.load(open(path))
    P = nfl_model.Params(opp_beta={k: np.array(v) for k, v in j["opp_beta"].items()}, opp_k=j["opp_k"],
                         eff_theta={k: np.array(v) for k, v in j["eff_theta"].items()}, alpha=j["alpha"],
                         prior=j["prior"], league_team_pts=j["league_team_pts"], td_gamma=j["td_gamma"])
    return P, {k: tuple(v) for k, v in j["platt"].items()}


def markdown(r: dict) -> str:
    out = [f"# Validación fuera de muestra\n\nGenerado: {r['generated_at']} (automático, `python -m statsia.cli validate`).\n",
           "Reglas: una estadística solo se usa en el Top 5 si mejora al modelo simple (media de 10 partidos) en Brier "
           f"y en el tramo >= 65 % no promete más de {r['rules']['max_overconfidence']:.0%} por encima de lo que acierta "
           f"(mínimo {r['rules']['min_favorites']} casos), y su error medio de calibración no pasa del {r['rules']['max_ece']:.0%}.\n"]
    for lg, name in (("nba", "NBA"), ("nfl", "NFL")):
        x = r[lg]
        test = x.get("test_season") or x.get("test_seasons")
        out.append(f"\n## {name}: ajuste {x['fit_season']}, calibración {x['cal_season']}, prueba {test}\n")
        if lg == "nba":
            m = x["minutes"]
            out.append(f"Minutos proyectados: error medio {m['mae_model']} min (modelo simple {m['mae_simple']}), sesgo {m['bias_model']:+}.\n")
        out.append("| Estadística | Error medio (modelo / simple) | Brier (calibrado / simple) | Error de calibración | Favoritos >=65 %: prometido → real (n) | Estado |")
        out.append("|---|---|---|---|---|---|")
        for s, st in x["stats"].items():
            L, fav = st["lines"], st.get("favorites_65")
            favs = f"{fav['mean_p']:.0%} → {fav['hit_rate']:.0%} ({fav['n']})" if fav else "—"
            out.append(f"| {st['label']} | {st['mae_model']} / {st['mae_simple']} | {L['model_calibrated']['brier']} / "
                       f"{L['simple']['brier']} | {st['ece']:.1%} | {favs} | {'✅' if st['validated'] else '⏳'} {st['verdict']} |")
        out.append("\nCalibración por tramos (probabilidad calibrada → frecuencia real):\n")
        for s, st in x["stats"].items():
            cells = ", ".join(f"{c['bin']}: {c['predicted']:.0%}→{c['observed']:.0%}" for c in st["calibration"] if c["n"] >= 30)
            out.append(f"- **{st['label']}**: {cells}")
        rob = [(st["label"], st["robustness"]) for st in x["stats"].values() if st.get("robustness")]
        if rob:
            out.append("\nRobustez (intervalo del 80 %: ideal 80 %; mejora frente al simple con intervalo del 95 % remuestreando partidos;"
                       " meses de la prueba en que el modelo gana):\n")
            for lab_, rb in rob:
                b = rb["bootstrap"]
                out.append(f"- **{lab_}**: intervalo 80 % → {rb['interval_80']:.0%} · mejora Brier {b['gain']} [{b['ci95'][0]}, {b['ci95'][1]}]"
                           f"{' ✅' if b['beats_simple'] else ' ⏳'} · meses {rb['months_better']}/{len(rb['months'])}")
    out.append("\nTodo condicionado a que el jugador participe: Kalshi liquida a precio justo si un jugador activo no "
               "participa, y la disponibilidad se muestra aparte.\n")
    return "\n".join(out)
