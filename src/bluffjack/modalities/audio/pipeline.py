"""Aquí tengo la tubería de audio, que va del micrófono a los eventos de voz, órdenes, prosodia y habla de
mesa. Es el componente de audio de MMI y tiene dos hilos. El primero es un hilo en tiempo real que toma
bloques de 32 ms del micrófono, los pasa por el VAD y publica voice.start, para el indicador "te escucho", y
voice.end, con el audio del segmento. El segundo es un hilo trabajador que, para cada segmento, intenta
reconocer una orden con Vosk, y si no es una orden, envía el audio a faster-whisper, que es el habla de mesa,
y además calcula la prosodia y la activación vocal.

Lo hago así porque el audio rápido, el VAD, nunca debe esperar al lento, que son el ASR, Whisper y la
prosodia, ya que no hay que bloquear la modalidad rápida esperando a la lenta (unidad 2.2). Por eso van en
hilos separados con una cola entre ellos. Además, el hilo trabajador necesita saber en qué fase del juego
estamos para usar la gramática correcta de Vosk, y se la pide a una función inyectada, de modo que este módulo
no depende del estado del juego.
"""

from __future__ import annotations

import logging
import queue
import threading
import time
from collections.abc import Callable
from typing import Any

import numpy as np

from bluffjack.modalities.audio.arousal_model import ModeloActivacion
from bluffjack.modalities.audio.asr_vosk import FASES_DE_JUEGO_VOZ, ReconocedorVosk
from bluffjack.modalities.audio.asr_whisper import TranscriptorWhisper
from bluffjack.modalities.audio.command_parser import _normalizar as normalizar_texto
from bluffjack.modalities.audio.prosody import Prosodia
from bluffjack.modalities.audio.table_talk import HablaDeMesa
from bluffjack.modalities.audio.vad import SegmentadorVoz, crear_detector
from bluffjack.modalities.capture.audio_source import AudioSource
from bluffjack.runtime import clock
from bluffjack.runtime.bus import Bus
from bluffjack.runtime.events import ModalityEvent, T
from bluffjack.runtime.lifecycle import Componente
from bluffjack.telemetry.latency import Telemetria

log = logging.getLogger(__name__)

# Unión de fragmentos. Cuando una persona hace pausas dentro de una orden, como "apuesto ... veinte" o "rey
# ... de corazones", el detector de voz la corta en trozos y Vosk entiende cada trozo por separado, por
# ejemplo "apuesto" y "veinte". Si lo que se entiende no es una frase completa de la gramática, espero un poco
# por si llega el resto y lo reconozco todo junto.
PAUSA_MAX_UNION_S = 1.5      # pausa máxima entre dos trozos para considerarlos la misma orden
ESPERA_FRAGMENTO_S = 1.6     # cuánto retengo un fragmento antes de darlo por definitivo
DURACION_MAX_UNION_S = 7.0   # no uno más de esto, para evitar acumular habla de mesa como si fuera una orden

# Filtro de eco del narrador. El micrófono del portátil oye los altavoces, y las ráfagas que el audio marca
# como eco ya se ignoran, pero la reverberación y los desfases dejan pasar a veces el final de una frase del
# narrador, y ahora el narrador cita órdenes, como "pido carta" o "me planto". Para que el sistema nunca se dé
# órdenes a sí mismo, además descarto lo que se entienda si coincide con lo que acaba de decir el narrador y
# se solapa con el momento en que hablaba.
FASES_DE_LISTO = ("REPARTO", "REVISION")
TROZOS_DE_LISTO = {"está", "estamos", "listas", "visto", "tenemos"}   # es lo que sale cuando "listo" se dice flojo o rápido
LISTO_DURACION_MAX_S = 1.6
LISTO_CONFIANZA_MIN = 0.7
ECO_COLA_S = 1.0             # segundos después de que calle el narrador en los que sigo desconfiando de lo que coincida
ECO_MEMORIA_S = 20.0         # cuánto recuerdo lo que dijo el narrador


class AudioComponent(Componente):
    nombre = "audio"
    opcional = True     # sin voz el juego sigue por teclado

    def __init__(
        self,
        bus: Bus,
        config: dict[str, Any],
        fuente: AudioSource,
        fase_actual: Callable[[], str],
        atribuir: Callable[[float, float, np.ndarray], int | None] | None = None,
        vosk: ReconocedorVosk | None = None,
        whisper: TranscriptorWhisper | None = None,
        prosodia: Prosodia | None = None,
        habla: HablaDeMesa | None = None,
        activacion: ModeloActivacion | None = None,
        telemetria: Telemetria | None = None,
    ) -> None:
        super().__init__(bus)
        self.config = config
        self.fuente = fuente
        self.fase_actual = fase_actual
        self.atribuir = atribuir
        self.vosk, self.whisper, self.prosodia = vosk, whisper, prosodia
        self.habla = habla or HablaDeMesa()
        self.activacion = activacion
        self.telemetria = telemetria or Telemetria()
        self.segmentador: SegmentadorVoz | None = None
        self._cola: queue.Queue[ModalityEvent] = queue.Queue(maxsize=20)
        self._corriendo = False
        self._hilos: list[threading.Thread] = []
        self._fase_vosk = ""
        self._pendiente: tuple[ModalityEvent, float] | None = None   # fragmento retenido y el instante en que lo retuve
        self._narrador: list[dict[str, Any]] = []                    # lo último que dijo el narrador, para el filtro de eco
        bus.suscribir(T.NARRATOR, self._al_narrador)
        bus.suscribir(T.NARRATOR_BUSY, self._al_narrador_ocupado)
        self.sin_biometria: dict[int, bool] = {1: False, 2: False}

    # A partir de aquí va el ciclo de vida.
    def preparar(self) -> None:
        self.segmentador = SegmentadorVoz(crear_detector(), self.config["vad"]["threshold"], 0.35,
                                          self.config["vad"]["open_blocks"], self.config["vad"]["close_ms"],
                                          self.config["vad"]["max_segment_s"], self.config["audio"]["block_ms"])
        if self.vosk is not None:
            self.vosk.preparar()
        if self.whisper is not None:
            # Cargo Whisper aquí porque antes nadie lo preparaba y, al oír habla que no era una orden, cada
            # segmento fallaba con un AssertionError. Es opcional, ya que solo sirve para el habla de mesa,
            # así que si no carga sigo sin él en lugar de romper el análisis de la voz.
            try:
                self.whisper.preparar()
            except Exception:  # noqa: BLE001
                log.exception("Whisper no disponible: sigo sin habla de mesa")
                self.whisper = None
        if self.prosodia is not None:
            try:
                self.prosodia.preparar()
            # la prosodia es opcional
            except Exception:  # noqa: BLE001
                log.exception("Prosodia no disponible")
                self.prosodia = None

    def iniciar(self) -> None:
        self._corriendo = True
        self._hilos = [threading.Thread(target=self._bucle_tiempo_real, name="hilo-audio-rt", daemon=True),
                       threading.Thread(target=self._bucle_trabajador, name="hilo-audio-asr", daemon=True)]
        for h in self._hilos:
            h.start()

    def parar(self) -> None:
        self._corriendo = False
        for h in self._hilos:
            h.join(timeout=2.0)

    # A partir de aquí va el filtro de eco del narrador.
    def _al_narrador(self, ev: ModalityEvent) -> None:
        """Apunto lo que dice el narrador y cuándo empieza."""
        texto = str(ev.value.get("texto", "")) if isinstance(ev.value, dict) else ""
        ahora = clock.ahora()
        self._narrador = [n for n in self._narrador if ahora - n["ini"] < ECO_MEMORIA_S]
        self._narrador.append({"texto": normalizar_texto(texto), "ini": ahora, "fin": None})

    def _al_narrador_ocupado(self, ev: ModalityEvent) -> None:
        """Cuando el narrador termina de hablar, apunto cuándo."""
        if not ev.value and self._narrador and self._narrador[-1]["fin"] is None:
            self._narrador[-1]["fin"] = clock.ahora()

    def es_eco_del_narrador(self, texto: str, t_inicio: float, t_fin: float) -> bool:
        """Compruebo si lo entendido es, o es un trozo de, lo que decía el narrador mientras sonaba o justo
        después.
        """
        t = normalizar_texto(texto)
        if not t:
            return False
        for n in list(self._narrador):
            fin = n["fin"] if n["fin"] is not None else float("inf")
            if t_fin < n["ini"] or t_inicio > fin + ECO_COLA_S:
                continue                                         # no se solapa con ese momento del narrador
            if t in n["texto"]:
                return True
        return False

    # A partir de aquí va el hilo en tiempo real.
    def _bucle_tiempo_real(self) -> None:
        assert self.segmentador is not None
        while self._corriendo:
            try:
                bloque = self.fuente.cola.get(timeout=0.1)
            except queue.Empty:
                continue
            t0 = time.perf_counter()
            for ev in self.segmentador.procesar(bloque):
                self.bus.publicar(ev)                         # voice.start y voice.end salen ya al bus
                if ev.kind == T.VOICE_END:
                    try:
                        self._cola.put_nowait(ev)
                    except queue.Full:
                        log.warning("El trabajador de audio va retrasado: descarto un segmento")
            self.telemetria.marcar("vad", t0, time.perf_counter())

    # A partir de aquí va el hilo trabajador.
    def _bucle_trabajador(self) -> None:
        while self._corriendo:
            try:
                fin = self._cola.get(timeout=0.1)
            except queue.Empty:
                self._soltar_fragmento_caducado()
                continue
            try:
                self._analizar(fin)
            except Exception:  # noqa: BLE001
                log.exception("Fallo analizando un segmento de voz")
                self.marcar("degraded", "fallo analizando voz")

    def _soltar_fragmento_caducado(self) -> None:
        """Si llevo un fragmento retenido demasiado tiempo sin que llegue el resto, lo doy por definitivo."""
        if self._pendiente is None or time.monotonic() - self._pendiente[1] < ESPERA_FRAGMENTO_S:
            return
        if self.segmentador is not None and self.segmentador.abierto:
            # Alguien está hablando ahora mismo y el trozo siguiente de esta orden aún no ha terminado, ya que
            # solo se conoce al acabar de hablar, así que sigo esperando en lugar de dar por definitivo el
            # fragmento.
            self._pendiente = (self._pendiente[0], time.monotonic())
            return
        fragmento, _ = self._pendiente
        self._pendiente = None
        try:
            self._analizar(fragmento, definitivo=True)
        except Exception:  # noqa: BLE001
            log.exception("Fallo analizando un fragmento de voz")
            self.marcar("degraded", "fallo analizando voz")

    def _unir_con_pendiente(self, fin: ModalityEvent) -> ModalityEvent:
        """Si hay un fragmento retenido y este trozo llega enseguida, devuelvo los dos juntos como una sola
        frase.
        """
        if self._pendiente is None:
            return fin
        previo, _ = self._pendiente
        self._pendiente = None
        if fin.t_start - previo.t_end > PAUSA_MAX_UNION_S:
            self._analizar(previo, definitivo=True)      # llegó tarde, así que el fragmento anterior era una frase aparte
            return fin
        hueco = np.zeros(int(0.12 * self.config["audio"]["rate"]), dtype=np.float32)
        audio = np.concatenate([previo.value["audio"], hueco, fin.value["audio"]])
        return ModalityEvent(kind=T.VOICE_END, t_start=previo.t_start, t_end=fin.t_end, value={"audio": audio})

    def _analizar(self, fin: ModalityEvent, definitivo: bool = False) -> None:
        if not definitivo:
            fin = self._unir_con_pendiente(fin)
        audio: np.ndarray = fin.value["audio"]
        duracion = len(audio) / self.config["audio"]["rate"]
        resultado = None
        if self.vosk is not None:
            fase = self.fase_actual()
            if fase != self._fase_vosk:
                self.vosk.cambiar_fase(fase)
                self._fase_vosk = fase
            t0 = time.perf_counter()
            # En fases de juego pruebo también con las frases de todo el juego, como explico en
            # ReconocedorVosk.reconocer_flexible.
            resultado = self.vosk.reconocer_flexible(audio, usar_global=fase in FASES_DE_JUEGO_VOZ)
            self.telemetria.marcar("asr", t0, time.perf_counter())
            # Un "listo" dicho corto y flojo a veces sale como un trozo de otra frase del vocabulario, como
            # "está" de "ya está" o "listas" de "cartas listas". Al empezar o cerrar una mano, si el segmento
            # es corto, es decir, una orden y no una conversación, y Vosk entendió uno de esos trozos, lo tomo
            # por "listo". Las conversaciones, de 3 a 7 s, no se tocan.
            if (resultado is not None and fase in FASES_DE_LISTO and duracion <= LISTO_DURACION_MAX_S
                    and resultado["texto"] in TROZOS_DE_LISTO and resultado["confianza"] >= LISTO_CONFIANZA_MIN):
                log.info("Entiendo %r como «listo» (segmento corto de %.1f s)", resultado["texto"], duracion)
                resultado = {**resultado, "texto": "listo"}
            # Es un fragmento si Vosk entiende algo que no es una frase entera, como "apuesto" o "rey de", o
            # si no entiende nada de un trozo muy corto, como una sílaba suelta tipo "me". En los dos casos
            # espero a ver si llega el resto.
            es_fragmento = (not self.vosk.es_frase_completa(resultado["texto"]) if resultado is not None
                            else duracion < 1.0)
            log.info("Voz t=%.2f-%.2f dur=%.2fs pico=%.3f fase=%s Vosk=%r conf=%.2f %s", fin.t_start, fin.t_end,
                     duracion, float(np.abs(audio).max()) if len(audio) else 0.0, fase,
                     resultado["texto"] if resultado else None, resultado["confianza"] if resultado else 0.0,
                     "(fragmento: espero el resto)" if es_fragmento and not definitivo else "")
            if resultado is not None and self.es_eco_del_narrador(resultado["texto"], fin.t_start, fin.t_end):
                log.info("Descarto el eco del narrador: %r", resultado["texto"])
                # es la voz del propio juego, así que no es ni orden ni habla de mesa
                return
            if es_fragmento and not definitivo and duracion < DURACION_MAX_UNION_S:
                self._pendiente = (fin, time.monotonic())
                return
        asiento = self.atribuir(fin.t_start, fin.t_end, audio) if self.atribuir else None
        if resultado is not None:
            self.bus.publicar(ModalityEvent(
                kind=T.ASR, seat=asiento, t_start=fin.t_start, t_end=fin.t_end, confidence=resultado["confianza"],
                nbest=resultado["nbest"], derived_from=(fin.id,),
                value={"texto": resultado["texto"], "audio": audio}))
        elif self.whisper is not None:
            # No era una orden, así que es habla de mesa y la trato sin prisa de latencia.
            t0 = time.perf_counter()
            r = self.whisper.transcribir(audio)
            self.telemetria.marcar("whisper", t0, time.perf_counter())
            if r["texto"]:
                datos = self.habla.analizar(r["texto"], duracion)
                self.bus.publicar(ModalityEvent(kind=T.TABLE_TALK, seat=asiento, t_start=fin.t_start,
                                                t_end=fin.t_end, value=datos, confidence=r["confianza"]))
        if asiento is None or self.sin_biometria.get(asiento, False):
            return                                              # sin asiento atribuido o sin biometría no analizo la voz
        self._prosodia_y_activacion(asiento, audio, fin)

    def _prosodia_y_activacion(self, asiento: int, audio: np.ndarray, fin: ModalityEvent) -> None:
        if self.prosodia is not None:
            try:
                r = self.prosodia.rasgos_principales(audio)
                z = self.prosodia.z(asiento, r)
                self.bus.publicar(ModalityEvent(kind=T.PROSODY, seat=asiento, t_start=fin.t_start, t_end=fin.t_end,
                                                value={**r, **z, "ritmo": 0.0}))
            except ValueError:
                pass                                            # audio demasiado corto para prosodia
        if self.activacion is not None and self.activacion.disponible:
            p = self.activacion.predecir(audio)
            if p is not None:
                self.bus.publicar(ModalityEvent(kind=T.AROUSAL, seat=asiento, value=p, t_start=fin.t_start,
                                                t_end=fin.t_end))

    def ahora(self) -> float:
        return clock.ahora()
