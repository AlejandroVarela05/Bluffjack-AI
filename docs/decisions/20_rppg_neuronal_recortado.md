# 20 · rPPG neuronal en directo: recortado

**Estado:** Recortado

## Contexto
Está en el orden de recorte (puesto 3) y el POS clásico es explicable y no necesita GPU.

## Alternativas consideradas
Red del rPPG-Toolbox en directo · POS clásico en directo y redes solo en E1.

## Decisión
Adaptador opcional (`rppg_neural.py`) que no se activa por defecto; las redes del toolbox se usarían solo en E1 (offline).

## Evidencia / dónde está
`modalities/vision/rppg_neural.py`.
