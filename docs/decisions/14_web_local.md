# 14 · Web local (FastAPI + WebSocket) en lugar de PySide6, pygame o React/Vite

**Estado:** Aplicada

## Contexto
Más libertad visual (CSS 3D, animaciones, imágenes), accesibilidad del navegador (ARIA, zoom) y separación vista/lógica. React+Vite añade Node y un paso de compilación que complica la reproducibilidad.

## Alternativas consideradas
PySide6 · pygame · React con Vite · web local sin compilar.

## Decisión
Web local con HTML/CSS/JS estándar, sin CDN y sin Node; el coste (un salto de red local) se mide en E2.

## Evidencia / dónde está
`web/`, `frontend/`; E2 ejecutado: ida y vuelta de software p95 ≈ 1,5 ms.
