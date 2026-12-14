# Validación fuera de muestra

Generado: 2026-12-14T15:47:16+00:00 (automático, `python -m statsia.cli validate`).

Reglas: una estadística solo se usa en el Top 5 si mejora al modelo simple (media de 10 partidos) en Brier y en el tramo >= 65 % no promete más de 5% por encima de lo que acierta (mínimo 100 casos), y su error medio de calibración no pasa del 3%.


## NBA: ajuste 2025, calibración 2026, prueba 2027

Minutos proyectados: error medio 4.76 min (modelo simple 5.21), sesgo +0.1.

| Estadística | Error medio (modelo / simple) | Brier (calibrado / simple) | Error de calibración | Favoritos >=65 %: prometido → real (n) | Estado |
|---|---|---|---|---|---|
| Puntos | 4.589 / 4.746 | 0.153 / 0.1656 | 1.3% | 81% → 79% (5662) | ✅ validada: promete 81% y acierta 79% (5662 casos) |
| Rebotes | 1.844 / 1.925 | 0.1526 / 0.1665 | 0.6% | 80% → 81% (6008) | ✅ validada: promete 80% y acierta 81% (6008 casos) |
| Asistencias | 1.339 / 1.378 | 0.15 / 0.1626 | 0.5% | 79% → 79% (3055) | ✅ validada: promete 79% y acierta 79% (3055 casos) |
| Triples | 0.902 / 0.92 | 0.1575 / 0.1695 | 0.7% | 77% → 77% (3870) | ✅ validada: promete 77% y acierta 77% (3870 casos) |
| Pts+Reb+Ast | 5.984 / 6.211 | 0.1484 / 0.1613 | 1.2% | 81% → 80% (6915) | ✅ validada: promete 81% y acierta 80% (6915 casos) |

Calibración por tramos (probabilidad calibrada → frecuencia real):

- **Puntos**: 0-10%: 4%→3%, 10-20%: 15%→13%, 20-30%: 25%→23%, 30-40%: 35%→34%, 40-50%: 45%→44%, 50-60%: 55%→55%, 60-70%: 65%→63%, 70-80%: 75%→74%, 80-90%: 85%→82%, 90-100%: 94%→91%
- **Rebotes**: 0-10%: 4%→4%, 10-20%: 15%→14%, 20-30%: 25%→25%, 30-40%: 35%→35%, 40-50%: 45%→46%, 50-60%: 55%→56%, 60-70%: 65%→65%, 70-80%: 75%→77%, 80-90%: 85%→85%, 90-100%: 94%→93%
- **Asistencias**: 0-10%: 4%→4%, 10-20%: 15%→14%, 20-30%: 25%→25%, 30-40%: 35%→34%, 40-50%: 45%→45%, 50-60%: 55%→56%, 60-70%: 65%→64%, 70-80%: 75%→75%, 80-90%: 85%→86%, 90-100%: 94%→94%
- **Triples**: 0-10%: 4%→5%, 10-20%: 15%→16%, 20-30%: 25%→25%, 30-40%: 35%→36%, 40-50%: 45%→45%, 50-60%: 55%→56%, 60-70%: 65%→63%, 70-80%: 75%→75%, 80-90%: 85%→85%, 90-100%: 92%→93%
- **Pts+Reb+Ast**: 0-10%: 4%→3%, 10-20%: 15%→13%, 20-30%: 25%→23%, 30-40%: 35%→34%, 40-50%: 45%→43%, 50-60%: 55%→53%, 60-70%: 65%→65%, 70-80%: 75%→74%, 80-90%: 85%→84%, 90-100%: 94%→92%

## NFL: ajuste 2024, calibración 2025, prueba [2026]

| Estadística | Error medio (modelo / simple) | Brier (calibrado / simple) | Error de calibración | Favoritos >=65 %: prometido → real (n) | Estado |
|---|---|---|---|---|---|
| Yardas de pase | 67.354 / 68.832 | 0.1398 / 0.1537 | 2.0% | 82% → 83% (865) | ✅ validada: promete 82% y acierta 83% (865 casos) |
| Touchdowns de pase | 0.932 / 0.949 | 0.1262 / 0.1462 | 1.9% | 78% → 78% (257) | ✅ validada: promete 78% y acierta 78% (257 casos) |
| Intentos de pase | 8.298 / 8.62 | 0.2073 / 0.2228 | 3.7% | 73% → 80% (604) | ⏳ mal calibrada: error medio de calibración 3.7% (> 3%) |
| Yardas por tierra | 26.213 / 26.977 | 0.1522 / 0.1627 | 2.1% | 85% → 83% (2089) | ✅ validada: promete 85% y acierta 83% (2089 casos) |
| Acarreos | 4.438 / 4.701 | 0.1554 / 0.1652 | 2.0% | 80% → 83% (795) | ✅ validada: promete 80% y acierta 83% (795 casos) |
| Yardas por recepción | 24.112 / 24.14 | 0.1415 / 0.1538 | 0.6% | 80% → 81% (3776) | ✅ validada: promete 80% y acierta 81% (3776 casos) |
| Recepciones | 1.713 / 1.716 | 0.1156 / 0.1271 | 1.5% | 80% → 81% (1682) | ✅ validada: promete 80% y acierta 81% (1682 casos) |
| Touchdown (anytime) | 0.43 / 0.428 | 0.0881 / 0.0998 | 0.9% | 69% → 86% (7) | ⏳ pocos casos favoritos (7 < 100) |

Calibración por tramos (probabilidad calibrada → frecuencia real):

- **Yardas de pase**: 0-10%: 5%→4%, 10-20%: 15%→12%, 20-30%: 25%→21%, 30-40%: 35%→37%, 40-50%: 45%→48%, 50-60%: 55%→58%, 60-70%: 65%→68%, 70-80%: 75%→75%, 80-90%: 85%→87%, 90-100%: 93%→94%
- **Touchdowns de pase**: 0-10%: 4%→3%, 10-20%: 14%→14%, 20-30%: 25%→21%, 30-40%: 35%→31%, 40-50%: 46%→45%, 50-60%: 55%→57%, 60-70%: 66%→55%, 70-80%: 75%→77%, 80-90%: 83%→85%
- **Intentos de pase**: 0-10%: 6%→9%, 10-20%: 15%→25%, 20-30%: 26%→28%, 30-40%: 36%→30%, 40-50%: 45%→43%, 50-60%: 55%→54%, 60-70%: 65%→68%, 70-80%: 74%→81%, 80-90%: 83%→94%
- **Yardas por tierra**: 0-10%: 4%→7%, 10-20%: 15%→16%, 20-30%: 25%→25%, 30-40%: 35%→36%, 40-50%: 45%→42%, 50-60%: 55%→51%, 60-70%: 65%→61%, 70-80%: 76%→74%, 80-90%: 85%→82%, 90-100%: 95%→94%
- **Acarreos**: 0-10%: 4%→7%, 10-20%: 15%→13%, 20-30%: 25%→25%, 30-40%: 35%→32%, 40-50%: 45%→44%, 50-60%: 55%→56%, 60-70%: 65%→66%, 70-80%: 75%→79%, 80-90%: 85%→86%, 90-100%: 93%→97%
- **Yardas por recepción**: 0-10%: 4%→4%, 10-20%: 15%→15%, 20-30%: 25%→26%, 30-40%: 35%→36%, 40-50%: 45%→45%, 50-60%: 55%→56%, 60-70%: 65%→65%, 70-80%: 75%→76%, 80-90%: 85%→87%, 90-100%: 94%→93%
- **Recepciones**: 0-10%: 3%→3%, 10-20%: 15%→16%, 20-30%: 25%→27%, 30-40%: 35%→36%, 40-50%: 45%→51%, 50-60%: 55%→57%, 60-70%: 65%→65%, 70-80%: 75%→78%, 80-90%: 85%→84%, 90-100%: 94%→94%
- **Touchdown (anytime)**: 0-10%: 3%→2%, 10-20%: 15%→16%, 20-30%: 25%→27%, 30-40%: 34%→34%, 40-50%: 44%→49%, 50-60%: 54%→62%

Todo condicionado a que el jugador participe: Kalshi liquida a precio justo si un jugador activo no participa, y la disponibilidad se muestra aparte.
