"""Aquí tengo la línea base robusta de cada jugador (sección 7.1). Durante la calibración guardo las muestras
de cada rasgo de cada jugador y calculo su mediana y su MAD, que es la desviación absoluta mediana. Después
convierto cada valor nuevo en una puntuación z que dice cuánto se aleja ese valor de lo normal para esa
persona. Para ello resto la mediana al valor, lo divido entre el mayor de dos números, 1,4826 por el MAD y un
epsilon muy pequeño, y recorto el resultado entre menos 3,5 y 3,5.

Lo hago así por varios motivos. Cada persona es distinta, ya que parpadea más o gesticula más, y comparar a
alguien consigo mismo reduce sesgos (tema 4.2) y hace que las señales sean comparables entre jugadores. Uso
mediana y MAD en vez de media y desviación típica porque no se dejan arrastrar por un estornudo o un gesto
aislado durante la calibración, es decir, son robustas a valores atípicos. El factor 1,4826 hace que el MAD
sea comparable a una desviación típica si los datos son normales, y el epsilon evita dividir por cero si el
jugador estuvo perfectamente quieto, que es cuando el MAD vale 0. Así mismo, el recorte entre menos 3,5 y 3,5
impide que un único valor extremo domine un índice. Por último, después de calibrar la línea base se actualiza
lentamente, con una media exponencial, y solo fuera de las ventanas de observación y de los momentos en que el
jugador habla, para que no aprenda justo las señales que quiero medir.
"""

from __future__ import annotations

from typing import Any

import numpy as np

FACTOR_MAD = 1.4826
RECORTE = 3.5
EPSILON_POR_DEFECTO = 0.01
MIN_MUESTRAS = 5      # con menos muestras no me fío de la mediana


class LineaBase:
    """Guardo, por cada asiento y rasgo, la mediana y el MAD, y calculo puntuaciones z."""

    def __init__(self, epsilon: float = EPSILON_POR_DEFECTO) -> None:
        self.epsilon = epsilon
        self._muestras: dict[tuple[int, str], list[float]] = {}
        self._mediana: dict[tuple[int, str], float] = {}
        self._mad: dict[tuple[int, str], float] = {}

    # A partir de aquí van los métodos de la calibración.
    def acumular(self, asiento: int, rasgo: str, valor: float) -> None:
        """Añado una muestra durante la calibración, y los valores que no son finitos se ignoran."""
        if np.isfinite(valor):
            self._muestras.setdefault((asiento, rasgo), []).append(float(valor))

    def cerrar(self, asiento: int | None = None) -> None:
        """Calculo la mediana y el MAD con las muestras acumuladas, ya sea de un asiento o de todos."""
        for (s, rasgo), valores in self._muestras.items():
            if asiento is not None and s != asiento:
                continue
            if len(valores) < MIN_MUESTRAS:
                continue
            arr = np.asarray(valores)
            mediana = float(np.median(arr))
            self._mediana[(s, rasgo)] = mediana
            self._mad[(s, rasgo)] = float(np.median(np.abs(arr - mediana)))

    def tiene(self, asiento: int, rasgo: str) -> bool:
        return (asiento, rasgo) in self._mediana

    # A partir de aquí van los métodos de uso de la línea base.
    def z(self, asiento: int, rasgo: str, valor: float) -> float:
        """Devuelvo la puntuación z robusta recortada entre menos 3,5 y 3,5, y si no hay línea base devuelvo
        0, que significa normal.
        """
        clave = (asiento, rasgo)
        if clave not in self._mediana or not np.isfinite(valor):
            return 0.0
        escala = max(FACTOR_MAD * self._mad[clave], self.epsilon)
        return float(np.clip((valor - self._mediana[clave]) / escala, -RECORTE, RECORTE))

    def escala(self, asiento: int, rasgo: str) -> float:
        """Devuelvo la desviación robusta de un rasgo (la sigma basal), que usan los detectores de eventos
        para sus umbrales de k veces sigma.
        """
        clave = (asiento, rasgo)
        if clave not in self._mad:
            return self.epsilon
        return max(FACTOR_MAD * self._mad[clave], self.epsilon)

    def mediana(self, asiento: int, rasgo: str) -> float:
        return self._mediana.get((asiento, rasgo), 0.0)

    def actualizar_lento(self, asiento: int, rasgo: str, valor: float, alfa: float = 0.01,
                         permitido: bool = True) -> None:
        """Hago una media exponencial de la mediana y del MAD, y con permitido=False no actualizo, que es lo
        que uso en las ventanas de observación o mientras se habla.
        """
        clave = (asiento, rasgo)
        if not permitido or clave not in self._mediana or not np.isfinite(valor):
            return
        m = self._mediana[clave]
        self._mediana[clave] = (1 - alfa) * m + alfa * valor
        self._mad[clave] = (1 - alfa) * self._mad[clave] + alfa * abs(valor - m)

    # A partir de aquí van los métodos de persistencia en el perfil.
    def exportar(self, asiento: int) -> dict[str, dict[str, float]]:
        """Devuelvo un diccionario con la mediana y el MAD de cada rasgo, listo para guardar en el perfil del
        jugador.
        """
        return {r: {"mediana": self._mediana[(s, r)], "mad": self._mad[(s, r)]}
                for (s, r) in self._mediana if s == asiento}

    def cargar(self, asiento: int, datos: dict[str, Any]) -> None:
        """Cargo la línea base guardada de un jugador conocido, lo que permite un arranque en caliente con 15
        s de calibración.
        """
        for rasgo, v in datos.items():
            self._mediana[(asiento, rasgo)] = float(v["mediana"])
            self._mad[(asiento, rasgo)] = float(v["mad"])
