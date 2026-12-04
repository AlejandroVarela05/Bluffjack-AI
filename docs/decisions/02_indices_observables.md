# 02 · Señales observables + índice de farol con su acierto, en lugar de «% Miente»

**Estado:** Aplicada

## Contexto
La expresión facial no da emociones, da caras (unidad 4.2); los modelos del 60 % no permiten decirle a alguien cómo se siente; la detección humana de mentiras ronda el 54 % (Bond y DePaulo, 2006).

## Alternativas consideradas
«% Miente / % Exageración / % Nerviosismo» · señales observables con incertidumbre + un índice de farol calibrado con su acierto real + aviso de incongruencia.

## Decisión
Se muestran señales medibles (pulso relativo, parpadeo, manos, latencia, tono) con banda de incertidumbre, y un único índice de farol **siempre acompañado de su acierto real** («acierta 7 de 11, 40-80 %»). El texto dice «se parece a sus faroles anteriores», nunca «miente».

## Evidencia / dónde está
`frontend/js/pods.js`, `inference/indices.py`, `inference/audit.py`. Honestidad del índice: requisito 3.4 (revisión de diseño).
