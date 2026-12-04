"""Aquí mido la latencia de cada etapa del sistema, para el experimento E2 y el panel F2. Cada etapa (cara,
manos, rPPG, VAD, ASR, fusión, pintado en el navegador y demás) llama a marcar con su nombre, su instante de
inicio y el de fin, y yo guardo las duraciones en un búfer circular por etapa. La función resumen devuelve el
percentil 50, el percentil 95 y el máximo de cada una, y al cerrar se vuelcan a results.

Lo hago así por varios motivos. Los requisitos de la sección 3.4 están en percentiles, por ejemplo que el peor
fotograma de visión en el p95 tarde menos de 33 ms, y no en medias, ya que una media bonita puede esconder
tirones que el usuario sí nota. El tiempo de pintado lo mide el propio navegador, desde la marca de tiempo del
mensaje state hasta el momento en que se pinta, y lo devuelve al servidor, de modo que mido también la red
local y no solo Python. Por último, uso un búfer limitado, una deque, para que medir no consuma memoria sin
fin durante una demo larga.
"""

from __future__ import annotations

import json
import threading
from collections import defaultdict, deque
from pathlib import Path

import numpy as np

CAPACIDAD = 5000


class Telemetria:
    """Aquí guardo los búferes de latencia por etapa, que son seguros entre hilos."""

    def __init__(self, capacidad: int = CAPACIDAD) -> None:
        self._duraciones: dict[str, deque[float]] = defaultdict(lambda: deque(maxlen=capacidad))
        self._cerrojo = threading.Lock()

    def marcar(self, etapa: str, t_inicio: float, t_fin: float) -> None:
        """Guardo la duración, en milisegundos, de una pasada de la etapa indicada."""
        with self._cerrojo:
            self._duraciones[etapa].append((t_fin - t_inicio) * 1000.0)

    def resumen(self) -> dict[str, dict[str, float]]:
        """Devuelvo, para cada etapa, el número de muestras, el percentil 50, el percentil 95 y el máximo,
        todo en milisegundos.
        """
        with self._cerrojo:
            copia = {e: np.array(v) for e, v in self._duraciones.items() if len(v)}
        return {e: {"n": int(len(a)), "p50": float(np.percentile(a, 50)), "p95": float(np.percentile(a, 95)),
                    "max": float(a.max())} for e, a in copia.items()}

    def volcar(self, ruta: Path) -> None:
        """Escribo el resumen en un JSON, que recoge E2 y el informe de la sesión."""
        ruta.parent.mkdir(parents=True, exist_ok=True)
        ruta.write_text(json.dumps(self.resumen(), indent=2), encoding="utf-8")
