"""Aquí tengo las fuentes de vídeo, que entregan siempre el último fotograma con su hora, venga de donde venga
(sección 5.2). Ofrezco una interfaz común, ultimo_fotograma, que devuelve la imagen y su instante, y tres
fuentes. CamaraSource es el iPhone 13 Pro por USB, con las apps iVCam o Camo, que lo exponen como webcam, o la
webcam del portátil, leídos con OpenCV en un hilo propio. ArchivoSource es un vídeo grabado, por ejemplo los
de D2-mini, reproducido a su ritmo real. ReplaySource no tiene imágenes, porque el modo repetición reproduce
rasgos ya extraídos.

Lo hago así por varios motivos. El hilo de cámara solo guarda el último fotograma y lo sobrescribe, de modo
que nunca se acumula una cola, y si el procesado va más lento que la cámara se descartan fotogramas viejos en
vez de acumular retraso, siguiendo la idea de no bloquear la modalidad rápida esperando a la lenta (tema 2.2).
Elegí USB y 30 fps en lugar de wifi y 60 fps, ya que el wifi comprime y retrasa, y eso destruye la señal del
pulso, que necesita color estable, mientras que 30 fps, un fotograma cada 33 ms, bastan para el rPPG y los
eventos faciales. Si la lectura falla, por ejemplo porque se desconecta el móvil, publico un Status degradado
y reintento abrir cada 2 s, y el juego sigue por voz y teclado, y si la cámara entrega otra resolución de la
pedida, aviso pero no falla. Además, en archivo la hora sale del número de fotograma dividido entre los fps y
no del reloj, para que sea reproducible. Por último, aquí se aplican también los fallos provocados F5, F7 y F9
de la demostración.
"""

from __future__ import annotations

import logging
import threading
import time
from pathlib import Path
from typing import Any

import numpy as np

from bluffjack.config import ruta_en_raiz
from bluffjack.runtime import clock
from bluffjack.runtime.bus import Bus
from bluffjack.runtime.faults import Fallos
from bluffjack.runtime.lifecycle import Componente

log = logging.getLogger(__name__)
REINTENTO_S = 2.0


class VideoSource(Componente):
    """Aquí tengo la base común, que guarda el último fotograma y aplica los fallos provocados."""

    nombre = "camara"
    opcional = True     # sin cámara el juego sigue por voz y teclado

    def __init__(self, bus: Bus, config: dict[str, Any], fallos: Fallos | None = None) -> None:
        super().__init__(bus)
        self.config = config
        self.fallos = fallos or Fallos()
        self._ultimo: tuple[np.ndarray | None, float] = (None, 0.0)
        self._cerrojo = threading.Lock()
        self._hilo: threading.Thread | None = None
        self._corriendo = False
        self.fps_reales = 0.0

    # A partir de aquí va la interfaz que usan la visión y la web.
    def ultimo_fotograma(self) -> tuple[np.ndarray | None, float]:
        """Devuelvo la imagen BGR y su instante aplicando los fallos activos, o None y el instante si no hay
        imagen.
        """
        with self._cerrojo:
            img, t = self._ultimo
        if img is None or self.fallos.activo("camara_cortada"):
            return None, t
        if self.fallos.activo("oscurecer"):
            img = (img * 0.08).astype(np.uint8)          # fallo F9, casi a oscuras por poca luz
        if self.fallos.activo("tapar_cara"):
            img = img.copy()
            h, w = img.shape[:2]
            mitad = slice(0, w // 2) if self.fallos.asiento_tapado == 1 else slice(w // 2, w)
            img[: int(h * 0.7), mitad] = 0                # fallo F7, tapo la cara de un asiento con un bloque negro
        return img, t

    def _guardar(self, img: np.ndarray | None, t: float) -> None:
        with self._cerrojo:
            self._ultimo = (img, t)

    # A partir de aquí va el ciclo de vida común.
    def iniciar(self) -> None:
        self._corriendo = True
        self._hilo = threading.Thread(target=self._bucle, name=f"hilo-{self.nombre}", daemon=True)
        self._hilo.start()

    def parar(self) -> None:
        self._corriendo = False
        if self._hilo is not None:
            self._hilo.join(timeout=2.0)

    # Este método lo implementan las subclases, y por eso lo excluyo de la cobertura.
    def _bucle(self) -> None:  # pragma: no cover
        raise NotImplementedError


class CamaraSource(VideoSource):
    """Aquí leo la cámara real con OpenCV, ya sea el móvil por USB o la webcam."""

    def preparar(self) -> None:
        self._abrir()

    def _abrir(self) -> bool:
        import cv2

        cap_cfg = self.config["capture"]
        # CAP_DSHOW abre mucho más rápido las cámaras virtuales (iVCam y Camo) en Windows.
        api = cv2.CAP_DSHOW if hasattr(cv2, "CAP_DSHOW") and Path("C:/Windows").exists() else cv2.CAP_ANY
        self._cap = cv2.VideoCapture(int(cap_cfg["device_index"]), api)
        if not self._cap.isOpened():
            raise RuntimeError(f"No puedo abrir la cámara {cap_cfg['device_index']}")
        self._cap.set(cv2.CAP_PROP_FRAME_WIDTH, cap_cfg["width"])
        self._cap.set(cv2.CAP_PROP_FRAME_HEIGHT, cap_cfg["height"])
        self._cap.set(cv2.CAP_PROP_FPS, cap_cfg["fps"])
        self._cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)         # búfer mínimo del driver, que da menos retraso
        ancho = int(self._cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        alto = int(self._cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        if (ancho, alto) != (cap_cfg["width"], cap_cfg["height"]):
            # Aviso, pero no fallo, porque la cámara puede ofrecer otra resolución y el sistema sigue
            # funcionando.
            log.warning("Pedí %dx%d y la cámara entrega %dx%d", cap_cfg["width"], cap_cfg["height"], ancho, alto)
        return True

    def _bucle(self) -> None:

        n, t_ref = 0, time.perf_counter()
        while self._corriendo:
            ok, img = self._cap.read() if self._cap is not None else (False, None)
            if not ok:
                self.marcar("degraded", "cámara desconectada: reintento cada 2 s")
                self._guardar(None, clock.ahora())
                time.sleep(REINTENTO_S)
                try:
                    self._cap.release()
                    self._abrir()
                    self.marcar("ok", "cámara reconectada")
                except Exception:  # noqa: BLE001
                    continue
                continue
            self._guardar(img, clock.ahora())             # sobrescribe, así que nunca se acumula cola
            n += 1
            if n % 60 == 0:
                self.fps_reales = 60 / (time.perf_counter() - t_ref)
                t_ref = time.perf_counter()
        self._cap.release()


class ArchivoSource(VideoSource):
    """Aquí leo un vídeo grabado, como D2-mini, y la hora sale del número de fotograma dividido entre los fps.
    """

    def preparar(self) -> None:
        import cv2

        ruta = ruta_en_raiz(self.config["capture"]["file"] or "")
        if not ruta.is_file():
            raise FileNotFoundError(f"No encuentro el vídeo {ruta}")
        self._cap = cv2.VideoCapture(str(ruta))
        self._fps = self._cap.get(cv2.CAP_PROP_FPS) or 30.0

    def _bucle(self) -> None:
        t0 = clock.ahora()
        n = 0
        while self._corriendo:
            ok, img = self._cap.read()
            if not ok:
                self.marcar("degraded", "fin del vídeo")
                break
            t = t0 + n / self._fps
            self._guardar(img, t)
            n += 1
            espera = t - clock.ahora()                    # reproduzco a ritmo real
            if espera > 0:
                time.sleep(espera)


class ReplaySource(VideoSource):
    """Modo repetición, en el que no hay imágenes y solo hay rasgos ya extraídos, así que la visión real queda
    desactivada.
    """

    def preparar(self) -> None:
        pass

    def _bucle(self) -> None:
        while self._corriendo:
            time.sleep(0.1)

    def ultimo_fotograma(self) -> tuple[np.ndarray | None, float]:
        return None, clock.ahora()


def crear_fuente(bus: Bus, config: dict[str, Any], fallos: Fallos | None = None) -> VideoSource:
    """Elijo la fuente según capture.source de la configuración."""
    origen = config["capture"]["source"]
    if origen == "replay":
        return ReplaySource(bus, config, fallos)
    if origen == "file":
        return ArchivoSource(bus, config, fallos)
    return CamaraSource(bus, config, fallos)      # phone_usb y webcam usan el mismo código con otro índice
