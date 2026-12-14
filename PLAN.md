# Stats IA · Top 5 jugadores NBA / NFL — Plan de implementación

App nueva, separada de Parley. Comprobado el 14 dic 2026 (pruebas reales desde este PC).

## 1. Fuentes de datos: qué hay, qué cuesta, qué se puede usar

| Fuente | Uso | Coste | Comprobado | Límites / notas |
|---|---|---|---|---|
| **ESPN (API pública no oficial)** | calendario, box scores NBA y NFL, lesiones, alineaciones, fotos de jugadores, logos | gratis | ✅ responde (200) | no oficial: puede cambiar sin aviso; sin licencia explícita → uso personal, no comercial |
| **nflverse** | NFL: snaps y % de snaps, targets, carries, intentos de pase, yardas aéreas, estadísticas por semana 1999‑2026 | gratis (licencia abierta con atribución) | ✅ `snap_counts_2026`, `stats_player_week_2026` descargan | se actualiza ~1 vez al día, no en vivo |
| **Kalshi API oficial** | mercados de props por partido y su enlace | gratis, sin clave para leer | ✅ | ver §1.1 |
| **NBA Stats (stats.nba.com / cdn.nba.com)** | tracking, quién defiende a quién, ritmo oficial | gratis pero no oficial | ❌ 403 desde aquí; bloquea IPs de servidores en la nube (GitHub Actions) | no se puede usar en el ciclo automático |
| **NBA Official Injury Report (PDF)** | lesiones oficiales | gratis | ❌ 403 sin navegador | se intentará con cabeceras; si no, ESPN lesiones (respaldo) |
| **NFL Official Injury Report** | lesiones oficiales | gratis (web) | — | ESPN ya trae el mismo estado (Out/Questionable…) |
| **Open‑Meteo** | clima del estadio NFL | gratis | — | sin clave |
| **BallDontLie** | NBA/NFL estadísticas | gratis 5 pet./min (estadísticas de jugador suelen exigir pago); de pago desde 9,99 $/mes por liga | — | solo si ESPN falla |
| **SportsDataIO / Sportradar** | todo, oficial y con licencia | **de pago** (cientos de $/mes; Sportradar solo prueba) | — | no necesario para empezar |
| **Routes run (rutas corridas)** | NFL | **de pago** (PFF / FTN) | — | se sustituye por targets + % de snaps; se indica en la app |

### 1.1 Kalshi: mercados que existen (todos con línea "X o más")
- NBA: `KXNBAPTS` puntos, `KXNBAREB` rebotes, `KXNBAAST` asistencias, `KXNBA3PT` triples, `KXNBAPRA` P+R+A.
- NFL: `KXNFLPASSYDS`, `KXNFLPASSTDS`, `KXNFLPASSATT`, `KXNFLRSHYDS`, `KXNFLRSHATT`, `KXNFLRECYDS`, `KXNFLREC`, `KXNFLANYTD`.
- Ejemplo real: `KXNBAPTS-26DEC14MINUTA-UTAKGEORGE3-30` = "Keyonte George: 30+ points". Cada jugador tiene varias líneas (escalera), así el motor puede elegir la línea útil.
- El precio de Kalshi **no** entra en la probabilidad. Solo se usa para encontrar el mercado y el enlace.

### 1.2 Lo que NO se puede hacer con datos gratis (se dirá en la app, sin inventar)
- Quién defenderá exactamente al jugador, dobles marcas, defensa en zona: requiere tracking de pago. **No se implementa.** Se usa lo medible: lo que concede cada rival por posición y estadística, y su ritmo.
- Instrucciones del entrenador: solo declaraciones públicas que aparezcan en las noticias/lesiones; el resto, inferencia marcada.
- Logos y fotos: son de ESPN/ligas. Uso personal; si la app se hiciera pública o comercial habría que licenciarlos.

## 2. Arquitectura (la misma receta gratis que ya funciona en Parley)
- **Backend** Python en GitHub Actions (ciclo que se encadena cada ~5 min; los tiempos de GitHub no son exactos).
- **Base de datos** Supabase (proyecto nuevo, plan gratis). Claves solo en GitHub Secrets.
- **App** PWA estática en GitHub Pages: iPhone, Android y computadora; notificaciones Web Push.
- Repositorio nuevo en GitHub (tu cuenta).

## 3. Motor matemático
**NBA**: proyección = (estadística reciente / minutos recientes, ponderada 5/10/20 partidos + temporada) × minutos proyectados × ajuste defensivo × ajuste de ritmo × ajuste de protagonismo. Cada ajuste se estima con regresión sobre temporadas anteriores, no a mano.
- Minutos proyectados: modelo propio (últimos 5/10/20, titular/suplente, compañeros fuera, back‑to‑back, regreso de lesión, riesgo de paliza según la diferencia esperada). Siempre marcados como "estimados".
- Distribuciones: binomial negativa para conteos (puntos, rebotes, asistencias, triples, PRA), Monte Carlo conjunto minutos × eficiencia con 20 000 simulaciones (con 100 000 la probabilidad cambia menos de 0,5 puntos).
- XGBoost fuera por ahora: solo se probará si el modelo simple ya está calibrado y el backtest demuestra que mejora.

**NFL**: proyección = oportunidades esperadas (snaps %, targets, carries, intentos) × rendimiento por oportunidad × ajustes (defensa rival, clima, estadio, marcador esperado).
- Yardas: gamma con masa en cero; recepciones/intentos: binomial negativa; touchdowns: Poisson y "anytime TD" = 1 − P(0).

**Selección diaria**: para cada jugador y estadística, el motor calcula la probabilidad de cada línea de Kalshi y elige **la línea más alta que todavía supera el umbral calibrado** (así no se escogen líneas regaladas). Puntuación final = probabilidad calibrada penalizada por incertidumbre, calidad de datos y disponibilidad. Máximo 5, sin rellenar: si solo hay 3 fiables, se muestran 3 y los demás como "menor confianza".

**Cobertura**: partidos, equipos, jugadores identificados / analizados / fuera por lesión / pendientes / sin datos, y % real.

## 4. Validación (requisito para mostrar "confiable")
- Backtest con temporadas 2024‑25 y 2025‑26 (NBA) y 2024‑2025 (NFL), usando solo datos anteriores a cada partido.
- MAE, RMSE, % de acierto, Brier, curva de calibración, sesgo (sobre/subestima), comparación contra un modelo simple (promedio de 10 partidos). Por deporte y estadística por separado.
- Mientras una estadística no pase, la app la muestra como "en validación", nunca con confianza alta.

## 5. Etapas
1. **Datos**: descarga histórica NBA (ESPN) y NFL (nflverse) a una base local; pruebas.
2. **Motor NBA** (minutos + eficiencia + ajustes + Monte Carlo) con pruebas.
3. **Motor NFL** con pruebas.
4. **Backtest y calibración** → informe `docs/BACKTEST.md` con los números reales.
5. **Selector Top 5 + cobertura + vínculo con Kalshi** (botón "Ver en Kalshi" solo si el mercado coincide en jugador, equipo, fecha, estadística y línea).
6. **App**: Inicio, NBA, NFL, En vivo, Historial; tarjetas, panel con gráficas animadas. NBA y NFL son la misma pantalla de jugadores analizados con filtro por deporte.
7. **Automatización**: actualización cada 15 min, cada 5 min en las 2 h previas a un partido y recálculo inmediato si cambia una lesión; sustituciones con motivo; registro inmutable de predicciones; 3 notificaciones desactivables (Top 5 publicado, jugador sustituido o lesionado, verificación final antes del partido).
8. **Prueba de extremo a extremo con datos reales** y guía de puesta en marcha.

El orden sigue lo pedido: primero la precisión del motor, después la interfaz.
