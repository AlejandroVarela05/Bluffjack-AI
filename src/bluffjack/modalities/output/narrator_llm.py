"""Aquí hago el resumen de la mano con un LLM local, que es Ollama, verificado contra los datos (sección 5.15
F). Al terminar una mano convierto los datos reales (jugadores, cartas, sumas, acciones, ganador y veredictos)
en un JSON, se lo paso a un LLM local pequeño, el phi3 en su versión mini, que elegí con E9, a través de
Ollama con una instrucción cerrada, y devuelvo un resumen en lenguaje natural. Antes de mostrarlo compruebo
que cada número y cada carta del texto coinciden con los datos, y si algo no coincide, o si el LLM tarda más
de 3 s, uso una plantilla de respaldo.

Lo hago así por varios motivos. El resumen del showdown es el único sitio donde un LLM encaja, ya que aquí 1 o
2 s de espera no importan y la narración suena más natural (unidad V), mientras que las órdenes del juego
siguen sin LLM. Un LLM puede alucinar, así que la verificación es obligatoria, y cuento cuántas veces inventa
un dato, en inventados, para el experimento E9, de forma que nunca se muestra un texto sin verificar. Por
último, hablo con Ollama por HTTP en localhost con la biblioteca estándar, urllib, de modo que no hay
dependencias extra ni sale ningún dato del portátil, y esta pieza es opcional y de las primeras que se
recortan.
"""

from __future__ import annotations

import json
import logging
import re
import time
import urllib.error
import urllib.request
from typing import Any

from bluffjack.game.cards import NOMBRE_PALO, NOMBRE_VALOR

log = logging.getLogger(__name__)
URL_OLLAMA = "http://127.0.0.1:11434/api/generate"


def numeros_en_texto(texto: str) -> set[int]:
    return {int(n) for n in re.findall(r"\d+", texto)}


def cartas_en_texto(texto: str) -> set[str]:
    """Devuelvo las cartas habladas, como reina de picas, que se mencionan en el texto."""
    t = texto.lower()
    return {f"{v} de {p}" for v in NOMBRE_VALOR.values() for p in NOMBRE_PALO.values() if f"{v} de {p}" in t}


def verificar(texto: str, hechos: dict[str, Any]) -> tuple[bool, str]:
    """Cada número y cada carta del texto deben aparecer en los hechos, y devuelvo si es válido y el motivo.
    """
    permitidos_num = numeros_en_texto(json.dumps(hechos))
    inventados = numeros_en_texto(texto) - permitidos_num
    if inventados:
        return False, f"números inventados: {sorted(inventados)}"
    permitidas = cartas_en_texto(" ".join(str(c) for c in hechos.get("cartas_habladas", [])))
    nuevas = cartas_en_texto(texto) - permitidas
    if nuevas:
        return False, f"cartas inventadas: {sorted(nuevas)}"
    # Añadí esta coherencia semántica tras E9, porque no basta con que los números y las cartas existan si el
    # texto los pone en la boca equivocada. Compruebo quién gana y qué sumó cada jugador, que es lo que más
    # fácil se confunde.
    t = texto.lower()
    ganador = hechos.get("ganador")
    for m in re.finditer(r"gan(?:a|ó|o|ador|ando)\s+(?:el\s+)?jugador\s+(\d)", t):
        if ganador is not None and int(m.group(1)) != int(ganador):
            return False, f"ganador incorrecto: dice jugador {m.group(1)} y gana el {ganador}"
    for m in re.finditer(r"jugador\s+(\d)\s+sum(?:ó|o)\s+(\d+)", t):
        real = hechos.get(f"suma_{m.group(1)}")
        if real is not None and int(m.group(2)) != int(real):
            return False, f"suma incorrecta del jugador {m.group(1)}: dice {m.group(2)} y es {real}"
    # Compruebo el dueño de las cartas, de modo que si una frase habla de un solo jugador y nombra una carta,
    # esa carta tiene que ser suya.
    for frase in re.split(r"[.!?\n]+", t):
        jugadores = set(re.findall(r"jugador\s+(\d)", frase))
        if len(jugadores) != 1:
            continue
        propias = cartas_en_texto(" ".join(str(c) for c in hechos.get(f"cartas_jugador_{next(iter(jugadores))}", []))) \
            if f"cartas_jugador_{next(iter(jugadores))}" in hechos else None
        if propias is not None and not cartas_en_texto(frase) <= propias:
            return False, f"carta atribuida al jugador equivocado en «{frase.strip()}»"
    return True, ""


class NarradorLLM:
    def __init__(self, modelo: str = "phi3:mini", timeout_s: float = 3.0, instruccion: str = "",
                 plantilla: str = "", temperatura: float = 0.2) -> None:
        self.modelo, self.timeout, self.temperatura = modelo, timeout_s, temperatura
        self.instruccion, self.plantilla = instruccion, plantilla
        self.estadisticas = {"n": 0, "inventados": 0, "rechazados": 0, "timeouts": 0, "latencias": []}

    def disponible(self) -> bool:
        """Compruebo si Ollama responde en localhost."""
        try:
            with urllib.request.urlopen("http://127.0.0.1:11434/api/tags", timeout=1.0):
                return True
        except (urllib.error.URLError, OSError, TimeoutError):
            return False

    def calentar(self, timeout_s: float = 120.0) -> bool:
        """Cargo el modelo en memoria con una petición mínima y sin el límite de 3 s.

        Lo descubrí con E9, ya que sin calentar los 11 primeros resúmenes superaban el tiempo máximo, porque
        el modelo tarda en cargarse la primera vez, y caían a la plantilla. Con keep_alive el modelo se queda
        cargado 30 minutos entre manos.
        """
        peticion = urllib.request.Request(
            URL_OLLAMA, method="POST", headers={"Content-Type": "application/json"},
            data=json.dumps({"model": self.modelo, "stream": False, "keep_alive": "30m", "prompt": "Hola",
                             "options": {"num_predict": 1}}).encode())
        try:
            with urllib.request.urlopen(peticion, timeout=timeout_s):
                return True
        except (urllib.error.URLError, OSError, TimeoutError):
            return False

    def _respaldo(self, hechos: dict[str, Any]) -> str:
        return self.plantilla.format(**{k: hechos.get(k, "") for k in (
            "mano", "ganador", "suma_ganador", "suma_1", "suma_2")}) if self.plantilla else "Mano terminada."

    def resumir(self, hechos: dict[str, Any]) -> tuple[str, str]:
        """Devuelvo el texto y su origen, que es llm o plantilla."""
        self.estadisticas["n"] += 1
        t0 = time.perf_counter()
        peticion = urllib.request.Request(
            URL_OLLAMA, method="POST", headers={"Content-Type": "application/json"},
            data=json.dumps({"model": self.modelo, "stream": False, "keep_alive": "30m", "options": {"temperature": self.temperatura},
                             "prompt": f"{self.instruccion}\n\nDatos: {json.dumps(hechos, ensure_ascii=False)}"}).encode())
        try:
            with urllib.request.urlopen(peticion, timeout=self.timeout) as r:
                texto = json.loads(r.read())["response"].strip()
        except (urllib.error.URLError, OSError, TimeoutError, KeyError, json.JSONDecodeError):
            self.estadisticas["timeouts"] += 1
            return self._respaldo(hechos), "plantilla"
        self.estadisticas["latencias"].append(time.perf_counter() - t0)
        valido, motivo = verificar(texto, hechos)
        if not valido:
            self.estadisticas["inventados"] += 1
            self.estadisticas["rechazados"] += 1
            log.warning("Resumen del LLM rechazado (%s): uso la plantilla", motivo)
            return self._respaldo(hechos), "plantilla"
        return texto, "llm"
