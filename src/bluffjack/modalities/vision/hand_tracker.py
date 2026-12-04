"""Aquí hago el seguimiento de manos con MediaPipe Hand Landmarker (sección 5.3). Ejecuto un solo Hand
Landmarker sobre la imagen completa, con hasta 4 manos, y asigno cada mano a un asiento según el lado de la
imagen en el que está su muñeca. Corre a 15 Hz normalmente y sube a 30 Hz cuando chip_push lo pide, es decir,
cuando alguien empuja fichas.

Lo hago así porque es la idea de detectar cada N fotogramas y seguir en los demás del tema 4.1. Las manos no
necesitan 30 Hz todo el rato, solo cuando hay un empuje, y así ahorro CPU en un portátil con 8 GB de RAM.
Además, asignar la mano por la posición de la muñeca es simple y robusto para dos personas sentadas una al
lado de la otra.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from bluffjack.runtime import clock

log = logging.getLogger(__name__)


@dataclass
class ManoFrame:
    asiento: int
    puntos: np.ndarray            # forma (21, 3), con x e y en píxeles de la imagen completa
    # distancia entre la muñeca y el nudillo del dedo corazón, que sirve para normalizar velocidades
    tam_mano: float


class HandTracker:
    def __init__(self, modelo: Path, max_manos: int = 4) -> None:
        self.modelo = Path(modelo)
        self.max_manos = max_manos
        self._detector: object | None = None

    def preparar(self) -> None:
        from mediapipe.tasks import python as mpp
        from mediapipe.tasks.python import vision

        if not self.modelo.is_file():
            raise FileNotFoundError(f"Falta {self.modelo.name}: ejecuta scripts/download_models.py")
        opciones = vision.HandLandmarkerOptions(
            base_options=mpp.BaseOptions(model_asset_path=str(self.modelo)),
            running_mode=vision.RunningMode.VIDEO, num_hands=self.max_manos)
        self._detector = vision.HandLandmarker.create_from_options(opciones)
        self.procesar(np.zeros((240, 320, 3), dtype=np.uint8), clock.ahora())   # precalentamiento

    def procesar(self, frame_bgr: np.ndarray, t: float) -> list[ManoFrame]:
        import mediapipe as mp

        assert self._detector is not None, "llama a preparar() antes"
        alto, ancho = frame_bgr.shape[:2]
        imagen = mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(frame_bgr[..., ::-1]))
        res = self._detector.detect_for_video(imagen, clock.a_ms_mediapipe(t))
        manos: list[ManoFrame] = []
        for lm in res.hand_landmarks or []:
            puntos = np.array([[p.x * ancho, p.y * alto, p.z * ancho] for p in lm], dtype=np.float32)
            asiento = 1 if puntos[0, 0] < ancho / 2 else 2     # la muñeca decide el asiento
            tam = float(np.linalg.norm(puntos[0, :2] - puntos[9, :2]))
            manos.append(ManoFrame(asiento, puntos, tam))
        return manos


def debe_ejecutar(n_fotograma: int, fps: float, hz: float) -> bool:
    """Es verdadero en los fotogramas en que toca correr las manos para alcanzar la frecuencia hz."""
    paso = max(1, round(fps / hz))
    return n_fotograma % paso == 0
