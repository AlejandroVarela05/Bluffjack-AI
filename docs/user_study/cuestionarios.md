# Cuestionarios del estudio: SEQ y SUS

## SEQ (Single Ease Question) — una pregunta tras CADA tarea
> «En general, ¿cómo de **fácil o difícil** fue esta tarea?»
>
> 1 = muy difícil · 2 · 3 · 4 · 5 · 6 · 7 = muy fácil

Se rellena una vez por tarea (T1–T6). Columnas en el CSV: `seq_t1` … `seq_t6`.

## SUS (System Usability Scale) — al final de la sesión

> **Fuente:** versión española **validada** de la SUS, tomada literalmente del Multimedia Appendix 2 de Sevilla-Gonzalez, M. et al. (2020), *Spanish Version of the System Usability
> Scale for the Assessment of Electronic Tools: Development and Validation*, JMIR Human Factors 7(4):e21161 (PMC7773510). **No la he traducido ni retocado**: el texto de los ítems es el
> del apéndice. Al leerlo, «esta herramienta» es BluffJack-AI.

Por favor seleccione de cada uno de los enunciados la opción que mejor describa su experiencia con la herramienta electrónica. Un puntaje de **1** significa que usted se encuentra
**totalmente en desacuerdo** con el enunciado, mientras que un puntaje en **5** significa que está **totalmente de acuerdo**; un puntaje de **3** significaría que usted se encuentra
**neutral** con el enunciado.

| Nº | Enunciado | 1 | 2 | 3 | 4 | 5 |
|---|---|---|---|---|---|---|
| 1 | Me gustaría usar esta herramienta frecuentemente. | ☐ | ☐ | ☐ | ☐ | ☐ |
| 2 | Considero que esta herramienta es innecesariamente compleja. | ☐ | ☐ | ☐ | ☐ | ☐ |
| 3 | Considero que la herramienta es fácil de usar. | ☐ | ☐ | ☐ | ☐ | ☐ |
| 4 | Considero necesario el apoyo de personal experto para poder utilizar esta herramienta. | ☐ | ☐ | ☐ | ☐ | ☐ |
| 5 | Considero que las funciones de la herramienta están bien integradas. | ☐ | ☐ | ☐ | ☐ | ☐ |
| 6 | Considero que la herramienta presenta muchas contradicciones. | ☐ | ☐ | ☐ | ☐ | ☐ |
| 7 | Imagino que la mayoría de las personas aprenderían a usar esta herramienta rápidamente. | ☐ | ☐ | ☐ | ☐ | ☐ |
| 8 | Considero que el uso de esta herramienta es tedioso. | ☐ | ☐ | ☐ | ☐ | ☐ |
| 9 | Me sentí muy confiado al usar la herramienta. | ☐ | ☐ | ☐ | ☐ | ☐ |
| 10 | Necesité saber bastantes cosas antes de poder empezar a usar esta herramienta. | ☐ | ☐ | ☐ | ☐ | ☐ |

(1 = totalmente en desacuerdo · 5 = totalmente de acuerdo.) Los ítems impares son positivos y los pares negativos, como en la SUS original; el orden coincide con el de la puntuación de abajo.

**Puntuación:** ítems impares (respuesta − 1), ítems pares (5 − respuesta); se suma y se multiplica por 2,5 → 0–100. La media de referencia es 68. Columnas del CSV: `sus_1` … `sus_10`.
El cálculo está en `experiments/e8_usability.py::puntuar_sus` y tiene un test con casos de respuesta conocida (100, 0 y 50).

## Preguntas abiertas del debriefing
1. ¿Qué fue lo más confuso?  2. ¿Qué echaste en falta?  3. ¿Qué te pareció el panel de tu rival (señales y acierto)? ¿Te fiarías?  4. ¿Te sentiste cómodo/a con la cámara y el micrófono?
