"""Aquí implemento el Dynamic Time Warping (DTW) con banda de Sakoe-Chiba, que sirve para tener plantillas de
gestos con pocos ejemplos (tema 4.3). Mido cuánto se parece una señal a una plantilla permitiendo que se
estiren o se encojan en el tiempo, de modo que dos empujes de fichas iguales pero a distinta velocidad siguen
siendo el mismo gesto. Con unos pocos ejemplos grabados por tipo de gesto, que son 8 tragos y 12 empujes en
D2-mini, clasifico cada evento nuevo por la plantilla más cercana.

Lo hago así porque es la técnica del tema para gestos con pocos ejemplos, cuando no hay datos para entrenar un
LSTM o un transformer desde cero. La banda de Sakoe-Chiba, del 10 %, limita cuánto se puede deformar el
tiempo, y por eso evita alineaciones absurdas y reduce el coste de O(n por m) a O(n por banda). Por último, lo
programo en numpy para no depender de ninguna librería extra.
"""

from __future__ import annotations

import numpy as np


def distancia(senal: np.ndarray, plantilla: np.ndarray, banda: float = 0.1) -> float:
    """Calculo la distancia DTW entre dos señales, de forma (T,) o (T, d), normalizada por la longitud del
    camino.
    """
    a = np.atleast_2d(np.asarray(senal, dtype=float).T).T if np.ndim(senal) == 1 else np.asarray(senal, dtype=float)
    b = np.atleast_2d(np.asarray(plantilla, dtype=float).T).T if np.ndim(plantilla) == 1 else np.asarray(plantilla, dtype=float)
    n, m = len(a), len(b)
    # La banda debe ser al menos la diferencia entre n y m para que exista un camino que llegue a la esquina
    # final.
    w = max(int(banda * max(n, m)), abs(n - m), 1)
    inf = np.inf
    coste = np.full((n + 1, m + 1), inf)
    coste[0, 0] = 0.0
    for i in range(1, n + 1):
        j0, j1 = max(1, i - w), min(m, i + w)
        for j in range(j0, j1 + 1):
            d = np.linalg.norm(a[i - 1] - b[j - 1])
            coste[i, j] = d + min(coste[i - 1, j], coste[i, j - 1], coste[i - 1, j - 1])
    return float(coste[n, m] / (n + m))


def normalizar(senal: np.ndarray) -> np.ndarray:
    """Dejo media 0 y desviación 1, así comparo la forma del gesto y no su amplitud absoluta."""
    s = np.asarray(senal, dtype=float)
    sd = s.std()
    return (s - s.mean()) / (sd if sd > 1e-9 else 1.0)


def clasificar(senal: np.ndarray, plantillas: dict[str, list[np.ndarray]], banda: float = 0.1) -> tuple[str, float]:
    """Devuelvo el tipo más cercano y su distancia, comparando con todas las plantillas de cada tipo."""
    s = normalizar(senal)
    mejor, mejor_d = "", np.inf
    for tipo, lista in plantillas.items():
        for p in lista:
            d = distancia(s, normalizar(p), banda)
            if d < mejor_d:
                mejor, mejor_d = tipo, d
    return mejor, float(mejor_d)


def elegir_umbral(ejemplos: list[np.ndarray], banda: float = 0.1, margen: float = 1.25) -> float:
    """Calculo el umbral de distancia dejando una repetición fuera, que es el método leave-one-out.

    Para cada ejemplo calculo su distancia a la plantilla más cercana entre los demás, y el umbral es el
    máximo de esas distancias por un pequeño margen. Así acepta variaciones normales del propio gesto.
    """
    if len(ejemplos) < 2:
        raise ValueError("Necesito al menos 2 ejemplos para elegir el umbral")
    normalizados = [normalizar(e) for e in ejemplos]
    mejores = []
    for i, e in enumerate(normalizados):
        otros = [o for j, o in enumerate(normalizados) if j != i]
        mejores.append(min(distancia(e, o, banda) for o in otros))
    return float(max(mejores) * margen)
