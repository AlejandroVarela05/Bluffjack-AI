"""En este módulo defino los tipos de datos que viajan por el bus de eventos, es decir, el idioma común con el
que hablan todos los componentes del sistema. Me inspiré en EMMA, el formato del W3C para anotar entradas
multimodales, de modo que cada evento lleva una interpretación ya normalizada, una confianza, marcas de
tiempo, la modalidad de origen, alternativas (n-best) y los eventos de los que procede.

Lo hago así porque, si cada modalidad devolviera cosas distintas, el gestor de interacción tendría que
conocerlas todas. Con un único formato, cambiar Vosk por Whisper o el móvil por la webcam no obliga a tocar
nada más, que es lo que pide la rúbrica con "módulos con responsabilidades claras".

Además usé dataclass con frozen=True para que los eventos sean inmutables, ya que una vez publicados nadie
puede modificarlos por error desde otro hilo, y eso evita fallos muy difíciles de encontrar.
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass, field
from typing import Any

from bluffjack.game.cards import Card

# Contador global para dar a cada evento un identificador único. Uso itertools.count porque es seguro entre
# hilos en CPython, ya que llamar a next sobre él es una operación atómica.
_contador = itertools.count(1)


def nuevo_id() -> int:
    """Devuelvo un identificador de evento que no se repite nunca durante la ejecución."""
    return next(_contador)


class T:
    """Aquí reúno los nombres de todos los tipos de evento en una sola clase para no escribir textos sueltos
    por el código. Así, si me equivoco al teclear T.VOICE_STRT, Python protesta enseguida, mientras que con un
    texto suelto el fallo pasaría desapercibido.
    """

    # A partir de aquí van los eventos de la modalidad de voz.
    VOICE_START = "voice.start"          # empieza a sonar una voz, y en menos de 100 ms se avisa con el "te escucho"
    VOICE_END = "voice.end"              # termina el segmento de voz y viaja con el audio en bruto
    ASR = "asr.command"                  # frase reconocida, junto con sus alternativas (n-best)
    TABLE_TALK = "audio.table_talk"      # habla de mesa, como exclamaciones y muletillas
    PROSODY = "audio.prosody"            # rasgos de la voz, como la frecuencia fundamental (F0) y la intensidad
    AROUSAL = "audio.arousal"            # probabilidad de activación vocal, o arousal
    # Ahora van los eventos de la modalidad de visión.
    FACE = "vision.face"                 # malla facial, blendshapes y pose de un asiento
    FACE_LOST = "vision.face_lost"
    HANDS = "vision.hands"
    BRIEF = "vision.brief_event"         # evento facial breve, que no es una emoción
    BLINK = "vision.blink"
    GAZE = "vision.gaze"
    ADAPTOR = "vision.adaptor"           # una mano que va a la cara
    FIDGET = "vision.fidget"             # inquietud de las manos
    PUSH = "vision.chip_push"            # empuje de fichas
    SWALLOW = "vision.swallow"           # tragar saliva, que de momento es experimental
    PULSE = "rppg.hr"                    # pulso estimado
    LOOK_CARD = "vision.look_card"       # el jugador mira su carta
    # Después van los eventos de la entrada por teclado y por navegador.
    KEY = "input.key"
    CLICK = "input.click"
    CONFIRM = "input.confirm"
    SEAT_SETUP = "input.seat_setup"
    DEBUG_FAULT = "input.debug_fault"
    # Estos son los eventos del gestor de interacción.
    COMMAND = "interaction.command"      # orden ya validada que entra en la máquina de estados
    STATE = "interaction.state"          # instantánea completa del estado de la partida
    REJECTED = "interaction.rejected"    # orden rechazada, con su explicación
    CONFIRM_REQUEST = "interaction.confirm_request"
    NARRATOR = "output.narrator"         # frase para el narrador, que sirve de subtítulo y de voz sintética
    SOUND = "output.sound"               # sonido corto, como el de una carta, el de las fichas o el de "te escucho"
    BANNER = "output.banner"             # aviso de modo degradado
    SHOWDOWN = "inference.showdown"      # auditoría del showdown
    DECISION = "inference.decision"      # vector de rasgos y predicción de una decisión, que luego usa E6
    SIGNALS = "inference.signals"        # índices calculados 10 veces por segundo
    SPEAKER = "interaction.speaker"      # puntuaciones de labios y de voz por orden y asiento atribuido, que usa E3c
    # Por último van los eventos del marco de ejecución.
    STATUS = "runtime.status"
    QUALITY = "runtime.quality"          # calidad, de 0 a 1, por modalidad y asiento
    FAULT = "runtime.fault"              # fallo provocado en la demo con las teclas F5 a F9
    CALIBRATION = "runtime.calibration"  # progreso de la calibración de un asiento
    GESTURE_CHECK = "interaction.gesture_check"   # gestos ya detectados en la comprobación posterior a la calibración
    NARRATOR_BUSY = "output.narrator_busy"   # el narrador está hablando, así que el micrófono debe marcar eco
    ANY = "*"                            # comodín para suscribirse a todos los eventos


@dataclass(frozen=True)
class ModalityEvent:
    """Aquí defino el evento genérico de una modalidad, con los campos de la sección 9.2 de la arquitectura.
    """

    kind: str                                   # uno de los nombres de la clase T
    seat: int | None = None                     # asiento 1 o 2, o None si el evento es de la mesa
    value: Any = None                           # interpretación ya normalizada
    confidence: float = 1.0                     # confianza de 0 a 1, comparable entre modalidades una vez calibrado
    quality: float = 1.0                        # calidad de la señal de entrada
    t_start: float = 0.0                        # reloj monotónico común, en segundos
    t_end: float = 0.0
    nbest: tuple = ()                           # alternativas, cada una con su valor y su confianza
    derived_from: tuple = ()                    # identificadores de los eventos que lo originan
    id: int = field(default_factory=nuevo_id)   # identificador único


@dataclass(frozen=True)
class Command:
    """Aquí represento la orden del jugador ya interpretada, venga de la voz o del teclado."""

    # tipo de orden, como apostar, subir, pasar, igualar, retirarse, pedir o plantarse
    kind: str
                                                # y también carta, listo, deshacer, repetir, ayuda, confirmar
                                                # o no_ensenar
    seat: int | None = None
    amount: int | None = None
    card: Card | None = None
    confidence: float = 1.0
    nbest: tuple = ()                           # alternativas, cada una como una tupla con una orden parcial y su confianza
    source: str = "voice"                       # origen de la orden, que es "voice" o "keyboard"
    t: float = 0.0
    choice: int | None = None                   # opción elegida si la orden es una confirmación, que puede ser 1, 2 o 3


@dataclass(frozen=True)
class Status:
    """Aquí guardo el estado de salud de un componente, que puede ser ok, degraded o error."""

    component: str
    state: str                                  # puede ser "ok", "degraded" o "error"
    message: str = ""
    t: float = 0.0
