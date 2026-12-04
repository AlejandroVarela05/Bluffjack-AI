# 18 · Encoder autosupervisado del comportamiento (con control PCA); sin red profunda de punta a punta

**Estado:** Aplicada (código); entrenamiento real pendiente

## Contexto
Habrá unas 200-300 decisiones etiquetadas pero miles de fotogramas sin etiqueta.

## Alternativas consideradas
Red profunda para el farol · LSTM/transformer supervisado · autosupervisado + modelo pequeño.

## Decisión
Tapar el 30 % de los fotogramas y reconstruir; comparar siempre con PCA; el aporte real se mide en E6. La red de punta a punta para el farol queda descartada (memorizaría ruido).

## Evidencia / dónde está
`inference/behavior_encoder.py`, `training/train_encoder.py` (verificado con datos simulados; **entrenamiento real pendiente de partidas**).
