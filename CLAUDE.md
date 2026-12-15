# Stats IA

- Directiva maestra (28 módulos): `docs/STATS_IA_BRAIN.yaml`. Progreso y matriz de implementación: `docs/IMPLEMENTATION.md`.
- Prioridad nº 1: el análisis (motor de probabilidades). Lo visual nunca altera ni inventa datos; la pestaña Trabajo solo muestra datos reales en curso.
- Nunca usar precios de Kalshi para calcular probabilidades. Nunca borrar fallos ni cambiar predicciones pasadas.
- Tests: `cd backend && python -m pytest -q` (deben pasar antes y después de cada cambio).
- Un modelo nuevo solo entra en producción si gana al campeón en la misma prueba (`statsia/registry.py`).
