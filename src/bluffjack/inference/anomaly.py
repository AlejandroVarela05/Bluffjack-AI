"""Aquí calculo la rareza, es decir, el aviso de "esto es raro en ti" (sección 5.15 A, uso 2). Dado el
embedding de 16 números de la ventana actual de un jugador, mido cuánto se aleja de los embeddings de su
propia calibración con la distancia de Mahalanobis, y lo convierto en un percentil de 0 a 100.

Lo hago así por tres motivos. Primero, la distancia de Mahalanobis tiene en cuenta cómo varía normalmente cada
dimensión y cómo se correlacionan entre sí, mientras que la euclídea trataría igual una variación habitual que
una rarísima. Segundo, en la calibración hay pocas ventanas, unas decenas, para estimar una covarianza de 16
por 16, de modo que la estimación sin más sería inestable, y por eso uso un encogimiento de Ledoit-Wolf, que
mezcla la covarianza muestral con una matriz diagonal de forma óptima y la deja invertible y estable. Tercero,
si el comportamiento es normal para esa persona, la distancia al cuadrado sigue aproximadamente una
chi-cuadrado de 16 grados de libertad, así que el percentil se lee en esa distribución, donde 50 es normal y
99 es muy raro.
"""

from __future__ import annotations

import numpy as np
from scipy.stats import chi2


def covarianza_ledoit_wolf(X: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Devuelvo la media y la covarianza encogida usando el estimador analítico de Ledoit y Wolf (2004)."""
    n, p = X.shape
    mu = X.mean(axis=0)
    Xc = X - mu
    S = Xc.T @ Xc / n
    # objetivo del encogimiento, que es una matriz identidad multiplicada por m
    m = np.trace(S) / p
    d2 = np.sum((S - m * np.eye(p)) ** 2) / p
    # b2 mide cuánto ruido hay en S, y cuanto más ruido, más encojo hacia la matriz m por la identidad.
    b2 = sum(np.sum((np.outer(x, x) - S) ** 2) for x in Xc) / (n**2 * p)
    b2 = min(b2, d2)
    a2 = d2 - b2
    if d2 <= 1e-12:
        return mu, m * np.eye(p)
    return mu, (b2 / d2) * m * np.eye(p) + (a2 / d2) * S


class Rareza:
    """Aquí hay una instancia por asiento, que se ajusta con los embeddings de la calibración."""

    def __init__(self, grados: int = 16) -> None:
        self.grados = grados
        self._mu: dict[int, np.ndarray] = {}
        self._inv: dict[int, np.ndarray] = {}

    def ajustar(self, asiento: int, embeddings_calibracion: np.ndarray) -> None:
        """Guardo la media y la covarianza encogida de ese asiento. Necesito al menos 3 ventanas para que
        tenga sentido.
        """
        if len(embeddings_calibracion) < 3:
            return
        mu, cov = covarianza_ledoit_wolf(np.asarray(embeddings_calibracion, dtype=float))
        self._mu[asiento] = mu
        self._inv[asiento] = np.linalg.inv(cov + 1e-9 * np.eye(len(mu)))

    def rareza(self, asiento: int, e: np.ndarray) -> float:
        """Devuelvo el percentil de 0 a 100 de la distancia al cuadrado entre el embedding y la media, medida
        con la inversa de la covarianza, dentro de una chi-cuadrado. Sin ajuste previo devuelvo 50.
        """
        if asiento not in self._mu:
            return 50.0
        d = np.asarray(e, dtype=float) - self._mu[asiento]
        d2 = float(d @ self._inv[asiento] @ d)
        return float(chi2.cdf(d2, df=self.grados) * 100.0)
