"""Aquí defino el ciclo de vida común de los componentes, siguiendo Prepare, Start, Cancel y Status de W3C
MMI. Establezco qué métodos tiene que ofrecer cualquier componente, como visión, audio o voz sintética, y un
gestor que los prepara en orden, mide cuánto tarda cada uno, los arranca y los para al salir en orden inverso.

Lo hago así porque en preparar() es donde se cargan los modelos y se hace una inferencia en vacío, de modo que
la primera orden real del jugador no tarda segundos (tema 2.3, precargar antes de necesitar). Asimismo, si un
componente opcional falla al cargar, por ejemplo el LLM, la aplicación arranca igual y lo marca como no
disponible, en lugar de caerse.
"""

from __future__ import annotations

import logging
import time
from abc import ABC, abstractmethod

from bluffjack.runtime.bus import Bus
from bluffjack.runtime.events import Status

log = logging.getLogger(__name__)


class Componente(ABC):
    """Aquí defino la interfaz que cumplen todos los componentes de modalidad."""

    nombre: str = "componente"
    opcional: bool = False   # si vale True, un fallo al prepararlo no impide que la aplicación arranque

    def __init__(self, bus: Bus) -> None:
        self.bus = bus
        self._estado = Status(self.nombre, "ok", "sin preparar")

    @abstractmethod
    def preparar(self) -> None:
        """Cargo los modelos y precaliento con una inferencia vacía."""

    @abstractmethod
    def iniciar(self) -> None:
        """Arranco los hilos o flujos."""

    @abstractmethod
    def parar(self) -> None:
        """Libero la cámara, el micrófono y los demás recursos."""

    def estado(self) -> Status:
        return self._estado

    def marcar(self, estado: str, mensaje: str = "") -> None:
        """Actualizo el estado y lo publico en el bus para que la interfaz lo pinte."""
        from bluffjack.runtime import clock

        self._estado = Status(self.nombre, estado, mensaje, clock.ahora())
        self.bus.publicar(self._estado)


class GestorCiclo:
    """Aquí preparo, arranco y paro una lista de componentes."""

    def __init__(self, componentes: list[Componente]) -> None:
        self.componentes = componentes
        self.tiempos_preparacion: dict[str, float] = {}
        self._iniciados: list[Componente] = []
        self._fallidos: set[str] = set()      # componentes cuya preparación falló, que por tanto no se arrancan

    def preparar_todos(self) -> None:
        for comp in self.componentes:
            t0 = time.perf_counter()
            try:
                comp.preparar()
                comp.marcar("ok", "preparado")
            except Exception as exc:  # noqa: BLE001
                log.warning("No pude preparar %s: %s", comp.nombre, exc)
                self._fallidos.add(comp.nombre)
                comp.marcar("error" if not comp.opcional else "degraded", f"no disponible: {exc}")
                if not comp.opcional:
                    log.warning("El componente obligatorio %s falló; sigo en modo degradado", comp.nombre)
            self.tiempos_preparacion[comp.nombre] = time.perf_counter() - t0

    def iniciar_todos(self) -> None:
        for comp in self.componentes:
            if comp.nombre in self._fallidos:
                continue        # no arranco un componente que no pudo cargar sus modelos
            try:
                comp.iniciar()
                self._iniciados.append(comp)
            except Exception as exc:  # noqa: BLE001
                log.exception("No pude iniciar %s", comp.nombre)
                comp.marcar("error", str(exc))

    def parar_todos(self) -> None:
        # Paro en orden inverso al de arranque, igual que se desmonta algo que se montó por capas.
        for comp in reversed(self._iniciados):
            try:
                comp.parar()
            except Exception:  # noqa: BLE001
                log.exception("Error al parar %s", comp.nombre)
        self._iniciados.clear()
