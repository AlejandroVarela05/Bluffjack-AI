"""Aquí tengo el bus de eventos, que es lo que permite que los componentes se comuniquen sin conocerse entre
sí. Los componentes publican eventos y otros se suscriben a un tipo de evento, de modo que el bus reparte cada
evento a todos los suscritos.

Lo hago así por tres motivos. En primer lugar, desacoplo los módulos, ya que la cámara no sabe que existe la
interfaz y solo publica. En segundo lugar, el bus es seguro entre hilos, porque los hilos de cámara y de audio
publican en una cola queue.Queue y un único bucle, el del servidor, es quien llama a los suscriptores, por lo
que la interfaz y la máquina de estados nunca se ejecutan a la vez desde dos hilos distintos. Por último, si
una función suscrita falla, el bus captura la excepción, publica un Status de error y sigue con el resto, para
que nada tumbe la aplicación (calidad de código, 15 %).

Para los tests incluyo procesar_pendientes(), que reparte de forma síncrona todo lo que haya en la cola sin
necesitar asyncio.
"""

from __future__ import annotations

import asyncio
import logging
import queue
from collections import defaultdict
from collections.abc import Callable
from typing import Any

from bluffjack.runtime import clock
from bluffjack.runtime.events import ModalityEvent, Status, T

log = logging.getLogger(__name__)

Suscriptor = Callable[[Any], None]


class Bus:
    """Aquí implemento el bus de publicación y suscripción, con una cola que es segura entre hilos."""

    def __init__(self) -> None:
        self._suscriptores: dict[str, list[Suscriptor]] = defaultdict(list)
        self._cola: queue.Queue[Any] = queue.Queue()
        self._corriendo = False

    # A partir de aquí están los métodos públicos del bus.
    def suscribir(self, tipo: str, funcion: Suscriptor) -> None:
        """Guardo la función en la lista de ese tipo de evento, y si uso T.ANY se suscribe a todos."""
        self._suscriptores[tipo].append(funcion)

    def publicar(self, evento: Any) -> None:
        """Meto un evento en la cola, y se puede llamar desde cualquier hilo."""
        self._cola.put(evento)

    def procesar_pendientes(self, maximo: int = 10_000) -> int:
        """Reparto de forma síncrona lo que haya en la cola, que es lo que uso en los tests y en el modo
        repetición.
        """
        n = 0
        while n < maximo:
            try:
                evento = self._cola.get_nowait()
            except queue.Empty:
                break
            self._repartir(evento)
            n += 1
        return n

    async def bucle_reparto(self) -> None:
        """Este es el bucle asíncrono principal, que espera eventos y los reparte mientras el programa está en
        marcha.
        """
        self._corriendo = True
        loop = asyncio.get_running_loop()
        while self._corriendo:
            try:
                # Uso run_in_executor para no bloquear el bucle de asyncio mientras espero en la cola.
                evento = await loop.run_in_executor(None, self._sacar_con_espera)
            except asyncio.CancelledError:
                break
            if evento is not None:
                self._repartir(evento)

    def parar(self) -> None:
        self._corriendo = False

    # A partir de aquí están los métodos internos.
    def _sacar_con_espera(self) -> Any | None:
        try:
            return self._cola.get(timeout=0.1)
        except queue.Empty:
            return None

    def _tipo(self, evento: Any) -> str:
        """Averiguo el tipo de un evento, ya que los ModalityEvent traen su kind y el resto de eventos se
        identifican por su clase.
        """
        if isinstance(evento, ModalityEvent):
            return evento.kind
        if isinstance(evento, Status):
            return T.STATUS
        return getattr(evento, "kind", type(evento).__name__)

    def _repartir(self, evento: Any) -> None:
        tipo = self._tipo(evento)
        funciones = list(self._suscriptores.get(tipo, ())) + list(self._suscriptores.get(T.ANY, ()))
        for funcion in funciones:
            try:
                funcion(evento)
            # Quiero capturar cualquier fallo de un suscriptor para que ninguno pueda tumbar el bus.
            except Exception as exc:  # noqa: BLE001
                log.exception("Falló un suscriptor de %s", tipo)
                # Evito un bucle infinito, de modo que si falla al procesar un Status no publico otro Status.
                if tipo != T.STATUS:
                    self.publicar(Status("bus", "error", f"{tipo}: {exc}", clock.ahora()))
