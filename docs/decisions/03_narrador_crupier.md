# 03 · Lo dice el narrador (crupier), no un humano

**Estado:** Aplicada

## Contexto
«Podéis mirar las cartas» lo decía una persona, con un instante impreciso.

## Alternativas consideradas
Humano que lo dice · narrador sintético que lo dice y abre la ventana.

## Decisión
El narrador por voz sintética abre la ventana de observación en un instante exacto y conocido, sin depender del ASR ni de su latencia; el bucle de interacción queda cerrado por diseño.

## Evidencia / dónde está
`interaction/game_fsm.py` (estado VENTANA, temporizador de 5 s) y `interaction/fission.py`.
