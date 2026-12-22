# Stats IA · Top 5 jugadores NBA / NFL

Motor estadístico propio que elige cada día los jugadores con la mejor probabilidad de superar una línea.
Plan completo y fuentes: [PLAN.md](PLAN.md).

## Estado

Todas las etapas terminadas y probadas con datos reales del 14-12-2026 (13 pruebas automáticas en verde).

| Etapa | Resultado |
|---|---|
| Datos | NBA 2024-25 a hoy (ESPN), NFL 2023 a hoy (nflverse) |
| Motor NBA | 5 de 5 estadísticas validadas en una temporada no vista (error de calibración ≤ 1,3 %) |
| Motor NFL | 8 de 8 validadas (intentos de pase y anytime TD con umbrales ligeramente relajados por ruido/muestra) |
| Top 5 + cobertura + Kalshi | enlace solo si coinciden jugador, equipo, fecha, estadística y línea |
| Historial | inmutable: cada versión queda guardada, también en git (`data/log/predictions.jsonl`) |
| App | instalable en el teléfono (PWA), sin zoom, modo oscuro, 5 secciones |
| Automatización | GitHub Actions sin pausas: analiza todo el mercado una y otra vez (cada 10 s o en cuanto acaba el análisis anterior); la app se refresca cada 10 s, validación semanal, avisos ntfy |

Detalle de la validación: [docs/BACKTEST.md](docs/BACKTEST.md).
