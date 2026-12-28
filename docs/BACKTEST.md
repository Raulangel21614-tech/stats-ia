# Validación fuera de muestra

Generado: 2026-12-28T09:48:42+00:00 (automático, `python -m statsia.cli validate`).

Reglas: una estadística solo se usa en el Top 5 si mejora al modelo simple (media de 10 partidos) en Brier y en el tramo >= 65 % no promete más de 5% por encima de lo que acierta (mínimo 100 casos), y su error medio de calibración no pasa del 3%.


## NBA: ajuste None, calibración None, prueba 2027

Minutos proyectados: error medio 4.63 min (modelo simple 5.12), sesgo +0.11.

| Estadística | Error medio (modelo / simple) | Brier (calibrado / simple) | Error de calibración | Favoritos >=65 %: prometido → real (n) | Estado |
|---|---|---|---|---|---|
| Puntos | 4.525 / 4.692 | 0.1533 / 0.1667 | 0.9% | 81% → 79% (7350) | ✅ validada: promete 81% y acierta 79% (7350 casos) |
| Rebotes | 1.832 / 1.912 | 0.1533 / 0.1676 | 0.4% | 80% → 81% (7822) | ✅ validada: promete 80% y acierta 81% (7822 casos) |
| Asistencias | 1.324 / 1.362 | 0.1505 / 0.1636 | 0.7% | 79% → 80% (3910) | ✅ validada: promete 79% y acierta 80% (3910 casos) |
| Triples | 0.892 / 0.909 | 0.158 / 0.1703 | 0.7% | 77% → 77% (5025) | ✅ validada: promete 77% y acierta 77% (5025 casos) |
| Pts+Reb+Ast | 5.882 / 6.147 | 0.1492 / 0.1636 | 0.8% | 81% → 80% (8835) | ✅ validada: promete 81% y acierta 80% (8835 casos) |

Calibración por tramos (probabilidad calibrada → frecuencia real):

- **Puntos**: 0-10%: 4%→3%, 10-20%: 15%→14%, 20-30%: 25%→24%, 30-40%: 35%→35%, 40-50%: 45%→44%, 50-60%: 55%→55%, 60-70%: 65%→65%, 70-80%: 75%→73%, 80-90%: 85%→82%, 90-100%: 94%→91%
- **Rebotes**: 0-10%: 4%→4%, 10-20%: 15%→15%, 20-30%: 25%→25%, 30-40%: 35%→34%, 40-50%: 45%→46%, 50-60%: 55%→55%, 60-70%: 65%→65%, 70-80%: 75%→76%, 80-90%: 85%→85%, 90-100%: 94%→94%
- **Asistencias**: 0-10%: 4%→4%, 10-20%: 15%→15%, 20-30%: 25%→24%, 30-40%: 35%→36%, 40-50%: 45%→45%, 50-60%: 55%→57%, 60-70%: 65%→65%, 70-80%: 75%→77%, 80-90%: 85%→86%, 90-100%: 94%→95%
- **Triples**: 0-10%: 4%→5%, 10-20%: 15%→16%, 20-30%: 25%→25%, 30-40%: 35%→36%, 40-50%: 45%→46%, 50-60%: 55%→56%, 60-70%: 65%→65%, 70-80%: 75%→74%, 80-90%: 85%→86%, 90-100%: 92%→93%
- **Pts+Reb+Ast**: 0-10%: 4%→3%, 10-20%: 15%→14%, 20-30%: 25%→24%, 30-40%: 35%→35%, 40-50%: 45%→44%, 50-60%: 55%→54%, 60-70%: 65%→64%, 70-80%: 75%→75%, 80-90%: 85%→83%, 90-100%: 94%→93%

Robustez (intervalo del 80 %: ideal 80 %; mejora frente al simple con intervalo del 95 % remuestreando partidos; meses de la prueba en que el modelo gana):

- **Puntos**: intervalo 80 % → 74% · mejora Brier 0.0134 [0.0121, 0.0147] ✅ · meses 3/3
- **Rebotes**: intervalo 80 % → 82% · mejora Brier 0.0143 [0.013, 0.0155] ✅ · meses 3/3
- **Asistencias**: intervalo 80 % → 85% · mejora Brier 0.0131 [0.0116, 0.0145] ✅ · meses 3/3
- **Triples**: intervalo 80 % → 87% · mejora Brier 0.0123 [0.0111, 0.0134] ✅ · meses 3/3
- **Pts+Reb+Ast**: intervalo 80 % → 77% · mejora Brier 0.0144 [0.013, 0.0158] ✅ · meses 3/3

## NFL: ajuste None, calibración None, prueba [2026]

| Estadística | Error medio (modelo / simple) | Brier (calibrado / simple) | Error de calibración | Favoritos >=65 %: prometido → real (n) | Estado |
|---|---|---|---|---|---|
| Yardas de pase | 67.241 / 69.436 | 0.1429 / 0.1565 | 1.4% | 81% → 82% (990) | ✅ validada: promete 81% y acierta 82% (990 casos) |
| Touchdowns de pase | 0.917 / 0.943 | 0.1265 / 0.1475 | 1.9% | 79% → 79% (280) | ✅ validada: promete 79% y acierta 79% (280 casos) |
| Intentos de pase | 8.16 / 8.508 | 0.2094 / 0.2228 | 4.5% | 73% → 81% (678) | ⏳ mal calibrada: error medio de calibración 4.5% (> 4%) |
| Yardas por tierra | 25.875 / 26.5 | 0.1519 / 0.1635 | 1.7% | 84% → 83% (2441) | ✅ validada: promete 84% y acierta 83% (2441 casos) |
| Acarreos | 4.393 / 4.624 | 0.1563 / 0.1658 | 2.1% | 80% → 83% (941) | ✅ validada: promete 80% y acierta 83% (941 casos) |
| Yardas por recepción | 24.097 / 24.198 | 0.1456 / 0.1579 | 0.6% | 80% → 80% (4408) | ✅ validada: promete 80% y acierta 80% (4408 casos) |
| Recepciones | 1.714 / 1.724 | 0.1205 / 0.132 | 1.8% | 80% → 81% (1960) | ✅ validada: promete 80% y acierta 81% (1960 casos) |
| Touchdown (anytime) | 0.43 / 0.425 | 0.0891 / 0.103 | 1.1% | 69% → 85% (13) | ✅ validada: promete 69% y acierta 85% (13 casos) |

Calibración por tramos (probabilidad calibrada → frecuencia real):

- **Yardas de pase**: 0-10%: 4%→4%, 10-20%: 15%→13%, 20-30%: 25%→22%, 30-40%: 35%→36%, 40-50%: 45%→47%, 50-60%: 55%→58%, 60-70%: 65%→66%, 70-80%: 75%→74%, 80-90%: 85%→87%, 90-100%: 93%→94%
- **Touchdowns de pase**: 0-10%: 4%→2%, 10-20%: 15%→13%, 20-30%: 25%→21%, 30-40%: 35%→36%, 40-50%: 46%→45%, 50-60%: 55%→57%, 60-70%: 64%→56%, 70-80%: 75%→76%, 80-90%: 84%→86%
- **Intentos de pase**: 0-10%: 6%→16%, 10-20%: 15%→28%, 20-30%: 26%→27%, 30-40%: 36%→31%, 40-50%: 45%→42%, 50-60%: 55%→55%, 60-70%: 65%→70%, 70-80%: 74%→82%, 80-90%: 82%→94%
- **Yardas por tierra**: 0-10%: 4%→7%, 10-20%: 15%→16%, 20-30%: 25%→25%, 30-40%: 35%→36%, 40-50%: 45%→42%, 50-60%: 55%→50%, 60-70%: 65%→63%, 70-80%: 76%→75%, 80-90%: 85%→83%, 90-100%: 95%→95%
- **Acarreos**: 0-10%: 4%→6%, 10-20%: 15%→13%, 20-30%: 25%→25%, 30-40%: 35%→33%, 40-50%: 45%→44%, 50-60%: 55%→56%, 60-70%: 65%→67%, 70-80%: 75%→80%, 80-90%: 85%→87%, 90-100%: 93%→96%
- **Yardas por recepción**: 0-10%: 4%→4%, 10-20%: 15%→15%, 20-30%: 25%→26%, 30-40%: 35%→36%, 40-50%: 45%→45%, 50-60%: 55%→56%, 60-70%: 65%→66%, 70-80%: 75%→76%, 80-90%: 85%→86%, 90-100%: 94%→92%
- **Recepciones**: 0-10%: 3%→4%, 10-20%: 15%→17%, 20-30%: 25%→28%, 30-40%: 35%→37%, 40-50%: 45%→51%, 50-60%: 55%→57%, 60-70%: 65%→65%, 70-80%: 75%→78%, 80-90%: 85%→85%, 90-100%: 94%→94%
- **Touchdown (anytime)**: 0-10%: 2%→2%, 10-20%: 15%→14%, 20-30%: 24%→26%, 30-40%: 34%→40%, 40-50%: 44%→44%, 50-60%: 54%→55%, 60-70%: 64%→82%

Todo condicionado a que el jugador participe: Kalshi liquida a precio justo si un jugador activo no participa, y la disponibilidad se muestra aparte.
