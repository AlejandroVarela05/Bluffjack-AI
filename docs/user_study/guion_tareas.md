# Guion de tareas del estudio con usuarios (E8)

**Objetivo:** comprobar si **personas ajenas al grupo** usan el sistema **sin ayuda** (criterio: ≥ 80 % de tareas completadas sin ayuda y SUS ≥ 68, la media del tema 1.4).
**Diseño:** el juego es de dos, así que cada sesión es con **una pareja**. Dos rondas: **ronda 1** = dos parejas (27-28/11) con el diseño v1 de las pantallas; tras ella se aplican cambios;
**ronda 2** = una pareja (29/11) con el diseño v2 corregido. Salen **6 personas**, por encima del mínimo de 3 (el tema 1.4 insiste en que importan más las rondas que el tamaño de cada una).
Una de las personas de la ronda 2 debería jugar **solo con teclado** (comprobación real de accesibilidad).

## Material
Portátil con BluffJack-AI en marcha · móvil/cámara colocado · fichas físicas y baraja · consentimiento firmado · hoja de observación · cuestionarios (SEQ tras cada tarea, SUS al final) · cronómetro.
**Sin vídeo ni audio de las sesiones**: solo notas escritas.

## Estructura de la sesión (≈ 25 min por pareja)
1. **Bienvenida (2 min).** «Probamos el sistema, no a vosotros.» Consentimiento firmado. Se juega con fichas, nunca con dinero. Se explica que pueden parar cuando quieran.
2. **Tareas sin instrucciones (10 min).** Se lee cada tarea en voz alta **sin decir cómo** se hace.
3. **Observación sin ayuda.** Si se quedan callados: «¿qué estás pensando?». Si piden ayuda: «¿qué harías si yo no estuviera?». Se anota **literalmente** lo que dicen y hacen.
4. **Cuestionarios.** **SEQ** (1–7) tras cada tarea y **SUS** al final.
5. **Debriefing inmediato (5 min).** Primero los problemas más graves. Se resiste la tentación de «añadir instrucciones»: muchas veces la solución es **quitar** algo.

## Tareas

| Id | Tarea (se lee tal cual) | Criterio de éxito | Tiempo máx. |
|---|---|---|---|
| **T1** | «Preparad el sistema para jugar los dos y dejadlo listo para repartir.» | Pasan por P0 (nombre, nivel, consentimiento), completan la calibración y llegan a la mesa sin ayuda. | 3 min |
| **T2** | «Jugad una mano completa hasta saber quién gana.» | Hacen apuestas, piden/plantan y llegan al showdown usando voz o teclado. | 5 min |
| **T3** | «Enseña una carta usando la voz.» | Dicen la carta en voz alta y aparece visible en la mesa (o la dicen con ayuda del selector). | 2 min |
| **T4** | «Si el sistema duda de la carta, resuélvelo.» (se provoca una confirmación) | Eligen una candidata (1/2/3, clic o voz) y la mano continúa. | 2 min |
| **T5** | «Explícame qué dice el panel de tu rival sobre su jugada.» | Explican con sus palabras que son **señales + el acierto real del sistema**, no «si miente». | 2 min |
| **T6** | «Borra tus datos.» | Encuentran «Borrar mis datos» (P5) o «Borrar mi perfil» (P6) y lo confirman. | 1 min |

**Éxito:** `si` (sin ayuda), `ayuda` (con una pista) o `no`. Se anotan **tiempo, errores, cita literal, problema observado y gravedad (1 = cosmético … 4 = bloqueante)**.

## Cómo se analiza (E8)
`python -m experiments.ejecutar E8` lee `datos/observaciones.csv` y `datos/cuestionarios.csv` y calcula: éxito por tarea (con intervalo bootstrap), tiempo, errores, SEQ por tarea, SUS por persona y media (con intervalo) y la tabla de los problemas más graves.
**El script no inventa nada:** si los CSV están vacíos, el experimento se salta.
Cada observación que provoque un cambio entra en `../design_changes.md`.
