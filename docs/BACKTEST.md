# Validación fuera de muestra

Generado: 2026-12-22T17:42:42+00:00 (automático, `python -m statsia.cli validate`).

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

## NFL: ajuste 2024, calibración 2025, prueba [2026]

| Estadística | Error medio (modelo / simple) | Brier (calibrado / simple) | Error de calibración | Favoritos >=65 %: prometido → real (n) | Estado |
|---|---|---|---|---|---|
| Yardas de pase | 67.605 / 69.562 | 0.1417 / 0.1554 | 1.8% | 81% → 83% (928) | ✅ validada: promete 81% y acierta 83% (928 casos) |
| Touchdowns de pase | 0.924 / 0.953 | 0.1268 / 0.1477 | 2.1% | 79% → 79% (261) | ✅ validada: promete 79% y acierta 79% (261 casos) |
| Intentos de pase | 8.259 / 8.599 | 0.2095 / 0.2223 | 4.5% | 73% → 81% (641) | ✅ validada: promete 73% y acierta 81% (641 casos) |
| Yardas por tierra | 25.742 / 26.461 | 0.1509 / 0.1623 | 1.6% | 84% → 83% (2288) | ✅ validada: promete 84% y acierta 83% (2288 casos) |
| Acarreos | 4.387 / 4.649 | 0.1556 / 0.1657 | 2.0% | 80% → 83% (873) | ✅ validada: promete 80% y acierta 83% (873 casos) |
| Yardas por recepción | 24.131 / 24.22 | 0.1444 / 0.1567 | 0.8% | 80% → 80% (4118) | ✅ validada: promete 80% y acierta 80% (4118 casos) |
| Recepciones | 1.709 / 1.716 | 0.1183 / 0.1298 | 1.7% | 80% → 81% (1832) | ✅ validada: promete 80% y acierta 81% (1832 casos) |
| Touchdown (anytime) | 0.431 / 0.426 | 0.0876 / 0.1014 | 1.0% | 69% → 85% (13) | ✅ validada: promete 69% y acierta 85% (13 casos) |

Calibración por tramos (probabilidad calibrada → frecuencia real):

- **Yardas de pase**: 0-10%: 4%→4%, 10-20%: 15%→13%, 20-30%: 25%→22%, 30-40%: 35%→37%, 40-50%: 45%→48%, 50-60%: 55%→59%, 60-70%: 65%→68%, 70-80%: 75%→74%, 80-90%: 85%→87%, 90-100%: 93%→94%
- **Touchdowns de pase**: 0-10%: 4%→2%, 10-20%: 15%→13%, 20-30%: 25%→22%, 30-40%: 35%→36%, 40-50%: 46%→44%, 50-60%: 55%→60%, 60-70%: 64%→55%, 70-80%: 76%→76%, 80-90%: 84%→86%
- **Intentos de pase**: 0-10%: 6%→16%, 10-20%: 15%→29%, 20-30%: 26%→26%, 30-40%: 36%→30%, 40-50%: 45%→42%, 50-60%: 55%→54%, 60-70%: 65%→69%, 70-80%: 74%→82%, 80-90%: 83%→94%
- **Yardas por tierra**: 0-10%: 4%→7%, 10-20%: 15%→15%, 20-30%: 25%→25%, 30-40%: 35%→36%, 40-50%: 45%→43%, 50-60%: 55%→51%, 60-70%: 65%→63%, 70-80%: 75%→75%, 80-90%: 85%→83%, 90-100%: 95%→94%
- **Acarreos**: 0-10%: 4%→6%, 10-20%: 15%→13%, 20-30%: 25%→25%, 30-40%: 35%→32%, 40-50%: 45%→44%, 50-60%: 55%→56%, 60-70%: 65%→66%, 70-80%: 75%→79%, 80-90%: 85%→87%, 90-100%: 93%→97%
- **Yardas por recepción**: 0-10%: 4%→4%, 10-20%: 15%→16%, 20-30%: 25%→26%, 30-40%: 35%→37%, 40-50%: 45%→46%, 50-60%: 55%→56%, 60-70%: 65%→65%, 70-80%: 75%→76%, 80-90%: 85%→86%, 90-100%: 94%→93%
- **Recepciones**: 0-10%: 3%→4%, 10-20%: 15%→17%, 20-30%: 25%→28%, 30-40%: 35%→37%, 40-50%: 45%→51%, 50-60%: 55%→58%, 60-70%: 65%→65%, 70-80%: 75%→78%, 80-90%: 85%→84%, 90-100%: 94%→94%
- **Touchdown (anytime)**: 0-10%: 2%→2%, 10-20%: 15%→14%, 20-30%: 24%→26%, 30-40%: 34%→40%, 40-50%: 44%→45%, 50-60%: 54%→54%, 60-70%: 64%→84%

Todo condicionado a que el jugador participe: Kalshi liquida a precio justo si un jugador activo no participa, y la disponibilidad se muestra aparte.
