"""Aquí implemento un filtro de Kalman en una dimensión para suavizar el pulso y saber cuándo un valor está
viejo (sección 5.6). Mantengo una estimación de la frecuencia cardíaca x y su incertidumbre P. Cuando no llega
ninguna medida, la estimación no cambia pero la duda P crece, que es el paso de predecir, y cuando llega una
medida z con una relación señal-ruido snr, se mezcla con la estimación en proporción a cuánto me fío de ella,
que es el paso de actualizar.

Lo hago así porque el ruido de medida R lo hago mayor cuanto peor es el SNR, de modo que si la medida es mala
el filtro casi no se la cree y apenas se mueve. Además, viejo, que es cuando P supera un umbral, permite que
la interfaz pinte el valor en gris, de forma que el último pulso se mantiene en pantalla pero marcado como
antiguo, en vez de desaparecer de golpe o de mostrarse como si fuera actual.
"""

from __future__ import annotations

import math


class Kalman1D:
    """Aquí tengo un estimador escalar con ruido de proceso q y ruido de medida que depende del SNR."""

    def __init__(self, q: float = 0.5, r_base: float = 25.0, umbral_viejo: float = 120.0, p0: float = 400.0) -> None:
        self.q = q                      # cuánto puede cambiar el pulso real por segundo, en latidos al cuadrado por segundo
        self.r_base = r_base            # ruido de medida con SNR de 0 dB
        self.umbral_viejo = umbral_viejo
        self.x: float | None = None
        self.p = p0

    def predecir(self, dt: float) -> None:
        """El valor no cambia pero la duda crece con el tiempo, ya que P pasa a ser P más Q por dt."""
        self.p += self.q * max(dt, 0.0)

    def actualizar(self, z: float, snr_db: float) -> float:
        """Mezclo la medida z con la estimación. Un SNR bajo implica un R alto y por tanto un paso pequeño."""
        snr_lin = 10 ** (snr_db / 10.0)
        r = self.r_base / max(snr_lin, 0.05)          # el suelo de 0,05 evita un R infinito con un SNR muy negativo
        if self.x is None:
            self.x = z
            self.p = r
            return self.x
        k = self.p / (self.p + r)                      # ganancia de Kalman, entre 0 y 1
        self.x = self.x + k * (z - self.x)
        self.p = (1.0 - k) * self.p
        return self.x

    @property
    def viejo(self) -> bool:
        """Es verdadero si la incertidumbre es tan alta que el valor ya no es fiable."""
        return self.x is None or self.p > self.umbral_viejo

    def valor(self) -> float | None:
        return self.x

    def reiniciar(self) -> None:
        self.x, self.p = None, 400.0


def sigmoide_calidad(snr_db: float) -> float:
    """Calculo la calidad de 0 a 1 a partir del SNR, y 0 dB corresponde a una calidad de unos 0,5."""
    return 1.0 / (1.0 + math.exp(-0.5 * snr_db))
