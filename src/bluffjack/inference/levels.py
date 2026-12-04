"""Aquí defino los niveles de jugador, con los pesos iniciales de cada nivel y el nivel observado (sección
7.10). Por un lado convierto la tabla de config/level_priors.yaml, que da pesos por bloque, en un vector de
pesos iniciales por rasgo, que es el prior del modelo de farol. Por otro lado estimo el nivel observado, de
modo que tras 10 eventos etiquetados comparo qué conjunto de pesos, el de novato, intermedio o experto,
explica mejor lo que el jugador ha hecho realmente.

Lo hago así porque en póker se habla de niveles de razonamiento. El novato enseña lo que siente, por ejemplo
exclama "¡buah, qué locura!" cuando le toca algo bueno, el intermedio conoce la regla clásica de que quien
finge fuerza es débil y puede exclamar precisamente para engañar, y el experto directamente no da esas
señales. Por eso el nivel cambia cómo se interpretan sus señales. Declarar el nivel es solo el punto de
partida, ya que la gente tiende a sobrevalorarse, así que el sistema estima el nivel observado y enseña la
diferencia entre el declarado y el observado, por ejemplo experto frente a intermedio, que es muy visual.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import yaml

from bluffjack.config import RAIZ
from bluffjack.inference.bluff_model import ajustar_map, log_verosimilitud
from bluffjack.inference.schema import (
    BLOQUE_DE_RASGO,
    FACTOR_PRIOR_RASGO,
    N_RASGOS,
    NOMBRES_RASGOS,
    SIGNO_A_PRIORI,
)

NIVELES = ("novato", "intermedio", "experto")
MIN_EVENTOS_NIVEL = 10
# un peso de bloque de 1,0 se traduce en un beta de 0,5 en positivo o negativo, que es moderado a propósito
ESCALA_PRIOR = 0.5
INTERCEPTO_PRIOR = -0.6


def cargar_priors(ruta: Path | None = None) -> dict[str, Any]:
    ruta = ruta or RAIZ / "config" / "level_priors.yaml"
    with open(ruta, encoding="utf-8") as f:
        return yaml.safe_load(f)


def prior_beta(nivel: str, priors: dict[str, Any] | None = None) -> np.ndarray:
    """Devuelvo el vector de pesos iniciales para un nivel, con el intercepto y un peso por rasgo.

    Cada rasgo recibe su signo a priori multiplicado por el peso del bloque y por la escala, y dividido entre
    la raíz del número de rasgos del bloque. Divido por la raíz del tamaño del bloque para que un bloque con
    17 rasgos, como el del embedding, no pese más que uno con 2 solo por tener más columnas.
    """
    priors = priors or cargar_priors()
    pesos_bloque: dict[str, float] = priors["niveles"][nivel]
    tam = {b: sum(1 for r in NOMBRES_RASGOS if BLOQUE_DE_RASGO[r] == b) for b in pesos_bloque}
    beta = np.zeros(N_RASGOS + 1)       # beta en la posición 0 es el intercepto
    # El intercepto parte de menos 0,6, porque a priori solo una minoría de las decisiones son engañosas, ya
    # que un jugador honesto apuesta fuerte y plantea débil con la mayoría de sus manos, así que sin señales
    # la probabilidad sale en torno al 35 %.
    beta[0] = INTERCEPTO_PRIOR
    for i, rasgo in enumerate(NOMBRES_RASGOS):
        bloque = _bloque_de_prior(BLOQUE_DE_RASGO[rasgo])
        peso = pesos_bloque.get(bloque, 0.0)
        beta[i + 1] = (SIGNO_A_PRIORI.get(rasgo, 0.0) * peso * ESCALA_PRIOR * FACTOR_PRIOR_RASGO.get(rasgo, 1.0)
                       / np.sqrt(tam.get(bloque, 1)))
    return beta


def _bloque_de_prior(bloque_rasgo: str) -> str:
    """Los bloques de rasgos y los del YAML coinciden, salvo voz_habla y manos_empuje, que ya están alineados.
    """
    return bloque_rasgo


def nivel_observado(X: np.ndarray, y: np.ndarray, tau: float = 1.0, priors: dict[str, Any] | None = None) -> str | None:
    """Devuelvo el nivel cuyo prior mejor explica los eventos del jugador, o None si hay menos de 10, que es
    el aún no.

    Para cada nivel ajusto el modelo partiendo de sus pesos y sumo la verosimilitud logarítmica de las
    etiquetas, y gana el nivel con mayor verosimilitud.
    """
    if len(y) < MIN_EVENTOS_NIVEL:
        return None
    priors = priors or cargar_priors()
    mejor, mejor_ll = None, -np.inf
    for nivel in NIVELES:
        beta0 = prior_beta(nivel, priors)
        beta = ajustar_map(X, y, beta0, tau)
        ll = log_verosimilitud(X, y, beta)
        if ll > mejor_ll:
            mejor, mejor_ll = nivel, ll
    return mejor
