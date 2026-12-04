"""Aquí hago la detección de voz, o VAD, para saber al instante cuándo empieza y cuándo acaba una frase
(sección 5.7). Proceso el audio en bloques de 32 ms, y con la probabilidad de voz de cada bloque, que la da
Silero VAD o, si no está instalado, un detector de energía de respaldo, decido dos cosas. Abro un segmento
cuando hay 2 bloques seguidos con probabilidad mayor que 0,5, guardando también los 320 ms anteriores para no
cortar el principio de la palabra, y publico voice.start. Cierro cuando pasan 450 ms seguidos con probabilidad
menor que 0,35, o si el segmento supera los 8 s, y publico voice.end con el audio del segmento. Los bloques
marcados como eco, que son la voz del narrador, se ignoran.

Lo hago así por varios motivos. Los dos umbrales distintos, 0,5 para abrir y 0,35 para cerrar, son otra
histéresis, y evitan que la probabilidad, al oscilar alrededor de un único valor, corte una frase en trozos.
El evento voice.start es lo que enciende el indicador "te escucho" en menos de 100 ms, que es feedback
inmediato frente al golfo de ejecución del tema 1.3, sin esperar a entender la frase. Por último,
SegmentadorVoz no sabe nada de hilos ni de Silero, porque recibe probabilidades, así que se puede probar con
probabilidades inventadas.
"""

from __future__ import annotations

import logging
from collections import deque
from typing import Protocol

import numpy as np

from bluffjack.modalities.capture.audio_source import BloqueAudio
from bluffjack.runtime.events import ModalityEvent, T

log = logging.getLogger(__name__)

# 10 bloques de 32 ms son unos 320 ms anteriores que conservo al abrir un segmento, y antes eran 200 ms pero
# se comía el inicio
BLOQUES_PREVIOS = 10


class ProbabilidadVoz(Protocol):
    def __call__(self, muestras: np.ndarray) -> float: ...


class SileroProb:
    """Calculo la probabilidad de voz con Silero VAD, que es un modelo ONNX o TorchScript de unos 2 MB con
    licencia MIT.
    """

    def __init__(self) -> None:
        import torch
        from silero_vad import load_silero_vad

        self._torch = torch
        self._modelo = load_silero_vad()
        self._modelo(torch.zeros(512), 16000)             # precalentamiento

    def __call__(self, muestras: np.ndarray) -> float:
        with self._torch.no_grad():
            return float(self._modelo(self._torch.from_numpy(muestras.astype(np.float32)), 16000).item())

    def reiniciar(self) -> None:
        if hasattr(self._modelo, "reset_states"):
            self._modelo.reset_states()


class EnergiaProb:
    """Es el respaldo sin dependencias, que da una probabilidad aproximada a partir de la energía del bloque y
    es menos robusto al ruido.
    """

    def __init__(self, umbral_rms: float = 0.015) -> None:
        self.umbral = umbral_rms

    def __call__(self, muestras: np.ndarray) -> float:
        rms = float(np.sqrt(np.mean(np.square(muestras))))
        return float(1.0 / (1.0 + np.exp(-(rms - self.umbral) * 400.0)))


def crear_detector() -> ProbabilidadVoz:
    """Uso Silero si se puede y, si no, el detector de energía, avisando en el log y sin fallar."""
    try:
        return SileroProb()
    except Exception as exc:  # noqa: BLE001
        log.warning("No puedo usar Silero VAD (%s): uso el detector de energía", exc)
        return EnergiaProb()


class SegmentadorVoz:
    """Es una máquina de dos estados, silencio y voz, con histéresis."""

    def __init__(self, prob: ProbabilidadVoz, umbral_abrir: float = 0.5, umbral_cerrar: float = 0.35,
                 bloques_abrir: int = 2, cierre_ms: int = 300, max_segmento_s: float = 8.0, bloque_ms: int = 32,
                 rate: int = 16000) -> None:
        self.prob = prob
        self.umbral_abrir, self.umbral_cerrar = umbral_abrir, umbral_cerrar
        self.bloques_abrir = bloques_abrir
        self.bloques_cierre = max(1, cierre_ms // bloque_ms)
        self.max_bloques = int(max_segmento_s * 1000 / bloque_ms)
        self.rate = rate
        self._previos: deque[BloqueAudio] = deque(maxlen=BLOQUES_PREVIOS)
        self._seguidos_voz = 0
        self._seguidos_silencio = 0
        self._segmento: list[BloqueAudio] = []
        self._abierto = False
        self._t_inicio = 0.0
        self._candidatos: list[BloqueAudio] = []

    @property
    def abierto(self) -> bool:
        return self._abierto

    def procesar(self, bloque: BloqueAudio) -> list[ModalityEvent]:
        """Proceso un bloque y devuelvo 0, 1 o 2 eventos, que son voice.start, voice.end o los dos."""
        if bloque.eco:
            # Es la voz del narrador y no la analizo, y si había un segmento abierto lo cierro para no
            # mezclarlos.
            return self._cerrar(bloque.t) if self._abierto else []
        p = self.prob(bloque.muestras)
        eventos: list[ModalityEvent] = []
        if not self._abierto:
            self._previos.append(bloque)
            if p > self.umbral_abrir:
                self._seguidos_voz += 1
                self._candidatos.append(bloque)
                if self._seguidos_voz >= self.bloques_abrir:
                    # Abro el segmento incluyendo los bloques previos, unos 320 ms, sin repetir los candidatos
                    # que ya tengo.
                    previos = [b for b in self._previos if b not in self._candidatos]
                    self._segmento = [*previos, *self._candidatos]
                    self._t_inicio = self._segmento[0].t
                    self._abierto, self._seguidos_silencio = True, 0
                    eventos.append(ModalityEvent(kind=T.VOICE_START, t_start=self._t_inicio, t_end=bloque.t))
            else:
                self._seguidos_voz = 0
                self._candidatos = []
            return eventos
        self._segmento.append(bloque)
        self._seguidos_silencio = self._seguidos_silencio + 1 if p < self.umbral_cerrar else 0
        if self._seguidos_silencio >= self.bloques_cierre or len(self._segmento) >= self.max_bloques:
            eventos += self._cerrar(bloque.t)
        return eventos

    def _cerrar(self, t_fin: float) -> list[ModalityEvent]:
        audio = np.concatenate([b.muestras for b in self._segmento]) if self._segmento else np.zeros(0, np.float32)
        ev = ModalityEvent(kind=T.VOICE_END, t_start=self._t_inicio, t_end=t_fin, value={"audio": audio})
        self._abierto, self._segmento, self._candidatos = False, [], []
        self._seguidos_voz = self._seguidos_silencio = 0
        return [ev]
