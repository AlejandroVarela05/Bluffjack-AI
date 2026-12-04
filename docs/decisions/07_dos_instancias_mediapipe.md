# 07 · Una instancia de MediaPipe por asiento (num_faces = 1)

**Estado:** Aplicada

## Contexto
MediaPipe solo aplica suavizado temporal cuando num_faces = 1.

## Alternativas consideradas
Una instancia con dos caras · dos instancias (una por mitad de imagen).

## Decisión
Dos instancias, que además fijan la identidad por asiento sin re-identificar a nadie.

## Evidencia / dónde está
`modalities/vision/face_tracker.py`.
