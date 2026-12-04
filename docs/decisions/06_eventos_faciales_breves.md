# 06 · «Eventos faciales breves» en lugar de «microexpresiones cazadas»

**Estado:** Aplicada

## Contexto
Localizar microexpresiones reales está sin resolver: en el reto MEGC 2025 el mejor equipo apenas superó un F1 de 0,1.

## Alternativas consideradas
Afirmar microexpresiones · medir eventos de inicio-pico-final < 500 ms y sus falsos positivos por minuto.

## Decisión
Eventos faciales breves con speech gating (se ignora la boca al hablar), sin ninguna etiqueta emocional.

## Evidencia / dónde está
`facial_signals.py` + test del speech gating; E5 mide falsos positivos por minuto en reposo y hablando.
