# Casos de uso (v2)

Diagrama general y una ficha por caso con **actor, precondición, flujo principal, flujos alternativos y flujos de error** (los exige la rúbrica de «diseño de interacción»).
Los casos salen de las personas del apartado 3.2 de la arquitectura: *grupo de amigos en una partida casera*, *jugador que entrena su autocontrol* y *espectador*.

```mermaid
flowchart LR
    J[Jugador] --> UC1(Calibrarse)
    J --> UC2(Mirar la carta)
    J --> UC3(Apostar)
    J --> UC4(Enseñar carta)
    UC4 -. extiende .-> UC5(Confirmar carta)
    J --> UC6(Showdown y auditoría)
    J --> UC7(Ver perfil)
    J --> UC8(Borrar datos)
    E[Espectador] --> UC9(Ver la mesa)
    S[(Sistema)] --> UC10(Degradar modalidades)
    UC3 -. incluye .-> UC10
    UC1 -. incluye .-> UC10
```

> Las fichas siguen el formato de la unidad 1.4 (DCU): qué hace el actor, qué pasa si algo no llega, llega mal o llega tarde.

---

## UC1 · Calibrarse
- **Actor:** jugador (dos asientos a la vez). **Precondición:** ha aceptado el aviso de P0; la cámara y el micrófono están disponibles (si no, ver UC10).
- **Flujo principal:** 1) se coloca en la silueta (0-5 s) → 2) permanece quieto mirando la mesa (5-20 s, línea base de blendshapes, parpadeo, mirada, manos, pulso) → 3) lee una frase en voz alta (20-27 s: F0, intensidad, embedding de voz, apertura de labios) → 4) empuja fichas al bote 3 veces (27-35 s) → la mano puede empezar.
- **Alternativos:** jugador conocido → reposo de 10 s y calibración total de 15 s. «Jugar sin biometría» → se salta y ese asiento no publica rasgos.
- **Errores:** *no llega* (un asiento sin cara) → «Acércate / más luz» y tras 60 s se permite seguir con calibración parcial marcada en pantalla. *Llega mal* (mucho movimiento) → se repite el tramo. *Llega tarde* → tras 60 s se ofrece seguir con calibración parcial.

## UC2 · Mirar la carta (ventana de observación)
- **Actor:** jugador; **sistema** como crupier. **Precondición:** cartas repartidas (o el jugador ha pedido carta).
- **Flujo principal:** el **narrador** dice «podéis mirar las cartas» → el sistema abre una ventana de 5 s por asiento (instante exacto y conocido) y guarda su huella (eventos faciales breves, mirada, parpadeo, manos).
- **Alternativos:** si pide carta, nueva ventana solo para ese jugador. **Errores:** si un jugador sale de cámara, su ventana se marca «sin datos»; si las cartas ocultan la cara se usan frente y ojos y se amplía la incertidumbre.

## UC3 · Apostar
- **Actor:** jugador. **Precondición:** fase de apuestas y es su turno.
- **Flujo principal:** dice «apuesto veinte» (o `A`+`20`+Intro) y empuja fichas al bote → la fusión comprueba voz, labios y turno → la máquina de estados aplica la acción → la mesa se actualiza en < 1 s.
- **Alternativos:** «paso», «igualo», «subo a…», «me retiro» (o `K`, `C`, `R`, `F`). **Deshacer** con `Ctrl+Z` durante 5 s.
- **Errores:** *no llega* → recordatorio a los 10 s (nunca avanza solo). *Llega mal* (orden ilegal, p. ej. «subo» cuando toca pedir carta) → se rechaza y se explica qué se puede decir ahora. *Llega tarde* → se aplica solo si el estado no cambió entretanto. Hablante dudoso → «¿lo dice el jugador 2?».

## UC4 · Enseñar carta
- **Actor:** jugador que ha pedido carta. **Precondición:** ventana de robo terminada.
- **Flujo principal:** elige cuál de sus dos ocultas deja boca abajo, voltea la otra y la dice: «enseño reina de picas» → la carta pasa a visible, se recalcula la probabilidad pública de pasarse.
- **Alternativos:** selector de carta por teclado (`V`+valor+palo). **Errores:** *no llega* → a los 8 s el narrador recuerda qué falta y se muestra el selector. *Llega mal* → ver UC5. *Llega tarde* → «¿era para el turno anterior?».

## UC5 · Confirmar carta (n-best)
- **Actor:** jugador. **Precondición:** confianza del ASR < 0,92, carta ya presente en la mesa o alternativas muy próximas.
- **Flujo principal:** aparecen 2-3 candidatas como imágenes grandes → el jugador elige con `1/2/3`, clic o voz («uno», «dos»…) → se aplica la carta elegida con confianza 1.
- **Alternativos:** «otra» / `Esc` → se vuelve a pedir la carta. **Errores:** una carta duplicada nunca se acepta en silencio (prevención de errores, Nielsen 5).

## UC6 · Showdown y auditoría
- **Actor:** ambos jugadores; sistema. **Precondición:** ambos se han plantado (o uno se retira y el ganador accede a enseñar).
- **Flujo principal:** cada uno descubre y dice su carta oculta → se calculan sumas y ganador → el sistema **etiqueta** cada decisión (engañosa/honesta) con la tabla 7.5, la compara con lo que sospechaba, actualiza el modelo del jugador y muestra «lo que dejaste ver» con las tres señales que más pesaron y el marcador IA vs rival.
- **Alternativos:** retirada → el ganador puede enseñar su carta «para que el sistema aprenda»; si no, esa mano no se etiqueta. **Errores:** si el LLM del resumen tarda más de 3 s o inventa un dato, se usa la plantilla.

## UC7 · Ver perfil
- **Actor:** jugador. **Precondición:** sesión en revisión o resumen. **Flujo principal:** P6 con radar de estilo, nivel declarado vs observado, aciertos del sistema con esa persona y botón «borrar mi perfil».
- **Errores:** jugador temporal (sin «recuérdame») → se indica que no se guarda nada.

## UC8 · Borrar datos
- **Actor:** jugador. **Flujo principal:** en P5 pulsa «Borrar mis datos» → se eliminan los registros de la sesión y los perfiles de esta sesión → mensaje de confirmación. **Garantía:** nunca hubo vídeo ni audio guardados.

## UC9 · Ver la mesa (espectador)
- **Actor:** espectador. **Flujo principal:** mira la pantalla: bote, cartas visibles, probabilidades y el momento clave de cada mano, sin jerga técnica. El **modo proyector** (`P`) agranda todo.

## UC10 · Degradar modalidades (sistema)
- **Actor:** sistema. **Disparador:** calidad de una modalidad < 0,5 durante más de 1 s (histéresis: vuelve tras 2 s buenos).
- **Flujo principal:** se marca la modalidad como no disponible → banner con lo que ocurre y a qué se pasa (tabla 4.5: cara → solo voz; pulso → excluido del índice; micro → teclado; narrador → subtítulos; cámara → reconectar cada 2 s).
- **Garantía:** los fallos de una modalidad **nunca cambian la fase del juego**; solo cambian pesos y banners.
