"""Aquí calculo el embedding de voz para saber quién habla (sección 5.15 B). En la calibración cada jugador
lee una frase y guardo su embedding de voz con ECAPA-TDNN, de SpeechBrain, preentrenado en VoxCeleb y local.
Después, para cada intervención, calculo el parecido, con el coseno, del audio con el embedding de cada
asiento y lo fusiono con el movimiento de los labios.

Lo hago así porque, con un solo micrófono, el movimiento de labios dice quién habla solo si la cara se ve, y
el embedding de voz resuelve el caso de la cara tapada por las cartas. Es importante que este embedding solo
distingue a los dos jugadores de esa sesión, y no es una base de datos de voces, ya que el perfil persistente
se sigue cargando por nombre, nunca por voz ni por cara. Los segmentos muy cortos, de menos de 0,8 s, dan
embeddings pobres, y en ese caso devuelvo None, que significa baja confianza, y manda el movimiento de labios.
"""

from __future__ import annotations

import logging
from typing import Any

import numpy as np

log = logging.getLogger(__name__)
MIN_AUDIO_S = 0.8


def coseno(a: np.ndarray, b: np.ndarray) -> float:
    na, nb = np.linalg.norm(a), np.linalg.norm(b)
    return float(a @ b / (na * nb)) if na > 1e-9 and nb > 1e-9 else 0.0


class EmbeddingVoz:
    def __init__(self, rate: int = 16000, carpeta: str = "data/models/ecapa") -> None:
        self.rate = rate
        self.carpeta = carpeta
        self._clf: Any = None
        self._torch: Any = None
        self._inscritos: dict[int, np.ndarray] = {}

    @property
    def disponible(self) -> bool:
        return self._clf is not None

    def preparar(self) -> None:
        import torch
        from speechbrain.inference.speaker import EncoderClassifier
        from speechbrain.utils.fetching import LocalStrategy

        self._torch = torch
        # Para empezar copio los archivos del modelo en vez de enlazarlos, porque SpeechBrain usa por defecto
        # enlaces simbólicos y en Windows, sin modo desarrollador ni administrador, falla con WinError 1314.
        # Lo descubrí al preparar las sesiones en directo, y sin esto la atribución de hablante por voz no
        # habría arrancado nunca en este portátil.
        self._clf = EncoderClassifier.from_hparams(source="speechbrain/spkrec-ecapa-voxceleb", savedir=self.carpeta,
                                                   local_strategy=LocalStrategy.COPY)

    def _embedding(self, audio: np.ndarray) -> np.ndarray | None:
        if self._clf is None or len(audio) < MIN_AUDIO_S * self.rate:
            return None
        with self._torch.no_grad():
            e = self._clf.encode_batch(self._torch.from_numpy(audio.astype(np.float32))[None])
        return e.squeeze().cpu().numpy()

    def inscribir(self, asiento: int, audio_frase_calibracion: np.ndarray) -> bool:
        """Guardo el embedding de la frase de calibración y devuelvo si se pudo, que ocurre si hay audio
        suficiente y el modelo está cargado.
        """
        e = self._embedding(audio_frase_calibracion)
        if e is None:
            return False
        self._inscritos[asiento] = e
        return True

    def similitudes(self, audio: np.ndarray) -> dict[int, float] | None:
        """Devuelvo el coseno del audio con cada asiento inscrito, o None si no se puede, ya sea por audio
        corto, falta de modelo o ausencia de inscritos.
        """
        if len(self._inscritos) < 2:
            return None
        e = self._embedding(audio)
        if e is None:
            return None
        return {s: coseno(e, ref) for s, ref in self._inscritos.items()}
