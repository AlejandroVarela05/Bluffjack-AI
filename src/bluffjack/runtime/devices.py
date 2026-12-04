"""Aquí decido si los modelos neuronales usan la GPU o la CPU, y para ello devuelvo "cuda" o "cpu" según el
perfil y la memoria de vídeo que quede libre.

Lo hago así porque mi portátil tiene una RTX 4050 con 6 GB y 8 GB de RAM, de modo que la memoria es el cuello
de botella. Si la GPU no tiene sitio para los modelos del perfil, bajo a light y aviso, en vez de quedarme sin
memoria a mitad de la demo. Por otro lado, importo torch dentro de la función ya que es una librería pesada y
opcional, y en el perfil cpu, o sin PyTorch instalado, no la necesito.
"""

from __future__ import annotations

import logging
from typing import Any

log = logging.getLogger(__name__)

# Memoria de vídeo mínima, en GB, que necesita cada perfil, tomada del presupuesto de la sección 9.7.
MEMORIA_NECESARIA_GB = {"full": 4.7, "light": 2.0}


def elegir(config: dict[str, Any]) -> str:
    """Devuelvo "cuda" o "cpu" y, si hace falta, rebajo el perfil de la configuración a light."""
    perfil = config["profile"]
    if perfil == "cpu":
        return "cpu"
    try:
        import torch  # Importo torch aquí dentro y no arriba, debido a que es opcional.
    except ImportError:
        log.warning("PyTorch no está instalado: uso CPU")
        return "cpu"
    if torch.cuda.is_available():
        libre_gb = torch.cuda.mem_get_info()[0] / 1e9
        if libre_gb < MEMORIA_NECESARIA_GB[perfil] and perfil == "full":
            log.warning("Solo hay %.1f GB de GPU libres: bajo al perfil light", libre_gb)
            config["profile"] = "light"
            config["llm"]["enabled"] = False
        return "cuda"
    log.warning("No encuentro GPU con CUDA: uso CPU")
    return "cpu"
