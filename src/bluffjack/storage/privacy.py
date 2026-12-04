"""Aquí pongo las garantías de privacidad en el código (sección 11). Por un lado, es_dato_permitido rechaza
cualquier valor que parezca una imagen o un audio en bruto, para que el registro de sesión no pueda
escribirlos ni por error. Por otro lado, comprobar_al_arrancar revisa que no haya vídeo ni audio guardados en
data y que la configuración no pida grabarlos. Así mismo, borrar_sesion y borrar_todo implementan el botón de
borrar de la pantalla de resumen (P5), y asiento_con_biometria respeta la opción de jugar sin análisis
biométrico de cada asiento.

Lo hago así porque el sistema infiere estados e intenciones a partir de datos biométricos, de modo que lo
diseño como un sistema de reconocimiento de emociones de pleno derecho, con aviso previo, consentimiento,
procesado local, sin vídeo ni audio guardados y una presentación honesta de la incertidumbre. Es mejor que la
garantía esté comprobada por código, y por tests, y no solo prometida en el texto de la memoria.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import numpy as np

log = logging.getLogger(__name__)

EXTENSIONES_PROHIBIDAS = (".mp4", ".mov", ".avi", ".mkv", ".wav", ".mp3", ".flac", ".jpg", ".jpeg", ".png")
MAX_MUESTRAS_AUDIO = 2000        # un array de enteros o de decimales más largo que esto parece audio en bruto


def es_dato_permitido(valor: Any) -> bool:
    """Devuelvo falso para imágenes, que son arrays de 2 dimensiones de bytes o de 3 dimensiones, y para
    audio, que son arrays de 1 dimensión largos, y todo lo demás se admite.
    """
    if isinstance(valor, np.ndarray):
        if valor.ndim >= 3:
            return False                                   # parece una imagen o un tensor de vídeo
        if valor.ndim == 2 and valor.dtype == np.uint8:
            return False                                   # imagen en escala de grises
        if valor.ndim == 1 and valor.size > MAX_MUESTRAS_AUDIO and valor.dtype in (np.int16, np.float32, np.float64):
            return False                                   # demasiadas muestras seguidas, así que es audio
    if isinstance(valor, (bytes, bytearray)) and len(valor) > 4096:
        return False
    return True


def comprobar_al_arrancar(config: dict[str, Any], raiz_datos: Path) -> list[str]:
    """Devuelvo la lista de problemas encontrados, que está vacía si todo está bien, y los anoto en el log."""
    problemas: list[str] = []
    for clave in ("save_video", "save_audio", "record_video", "record_audio"):
        if config.get("capture", {}).get(clave) or config.get("audio", {}).get(clave):
            problemas.append(f"La configuración pide grabar ({clave}): no está permitido")
    sesiones = raiz_datos / "sessions"
    if sesiones.exists():
        for archivo in sesiones.rglob("*"):
            if archivo.suffix.lower() in EXTENSIONES_PROHIBIDAS:
                problemas.append(f"Hay un archivo de medios en las sesiones: {archivo.name}")
    for p in problemas:
        log.warning("PRIVACIDAD: %s", p)
    return problemas


def borrar_sesion(ruta_jsonl: Path) -> int:
    """Borro el registro de una sesión y su archivo de fotogramas, y devuelvo cuántos archivos eliminé."""
    n = 0
    for archivo in (ruta_jsonl, ruta_jsonl.with_name(ruta_jsonl.stem + "_frames.npz")):
        if archivo.exists():
            archivo.unlink()
            n += 1
    return n


def borrar_todo(raiz_datos: Path) -> int:
    """Borro todos los registros de sesión, sin tocar los modelos, y devuelvo cuántos archivos eliminé."""
    n = 0
    sesiones = raiz_datos / "sessions"
    if sesiones.exists():
        for archivo in sesiones.glob("*"):
            if archivo.is_file():
                archivo.unlink()
                n += 1
    return n


def asiento_con_biometria(sin_biometria: dict[int, bool], asiento: int | None) -> bool:
    """Si un asiento eligió jugar sin análisis biométrico, no publica rasgos ni se registran."""
    return asiento is None or not sin_biometria.get(asiento, False)
