# Stats IA · Top 5 jugadores NBA / NFL

Motor estadístico propio que elige cada día los jugadores con la mejor probabilidad de superar una línea.
Plan completo y fuentes: [PLAN.md](PLAN.md).

## Estado

Todas las etapas terminadas y probadas con datos reales del 14-12-2026 (13 pruebas automáticas en verde).

| Etapa | Resultado |
|---|---|
| Datos | NBA 2024-25 a hoy (ESPN), NFL 2023 a hoy (nflverse) |
| Motor NBA | 5 de 5 estadísticas validadas en una temporada no vista (error de calibración ≤ 1,3 %) |
| Motor NFL | 8 de 8 validadas; intentos de pase y touchdown con umbrales más permisivos (`NFL_RELAXED` en `validation.py`) |
| Top 5 + cobertura + Kalshi | enlace y precio (solo informativo) si coinciden jugador, equipo, fecha, estadística y línea |
| Historial | inmutable: cada versión queda guardada, también en git (`data/log/predictions.jsonl`) |
| App | instalable en el teléfono (PWA), sin zoom, modo oscuro, 5 secciones |
| Automatización | GitHub Actions sin pausas: analiza todo el mercado una y otra vez (cada 10 s o en cuanto acaba el análisis anterior); la app se refresca cada 10 s, validación semanal, avisos ntfy |

Detalle de la validación: [docs/BACKTEST.md](docs/BACKTEST.md).

## Puesta en marcha (una sola vez)

1. Crear en GitHub el repositorio **público** `stats-ia` (Pages y los datos en `raw.githubusercontent` lo necesitan) y subir este código.
2. En el repositorio: *Settings → Pages → Source: GitHub Actions*.
3. *Actions → Ciclo → Run workflow* (la primera vez descarga las temporadas; tarda un rato).
4. Abrir `https://raulangel21614-tech.github.io/stats-ia/` en el teléfono y *Añadir a pantalla de inicio*.
5. Avisos: instalar la app gratuita **ntfy** y suscribirse a los temas que aparecen en *Ajustes* de la app.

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

## Límites conocidos

- ESPN es una fuente no oficial; si falla, la app lo dice ("fuente con fallo") y no inventa datos.
- Los minutos proyectados son una estimación del modelo, nunca un dato oficial.
- NFL: el clima solo se conoce al cerrar el partido (nflverse); para partidos futuros no se usa.
- Fotos y logos de ESPN: solo uso personal.
- La app nunca compra ni apuesta; los precios de Kalshi no se usan para calcular probabilidades.
- El zoom está bloqueado a petición; quien necesite letra más grande puede usar el tamaño de texto del sistema.
