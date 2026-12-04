# 08 · Codificador autosupervisado sin ajuste emocional previo para la activación vocal

**Estado:** Aplicada (código); medición pendiente

## Contexto
El modelo wav2vec2 de ehcalabres ya se entrenó con RAVDESS: evaluarlo en RAVDESS sería fuga de datos.

## Alternativas consideradas
wav2vec2 de ehcalabres · MFCC+SVM · eGeMAPS+logística/boosting · WavLM base plus congelado o ajustado.

## Decisión
Comparar MFCC, eGeMAPS y WavLM con partición estricta por actor (1-16 / 17-20 / 21-24) y calibración de Platt; «estrés» no es una etiqueta de RAVDESS, la activación sí.

## Evidencia / dónde está
`experiments/e4_arousal.py`, `training/finetune_wavlm.py`. **E4 pendiente de descargar RAVDESS.**
