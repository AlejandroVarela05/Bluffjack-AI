"""Aquí calculo la calidad, entre 0 y 1, de cada modalidad por asiento (sección 7.2). Convierto medidas
crudas, como la fracción de fotogramas con cara, la relación señal-ruido del pulso, la relación señal-ruido
del audio o la confianza del ASR, en un número entre 0 y 1 que dice cuánto me puedo fiar de esa modalidad
ahora mismo.

Lo hago así porque la calidad es la que decide los pesos en la fusión de señales y la que dispara los modos
degradados de interaction/policies.py. Al ser siempre un número de 0 a 1 comparable, cualquier modalidad se
puede ponderar con la misma fórmula y una modalidad con calidad baja simplemente pesa menos en vez de romper
nada.
"""

from __future__ import annotations

import math
from collections import deque

from bluffjack.runtime import clock
from bluffjack.runtime.bus import Bus
from bluffjack.runtime.events import ModalityEvent, T


def sigmoide(x: float) -> float:
    """Es la función logística, protegida contra desbordamientos con números muy grandes."""
    if x >= 0:
        return 1.0 / (1.0 + math.exp(-x))
    e = math.exp(x)
    return e / (1.0 + e)


def calidad_pulso(snr_db: float, centro_db: float = 0.0, pendiente: float = 0.5) -> float:
    """Paso el SNR espectral del pulso por una sigmoide, de modo que 0 dB da aproximadamente 0,5 y la calidad
    sube suavemente con más SNR.
    """
    return sigmoide(pendiente * (snr_db - centro_db))


def calidad_audio(snr_db: float, centro_db: float = 10.0, pendiente: float = 0.3) -> float:
    return sigmoide(pendiente * (snr_db - centro_db))


def calidad_cara(presencias: list[bool]) -> float:
    """Devuelvo la fracción de fotogramas con cara detectada en la ventana, que son los últimos 2 s."""
    return sum(presencias) / len(presencias) if presencias else 0.0


def calidad_cuello(proporcion_piel: float, minimo: float = 0.2) -> float:
    """Devuelvo la proporción de piel visible bajo la barbilla, normalizada para que el valor mínimo
    corresponda a una calidad de unos 0,5.
    """
    return min(1.0, max(0.0, proporcion_piel / (2 * minimo)))


class MonitorCalidad:
    """Voy guardando medidas y publico eventos QUALITY para que Politicas aplique la histéresis."""

    def __init__(self, bus: Bus, fps: float = 30.0, ventana_s: float = 2.0) -> None:
        self.bus = bus
        self._cara = {1: deque(maxlen=int(fps * ventana_s)), 2: deque(maxlen=int(fps * ventana_s))}
        self._manos = {1: deque(maxlen=int(fps * ventana_s)), 2: deque(maxlen=int(fps * ventana_s))}

    def fotograma(self, asiento: int, hay_cara: bool, hay_mano: bool) -> None:
        self._cara[asiento].append(hay_cara)
        self._manos[asiento].append(hay_mano)

    def publicar(self, asiento: int, modalidad: str, calidad: float) -> None:
        self.bus.publicar(ModalityEvent(
            kind=T.QUALITY, seat=asiento, value=modalidad, quality=float(calidad), t_start=clock.ahora()))

    def publicar_todas(self) -> None:
        """Calculo la calidad de cara y manos a partir de lo acumulado, y se llama unas 2 veces por segundo.
        """
        for s in (1, 2):
            if self._cara[s]:
                self.publicar(s, "cara", calidad_cara(list(self._cara[s])))
                self.publicar(s, "manos", calidad_cara(list(self._manos[s])))
