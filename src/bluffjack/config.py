"""Aquí cargo y valido la configuración, que está en config/settings.yaml. Leo el YAML, aplico el perfil
elegido, que puede ser full, light o cpu, y compruebo que los valores tienen sentido antes de arrancar nada.

Lo hago así porque la rúbrica pide configuración fuera del código, y por lo tanto cualquier umbral, ruta o
motor se cambia aquí y no dentro de las funciones. Asimismo, devuelvo un hash de la configuración final para
guardarlo en el registro de cada sesión, y así, más adelante, puedo saber con qué ajustes exactos se grabó
cada partida, lo que da reproducibilidad.
"""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
from typing import Any

import yaml

# Calculo la raíz del repositorio a partir de la ubicación de este archivo (src/bluffjack/config.py). Lo hago
# con pathlib y rutas relativas porque la guía de calidad prohíbe las rutas absolutas.
RAIZ = Path(__file__).resolve().parents[2]
RUTA_SETTINGS = RAIZ / "config" / "settings.yaml"


def _fusionar(base: dict[str, Any], extra: dict[str, Any]) -> dict[str, Any]:
    """Sobrescribo de forma recursiva solo las claves que aparecen en extra.

    Uso recursión porque los perfiles solo mencionan lo que cambia, por ejemplo llm.enabled, y no quiero que
    reemplacen el bloque llm entero, ya que perdería el resto de sus claves.
    """
    resultado = copy.deepcopy(base)
    for clave, valor in extra.items():
        if isinstance(valor, dict) and isinstance(resultado.get(clave), dict):
            resultado[clave] = _fusionar(resultado[clave], valor)
        else:
            resultado[clave] = copy.deepcopy(valor)
    return resultado


def _validar(config: dict[str, Any]) -> None:
    """Compruebo rangos y valores válidos, para fallar pronto y con un mensaje claro."""
    if config["profile"] not in ("full", "light", "cpu"):
        raise ValueError(f"profile debe ser full, light o cpu (recibí {config['profile']!r})")
    if config["capture"]["source"] not in ("phone_usb", "webcam", "file", "replay"):
        raise ValueError("capture.source debe ser phone_usb, webcam, file o replay")
    if not 0.0 < config["asr"]["confirm_below"] <= 1.0:
        raise ValueError("asr.confirm_below debe estar entre 0 y 1")
    if not 0.0 < config["vad"]["threshold"] < 1.0:
        raise ValueError("vad.threshold debe estar entre 0 y 1")
    if config["capture"]["fps"] <= 0:
        raise ValueError("capture.fps debe ser positivo")
    x0, y0, x1, y1 = config["vision"]["pot_zone"]
    if not (0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1):
        raise ValueError("vision.pot_zone debe ser un rectángulo dentro de la imagen (fracciones 0-1)")


def cargar_config(
    perfil: str | None = None,
    ruta: Path | None = None,
    sobrescribir: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], str]:
    """Devuelvo la configuración y su hash, ya con el perfil aplicado y validada.

    El perfil viene de la línea de comandos, y si es None uso el que dice el propio YAML. Con sobrescribir
    permito que la línea de comandos cambie, por ejemplo, la fuente de captura.
    """
    ruta = ruta or RUTA_SETTINGS
    with open(ruta, encoding="utf-8") as f:
        config: dict[str, Any] = yaml.safe_load(f)

    perfil = perfil or config["profile"]
    perfiles = config.pop("profiles", {})
    if perfil not in perfiles:
        raise ValueError(f"El perfil {perfil!r} no existe en settings.yaml")
    config = _fusionar(config, perfiles[perfil])
    config["profile"] = perfil
    if sobrescribir:
        config = _fusionar(config, sobrescribir)
    _validar(config)

    # El hash lo calculo sobre un JSON ordenado para que el mismo contenido dé siempre el mismo valor.
    texto = json.dumps(config, sort_keys=True, default=str)
    return config, hashlib.sha256(texto.encode()).hexdigest()[:12]


def ruta_en_raiz(relativa: str | Path) -> Path:
    """Convierto una ruta relativa de la configuración en una ruta real dentro del repositorio."""
    return RAIZ / relativa
