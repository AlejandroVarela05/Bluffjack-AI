"""Aquí genero el vídeo de cada asiento para la página, en MJPEG desde memoria (sección 8.1), y nada se
escribe en disco. Para cada asiento genero un flujo MJPEG, que es una sucesión de JPEG, a unos 15 fps,
recortando su mitad de la última imagen de la cámara. Si el modo rayos X está activo, dibujo encima la malla
facial, el esqueleto de las manos, las regiones del pulso, la franja del cuello, la zona del bote y la última
trayectoria de empuje.

Lo hago así por varios motivos. MJPEG funciona en cualquier navegador con una simple etiqueta img, sin
JavaScript ni librerías. Se sirve desde memoria y no se guarda nunca, lo que es coherente con la garantía de
privacidad, ya que los fotogramas solo viven milisegundos en RAM. El modo rayos X permite enseñar lo que mide
el sistema, para la defensa y la transparencia, sin tocar la lógica. Por último, si no hay imagen, ya sea por
el modo repetición, una cámara desconectada o un fallo provocado, genero una imagen de sustitución con un
texto claro, de modo que la interfaz nunca queda con un hueco roto.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from typing import Any

import numpy as np

from bluffjack.modalities.vision.pipeline import franja_cuello, regiones_rppg

FPS_STREAM = 15
CALIDAD_JPEG = 70
LIMITE = b"--cuadro"


def imagen_sustituta(texto: str, ancho: int = 480, alto: int = 360) -> np.ndarray:
    """Dibujo una silueta gris con un mensaje, que se usa cuando no hay vídeo."""
    import cv2

    img = np.full((alto, ancho, 3), 28, dtype=np.uint8)
    cv2.ellipse(img, (ancho // 2, int(alto * 0.42)), (int(ancho * 0.16), int(alto * 0.26)), 0, 0, 360, (70, 70, 70), 2)
    cv2.ellipse(img, (ancho // 2, int(alto * 1.02)), (int(ancho * 0.32), int(alto * 0.34)), 0, 180, 360, (70, 70, 70), 2)
    (w, _), _ = cv2.getTextSize(texto, cv2.FONT_HERSHEY_SIMPLEX, 0.55, 1)
    cv2.putText(img, texto, ((ancho - w) // 2, alto - 18), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (200, 200, 200), 1, cv2.LINE_AA)
    return img


def dibujar_rayos_x(img: np.ndarray, datos: dict[str, Any], x_offset: int, pot_zone: tuple, ancho_total: int, alto_total: int) -> None:
    """Dibujo sobre la imagen, que es la mitad del asiento, lo que mide el sistema, y los datos vienen de
    VisionComponent.ultimo.
    """
    import cv2

    puntos = datos.get("puntos")
    if puntos is not None:
        # un punto de cada 4, para que se vea la malla sin saturar
        for x, y, _z in puntos[::4]:
            cv2.circle(img, (int(x - x_offset), int(y)), 1, (80, 220, 120), -1)
        for nombre, (x0, y0, x1, y1) in regiones_rppg(puntos).items():
            cv2.rectangle(img, (x0 - x_offset, y0), (x1 - x_offset, y1), (255, 200, 60), 1)
        x0, y0, x1, y1 = franja_cuello(puntos)
        cv2.rectangle(img, (x0 - x_offset, y0), (x1 - x_offset, y1), (60, 160, 255), 1)
    for mano in datos.get("manos", []):
        for x, y, _z in mano.puntos:
            cv2.circle(img, (int(x - x_offset), int(y)), 3, (255, 120, 200), -1)
    # zona del bote, dada en fracciones de la imagen completa
    px0, py0, px1, py1 = pot_zone
    cv2.rectangle(img, (int(px0 * ancho_total) - x_offset, int(py0 * alto_total)),
                  (int(px1 * ancho_total) - x_offset, int(py1 * alto_total)), (200, 200, 200), 1)


async def generador_mjpeg(app: Any, asiento: int) -> AsyncIterator[bytes]:
    """Genero partes MJPEG mientras el cliente siga conectado, y app es la Aplicacion."""
    import cv2

    intervalo = 1.0 / FPS_STREAM
    while True:
        frame, _t = app.video.ultimo_fotograma()
        if frame is None:
            if app.config["capture"]["source"] == "replay":
                texto = "Modo repetición (sin imagen)"
            elif app.fallos.activo("camara_cortada"):
                texto = "Cámara cortada (fallo F5)"
            else:
                texto = "Sin imagen de la cámara"
            img = imagen_sustituta(texto)
        else:
            alto, ancho = frame.shape[:2]
            x0, x1 = (0, ancho // 2) if asiento == 1 else (ancho // 2, ancho)
            img = frame[:, x0:x1].copy()
            if app.xray:
                dibujar_rayos_x(img, app.vision.ultimo.get(asiento, {}) if app.vision else {}, x0,
                                tuple(app.config["vision"]["pot_zone"]), ancho, alto)
        ok, jpeg = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, CALIDAD_JPEG])
        if ok:
            datos = jpeg.tobytes()
            yield LIMITE + b"\r\nContent-Type: image/jpeg\r\nContent-Length: " + str(len(datos)).encode() + b"\r\n\r\n" + datos + b"\r\n"
        await asyncio.sleep(intervalo)
