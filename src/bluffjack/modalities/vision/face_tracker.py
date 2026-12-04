"""Aquí hago el seguimiento de la cara por asiento con MediaPipe Face Landmarker (sección 5.3). Parto la
imagen por la mitad, con el asiento izquierdo como jugador 1 y el derecho como jugador 2, y ejecuto una
instancia de Face Landmarker por mitad, cada una con num_faces igual a 1. Devuelvo, para cada asiento, los 478
puntos de la malla, los 52 coeficientes de expresión (blendshapes) y la orientación de la cabeza.

Lo hago así por varios motivos. MediaPipe solo aplica suavizado temporal cuando num_faces es 1, y con dos
caras en una sola instancia no se suaviza y los puntos tiemblan, así que dos instancias, una por asiento,
recuperan el suavizado. Además, la identidad queda fijada por asiento, de modo que no hace falta
re-identificar a nadie y por tanto no hay reconocimiento facial. Los blendshapes son el mismo modelo que ya da
los puntos, por lo que no necesito otra red para las unidades de acción, y descarté Py-Feat y LibreFace por
eso, y la asimetría sale gratis porque hay lado izquierdo y derecho. Por otro lado, en modo vídeo MediaPipe
exige marcas de tiempo estrictamente crecientes, y las pido a clock. Por último, dejo un pequeño solape entre
mitades, del 5 %, por si una cabeza se inclina hacia el centro.
"""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from bluffjack.inference.schema import BLENDSHAPES
from bluffjack.runtime import clock

log = logging.getLogger(__name__)
SOLAPE = 0.05
OJO_IZQ, OJO_DER = 33, 263


@dataclass
class FaceFrame:
    """Guardo el resultado de un fotograma para un asiento, con los puntos en píxeles de la imagen completa.
    """

    asiento: int
    puntos: np.ndarray                         # forma (478, 3), con x e y en píxeles y z relativa
    blend: dict[str, float]
    pose: dict[str, float]                     # yaw, pitch y roll en grados
    ancho_cara_px: float
    extras: dict = field(default_factory=dict)


def angulos_desde_matriz(m: np.ndarray) -> dict[str, float]:
    """Calculo yaw, pitch y roll, en grados, a partir de la matriz de transformación 4x4 de la cabeza."""
    r = np.asarray(m, dtype=float)[:3, :3]
    sy = math.sqrt(r[0, 0] ** 2 + r[1, 0] ** 2)
    if sy > 1e-6:
        pitch, yaw, roll = math.atan2(r[2, 1], r[2, 2]), math.atan2(-r[2, 0], sy), math.atan2(r[1, 0], r[0, 0])
    else:                                       # caso degenerado, que es el gimbal lock
        pitch, yaw, roll = math.atan2(-r[1, 2], r[1, 1]), math.atan2(-r[2, 0], sy), 0.0
    return {"yaw": math.degrees(yaw), "pitch": math.degrees(pitch), "roll": math.degrees(roll)}


class FaceTracker:
    """Aquí tengo dos instancias de Face Landmarker, una por asiento."""

    def __init__(self, modelo: Path, min_confianza: float = 0.5) -> None:
        self.modelo = Path(modelo)
        self.min_conf = min_confianza
        self._detectores: dict[int, object] = {}

    def preparar(self) -> None:
        """Creo los dos detectores y hago una inferencia en vacío para que la primera real no tarde."""
        from mediapipe.tasks import python as mpp
        from mediapipe.tasks.python import vision

        if not self.modelo.is_file():
            raise FileNotFoundError(f"Falta {self.modelo.name}: ejecuta scripts/download_models.py")
        for asiento in (1, 2):
            opciones = vision.FaceLandmarkerOptions(
                base_options=mpp.BaseOptions(model_asset_path=str(self.modelo)),
                running_mode=vision.RunningMode.VIDEO,
                num_faces=1,                                    # es la clave, porque así MediaPipe suaviza en el tiempo
                min_face_detection_confidence=self.min_conf,
                min_face_presence_confidence=self.min_conf,
                min_tracking_confidence=self.min_conf,
                output_face_blendshapes=True,
                output_facial_transformation_matrixes=True)
            self._detectores[asiento] = vision.FaceLandmarker.create_from_options(opciones)
        vacio = np.zeros((240, 320, 3), dtype=np.uint8)
        for asiento in (1, 2):
            self._detectar(asiento, vacio, clock.ahora())

    def _detectar(self, asiento: int, recorte_bgr: np.ndarray, t: float):
        import mediapipe as mp

        rgb = np.ascontiguousarray(recorte_bgr[..., ::-1])
        imagen = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
        return self._detectores[asiento].detect_for_video(imagen, clock.a_ms_mediapipe(t))

    def procesar(self, frame_bgr: np.ndarray, t: float) -> dict[int, FaceFrame | None]:
        """Detecto la cara de cada asiento, y devuelvo None para el asiento cuya cara no se ve."""
        alto, ancho = frame_bgr.shape[:2]
        limites = {1: (0, int(ancho * (0.5 + SOLAPE))), 2: (int(ancho * (0.5 - SOLAPE)), ancho)}
        salida: dict[int, FaceFrame | None] = {}
        for asiento, (x0, x1) in limites.items():
            recorte = frame_bgr[:, x0:x1]
            res = self._detectar(asiento, recorte, t)
            if not res.face_landmarks:
                salida[asiento] = None
                continue
            lm = res.face_landmarks[0]
            ancho_rec = x1 - x0
            # Paso los puntos normalizados del recorte a píxeles de la imagen completa.
            puntos = np.array([[p.x * ancho_rec + x0, p.y * alto, p.z * ancho_rec] for p in lm], dtype=np.float32)
            blend = {c.category_name: float(c.score) for c in (res.face_blendshapes[0] if res.face_blendshapes else [])}
            for nombre in BLENDSHAPES:
                blend.setdefault(nombre, 0.0)
            pose = angulos_desde_matriz(res.facial_transformation_matrixes[0]) if res.facial_transformation_matrixes else {
                "yaw": 0.0, "pitch": 0.0, "roll": 0.0}
            ancho_cara = float(np.linalg.norm(puntos[OJO_IZQ, :2] - puntos[OJO_DER, :2]))
            salida[asiento] = FaceFrame(asiento, puntos, blend, pose, ancho_cara)
        return salida
