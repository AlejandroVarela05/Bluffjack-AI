# 09 · Jitter y shimmer solo con ≥ 1 s de voz sonora

**Estado:** Aplicada

## Contexto
Las medidas de perturbación necesitan muchos ciclos glotales; las frases de medio segundo no los tienen.

## Alternativas consideradas
Calcularlos en cada apuesta · solo cuando hay ≥ 1 s sonora.

## Decisión
Solo con ≥ 1 s de voz sonora; el resto de rasgos (F0, intensidad, duración, latencia) sí en cada intervención.

## Evidencia / dónde está
`modalities/audio/prosody.py`.
