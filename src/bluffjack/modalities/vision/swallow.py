"""Aquí tengo el detector experimental de tragar saliva (sección 5.13). Miro una franja del cuello justo
debajo de la barbilla y calculo el flujo óptico vertical (Farnebäck) entre fotogramas. A ese desplazamiento
vertical medio le resto el movimiento vertical de la nariz, para quitar el cabeceo. Un trago es una subida y
una bajada del cuello en 0,5 a 1,5 s, con una amplitud mayor que k veces σ basal, con la boca cerrada (jawOpen
menor que 0,1) y sin voz, y tras un trago hay un periodo refractario de 2 s.

Lo explico con honestidad. Los trabajos que detectan el trago por vídeo usan cámaras cerca del cuello o de
profundidad (Chesney et al., 2023), y a 1,2 m con una cámara normal es una apuesta y no una promesa. Se prueba
con tragos forzados en D2-mini y en las partidas, y si no funciona queda como alternativa probada y
descartada, que también suma en la memoria. La calidad es la proporción de piel visible en la franja, y con
barba, cuello alto o bufanda baja y la señal deja de usarse automáticamente.
"""

from __future__ import annotations

from collections import deque
from typing import Any

import numpy as np

DURACION_MIN_S, DURACION_MAX_S = 0.5, 1.5
REFRACTARIO_S = 2.0
K_SIGMA = 3.0
CALIDAD_PIEL_MIN = 0.4


def detectar_trago(t: np.ndarray, senal: np.ndarray, sigma: float, k: float = K_SIGMA) -> list[tuple[float, float]]:
    """Busco subidas y bajadas consecutivas en una serie de desplazamiento vertical.

    Devuelvo una lista de instante y amplitud. Es una función pura, sin OpenCV, para poder probarla con series
    sintéticas. Un trago es un pico positivo y uno negativo, o al revés, de amplitud mayor que k veces σ,
    separados de 0,5 a 1,5 s en total.
    """
    umbral = k * sigma
    eventos: list[tuple[float, float]] = []
    ultimo_t = -1e9
    i = 0
    n = len(senal)
    while i < n:
        if abs(senal[i]) > umbral:
            signo = np.sign(senal[i])
            # Busco el pico contrario dentro de la ventana permitida.
            for j in range(i + 1, n):
                if t[j] - t[i] > DURACION_MAX_S:
                    break
                if np.sign(senal[j]) == -signo and abs(senal[j]) > umbral:
                    dur = t[j] - t[i]
                    if dur >= 0.1 and (t[j] - t[i]) <= DURACION_MAX_S and t[i] - ultimo_t > REFRACTARIO_S:
                        eventos.append((float(t[i]), float(min(abs(senal[i]), abs(senal[j])))))
                        ultimo_t = float(t[j])
                    i = j
                    break
        i += 1
    return eventos


class DetectorTragar:
    """Aquí tengo el detector de un solo asiento, que necesita OpenCV para el flujo óptico."""

    def __init__(self, asiento: int, sigma_basal: float = 0.15) -> None:
        self.asiento = asiento
        self.sigma_basal = sigma_basal
        self._previa: np.ndarray | None = None
        self._serie: deque[tuple[float, float]] = deque(maxlen=120)
        self._t_ultimo = -1e9
        self.calidad = 0.0

    def fotograma(self, t: float, franja_gris: np.ndarray, proporcion_piel: float, mov_nariz_y: float,
                  jaw_open: float, hablando: bool) -> dict[str, Any] | None:
        """El parámetro franja_gris es el recorte en gris de la franja bajo la barbilla, con el mismo tamaño
        en todos los fotogramas.
        """
        import cv2

        self.calidad = float(min(1.0, proporcion_piel / (2 * CALIDAD_PIEL_MIN)))
        previa, self._previa = self._previa, franja_gris
        if previa is None or previa.shape != franja_gris.shape or proporcion_piel < CALIDAD_PIEL_MIN:
            # calidad baja, así que no publico nada, por ejemplo con el cuello con barba
            return None
        flujo = cv2.calcOpticalFlowFarneback(previa, franja_gris, None, 0.5, 2, 15, 2, 5, 1.1, 0)
        señal = float(flujo[..., 1].mean()) - mov_nariz_y   # desplazamiento vertical medio menos el de la nariz
        self._serie.append((t, señal))
        if jaw_open >= 0.1 or hablando or len(self._serie) < 30:
            return None
        ts = np.array([x[0] for x in self._serie])
        ss = np.cumsum([x[1] for x in self._serie])         # acumulo el desplazamiento para ver la subida y la bajada
        ss = ss - np.mean(ss)
        for t_ev, amp in detectar_trago(ts, ss, self.sigma_basal):
            if t_ev > self._t_ultimo + REFRACTARIO_S and t - t_ev < 1.0:
                self._t_ultimo = t_ev
                return {"kind": "SWALLOW", "value": {"amp": amp}, "quality": self.calidad}
        return None
