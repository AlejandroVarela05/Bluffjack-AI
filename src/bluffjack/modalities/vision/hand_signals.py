"""Aquí detecto la mano a la cara, que es el gesto adaptador, y la inquietud de manos (secciones 5.5 y 18.9).
Un gesto adaptador, como tocarse la nariz, la boca o el cuello, se detecta cuando la distancia de las yemas de
los dedos a esas zonas, normalizada por la distancia entre los ojos, baja de un umbral de entrada (0,35) y se
mantiene al menos 3 fotogramas. Se cierra al superar un umbral de salida mayor (0,5) y luego hay un periodo
refractario de 1 s para no contarlo dos veces. Por otro lado, la inquietud es la energía de la velocidad de
las muñecas en los últimos 2 s dividida por la de la línea base del jugador. Así mismo, descarto las manos que
sostienen las cartas cerca de la cara durante la ventana de observación, ya que eso es mirar la carta y no un
gesto.

Lo hago así porque normalizar por la distancia entre ojos hace que el umbral valga igual cerca o lejos de la
cámara. La histéresis, con dos umbrales, más el periodo refractario son exactamente las dos herramientas que
vimos en el tema 4.3 para segmentar gestos sin contar el mismo varias veces.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import Any

import numpy as np

# Índices de MediaPipe, que son las yemas de la mano, es decir, pulgar, índice, corazón, anular y meñique, y
# los puntos de la cara.
YEMAS = (4, 8, 12, 16, 20)
MUNECA = 0
NARIZ, BOCA, MENTON = 1, 13, 152
OJO_IZQ, OJO_DER = 33, 263

ENTRADA, SALIDA = 0.35, 0.5
FOTOGRAMAS_MIN = 3
REFRACTARIO_S = 1.0


@dataclass
class SenalesManos:
    """Aquí tengo el detector de gestos de manos de un solo asiento."""

    asiento: int
    energia_basal: float = 1.0                     # la fija la calibración
    _estado: str = "normal"
    _n_cerca: int = 0
    _t_inicio: float = 0.0
    _zona: str = ""
    _min_d: float = 9.9
    _t_refractario: float = -1e9
    _vel: deque = field(default_factory=lambda: deque(maxlen=90))      # instante y velocidad de las muñecas
    _prev: dict[int, tuple[float, np.ndarray]] = field(default_factory=dict)

    @staticmethod
    def _distancia_a_zonas(mano: np.ndarray, cara: np.ndarray) -> tuple[float, str]:
        """Calculo la distancia mínima, normalizada por la distancia entre ojos, de las yemas a la nariz, la
        boca y el cuello.
        """
        ojos = np.linalg.norm(cara[OJO_IZQ, :2] - cara[OJO_DER, :2])
        if ojos < 1e-6:
            return 9.9, ""
        # El cuello lo aproximo como un punto bajo el mentón, a un tercio de la altura de la cara.
        cuello = cara[MENTON, :2] + np.array([0.0, 0.5 * ojos * 1.2])
        zonas = {"nariz": cara[NARIZ, :2], "boca": cara[BOCA, :2], "cuello": cuello}
        mejor, nombre = 9.9, ""
        for z, punto in zonas.items():
            d = min(np.linalg.norm(mano[i, :2] - punto) for i in YEMAS) / ojos
            if d < mejor:
                mejor, nombre = float(d), z
        return mejor, nombre

    def fotograma(self, t: float, manos: list[np.ndarray], cara: np.ndarray | None,
                  en_ventana_observacion: bool = False) -> list[dict[str, Any]]:
        """El parámetro manos es la lista de arrays (21, 3) de la mano de este asiento, y cara es un array
        (478, 3) o None.
        """
        eventos: list[dict[str, Any]] = []
        for k, mano in enumerate(manos):
            self._registrar_velocidad(k, t, mano[MUNECA, :2])
        if cara is None or not manos:
            return eventos
        d, zona = min((self._distancia_a_zonas(m, cara) for m in manos), key=lambda x: x[0])

        if self._estado == "normal":
            if d < ENTRADA and (t - self._t_refractario) > REFRACTARIO_S:
                self._n_cerca += 1
                if self._n_cerca == 1:
                    self._t_inicio, self._zona, self._min_d = t, zona, d
                if self._n_cerca >= FOTOGRAMAS_MIN:
                    # Si estamos en la ventana de observación y la mano sujeta una carta cerca de la cara, es
                    # mirar la carta y por eso lo ignoro, aunque sigo esperando a que baje la mano.
                    if en_ventana_observacion:
                        self._estado = "ignorado"
                    else:
                        self._estado = "gesto"
            else:
                self._n_cerca = 0
        elif self._estado in ("gesto", "ignorado"):
            self._min_d = min(self._min_d, d)
            if d > SALIDA:                                          # umbral de salida mayor, así que cierro
                if self._estado == "gesto":
                    eventos.append({"kind": "ADAPTOR", "value": {
                        "zona": self._zona, "dur": t - self._t_inicio, "dist_min": self._min_d}})
                self._estado, self._n_cerca = "normal", 0
                self._t_refractario = t                              # periodo refractario de 1 s
        return eventos

    def _registrar_velocidad(self, k: int, t: float, muneca: np.ndarray) -> None:
        previo = self._prev.get(k)
        if previo is not None and t > previo[0]:
            v = float(np.linalg.norm(muneca - previo[1]) / (t - previo[0]))
            self._vel.append((t, v))
        self._prev[k] = (t, muneca.copy())

    def inquietud(self, t: float) -> float:
        """Calculo la energía de la velocidad de las muñecas en los últimos 2 s dividida por la basal, de modo
        que 1 es lo normal.
        """
        recientes = [v for ti, v in self._vel if t - ti <= 2.0]
        if len(recientes) < 5:
            return 1.0
        energia = float(np.mean(np.square(recientes)))
        return energia / max(self.energia_basal, 1e-6)

    def calibrar_inquietud(self, t: float) -> None:
        """Fijo la energía basal con lo que pasó en los últimos segundos de reposo."""
        recientes = [v for ti, v in self._vel if t - ti <= 15.0]
        if len(recientes) >= 5:
            self.energia_basal = max(float(np.mean(np.square(recientes))), 1e-4)
