"""Aquí tengo el modelo de farol de cada jugador, que aprende tras cada showdown (sección 7.6). Es una
regresión logística que estima la probabilidad de que una acción sea engañosa a partir del vector de rasgos de
esa decisión, y se actualiza después de cada showdown con las etiquetas objetivas de game/labels.py.

Lo hago así por varios motivos. Hay muy pocas etiquetas, unas 200 o 300 decisiones, así que entrenar una red
profunda de punta a punta memorizaría ruido, mientras que una regresión logística es pequeña, se entrena en
milisegundos con numpy y, sobre todo, es explicable, ya que cada rasgo aporta una cantidad, igual a su peso
por su valor, que se puede enseñar tal cual, por ejemplo empuje titubeante suma, latencia larga suma y voz
tranquila resta. Además está regularizada hacia unos pesos iniciales razonados, que son el prior de cada
nivel, de modo que con pocos datos se queda cerca del prior y con muchos aprende el estilo del jugador.
Matemáticamente maximizo la suma de los logaritmos de la probabilidad de las etiquetas, menos una penalización
que crece con el cuadrado de la distancia entre los pesos y los del prior, dividida entre dos veces tau al
cuadrado, y lo hago con unas pocas iteraciones del método de Newton-Raphson, que tardan milisegundos. Así los
pesos dejan de ser opinión y pasan a ser evidencia, y esa es la parte de aprender del sistema. Por último, los
bloques de rasgos que faltan, por ejemplo con la cámara tapada, se ponen a 0 y por tanto no aportan.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from bluffjack.inference.quality import sigmoide
from bluffjack.inference.schema import N_RASGOS, NOMBRES_RASGOS

MIN_EVENTOS_CALIBRADO = 5    # con menos eventos etiquetados el índice se muestra como "calibrando"


def _sigmoide_vec(z: np.ndarray) -> np.ndarray:
    # Uso np.clip para evitar el desbordamiento de exp con valores enormes.
    return 1.0 / (1.0 + np.exp(-np.clip(z, -35, 35)))


def log_verosimilitud(X: np.ndarray, y: np.ndarray, beta: np.ndarray) -> float:
    """Calculo la suma de los logaritmos de la probabilidad de las etiquetas para una matriz de rasgos X, sin
    la columna de unos, que añado aquí.
    """
    p = _sigmoide_vec(beta[0] + X @ beta[1:])
    p = np.clip(p, 1e-9, 1 - 1e-9)
    return float(np.sum(y * np.log(p) + (1 - y) * np.log(1 - p)))


def ajustar_map(X: np.ndarray, y: np.ndarray, beta_prior: np.ndarray, tau: float, iteraciones: int = 8) -> np.ndarray:
    """Hago una estimación máximo a posteriori con Newton-Raphson, regularizada hacia beta_prior.

    Sigo el pseudocódigo del documento de esquemas y lo repito entre 5 y 10 veces. En cada iteración calculo
    las probabilidades con la sigmoide de X por beta, y después el gradiente, que es X traspuesta por la
    diferencia entre y y p, menos la distancia a los pesos iniciales dividida entre tau al cuadrado. A
    continuación calculo la hessiana, que es menos X traspuesta por la diagonal de p por uno menos p por X,
    menos la identidad dividida entre tau al cuadrado, y por último actualizo beta restándole la inversa de la
    hessiana multiplicada por el gradiente.
    """
    A = np.hstack([np.ones((len(y), 1)), X])          # añado la columna del intercepto
    beta = beta_prior.copy()
    reg = np.eye(len(beta)) / tau**2
    for _ in range(iteraciones):
        p = _sigmoide_vec(A @ beta)
        gradiente = A.T @ (y - p) - (beta - beta_prior) / tau**2
        w = p * (1 - p)
        hessiana = -(A.T * w) @ A - reg
        try:
            paso = np.linalg.solve(hessiana, gradiente)
        except np.linalg.LinAlgError:
            break
        beta = beta - paso
        if np.max(np.abs(paso)) < 1e-6:
            break
    return beta


class ModeloFarol:
    """Aquí tengo el modelo de farol de un solo jugador."""

    def __init__(self, beta_prior: np.ndarray, tau: float = 1.0, n_eventos_previos: int = 0) -> None:
        if len(beta_prior) != N_RASGOS + 1:
            raise ValueError("beta_prior debe tener intercepto + un peso por rasgo")
        self.beta_prior = beta_prior.copy()
        self.beta = beta_prior.copy()
        self.tau = tau
        self.n_eventos = n_eventos_previos
        self._X: list[np.ndarray] = []
        self._y: list[int] = []

    # A partir de aquí van los métodos de predicción.
    def predecir(self, x: np.ndarray) -> tuple[float, dict[str, float]]:
        """Devuelvo la probabilidad y las contribuciones, y las contribuciones son el peso por el valor de
        cada rasgo.
        """
        contribuciones = self.beta[1:] * x
        logit = self.beta[0] + float(np.sum(contribuciones))
        p = sigmoide(logit)
        return p, {NOMBRES_RASGOS[i]: float(c) for i, c in enumerate(contribuciones) if c != 0.0}

    @property
    def calibrando(self) -> bool:
        """Vale True mientras haya menos de 5 eventos etiquetados, y entonces la barra se pinta en gris."""
        return self.n_eventos < MIN_EVENTOS_CALIBRADO

    # A partir de aquí van los métodos de aprendizaje.
    def actualizar(self, X_nuevos: list[np.ndarray], y_nuevos: list[int]) -> None:
        """Añado eventos etiquetados y reajusto con todos los eventos del jugador de esta sesión."""
        if not y_nuevos:
            return
        self._X.extend(X_nuevos)
        self._y.extend(y_nuevos)
        self.n_eventos += len(y_nuevos)
        X = np.vstack(self._X)
        y = np.asarray(self._y, dtype=float)
        self.beta = ajustar_map(X, y, self.beta_prior, self.tau)

    def datos(self) -> tuple[np.ndarray, np.ndarray]:
        if not self._y:
            return np.zeros((0, N_RASGOS)), np.zeros(0)
        return np.vstack(self._X), np.asarray(self._y, dtype=float)

    # A partir de aquí van los métodos de persistencia.
    def exportar(self) -> dict[str, Any]:
        return {"beta": self.beta.tolist(), "n_eventos": self.n_eventos}

    @classmethod
    def desde_perfil(cls, datos: dict[str, Any], tau: float = 1.0) -> ModeloFarol:
        """Es el arranque en caliente, en el que los pesos guardados del jugador son el nuevo punto de
        partida, o prior.
        """
        beta = np.asarray(datos["beta"], dtype=float)
        return cls(beta, tau=tau, n_eventos_previos=int(datos.get("n_eventos", 0)))
