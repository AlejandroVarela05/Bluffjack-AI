"""Aquí tengo la fuente de audio, que es el micrófono a 16 kHz mono en bloques de 32 ms (sección 5.7). Abro el
micrófono con sounddevice y voy metiendo bloques de 512 muestras, de 32 ms, en una cola acotada. Cada bloque
sale marcado como eco mientras el narrador está hablando y durante un margen posterior.

Lo hago así por varios motivos. 16 kHz mono es el estándar para reconocimiento de voz (unidad 5.1), ya que son
menos datos que a 44,1 kHz y es lo que esperan Vosk, Silero y Whisper. Los bloques de 32 ms permiten que el
detector de voz reaccione muy rápido, porque el indicador "te escucho" debe encenderse en menos de 100 ms para
dar feedback inmediato, que es el golfo de ejecución del tema 1.3. Mientras suena el narrador, el micrófono
marca su propio audio como eco y no se analiza, que es la versión simple de la cancelación de eco (tema 5.3) y
evita que el sistema se dé órdenes a sí mismo, el riesgo de las órdenes fantasma que comprueba E7. Si el micro
se desconecta o falla, publico un Status y reintento, y los fallos F6, de ruido, y F8, de micro silenciado, de
la demostración se aplican aquí, sobre los bloques. Por último, la cola está acotada, de modo que si el
consumidor va lento se descartan bloques antiguos antes que acumular retraso.
"""

from __future__ import annotations

import logging
import os
import queue
import threading
import time
from dataclasses import dataclass
from typing import Any

import numpy as np

from bluffjack.runtime import clock
from bluffjack.runtime.bus import Bus
from bluffjack.runtime.events import ModalityEvent, T
from bluffjack.runtime.faults import Fallos
from bluffjack.runtime.lifecycle import Componente

log = logging.getLogger(__name__)
COLA_MAX = 200                # unos 6,4 s de audio, y más que eso ya no tiene sentido analizarlo
# el eco sigue activo 500 ms después de que calle el narrador, porque la sala reverbera, y antes eran 200 ms
COLA_ECO_S = 0.5
NIVEL_RUIDO_F6 = 0.08         # amplitud, de 0 a 1, del ruido blanco que añade el fallo F6


@dataclass(frozen=True)
class BloqueAudio:
    """Aquí represento un bloque de 32 ms, con muestras float32 entre menos 1 y 1, su instante y si es eco del
    narrador.
    """

    t: float
    muestras: np.ndarray
    eco: bool = False


def resolver_dispositivo(valor: Any, dispositivos: list[dict[str, Any]] | None = None) -> Any:
    """Convierto audio.device de settings.yaml en lo que entiende PortAudio, que puede ser None, que es el de
    Windows, un índice o un nombre.

    Para empezar permito poner una parte del nombre, como Realtek, porque el índice numérico cambia cuando se
    conecta o se desconecta algo, por ejemplo el iPhone con iVCam, y el micrófono elegido dejaría de ser el
    que probé. Si el nombre coincide con varios, ya que Windows lista el mismo micrófono por varias interfaces
    de audio, me quedo con el primero, que es el de la interfaz estándar (MME). Si no coincide ninguno,
    devuelvo None, que es el micrófono por defecto, en vez de fallar.
    """
    if valor is None or isinstance(valor, int):
        return valor
    texto = str(valor).strip()
    if texto.lstrip("-").isdigit():
        return int(texto)
    if dispositivos is None:
        import sounddevice as sd

        dispositivos = list(sd.query_devices())
    for i, d in enumerate(dispositivos):
        if d["max_input_channels"] > 0 and texto.lower() in d["name"].lower():
            return i
    log.warning("No encuentro ningún micrófono que contenga «%s»: uso el de Windows por defecto", texto)
    return None


class AudioSource(Componente):
    nombre = "microfono"
    opcional = True     # sin micrófono el juego sigue por teclado

    def __init__(self, bus: Bus, config: dict[str, Any], fallos: Fallos | None = None) -> None:
        super().__init__(bus)
        a = config["audio"]
        self.rate = int(a["rate"])
        self.bloque = int(self.rate * a["block_ms"] / 1000)       # 512 muestras a 16 kHz y 32 ms
        self.dispositivo = a["device"]
        self.fallos = fallos or Fallos()
        self.cola: queue.Queue[BloqueAudio] = queue.Queue(maxsize=COLA_MAX)
        self._narrador_hasta = 0.0                                # instante hasta el que consideramos eco
        self._narrador_hablando = False
        self._stream: Any = None
        self._corriendo = False
        self._vigilante: threading.Thread | None = None
        self._ultimo_bloque = 0.0
        # Contadores de salud del audio, sin los cuales no se ve si el micrófono pierde trozos, que son los
        # desbordes, o si el consumidor va tan lento que descarta bloques. Son los dos motivos típicos de que
        # el sistema no me entienda nada.
        self.desbordes = 0
        self.descartados = 0
        # Modo de depuración, que solo se activa a propósito con BLUFFJACK_DEBUG_AUDIO igual a 1. Guarda el
        # audio crudo para poder comprobar después, sin adivinar, qué oyó realmente el programa, y nunca se
        # activa en los estudios.
        self.depuracion = os.environ.get("BLUFFJACK_DEBUG_AUDIO") == "1"
        self._volcado: list[np.ndarray] = []
        self._cerrojo = threading.Lock()
        self._ruta_volcado: Any = None
        self.t_inicio_volcado = 0.0
        bus.suscribir(T.NARRATOR_BUSY, self._al_cambiar_narrador)

    # A partir de aquí va el eco del narrador.
    def _al_cambiar_narrador(self, ev: ModalityEvent) -> None:
        self._narrador_hablando = bool(ev.value)
        if not self._narrador_hablando:
            self._narrador_hasta = clock.ahora() + COLA_ECO_S

    @property
    def es_eco(self) -> bool:
        return self._narrador_hablando or clock.ahora() < self._narrador_hasta

    # A partir de aquí va el ciclo de vida.
    def preparar(self) -> None:
        import sounddevice as sd

        # Compruebo que existe al menos un dispositivo de entrada, y si no, fallo aquí y el gestor lo marca.
        if not any(d["max_input_channels"] > 0 for d in sd.query_devices()):
            raise RuntimeError("No hay ningún micrófono disponible")

    def iniciar(self) -> None:
        self._corriendo = True
        self._abrir()
        self._vigilante = threading.Thread(target=self._vigilar, name="vigilante-micro", daemon=True)
        self._vigilante.start()

    def _abrir(self) -> None:
        import sounddevice as sd

        dispositivo = resolver_dispositivo(self.dispositivo)
        log.info("Micrófono: %s", sd.query_devices(dispositivo if dispositivo is not None else sd.default.device[0])["name"])
        self._stream = sd.InputStream(samplerate=self.rate, channels=1, dtype="float32", blocksize=self.bloque,
                                      device=dispositivo, callback=self._callback)
        self._stream.start()
        self._ultimo_bloque = time.monotonic()
        if self.depuracion and self._ruta_volcado is None and not self._volcado:
            self.t_inicio_volcado = clock.ahora()
            log.warning("DEPURACIÓN DE AUDIO ACTIVA: guardo el audio crudo del micrófono (t0 del reloj = %.3f)",
                        self.t_inicio_volcado)

    def _guardar_volcado(self) -> None:
        """Añado el audio crudo acumulado a un archivo PCM, de int16, 16 kHz y mono, en
        data/pruebas_tecnicas_no_usar/audio_debug.

        Lo escribo en crudo y cada segundo, y no en un WAV al cerrar, así sigue valiendo aunque el proceso se
        pare a la fuerza.
        """
        with self._cerrojo:
            bloques, self._volcado = self._volcado, []
        if not bloques:
            return
        if self._ruta_volcado is None:
            from bluffjack.config import ruta_en_raiz

            carpeta = ruta_en_raiz("data/pruebas_tecnicas_no_usar/audio_debug")
            carpeta.mkdir(parents=True, exist_ok=True)
            self._ruta_volcado = carpeta / f"crudo_{time.strftime('%Y%m%d_%H%M%S')}_t0_{self.t_inicio_volcado:.3f}.pcm"
            log.warning("Audio crudo en %s", self._ruta_volcado)
        datos = (np.clip(np.concatenate(bloques), -1, 1) * 32767).astype(np.int16)
        with open(self._ruta_volcado, "ab") as f:
            f.write(datos.tobytes())

    def parar(self) -> None:
        self._corriendo = False
        if self.depuracion:
            self._guardar_volcado()
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception:  # noqa: BLE001
                log.exception("Error al cerrar el micrófono")

    # A partir de aquí va el callback de audio.
    def _callback(self, datos: np.ndarray, frames: int, tiempo: Any, estado: Any) -> None:
        """Lo llama el hilo de audio de PortAudio cada 32 ms, y debe ser muy rápido y no bloquear."""
        self._ultimo_bloque = time.monotonic()
        # PortAudio avisa de un desborde de entrada, lo que significa que se perdió audio
        if estado:
            self.desbordes += 1
        x = datos[:, 0].copy()
        if self.depuracion:
            with self._cerrojo:
                self._volcado.append(x.copy())
        if self.fallos.activo("micro_silenciado"):
            x[:] = 0.0                                              # fallo F8, micro silenciado
        if self.fallos.activo("ruido"):
            x = np.clip(x + NIVEL_RUIDO_F6 * np.random.randn(len(x)).astype(np.float32), -1, 1)   # fallo F6, ruido
        bloque = BloqueAudio(clock.ahora(), x, self.es_eco)
        try:
            self.cola.put_nowait(bloque)
        except queue.Full:
            self.descartados += 1
            try:
                self.cola.get_nowait()                              # descarto el más viejo y meto el nuevo
                self.cola.put_nowait(bloque)
            except queue.Empty:
                pass

    def _vigilar(self) -> None:
        """Si dejan de llegar bloques, porque el micro se desconectó, aviso y reintento abrirlo cada 2 s."""
        anterior = (0, 0)
        while self._corriendo:
            time.sleep(1.0)
            if self.depuracion:
                self._guardar_volcado()
            actual = (self.desbordes, self.descartados)
            if actual != anterior:
                log.warning("Salud del audio: desbordes de entrada=%d, bloques descartados=%d, cola=%d",
                            self.desbordes, self.descartados, self.cola.qsize())
                anterior = actual
            if time.monotonic() - self._ultimo_bloque > 2.0 and self._corriendo:
                self.marcar("degraded", "el micrófono no entrega audio: reintento")
                try:
                    self.parar()
                    self._corriendo = True
                    self._abrir()
                    self.marcar("ok", "micrófono recuperado")
                except Exception:  # noqa: BLE001
                    log.exception("No pude reabrir el micrófono")
