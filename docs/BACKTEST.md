# Validación fuera de muestra

Generado: 2026-12-22T17:16:49+00:00 (automático, `python -m statsia.cli validate`).

Reglas: una estadística solo se usa en el Top 5 si mejora al modelo simple (media de 10 partidos) en Brier y en el tramo >= 65 % no promete más de 5% por encima de lo que acierta (mínimo 100 casos), y su error medio de calibración no pasa del 3%.


## NBA: ajuste 2025, calibración 2026, prueba 2027

Minutos proyectados: error medio 4.66 min (modelo simple 5.17), sesgo +0.06.

| Estadística | Error medio (modelo / simple) | Brier (calibrado / simple) | Error de calibración | Favoritos >=65 %: prometido → real (n) | Estado |
|---|---|---|---|---|---|
| Puntos | 4.53 / 4.715 | 0.1522 / 0.1663 | 1.0% | 81% → 79% (6529) | ✅ validada: promete 81% y acierta 79% (6529 casos) |
| Rebotes | 1.835 / 1.92 | 0.1528 / 0.1673 | 0.7% | 80% → 81% (6897) | ✅ validada: promete 80% y acierta 81% (6897 casos) |
| Asistencias | 1.33 / 1.371 | 0.1501 / 0.1633 | 0.7% | 79% → 80% (3459) | ✅ validada: promete 79% y acierta 80% (3459 casos) |
| Triples | 0.892 / 0.913 | 0.1572 / 0.1698 | 0.9% | 77% → 77% (4419) | ✅ validada: promete 77% y acierta 77% (4419 casos) |
| Pts+Reb+Ast | 5.886 / 6.172 | 0.1475 / 0.1624 | 0.8% | 81% → 80% (7862) | ✅ validada: promete 81% y acierta 80% (7862 casos) |

Calibración por tramos (probabilidad calibrada → frecuencia real):

- **Puntos**: 0-10%: 4%→3%, 10-20%: 15%→14%, 20-30%: 25%→24%, 30-40%: 35%→35%, 40-50%: 45%→45%, 50-60%: 55%→55%, 60-70%: 65%→65%, 70-80%: 75%→73%, 80-90%: 85%→82%, 90-100%: 94%→92%
- **Rebotes**: 0-10%: 4%→4%, 10-20%: 15%→14%, 20-30%: 25%→26%, 30-40%: 35%→34%, 40-50%: 45%→46%, 50-60%: 55%→56%, 60-70%: 65%→66%, 70-80%: 75%→76%, 80-90%: 85%→85%, 90-100%: 94%→94%
- **Asistencias**: 0-10%: 4%→4%, 10-20%: 15%→15%, 20-30%: 25%→24%, 30-40%: 35%→36%, 40-50%: 45%→46%, 50-60%: 55%→57%, 60-70%: 65%→64%, 70-80%: 75%→77%, 80-90%: 85%→86%, 90-100%: 94%→95%
- **Triples**: 0-10%: 4%→5%, 10-20%: 15%→16%, 20-30%: 25%→26%, 30-40%: 35%→36%, 40-50%: 45%→46%, 50-60%: 55%→57%, 60-70%: 65%→64%, 70-80%: 75%→74%, 80-90%: 85%→86%, 90-100%: 92%→93%
- **Pts+Reb+Ast**: 0-10%: 4%→3%, 10-20%: 15%→14%, 20-30%: 25%→24%, 30-40%: 35%→35%, 40-50%: 45%→45%, 50-60%: 55%→54%, 60-70%: 65%→65%, 70-80%: 75%→75%, 80-90%: 85%→83%, 90-100%: 94%→94%

Robustez (intervalo del 80 %: ideal 80 %; mejora frente al simple con intervalo del 95 % remuestreando partidos; meses de la prueba en que el modelo gana):

- **Puntos**: intervalo 80 % → 74% · mejora Brier 0.0141 [0.0127, 0.0154] ✅ · meses 3/3
- **Rebotes**: intervalo 80 % → 82% · mejora Brier 0.0145 [0.0132, 0.0157] ✅ · meses 3/3
- **Asistencias**: intervalo 80 % → 85% · mejora Brier 0.0132 [0.0118, 0.0146] ✅ · meses 3/3
- **Triples**: intervalo 80 % → 87% · mejora Brier 0.0126 [0.0113, 0.014] ✅ · meses 3/3
- **Pts+Reb+Ast**: intervalo 80 % → 77% · mejora Brier 0.0148 [0.0132, 0.0163] ✅ · meses 3/3

## NFL: ajuste None, calibración None, prueba [2026]

| Estadística | Error medio (modelo / simple) | Brier (calibrado / simple) | Error de calibración | Favoritos >=65 %: prometido → real (n) | Estado |
|---|---|---|---|---|---|
| Yardas de pase | 67.396 / 69.189 | 0.1402 / 0.154 | 2.0% | 81% → 83% (911) | ✅ validada: promete 81% y acierta 83% (911 casos) |
| Touchdowns de pase | 0.927 / 0.944 | 0.1265 / 0.146 | 1.5% | 78% → 78% (269) | ✅ validada: promete 78% y acierta 78% (269 casos) |
| Intentos de pase | 8.271 / 8.607 | 0.2079 / 0.2212 | 4.3% | 73% → 81% (630) | ✅ validada: promete 73% y acierta 81% (630 casos) |
| Yardas por tierra | 25.933 / 26.671 | 0.1519 / 0.1635 | 1.8% | 84% → 83% (2223) | ✅ validada: promete 84% y acierta 83% (2223 casos) |
| Acarreos | 4.39 / 4.65 | 0.1554 / 0.1652 | 2.0% | 80% → 83% (849) | ✅ validada: promete 80% y acierta 83% (849 casos) |
| Yardas por recepción | 24.159 / 24.232 | 0.1438 / 0.1563 | 0.8% | 80% → 81% (4020) | ✅ validada: promete 80% y acierta 81% (4020 casos) |
| Recepciones | 1.709 / 1.715 | 0.1176 / 0.1291 | 1.7% | 80% → 81% (1785) | ✅ validada: promete 80% y acierta 81% (1785 casos) |
| Touchdown (anytime) | 0.428 / 0.426 | 0.0893 / 0.1007 | 0.9% | 69% → 88% (8) | ✅ validada: promete 69% y acierta 88% (8 casos) |

Calibración por tramos (probabilidad calibrada → frecuencia real):

- **Yardas de pase**: 0-10%: 4%→4%, 10-20%: 15%→12%, 20-30%: 25%→22%, 30-40%: 35%→38%, 40-50%: 45%→48%, 50-60%: 55%→59%, 60-70%: 65%→68%, 70-80%: 75%→74%, 80-90%: 85%→88%, 90-100%: 93%→94%
- **Touchdowns de pase**: 0-10%: 4%→3%, 10-20%: 14%→14%, 20-30%: 25%→22%, 30-40%: 35%→32%, 40-50%: 46%→45%, 50-60%: 55%→56%, 60-70%: 66%→59%, 70-80%: 76%→76%, 80-90%: 83%→85%
- **Intentos de pase**: 0-10%: 6%→16%, 10-20%: 15%→27%, 20-30%: 26%→26%, 30-40%: 36%→30%, 40-50%: 45%→43%, 50-60%: 55%→55%, 60-70%: 65%→69%, 70-80%: 74%→82%, 80-90%: 83%→94%
- **Yardas por tierra**: 0-10%: 4%→7%, 10-20%: 15%→16%, 20-30%: 25%→25%, 30-40%: 35%→36%, 40-50%: 45%→43%, 50-60%: 55%→51%, 60-70%: 65%→62%, 70-80%: 75%→75%, 80-90%: 85%→82%, 90-100%: 95%→94%
- **Acarreos**: 0-10%: 4%→7%, 10-20%: 15%→13%, 20-30%: 25%→25%, 30-40%: 35%→32%, 40-50%: 45%→44%, 50-60%: 55%→56%, 60-70%: 65%→66%, 70-80%: 75%→79%, 80-90%: 85%→87%, 90-100%: 93%→97%
- **Yardas por recepción**: 0-10%: 4%→4%, 10-20%: 15%→16%, 20-30%: 25%→26%, 30-40%: 35%→37%, 40-50%: 45%→46%, 50-60%: 55%→56%, 60-70%: 65%→65%, 70-80%: 75%→76%, 80-90%: 85%→87%, 90-100%: 94%→93%
- **Recepciones**: 0-10%: 3%→4%, 10-20%: 15%→17%, 20-30%: 25%→28%, 30-40%: 35%→37%, 40-50%: 45%→51%, 50-60%: 55%→58%, 60-70%: 65%→65%, 70-80%: 75%→78%, 80-90%: 85%→84%, 90-100%: 94%→94%
- **Touchdown (anytime)**: 0-10%: 3%→2%, 10-20%: 15%→15%, 20-30%: 25%→27%, 30-40%: 34%→35%, 40-50%: 44%→50%, 50-60%: 54%→62%

Todo condicionado a que el jugador participe: Kalshi liquida a precio justo si un jugador activo no participa, y la disponibilidad se muestra aparte.
