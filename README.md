# Stats IA · Top 5 jugadores NBA / NFL

Motor estadístico propio que elige cada día los jugadores con la mejor probabilidad de superar una línea.
Plan completo y fuentes: [PLAN.md](PLAN.md).

## Estado

| Etapa | Estado |
|---|---|
| 0. Fuentes y plan | ✅ |
| 1. Datos históricos | ✅ NBA (ESPN) y NFL (nflverse) en `data/history.db` |
| 2. Motor NBA | pendiente |
| 3. Motor NFL | pendiente |
| 4. Backtest y calibración | pendiente |
| 5. Top 5 + cobertura + Kalshi | pendiente |
| 6. App | pendiente |
| 7. Automatización y avisos | pendiente |
| 8. Prueba final con datos reales | pendiente |

## Probar en local (Windows)

```powershell
py -3.12 -m venv $HOME\.venvs\stats-ia
& $HOME\.venvs\stats-ia\Scripts\python -m pip install -r backend\requirements.txt
cd backend
& $HOME\.venvs\stats-ia\Scripts\python -m pytest -q
& $HOME\.venvs\stats-ia\Scripts\python -m statsia.cli sync-nba 2025 2026 2027
& $HOME\.venvs\stats-ia\Scripts\python -m statsia.cli sync-nfl 2023 2024 2025 2026
& $HOME\.venvs\stats-ia\Scripts\python -m statsia.cli summary
```

La descarga se puede repetir: solo pide lo que falta.
El entorno de Python va fuera de OneDrive para no sincronizar miles de archivos.

## Datos

- NBA: ESPN (no oficial). Temporada = año en que termina (2027 = 2026-27). Incluye minutos, titular y motivo cuando un jugador no juega.
- NFL: nflverse (datos abiertos, con atribución). Snaps, targets, carries, intentos, partes de lesiones, línea de cierre, techo y clima.
- Atribución: datos NFL de [nflverse](https://github.com/nflverse/nflverse-data); snaps de Pro Football Reference vía nflverse.
