"""Aquí calculo la actividad de los labios de cada asiento para saber quién está hablando (sección 5.7). Por
cada fotograma calculo la apertura de la boca, que es la distancia entre el labio superior y el inferior
dividida por el ancho de la boca, y la guardo con su instante. La función actividad(asiento, t0, t1) devuelve
la desviación típica de esa apertura en el intervalo, de modo que habla quien más mueve la boca.

Lo hago así porque, con un solo micrófono para dos jugadores, la imagen dice quién habla (tema 4.4, datos
heterogéneos). Uso la desviación de la apertura y no su valor absoluto porque una boca abierta en reposo, por
ejemplo por sorpresa, no es lo mismo que una boca moviéndose para articular. Si no hay muestras de un asiento,
porque no se ve su cara, devuelvo None y la fusión no se fía de los labios.
"""

from __future__ import annotations

from collections import deque

import numpy as np

# Índices de la malla facial de MediaPipe, que son el labio superior interno, el inferior interno y las
# comisuras.
LABIO_SUP, LABIO_INF, COMISURA_IZQ, COMISURA_DER = 13, 14, 61, 291


def apertura_boca(puntos: np.ndarray) -> float:
    """Calculo la apertura normalizada de la boca a partir de los 478 puntos (x, y) de la cara."""
    alto = np.linalg.norm(puntos[LABIO_SUP, :2] - puntos[LABIO_INF, :2])
    ancho = np.linalg.norm(puntos[COMISURA_IZQ, :2] - puntos[COMISURA_DER, :2])
    return float(alto / ancho) if ancho > 1e-6 else 0.0


class ActividadLabios:
    """Aquí guardo la serie temporal de aperturas por asiento, y cumple el protocolo ProveedorLabios de la
    fusión.
    """

    def __init__(self, memoria_s: float = 20.0) -> None:
        self.memoria_s = memoria_s
        self._serie: dict[int, deque[tuple[float, float]]] = {1: deque(), 2: deque()}

    def registrar(self, asiento: int, t: float, apertura: float) -> None:
        cola = self._serie[asiento]
        cola.append((t, apertura))
        while cola and t - cola[0][0] > self.memoria_s:
            cola.popleft()

    def actividad(self, asiento: int, t_inicio: float, t_fin: float) -> float | None:
        """Devuelvo la desviación típica de la apertura en el intervalo entre t_inicio y t_fin, o None si hay
        menos de 3 muestras.
        """
        valores = [a for t, a in self._serie[asiento] if t_inicio <= t <= t_fin]
        if len(valores) < 3:
            return None
        return float(np.std(valores))
