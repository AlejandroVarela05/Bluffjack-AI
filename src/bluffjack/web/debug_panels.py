"""Aquí tengo los paneles de la demostración, que son las latencias en vivo (F2) y los fallos provocados a
voluntad (F5 a F9) (sección 8.3). La función mensaje_telemetria junta las latencias por etapa (p50, p95 y
máximo), el uso de recursos (RAM, CPU y memoria de vídeo) y los fallos activos en un único mensaje telemetry
para el panel F2. Por otro lado, alternar_fallo activa o desactiva el fallo de una tecla de F5 a F9, lo
registra como evento fault y se lo dice al navegador.

Lo hago así porque la demo pesa un 30 % de la nota de defensa y la rúbrica pide mostrar también los límites,
es decir, qué pasa cuando falla algo. Con las teclas F5 a F9 los fallos (cortar la cámara, meter ruido, tapar
una cara, quitar el micro y apagar la luz) ocurren de forma limpia y repetible, y con F2 enseño las latencias
reales en lugar de afirmarlas. Además, cada fallo se activa y se desactiva con la misma tecla y queda
registrado para E7.
"""

from __future__ import annotations

from typing import Any

from bluffjack.runtime import clock
from bluffjack.runtime.bus import Bus
from bluffjack.runtime.events import ModalityEvent, T
from bluffjack.runtime.faults import FALLOS_POR_TECLA, Fallos
from bluffjack.telemetry import resources
from bluffjack.telemetry.latency import Telemetria
from bluffjack.web import protocol


def mensaje_telemetria(telemetria: Telemetria, fallos: Fallos) -> dict[str, Any]:
    return protocol.telemetry(telemetria.resumen(), resources.muestrear(), fallos.todos())


def alternar_fallo(tecla: str, fallos: Fallos, bus: Bus) -> dict[str, Any]:
    """Activo o desactivo el fallo asociado a la tecla y devuelvo el mensaje fault para el navegador."""
    nombre = FALLOS_POR_TECLA[tecla]
    activo = fallos.alternar(nombre)
    bus.publicar(ModalityEvent(kind=T.FAULT, value={"nombre": nombre, "activo": activo, "tecla": tecla},
                               t_start=clock.ahora()))
    return protocol.fault(nombre, activo)
