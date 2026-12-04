"""Aquí extraigo los rasgos de la voz, la prosodia, con openSMILE eGeMAPSv02 (sección 5.9). Por cada
intervención de voz extraigo los 88 descriptores eGeMAPSv02, y de ellos uso sobre todo la F0 media y su rango,
la intensidad, que es la sonoridad, la duración y el ritmo. El jitter y el shimmer solo cuentan si hay al
menos 1 s de voz sonora. Después normalizo cada rasgo con la línea base del jugador, que es la puntuación z.

Lo hago así por varios motivos. eGeMAPSv02 es un estándar citable con 88 descriptores bien definidos (Eyben et
al., 2016), de modo que no invento un conjunto propio de características acústicas. Las medidas de
perturbación, jitter y shimmer, necesitan muchos ciclos glotales para ser fiables, y en frases de medio
segundo como "igualo" no significan nada, por lo que las ignoro por debajo de 1 s de voz sonora, una decisión
que corrige la idea original de calcularlas en cada apuesta. Por último, se normaliza respecto a cada jugador
porque una voz grave y una aguda no son comparables en bruto.
"""

from __future__ import annotations

import logging
from typing import Any

import numpy as np

from bluffjack.inference.baseline import LineaBase

log = logging.getLogger(__name__)
SONORA_MIN_S = 1.0

# Nombres de los descriptores eGeMAPSv02 que uso, ya que los demás se guardan pero no se usan en el índice.
F0_MEDIA = "F0semitoneFrom27.5Hz_sma3nz_amean"
F0_RANGO = "F0semitoneFrom27.5Hz_sma3nz_percentile80.0"      # aproximo el rango con un percentil alto
INTENSIDAD = "loudness_sma3_amean"
JITTER = "jitterLocal_sma3nz_amean"
SHIMMER = "shimmerLocaldB_sma3nz_amean"
SEGMENTOS_SONOROS_S = "VoicedSegmentsPerSec"
LONG_SEGMENTO_S = "MeanVoicedSegmentLengthSec"


class Prosodia:
    def __init__(self, base: LineaBase | None = None, rate: int = 16000) -> None:
        self.base = base or LineaBase()
        self.rate = rate
        self._smile: Any = None

    def preparar(self) -> None:
        import opensmile

        self._smile = opensmile.Smile(feature_set=opensmile.FeatureSet.eGeMAPSv02,
                                      feature_level=opensmile.FeatureLevel.Functionals)
        self.extraer(np.random.randn(self.rate).astype(np.float32) * 0.01)     # precalentamiento

    def extraer(self, audio: np.ndarray) -> dict[str, float]:
        """Devuelvo los 88 descriptores del audio, en float32 a 16 kHz, como diccionario, y lanzo un error si
        el audio es muy corto.
        """
        assert self._smile is not None, "llama a preparar() antes"
        if len(audio) < self.rate // 4:
            raise ValueError("Audio demasiado corto para extraer prosodia")
        fila = self._smile.process_signal(audio.astype(np.float32), self.rate)
        return {k: float(v) for k, v in fila.iloc[0].items()}

    def rasgos_principales(self, audio: np.ndarray) -> dict[str, float]:
        """Devuelvo los rasgos que usa el índice, con jitter y shimmer solo si hay al menos 1 s de voz sonora.
        """
        d = self.extraer(audio)
        sonora_s = d.get(SEGMENTOS_SONOROS_S, 0.0) * d.get(LONG_SEGMENTO_S, 0.0) * (len(audio) / self.rate)
        r = {"f0": d.get(F0_MEDIA, 0.0), "f0_rango": d.get(F0_RANGO, 0.0), "intensidad": d.get(INTENSIDAD, 0.0),
             "duracion": len(audio) / self.rate, "sonora_s": sonora_s}
        if sonora_s >= SONORA_MIN_S:
            r["jitter"], r["shimmer"] = d.get(JITTER, 0.0), d.get(SHIMMER, 0.0)
        return r

    def z(self, asiento: int, rasgos: dict[str, float]) -> dict[str, float]:
        """Devuelvo las puntuaciones z de los rasgos respecto a la línea base de ese jugador."""
        return {f"{k}_z": self.base.z(asiento, k, v) for k, v in rasgos.items() if k in ("f0", "f0_rango", "intensidad")}
