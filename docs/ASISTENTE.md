# Asistente de Stats IA — etapa 1 (16 dic 2026)

Punto de restauración: etiqueta git `restore-asistente-2026-12-16` (antes de cualquier cambio).
Decisión del usuario: el Asistente va en Stats IA y **sin IA de pago** (sin claves ni costes). Entiende las preguntas con
reglas propias; todos los números salen de los datos del servidor o de fórmulas que se pueden repetir.

## 1. Qué existía (auditoría)

| Sistema | Dónde | Estado |
|---|---|---|
| Datos reales NBA/NFL (ESPN, nflverse) | `backend/statsia/espn.py`, `nba.py`, `nfl.py` | funciona |
| Motor NBA: binomial negativa + Gauss–Hermite, minutos, rival, ritmo, uso | `nba_model.py` | funciona, validado |
| Motor NFL: oportunidades × rendimiento, TD Poisson | `nfl_model.py` | funciona |
| Calibración Platt + prudencia aprendida de resultados reales | `today.py`, `learning.py` | funciona (desde hoy) |
| Backtest cronológico fuera de muestra (Brier, log loss, MAE, RMSE, ECE, cobertura, bootstrap, mensual) | `backtest.py`, `validation.py` | funciona, cada lunes |
| Campeón–aspirante y laboratorio semanal | `registry.py`, `validation.py` | funciona |
| Historial inalterable + integridad | `history.py`, `data/log/predictions.jsonl` | funciona |
| Monte Carlo 20 000 en el teléfono (pestaña Trabajo) | `web/work.js` | funciona |
| Kalshi solo para localizar el mercado (su precio no se usa) | `kalshi.py` | funciona |
| SQL | SQLite `history.db` en el servidor | funciona (el teléfono lee JSON, no SQL) |

Lo que faltaba: un lugar para hacer preguntas; un segundo motor independiente para contrastar; un validador visible
por respuesta. No había MLB, fútbol ni fútbol universitario (siguen sin existir; ver §5).

## 2. Qué se añadió

| Pieza | Archivo | Qué hace |
|---|---|---|
| Pestaña **Asistente** (8.ª pestaña) | `web/assistant.js`, `index.html`, `app.css` | chat, texto, micrófono (Web Speech si el navegador lo trae), español/inglés según la pregunta, memoria de la conversación, consultas recientes, pasos de proceso, fotos y logos, gráfica de partidos, tablas, fuentes y hora de los datos |
| Comprensión de la pregunta | `assistant-core.js` `parse` | jugador (nombre completo o apellido; si hay varios, pregunta cuál), estadística, línea («más de 24.5» = 25+), intención (jugador, comparar, Top 5, partidos, bajas, historial, equipo), seguimiento («¿y rebotes?», «¿y 30?», «¿por qué?») |
| Motor A | el modelo del servidor (el mismo del Top 5, Trabajo e Historial) | línea analizada: número oficial; otra línea: **10 000 simulaciones Monte Carlo** con semilla fija + la misma calibración y prudencia |
| Motor B (independiente) | `motorB` | solo forma reciente: binomial negativa por momentos (o Poisson); yardas: normal. No se mezcla con A; si difieren ≥ 15 puntos, la fiabilidad baja |
| Validador independiente | `analyze` | identidad, rival y fecha, partido no empezado, disponibilidad, datos < 6 h, muestra (≥ 10 partidos), simulación reproduce al servidor, estadística validada, A y B coinciden. Si falla algo grave, **no da predicción** y dice por qué |
| Detección de anomalías | `anomalies` | partidos con menos de la mitad de los minutos habituales o a más de 2,5 desviaciones |
| Incertidumbre | rango del 80 % (P10–P90) de la simulación y nivel de fiabilidad Alta/Media/Baja |
| Mercado separado | la fila Kalshi solo enlaza al mercado; el precio no se usa |

Cerebro central compartido: el Asistente no tiene modelo propio de probabilidad; usa los parámetros que publica el
servidor (`players.json → stats[s].math`), los mismos que usan Inicio, Trabajo e Historial. No hay motores contradictorios.

## 3. Pruebas hechas (reales)

- `node web/assistant.test.mjs` (también en GitHub Actions «Pruebas»): comprensión, memoria, ambigüedad, otro deporte,
  Monte Carlo reproducible, Motor B (Poisson media 10 → 54,2 %), validador (partido empezado o baja → sin predicción),
  y con los datos reales publicados: **200 de 200 cálculos del servidor reproducidos** dentro de la tolerancia.
- `pytest`: 37 de 37 (el motor del servidor no cambió).
- Navegador (vista de teléfono 375×812): SGA 30+ (54 %, 9/9 comprobaciones), «¿y rebotes?», «¿y 8+?», «George puntos»
  (pregunta cuál de los tres George), pregunta en inglés, comparación, Top 5, bajas de Boston, Real Madrid (responde
  que no hay datos de fútbol), historial (11 acertadas / 8 perdidas), partidos, y la ficha completa sigue igual.

## 4. Statz.ai — qué se comprobó

- Páginas: `statz.ai` (200, fútbol: probabilidades de victoria/empate y goles proyectados, sin nombrar modelos) y el caso
  de Sipod (200: LLM con *function calling* sobre SQL seguro y RAG con índice vectorial; es lo que dice el proveedor).
  `methodology/football`, `nba/about`, `chatgpt-claude` y **los términos de uso** devolvieron 403 a la lectura automática.
- Servidores MCP `statz.ai/nba/mcp`, `/nfl/mcp`, `/mcp`: **activos, sin clave**, transporte HTTP de MCP 2025-06-18,
  límite 1200 peticiones. Herramientas: NBA 12 (`get_player`, `get_player_game_log`, `get_player_projections`,
  `get_injuries`, `get_games`, `get_standings`…), NFL 11 (`get_player_projections`, `get_upcoming_games`, `get_injuries`…),
  fútbol 10 (`get_upcoming_fixtures`, `get_top_projections`, `get_player_stat_leaders`, `get_active_streaks`…).
- **No se integraron**: no se pudieron leer sus términos de uso. Stats IA funciona entero sin Statz.

## 5. Qué falta y qué necesita

| Pendiente | Qué hace falta |
|---|---|
| MLB, fútbol y fútbol universitario | datos reales (MLB Stats API es gratis; fútbol necesita una fuente con permiso) y modelos propios (Poisson/Dixon-Coles/Elo para fútbol) validados con temporadas pasadas antes de mostrarse. Es un proyecto aparte |
| Preguntas totalmente libres | un modelo de lenguaje en un servidor con clave (descartado por ahora: sin coste) |
| Statz como fuente de contraste | que el usuario lea sus términos (`statz.ai/terms-of-service`) y diga si se permite; entonces se consultaría desde el servidor, nunca desde el teléfono, marcado como «predicción externa» |
| Últimos 20, 7/14/30 días, temporada, local/visitante | el servidor publica hoy solo los últimos 10 partidos por jugador (`form.json`); ampliarlo es un cambio en el servidor |
| Métricas avanzadas (Usage Rate, Pace, ORtg/DRtg, EPA, snaps…) | el modelo ya usa ajustes de ritmo, defensa y uso; las cifras con nombre propio no se publican al teléfono |
| Que el Motor B mejore la probabilidad | no se mezcla: solo bajaría o subiría la confianza. Mezclarlo exigiría pasar el laboratorio (campeón–aspirante) |
| Gráficas de jugadores que no juegan hoy | el Asistente solo conoce a los jugadores de los partidos analizados |
| Búsqueda «semántica» | es búsqueda de nombres aproximada (sin acentos, por apellido), no un índice vectorial |
