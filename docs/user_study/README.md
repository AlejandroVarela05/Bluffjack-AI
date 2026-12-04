# Estudio con usuarios (E8)

| Archivo | Para qué |
|---|---|
| [`guion_tareas.md`](guion_tareas.md) | Protocolo: objetivo, estructura de la sesión, tareas T1–T6 con criterio de éxito y tiempo máximo |
| [`hoja_observacion.md`](hoja_observacion.md) | Hoja para anotar literalmente lo que dicen y hacen |
| [`cuestionarios.md`](cuestionarios.md) | SEQ (tras cada tarea) y SUS (al final) |
| [`../consent/consentimiento_estudio.md`](../consent/consentimiento_estudio.md) | Consentimiento informado |
| [`datos/observaciones.csv`](datos/observaciones.csv), [`datos/cuestionarios.csv`](datos/cuestionarios.csv) | **Aquí están los datos reales** (30 observaciones y 5 cuestionarios) |

## Estado (honesto)
Las sesiones **se realizaron el 02 y el 03/12/2026** con **5 personas** (P1 en la ronda 1 y P2 a P5 en la ronda 2), frente al mínimo de 3 que exige el estudio y a las 6 previstas, y ninguna de ellas fue el autor. Los CSV de `datos/` tienen las 30 observaciones y los 5 cuestionarios, las hojas originales están en `hojas_rellenas/` y el informe de E8 está en `../../results/E8/2026-12-03_004916_nogit`. **Nada de lo que aparece en la memoria como resultado de E8 está inventado**, y sus cifras salen de esos ficheros.

## Cómo completarlo
1. Imprime el consentimiento y la hoja de observación; prepara el sistema (`python -m bluffjack`).
2. Haz las sesiones siguiendo `guion_tareas.md`; anota **literalmente**.
3. Pasa las notas a `datos/observaciones.csv` y `datos/cuestionarios.csv` (anónimos: P1, P2…).
4. python -m experiments.ejecutar E8 → tablas y figuras en `results/E8/`.
5. Pasa los problemas graves a `../design_changes.md` y a la sección «Evaluación con usuarios» de la memoria (guion, participantes, métricas, observaciones literales, qué cambió y por qué).
