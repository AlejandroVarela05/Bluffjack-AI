"""Aquí hago el reconocimiento libre con faster-whisper, para la comparativa E3 y para el habla de mesa
(sección 5.14). Cargo un modelo faster-whisper del tamaño que dice el perfil, como tiny, base o small, en GPU
o en CPU, y transcribo en español con un prompt inicial con el vocabulario del juego. La confianza sale de la
probabilidad media de los tokens.

Lo hago así por varios motivos. Whisper es más robusto a formulaciones libres, pero más lento y menos
predecible que Vosk con gramática, y por eso en el juego lo uso solo para lo que no es una orden, que es el
habla de mesa, con exclamaciones y muletillas, en segundo plano y sin prisa de latencia, y como alternativa
que se compara con Vosk en el experimento E3. Corre en una cola aparte para no bloquear nunca las órdenes,
siguiendo la idea de no bloquear la modalidad rápida esperando a la lenta (tema 2.2). Por último, en Windows
con GPU faster-whisper necesita las librerías cuBLAS y cuDNN de CUDA 12, y si no las encuentra, cae a CPU con
INT8 y sigue funcionando, con un aviso en el log.
"""

from __future__ import annotations

import logging
import math
from typing import Any

import numpy as np

log = logging.getLogger(__name__)
PROMPT_JUEGO = ("Partida de cartas. Apuesto, subo, paso, igualo, me retiro, pido carta, me planto, "
                "enseño reina de picas, rey de corazones, sota de diamantes, as de tréboles, diez.")


class TranscriptorWhisper:
    def __init__(self, tamano: str = "small", dispositivo: str = "cpu") -> None:
        self.tamano = tamano
        self.dispositivo = dispositivo
        self._modelo: Any = None

    def preparar(self) -> None:
        from faster_whisper import WhisperModel

        try:
            tipo = "float16" if self.dispositivo == "cuda" else "int8"
            self._modelo = WhisperModel(self.tamano, device=self.dispositivo, compute_type=tipo)
        # Lo típico es que falten cuBLAS y cuDNN de CUDA 12.
        except Exception as exc:  # noqa: BLE001
            log.warning("faster-whisper no pudo usar %s (%s): paso a CPU con INT8", self.dispositivo, exc)
            self._modelo = WhisperModel(self.tamano, device="cpu", compute_type="int8")
            self.dispositivo = "cpu"
        self.transcribir(np.zeros(8000, dtype=np.float32))               # precalentamiento

    def transcribir(self, audio: np.ndarray) -> dict[str, Any]:
        """Devuelvo un diccionario con el texto y la confianza, que es la exponencial del logprob medio de los
        segmentos.
        """
        assert self._modelo is not None
        segmentos, _ = self._modelo.transcribe(audio.astype(np.float32), language="es", initial_prompt=PROMPT_JUEGO,
                                               beam_size=1, vad_filter=False, condition_on_previous_text=False)
        segs = list(segmentos)
        texto = " ".join(s.text.strip() for s in segs).strip()
        confianza = float(math.exp(np.mean([s.avg_logprob for s in segs]))) if segs else 0.0
        return {"texto": texto, "confianza": min(1.0, confianza)}
