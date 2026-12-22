"""Ajuste opcional por el defensor directo (tracking). Sin datos reales no cambia nada: nunca se inventan.

Datos: data/tracking/<liga>_<año>.csv (año del partido) con las columnas player_id, opponent, date, mult.
  - player_id y opponent: los mismos ids que usa la app ("nba:1966", "nba:5", "nfl:KC").
  - date: día del partido en hora de Nueva York (AAAA-MM-DD).
  - mult: cuánto rinde el jugador frente a ese defensor (1.10 = un 10 % más; 0.90 = un 10 % menos). Se limita a 0.85–1.15.
El CSV debe salir solo de información anterior al partido; si no, el backtest haría trampa.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

DATA = Path(__file__).resolve().parents[2] / "data" / "tracking"
LOW, HIGH = 0.85, 1.15
KEYS = ["player_id", "opponent", "date"]


def multiplier(d: pd.DataFrame, league: str) -> pd.Series:
    """Un multiplicador por fila de d (columnas player_id, opp, t); 1.0 donde no hay dato."""
    out = pd.Series(1.0, index=d.index)
    if not any(DATA.glob(f"{league}_*.csv")):
        return out
    day = d.t.dt.tz_convert("America/New_York").dt.strftime("%Y-%m-%d")
    for year in day.str[:4].unique():
        path = DATA / f"{league}_{year}.csv"
        if not path.exists():
            continue
        try:
            known = pd.read_csv(path, dtype={k: str for k in KEYS}).drop_duplicates(KEYS, keep="last").set_index(KEYS)["mult"]
            known = pd.to_numeric(known, errors="coerce")
        except (KeyError, ValueError, OSError) as e:  # archivo mal hecho: se avisa y no se usa
            print(f"tracking: {path.name} no se puede usar ({e})", file=sys.stderr)
            continue
        found = known.reindex(pd.MultiIndex.from_arrays([d.player_id, d.opp, day])).to_numpy()
        out = out.where(pd.isna(found), found)
    return out.clip(LOW, HIGH)
