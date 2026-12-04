"""Aquí tengo los sonidos cortos de la mesa, que son el de carta, el de fichas y el de "te escucho" (secciones
5.11 y 8.3). Traduzco los eventos del juego en eventos de sonido, output.sound, que el servidor reenvía al
navegador. El navegador los genera con la API de audio, usando osciladores y ruido filtrado, los precarga al
abrir la página, no bloquea y tiene un volumen propio, separado del volumen del narrador.

Lo hago así porque no dependo de archivos de audio de terceros, con lo que no hay problemas de licencia ni
peso extra, y porque los sonidos son tan cortos que se generan al instante. Además, el volumen separado deja
bajar los efectos sin perder la voz del narrador, y al revés. El tono de "te escucho" lo publica la fisión en
cuanto el VAD detecta voz, en menos de 100 ms.
"""

from __future__ import annotations

from bluffjack.runtime import clock
from bluffjack.runtime.bus import Bus
from bluffjack.runtime.events import ModalityEvent, T

# Qué evento de la máquina de estados produce qué sonido.
SONIDO_POR_EVENTO = {
    "carta_ensenada": "carta", "carta_revelada": "carta", "reparto": "carta",
    "turno_apuesta": None, "ganador": "fichas", "empate": "fichas",
}
SONIDO_POR_ACCION = {"apostar": "fichas", "subir": "fichas", "igualar": "fichas"}


class Sonidos:
    """Convierto eventos del juego en eventos SOUND."""

    def __init__(self, bus: Bus) -> None:
        self.bus = bus
        bus.suscribir(T.STATE, self._al_estado)
        bus.suscribir(T.COMMAND, self._al_comando)

    def _emitir(self, nombre: str | None) -> None:
        if nombre:
            self.bus.publicar(ModalityEvent(kind=T.SOUND, value=nombre, t_start=clock.ahora()))

    def _al_estado(self, ev: ModalityEvent) -> None:
        if isinstance(ev.value, dict):
            self._emitir(SONIDO_POR_EVENTO.get(ev.value.get("evento", "")))

    def _al_comando(self, ev: ModalityEvent) -> None:
        if isinstance(ev.value, dict):
            self._emitir(SONIDO_POR_ACCION.get(ev.value.get("kind", "")))
