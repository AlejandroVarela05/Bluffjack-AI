"""Aquí calculo el pulso con una red neuronal del rPPG-Toolbox, que puede ser PhysNet, EfficientPhys o TS-CAN,
y es opcional. Ofrezco la misma salida que rppg.py, que es la frecuencia cardíaca y el SNR, pero usando un
modelo preentrenado del rPPG-Toolbox ejecutado en la GPU. Mantengo un búfer de recortes de cara del tamaño que
pide el modelo, infiero cada N fotogramas y paso la señal resultante por el mismo Welch y SNR.

Lo explico con honestidad. Esta pieza está al final del orden de recorte, que es la tercera que se recorta si
falta tiempo. El pulso clásico (POS) es explicable y no necesita GPU, y la red neuronal solo se usa de
referencia en el experimento E1 y, si hay tiempo, en directo. El método cargar no lanza error si el
rPPG-Toolbox o los pesos no están, ya que devuelve False y el sistema se queda con POS. En esta entrega la
integración en directo no está activada por defecto (rppg.method igual a pos), y queda documentado en la
memoria como trabajo recortado.
"""

from __future__ import annotations

import logging
from collections import deque
from pathlib import Path
from typing import Any

import numpy as np

from bluffjack.modalities.vision.rppg import pasa_banda, pico_espectral

log = logging.getLogger(__name__)
TAM_RECORTE = 72            # lado del recorte de cara que usan TS-CAN y EfficientPhys
PASO_FOTOGRAMAS = 30


class EstimadorPulsoNeural:
    def __init__(self, fs: float = 30.0, dispositivo: str = "cpu") -> None:
        self.fs = fs
        self.dispositivo = dispositivo
        self.modelo: Any = None
        self._recortes: deque[np.ndarray] = deque(maxlen=int(fs * 10))
        self._n = 0

    @property
    def disponible(self) -> bool:
        return self.modelo is not None

    def cargar(self, ruta_pesos: Path) -> bool:
        """Intento cargar un modelo TorchScript exportado desde el rPPG-Toolbox, y devuelvo False si no se
        puede.
        """
        try:
            import torch
        except ImportError:
            log.warning("rPPG neuronal desactivado: falta PyTorch")
            return False
        if not Path(ruta_pesos).is_file():
            log.warning("rPPG neuronal desactivado: no encuentro %s", ruta_pesos)
            return False
        try:
            self.modelo = torch.jit.load(str(ruta_pesos), map_location=self.dispositivo).eval()
        except Exception:  # noqa: BLE001
            log.exception("No pude cargar el modelo rPPG neuronal")
            return False
        return True

    def agregar(self, recorte_rgb: np.ndarray) -> None:
        import cv2

        self._recortes.append(cv2.resize(recorte_rgb, (TAM_RECORTE, TAM_RECORTE)).astype(np.float32) / 255.0)
        self._n += 1

    def estimar(self) -> dict[str, float] | None:
        """Cada PASO_FOTOGRAMAS fotogramas infiero y devuelvo un diccionario con hr y snr, o None si aún no
        toca.
        """
        if self.modelo is None or len(self._recortes) < self.fs * 6 or self._n % PASO_FOTOGRAMAS:
            return None
        import torch

        with torch.no_grad():
            x = torch.as_tensor(np.stack(self._recortes)[None], device=self.dispositivo).permute(0, 4, 1, 2, 3)
            senal = self.modelo(x).squeeze().cpu().numpy()
        senal = pasa_banda(senal, self.fs)
        f, snr = pico_espectral(senal, self.fs)
        return {"hr": f * 60.0, "snr": snr}
