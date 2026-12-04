# 05 · 52 blendshapes de MediaPipe en lugar de unidades de acción con Py-Feat/LibreFace

**Estado:** Aplicada

## Contexto
Los blendshapes salen del mismo modelo que ya da los puntos; no hace falta otra red y la asimetría (lado izquierdo/derecho) sale gratis.

## Alternativas consideradas
Py-Feat · LibreFace/OpenFace · blendshapes de MediaPipe.

## Decisión
Blendshapes + derivadas temporales con histéresis.

## Evidencia / dónde está
`modalities/vision/facial_signals.py`; comparación formal diferida (E5, sin datos todavía).
