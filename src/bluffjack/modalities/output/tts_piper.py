"""Aquí tengo la voz sintética del narrador con Piper, y pyttsx3 como respaldo (sección 5.10). Recibo las
frases del narrador, las normalizo, por ejemplo "Q♠" pasa a "reina de picas" y "17" pasa a "diecisiete", las
sintetizo en local con Piper y las reproduzco sin bloquear. Mientras suena, publico narrator_busy para que el
micrófono marque su propio audio como eco, y al terminar espero 200 ms y lo desactivo.

Lo hago así por varios motivos. Piper usa un modelo no autorregresivo, que es rápido, local y de buena calidad
en español (unidad 5.2). Si falta el modelo o falla, uso pyttsx3, que usa las voces del sistema, y si tampoco
funciona, el narrador queda solo con subtítulos, que es lo que dice la tabla de disponibilidad para el caso de
narrador sin voz. Las frases son cortas, con tono neutro y una sola voz para toda la partida, porque elegir la
voz es una decisión de diseño. Normalizar el texto antes de sintetizar es imprescindible, ya que ningún TTS
lee bien "Q♠" ni "17♦". Así mismo mido el tiempo hasta el primer sonido para el experimento E2. Por último, la
síntesis y la reproducción van en un hilo aparte, de modo que el narrador nunca bloquea el bucle del juego.
"""

from __future__ import annotations

import logging
import queue
import re
import threading
import time
from typing import Any

import numpy as np

from bluffjack.config import ruta_en_raiz
from bluffjack.game.cards import NOMBRE_PALO, NOMBRE_VALOR
from bluffjack.runtime import clock
from bluffjack.runtime.bus import Bus
from bluffjack.runtime.events import ModalityEvent, T
from bluffjack.runtime.lifecycle import Componente
from bluffjack.telemetry.latency import Telemetria

log = logging.getLogger(__name__)

_UNIDADES = ["cero", "uno", "dos", "tres", "cuatro", "cinco", "seis", "siete", "ocho", "nueve", "diez", "once", "doce",
             "trece", "catorce", "quince", "dieciséis", "diecisiete", "dieciocho", "diecinueve", "veinte", "veintiuno",
             "veintidós", "veintitrés", "veinticuatro", "veinticinco", "veintiséis", "veintisiete", "veintiocho",
             "veintinueve"]
_DECENAS = {3: "treinta", 4: "cuarenta", 5: "cincuenta", 6: "sesenta", 7: "setenta", 8: "ochenta", 9: "noventa"}
_CENTENAS = {1: "ciento", 2: "doscientos", 3: "trescientos", 4: "cuatrocientos", 5: "quinientos", 6: "seiscientos",
             7: "setecientos", 8: "ochocientos", 9: "novecientos"}
_SIMBOLO_A_PALO = {"♠": "S", "♥": "H", "♦": "D", "♣": "C"}


def numero_a_letras(n: int) -> str:
    """Paso un número entero de 0 a 999 a letra en español, por ejemplo 17 a diecisiete y 120 a ciento veinte.
    """
    if n < 30:
        return _UNIDADES[n]
    if n < 100:
        d, u = divmod(n, 10)
        return _DECENAS[d] + (f" y {_UNIDADES[u]}" if u else "")
    if n == 100:
        return "cien"
    c, resto = divmod(n, 100)
    return _CENTENAS[c] + (f" {numero_a_letras(resto)}" if resto else "")


def normalizar_texto(texto: str) -> str:
    """Paso las cartas y los números a palabras para que Piper los lea bien."""
    def carta(m: re.Match[str]) -> str:
        valor = {"A": "A", "J": "J", "Q": "Q", "K": "K"}.get(m.group(1), m.group(1))
        return f"{NOMBRE_VALOR[valor]} de {NOMBRE_PALO[_SIMBOLO_A_PALO[m.group(2)]]}"

    texto = re.sub(r"\b(10|[2-9]|[AJQK])([♠♥♦♣])", carta, texto)
    texto = re.sub(r"\b\d{1,3}\b", lambda m: numero_a_letras(int(m.group(0))), texto)
    return texto


class NarradorTTS(Componente):
    nombre = "narrador"
    opcional = True            # sin voz el juego sigue con subtítulos

    def __init__(self, bus: Bus, config: dict[str, Any], telemetria: Telemetria | None = None) -> None:
        super().__init__(bus)
        self.config = config
        self.telemetria = telemetria or Telemetria()
        self._voz: Any = None
        self._motor: str = "ninguno"
        self._cola: queue.Queue[tuple[str, float]] = queue.Queue(maxsize=10)
        self._hilo: threading.Thread | None = None
        self._corriendo = False
        self.activo = False
        bus.suscribir(T.NARRATOR, self._al_narrador)

    # A partir de aquí va el ciclo de vida.
    def preparar(self) -> None:
        if not self.config["narrator"].get("voice_enabled", True):
            raise RuntimeError("voz del narrador desactivada por configuración: solo subtítulos")
        ruta = ruta_en_raiz(self.config["narrator"]["piper_model"])
        if ruta.is_file():
            try:
                from piper import PiperVoice

                self._voz = PiperVoice.load(str(ruta))
                self._motor = "piper"
                self._sintetizar_a_audio("Listo.")                    # precalentamiento
                self.activo = True
                return
            except Exception:  # noqa: BLE001
                log.exception("Piper no pudo cargarse: pruebo pyttsx3")
        try:
            # Solo compruebo que existe.
            import pyttsx3  # noqa: F401

            # Ojo, el motor de voz de Windows (COM) debe crearse y usarse en el mismo hilo, por eso no lo creo
            # aquí, en el hilo de arranque, sino de forma perezosa dentro del hilo del narrador (ver _decir).
            self._voz = None
            self._motor = "pyttsx3"
            self.activo = True
        except Exception as exc:  # noqa: BLE001
            self._motor = "ninguno"
            self.activo = False
            raise RuntimeError("Sin voz sintética: el narrador solo mostrará subtítulos") from exc

    def iniciar(self) -> None:
        self._corriendo = True
        self._hilo = threading.Thread(target=self._bucle, name="hilo-tts", daemon=True)
        self._hilo.start()

    def parar(self) -> None:
        self._corriendo = False
        if self._hilo is not None:
            self._hilo.join(timeout=2.0)

    # A partir de aquí va la narración.
    def _al_narrador(self, ev: ModalityEvent) -> None:
        """El gestor publica la frase y yo solo la meto en la cola, porque el audio lo hace otro hilo."""
        if not self.activo:
            return
        try:
            self._cola.put_nowait((ev.value["texto"], ev.t_start))
        except queue.Full:
            log.warning("Cola del narrador llena: descarto una frase")

    def _bucle(self) -> None:
        while self._corriendo:
            try:
                texto, t_pedido = self._cola.get(timeout=0.1)
            except queue.Empty:
                continue
            try:
                self._decir(normalizar_texto(texto), t_pedido)
            except Exception:  # noqa: BLE001
                log.exception("Falló la síntesis: dejo solo el subtítulo")
                self.marcar("degraded", "fallo de síntesis: solo subtítulos")
                self.bus.publicar(ModalityEvent(kind=T.NARRATOR_BUSY, value=False, t_start=clock.ahora()))

    def _decir(self, texto: str, t_pedido: float) -> None:
        # aviso al micrófono de que debe marcar eco
        self.bus.publicar(ModalityEvent(kind=T.NARRATOR_BUSY, value=True, t_start=clock.ahora()))
        if self._motor == "piper":
            audio, rate = self._sintetizar_a_audio(texto)
            import sounddevice as sd

            self.telemetria.marcar("tts_primer_sonido", t_pedido, clock.ahora())
            sd.play(audio, rate)
            sd.wait()
        else:
            # creación perezosa en el hilo del narrador, como se explica en preparar
            if self._voz is None:
                import pyttsx3

                self._voz = pyttsx3.init()
            self.telemetria.marcar("tts_primer_sonido", t_pedido, clock.ahora())
            self._voz.say(texto)
            self._voz.runAndWait()
        time.sleep(0.2)                                               # 200 ms de cola de eco
        self.bus.publicar(ModalityEvent(kind=T.NARRATOR_BUSY, value=False, t_start=clock.ahora()))

    def _sintetizar_a_audio(self, texto: str) -> tuple[np.ndarray, int]:
        """Sintetizo con Piper y devuelvo el audio en int16 y su frecuencia, y es compatible con las dos APIs
        de Piper.
        """
        trozos = []
        rate = 22050
        for chunk in self._voz.synthesize(texto):
            rate = getattr(chunk, "sample_rate", rate)
            datos = getattr(chunk, "audio_int16_array", None)
            if datos is None:
                datos = np.frombuffer(chunk.audio_int16_bytes, dtype=np.int16)
            trozos.append(np.asarray(datos, dtype=np.int16).reshape(-1))
        return (np.concatenate(trozos) if trozos else np.zeros(1, np.int16)), rate
