# 04 · 30 fps por USB en lugar de 60 fps por wifi

**Estado:** Aplicada (diseño); medición pendiente

## Contexto
El wifi comprime y retrasa; el rPPG necesita color estable y un fotograma cada 33 ms basta para el pulso y los eventos faciales breves.

## Alternativas consideradas
60 fps 1080p por wifi · 30 fps 720p/1080p por USB (iVCam o Camo) · webcam del portátil.

## Decisión
30 fps por USB con exposición y balance de blancos bloqueados; webcam como alternativa. iVCam y Camo se comparan el primer día midiendo el ancho de cada cara en píxeles y si bloquean la exposición.

## Evidencia / dónde está
`modalities/capture/video_source.py`; README (apartado de la cámara). **Pendiente de medir con el iPhone real.**
