# 16 · No medir el pulso en la mesa real (E1c eliminado)

**Estado:** Aplicada

## Contexto
Sin grabaciones de referencia con pulsioxímetro no se puede medir el error en condiciones reales.

## Alternativas consideradas
Grabar con pulsómetro · declarar el límite.

## Decisión
El pulso se evalúa solo contra UBFC-rPPG (laboratorio) y en directo se publica con su calidad y se excluye si es mala.

## Evidencia / dónde está
`inference/quality.py`, `interaction/policies.py`; E1.
