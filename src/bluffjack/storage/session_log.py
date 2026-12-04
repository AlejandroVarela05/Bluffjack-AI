"""Aquí registro cada partida, con un JSONL de eventos y un NPZ de señales por fotograma, y también la
reproduzco (sección 18.7). RegistroSesion escribe una línea JSON por evento, con rasgos, acciones,
transcripciones con su confianza, cartas del showdown y demás, y un archivo de fotogramas en formato npz con
las unas 65 señales de cada fotograma y asiento, que sirve para entrenar el encoder. Todo son números y nunca
imágenes ni audio. Por otro lado, LectorRepeticion recorre un JSONL respetando los tiempos originales, o más
rápido, y vuelve a publicar los eventos en el bus como si vinieran de la cámara y del micrófono.

Lo hago así por varios motivos. El registro es el dataset principal del proyecto, ya que no hay campaña de
grabación y cada partida con amigos genera datos etiquetados gracias al showdown. El modo repetición permite
que un tercero, o el profesor, ejecute todo el escenario de demostración sin móvil, sin cámara y sin vídeo
crudo, porque solo se reproducen rasgos ya extraídos. Además, la primera línea lleva la versión del formato y
se vuelca el búfer cada segundo, de forma que si el programa se cae, lo escrito hasta ese momento sigue siendo
legible, y una línea rota no estropea las demás.
"""

from __future__ import annotations

import dataclasses
import json
import logging
import threading
import time
from pathlib import Path
from typing import Any

import numpy as np

from bluffjack.runtime import clock
from bluffjack.runtime.bus import Bus
from bluffjack.runtime.events import ModalityEvent, T
from bluffjack.storage.privacy import es_dato_permitido

log = logging.getLogger(__name__)

VERSION_FORMATO = 1

# Tipos que se registran, que son la percepción, que se puede reproducir, y las decisiones del juego, que son
# informativas.
TIPOS_REPRODUCIBLES = {
    T.VOICE_START, T.ASR, T.TABLE_TALK, T.PROSODY, T.AROUSAL, T.BRIEF, T.BLINK, T.GAZE, T.ADAPTOR, T.FIDGET,
    T.PUSH, T.SWALLOW, T.PULSE, T.LOOK_CARD, T.QUALITY,
}
TIPOS_INFORMATIVOS = {T.COMMAND, T.CONFIRM_REQUEST, T.REJECTED, T.FAULT, T.SHOWDOWN, T.DECISION, T.SPEAKER}


def a_json(valor: Any) -> Any:
    """Convierto lo que haya en un evento, como numpy, cartas o dataclasses, en algo serializable, filtrando
    audio e imágenes.
    """
    if isinstance(valor, np.ndarray):
        return valor.tolist() if es_dato_permitido(valor) else None
    if isinstance(valor, (np.floating, np.integer)):
        return valor.item()
    if dataclasses.is_dataclass(valor) and not isinstance(valor, type):
        return {k: a_json(v) for k, v in dataclasses.asdict(valor).items()}
    if isinstance(valor, dict):
        # Quito explícitamente la clave "audio", porque el audio en bruto jamás se guarda.
        return {str(k): a_json(v) for k, v in valor.items() if k != "audio" and es_dato_permitido(v)}
    if isinstance(valor, (list, tuple)):
        return [a_json(v) for v in valor if es_dato_permitido(v)]
    if hasattr(valor, "codigo"):
        return valor.codigo()
    return valor


class RegistroSesion:
    """Aquí escribo el JSONL y el NPZ de una sesión."""

    def __init__(self, carpeta: Path, tiempo=clock.ahora) -> None:
        self.carpeta = Path(carpeta)
        self.tiempo = tiempo
        self.ruta: Path | None = None
        self._f = None
        self._seq = 0
        self._cerrojo = threading.Lock()
        self._ultimo_vaciado = 0.0
        self._frames: dict[int, list[tuple[float, np.ndarray]]] = {1: [], 2: []}
        self.sin_biometria: set[int] = set()
        self._t0 = 0.0

    # A partir de aquí va el ciclo de vida.
    def abrir_sesion(self, perfil: str, config_hash: str, alias: dict[int, str], niveles: dict[int, str],
                     origen: str = "directo") -> Path:
        self.carpeta.mkdir(parents=True, exist_ok=True)
        self.ruta = self.carpeta / f"{time.strftime('%Y%m%d_%H%M')}.jsonl"
        self._f = open(self.ruta, "a", encoding="utf-8")
        self._t0 = self.tiempo()
        self._escribir_linea({"type": "session_start", "version_formato": VERSION_FORMATO, "perfil": perfil,
                              "config_hash": config_hash, "alias": {str(k): v for k, v in alias.items()},
                              "niveles": {str(k): v for k, v in niveles.items()}, "origen": origen})
        return self.ruta

    def suscribir(self, bus: Bus) -> None:
        """Me suscribo a todo y filtro, así cualquier evento nuevo de percepción queda registrado sin tocar
        nada.
        """
        bus.suscribir(T.ANY, self._al_evento)

    def _al_evento(self, ev: Any) -> None:
        if not isinstance(ev, ModalityEvent) or self._f is None:
            return
        if ev.kind not in TIPOS_REPRODUCIBLES and ev.kind not in TIPOS_INFORMATIVOS:
            # Del estado solo registro los eventos con nombre, como cue o hand_start, y no las instantáneas
            # completas.
            if ev.kind == T.STATE and isinstance(ev.value, dict) and ev.value.get("evento") in (
                    "reparto", "ventana_robo", "showdown", "ganador", "empate", "prediccion"):
                self.escribir({"type": "state_event", "evento": ev.value["evento"],
                               "mano": ev.value.get("estado", {}).get("mano")}, ev.t_start)
            return
        if not self._asiento_permitido(ev.seat) and ev.kind in TIPOS_REPRODUCIBLES:
            return                                   # un asiento sin biometría no registra nada suyo
        self.escribir({"type": ev.kind, "seat": ev.seat, "value": a_json(ev.value), "confidence": ev.confidence,
                       "quality": ev.quality, "t_end": ev.t_end - self._t0, "nbest": a_json(ev.nbest)},
                      ev.t_start)

    def _asiento_permitido(self, seat: int | None) -> bool:
        return seat is None or seat not in self.sin_biometria

    # A partir de aquí va la escritura.
    def escribir(self, evento: dict[str, Any], t: float | None = None) -> None:
        """Añado una línea con bloqueo entre hilos y vacío el búfer cada segundo."""
        t = self.tiempo() if t is None else t
        self._escribir_linea({**evento, "t": round(t - self._t0, 4)})

    def _escribir_linea(self, d: dict[str, Any]) -> None:
        if self._f is None:
            return
        with self._cerrojo:
            self._seq += 1
            d = {"seq": self._seq, **d}
            self._f.write(json.dumps(d, ensure_ascii=False, default=str) + "\n")
            ahora = time.monotonic()
            if ahora - self._ultimo_vaciado > 1.0:
                self._f.flush()
                self._ultimo_vaciado = ahora

    def escribir_fotograma(self, asiento: int, t: float, senales: np.ndarray) -> None:
        """Acumulo las señales por fotograma de un asiento, que se guardan en el NPZ al cerrar."""
        if self._asiento_permitido(asiento):
            self._frames[asiento].append((t - self._t0, np.asarray(senales, dtype=np.float32)))

    def cerrar(self) -> None:
        with self._cerrojo:
            if self._f is not None:
                self._f.flush()
                self._f.close()
                self._f = None
        if self.ruta is not None and any(self._frames.values()):
            datos: dict[str, np.ndarray] = {}
            for s, lista in self._frames.items():
                if lista:
                    datos[f"seat{s}_t"] = np.array([t for t, _ in lista], dtype=np.float32)
                    datos[f"seat{s}_x"] = np.stack([x for _, x in lista])
            np.savez_compressed(self.ruta.with_name(self.ruta.stem + "_frames.npz"), **datos)


def leer_jsonl(ruta: Path) -> list[dict[str, Any]]:
    """Leo un registro tolerando una última línea rota, que puede deberse a un cierre inesperado del programa.
    """
    lineas: list[dict[str, Any]] = []
    # Uso utf-8-sig porque también tolera archivos que empiezan con la marca BOM que Windows añade a veces.
    with open(ruta, encoding="utf-8-sig") as f:
        for numero, texto in enumerate(f, 1):
            try:
                lineas.append(json.loads(texto))
            except json.JSONDecodeError:
                log.warning("Línea %d de %s ilegible: la ignoro", numero, ruta.name)
    return lineas


class LectorRepeticion:
    """Reproduzco un JSONL volviendo a publicar sus eventos en el bus, y es lo que se usa en el modo replay.
    """

    def __init__(self, ruta: Path, bus: Bus, velocidad: float = 1.0, tiempo=clock.ahora) -> None:
        self.bus = bus
        self.velocidad = velocidad
        self.tiempo = tiempo
        self.lineas = [d for d in leer_jsonl(ruta) if d.get("type") in {
            *TIPOS_REPRODUCIBLES}]
        self.lineas.sort(key=lambda d: d.get("t", 0.0))
        self.cabecera = next((d for d in leer_jsonl(ruta) if d.get("type") == "session_start"), {})
        self._indice = 0
        self._t_inicio: float | None = None

    def arrancar(self, t: float | None = None) -> None:
        """Pongo en marcha el reloj de la reproducción, que se llama al empezar la primera mano."""
        self._t_inicio = self.tiempo() if t is None else t
        self._indice = 0

    @property
    def terminado(self) -> bool:
        return self._indice >= len(self.lineas)

    @property
    def activo(self) -> bool:
        return self._t_inicio is not None and not self.terminado

    def avanzar(self, ahora: float | None = None) -> int:
        """Publico todos los eventos cuyo instante, escalado por la velocidad, ya pasó, y devuelvo cuántos
        eran.
        """
        if self._t_inicio is None:
            return 0
        ahora = self.tiempo() if ahora is None else ahora
        transcurrido = (ahora - self._t_inicio) * self.velocidad
        n = 0
        while self._indice < len(self.lineas) and self.lineas[self._indice].get("t", 0.0) <= transcurrido:
            d = self.lineas[self._indice]
            self._indice += 1
            self._publicar(d, self._t_inicio + d.get("t", 0.0) / self.velocidad)
            n += 1
        return n

    def _publicar(self, d: dict[str, Any], t_abs: float) -> None:
        duracion = max(0.0, d.get("t_end", d.get("t", 0.0)) - d.get("t", 0.0)) / self.velocidad
        nbest = tuple(tuple(x) for x in (d.get("nbest") or ()))
        self.bus.publicar(ModalityEvent(
            kind=d["type"], seat=d.get("seat"), value=d.get("value"), confidence=d.get("confidence", 1.0),
            quality=d.get("quality", 1.0), t_start=t_abs, t_end=t_abs + duracion, nbest=nbest))
