# 10 · Pesos de fusión como punto de partida + aprendizaje con el showdown

**Estado:** Aplicada

## Contexto
Los pesos fijados a mano (0,30 / 0,25…) eran opinión, no evidencia.

## Alternativas consideradas
Pesos fijos · regresión logística regularizada hacia un prior razonado.

## Decisión
Regresión logística por jugador, regularizada hacia el prior de su nivel y actualizada tras cada showdown con 5-10 iteraciones de Newton-Raphson.

## Evidencia / dónde está
`inference/bluff_model.py` + tests (sin datos se queda en el prior; con datos claros se mueve en la dirección correcta). E6 mide si aportan algo.
