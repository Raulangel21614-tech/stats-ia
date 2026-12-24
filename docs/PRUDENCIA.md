# Política de prudencia por versión (acordada el 2026-12-23)

La prudencia (`learning.recalibration`) baja las probabilidades cuando los resultados reales quedan por debajo de lo prometido.

1. **Sigue activa** como capa provisional de seguridad, aunque se aprendiera casi toda con v0. "No penalizar" va en sombra.
2. **Cada versión se examina con sus propios resultados.** `learning.supervisor` → `caution` cuenta solo la versión actual:
   Brier con y sin prudencia, y lo prometido frente a lo acertado en las que pierden la confianza alta.
3. **Nada se hereda por costumbre.** Pasar evidencia de una versión a otra exige un peso aprendido y validado fuera de muestra.
4. **Lecturas:** 30 resultados solo para mirar; 150 primera lectura; decidir con 300 o más y 21 días o más de esa versión.
5. **Para quitarla o cambiarla:** la alternativa mejora el Brier 0,0005 o más, con el intervalo del 95 % (agrupado por partido)
   fuera del cero y sin empeorar la calibración por rangos ni la cobertura.
6. **Daño por exceso de filtro:** si las que pierden la confianza alta cumplen lo que prometían sin prudencia, el filtro sobra.
   Se compara siempre con la probabilidad pronosticada, no solo por aciertos: si no, se premiarían las líneas fáciles.
   Límite: solo se ven las publicadas; de los candidatos que nunca se publicaron no se guarda el resultado.
7. **Pruebas con temporadas pasadas:** cuentan como evidencia solo si el modelo no las usó. v5: ajuste 2025, calibración 2026,
   prueba 2027 (`validation.json`). La de 2026 es contexto.

`recal_shift` incluye también el freno por cambio de equipo: "sin prudencia" quita los dos.

# Viento de la NFL: medición, no regla nueva (2026-12-23)

El ajuste activo no cambia. Cada pronóstico guarda `wind`, `p_nowind` (misma línea sin viento) y `wind_src` (fuente, valor original,
hora de emisión y de lectura); la versión del ajuste es `model_version`. `learning.supervisor` → `wind` los compara. Si falta un dato o
no es anterior al partido, el caso se cuenta en `unproven` y no entra en la evaluación. Solo cuentan pronósticos desde el 2026-12-24.

# Vista "Con valor" (2026-12-23)

"Más probables" ordena por probabilidad; "Con valor" busca en todos los analizados y ordena por ventaja neta: probabilidad menos precio
de compra y comisión (`backend/statsia/value.py`, mínimo 2 puntos). El precio nunca cambia ni la probabilidad ni la línea. Con el precio
vencido (más de 10 min o sin hora) se oculta; si ninguna compensa, se dice y no se rellena. `value_log` congela línea, probabilidad,
precio, comisión, hora del precio y versión la primera vez que se muestra, y se liquida con el resultado oficial. Con la misma regla que
el resto: hasta tener 300 resultados y 21 días, está en prueba.

# Seguimiento diario y compañeros en duda (2026-12-23)

`backend/statsia/followup.py` solo apunta, después de elegir el Top 5; el motor no lo lee. `follow`: una fila por cambio relevante de cada
candidato (primera hora, cuántos análisis duró y motivo); se borra a los 60 días salvo quien estuvo en el Top 5. `doubts`
(`doubts.json` en la rama data): cada jugador NBA en duda, su último estado antes del partido y si jugó; se conserva. Primera lectura con
150 dudas resueltas; decidir con 300 o más y 21 días, fuera de muestra y con la misma vara que el resto.
