"""Aquí tengo el clasificador de activación vocal, alta o baja, entrenado en RAVDESS (sección 5.9). Cargo el
mejor modelo del experimento E4, que es una cabeza sobre rasgos eGeMAPS o un WavLM ajustado según el perfil,
junto con su calibración de Platt, y devuelvo la probabilidad, de 0 a 1, de que una intervención tenga una
activación vocal alta. En el perfil cpu solo se usa la versión eGeMAPS.

Lo hago así por varios motivos, y también hay que dejar claro qué no es. El estrés no es una etiqueta de
RAVDESS, pero la activación sí se deriva de sus emociones e intensidad, de modo que es alta con enfado, miedo,
sorpresa y alegría, y baja con neutral, calma y tristeza, y el asco se excluye por ambiguo. El modelo wav2vec2
de ehcalabres ya se entrenó con RAVDESS, así que evaluarlo ahí sería fuga de datos, y por eso uso
codificadores autosupervisados sin ajuste emocional previo y una partición estricta por actor. En directo, la
salida es solo un rasgo más, normalizado respecto a la línea base del jugador, porque pasar de actores
ingleses actuando a jugadores españoles hablando es un cambio de dominio que hay que reconocer. Por último, si
el modelo no existe, disponible es falso y el rasgo queda ausente, de modo que el sistema sigue funcionando.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import numpy as np

log = logging.getLogger(__name__)


class ModeloCalibrado:
    """Aquí junto un clasificador base con una calibración de Platt, que es una regresión logística sobre sus
    puntuaciones.

    Lo dejo en un módulo importable, y no dentro del script de entrenamiento, porque joblib guarda la clase
    por su ruta de importación, y si estuviera en __main__ el modelo guardado no se podría volver a cargar
    desde la app.
    """

    def __init__(self, base: Any, platt: Any) -> None:
        self.base, self.platt = base, platt

    def _puntuacion(self, X: np.ndarray) -> np.ndarray:
        return (self.base.decision_function(X) if hasattr(self.base, "decision_function")
                else self.base.predict_proba(X)[:, 1]).reshape(-1, 1)

    def predict_proba(self, X: np.ndarray) -> np.ndarray:
        return self.platt.predict_proba(self._puntuacion(X))


class ModeloActivacion:
    def __init__(self) -> None:
        self._modelo: Any = None
        self._extractor: Any = None

    @property
    def disponible(self) -> bool:
        return self._modelo is not None and self._extractor is not None

    def cargar(self, ruta: Path, extractor) -> bool:
        """El extractor recibe el audio y devuelve un diccionario con los descriptores eGeMAPS, y lo da
        Prosodia.extraer.
        """
        try:
            import joblib
        except ImportError:
            log.warning("Sin joblib: no puedo cargar el clasificador de activación")
            return False
        if not Path(ruta).is_file():
            log.warning("No encuentro %s: ejecuta experiments/e4_arousal.py para entrenarlo", ruta)
            return False
        paquete = joblib.load(ruta)
        self._modelo, self._nombres = paquete["modelo"], paquete["nombres"]
        self._extractor = extractor
        return True

    def predecir(self, audio: np.ndarray) -> float | None:
        """Devuelvo la probabilidad de activación alta, o None si no hay modelo o el audio es demasiado corto.
        """
        if not self.disponible:
            return None
        try:
            d = self._extractor(audio)
        except ValueError:
            return None
        x = np.array([[d[n] for n in self._nombres]])
        return float(self._modelo.predict_proba(x)[0, 1])
