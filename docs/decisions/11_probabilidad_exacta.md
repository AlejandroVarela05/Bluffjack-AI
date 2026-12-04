# 11 · Probabilidad de pasarse por enumeración exacta, sin datasets de Kaggle

**Estado:** Aplicada

## Contexto
Es combinatoria pura sobre la baraja restante.

## Alternativas consideradas
Dataset de Kaggle · enumeración exacta de las cartas no vistas.

## Decisión
Enumeración exacta (33 de 49 → 67 % en el ejemplo de la interfaz).

## Evidencia / dónde está
`game/probability.py` + test contra Monte Carlo.
