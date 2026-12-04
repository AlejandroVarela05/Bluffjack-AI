"""Aquí hago la fisión, que decide qué sale por qué canal y cuándo (sección 4.2). Cuando cambia el estado del
juego, elijo la frase del narrador según el evento y el nivel del jugador, la meto en una cola con prioridad y
la emito cuando el narrador está libre. Cada frase sale por dos canales a la vez, que son la voz sintética y
el subtítulo en pantalla.

Lo hago así por varios motivos. Nunca se dicen dos frases a la vez, y para ello uso una cola con prioridad en
la que los avisos de error van antes que el turno y el turno antes que los comentarios. Las frases viejas que
ya no valen se descartan, ya que si el turno cambió mientras una frase esperaba, ya no tiene sentido decirla.
Las frases son cortas, de unas 12 palabras como máximo, y sin listas de números, porque el audio no se puede
releer, de modo que los detalles numéricos van en pantalla. Todo lo que dice el narrador también aparece como
subtítulo, por accesibilidad y consistencia. Por último, mientras el narrador habla, el micrófono marca su
audio como eco para no analizar su propia voz, que es una versión simple de la cancelación de eco (tema 5.3).
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from bluffjack.config import RAIZ
from bluffjack.game.cards import desde_codigo
from bluffjack.runtime import clock
from bluffjack.runtime.bus import Bus
from bluffjack.runtime.events import ModalityEvent, T

# Prioridades, donde un número menor se dice antes.
P_ERROR, P_TURNO, P_COMENTARIO = 0, 1, 2

REPETIR_RECHAZO_S = 8.0      # no repito el mismo aviso de "ahora no toca eso" antes de estos segundos

# Relaciono cada evento de la máquina de estados con su plantilla del narrador y con su prioridad.
EVENTOS_NARRADOR: dict[str, tuple[str, int]] = {
    "reparto": ("reparto", P_TURNO),
    "turno_apuesta": ("turno_apuesta", P_TURNO),
    # va antes de "¿quieres otra carta?", ya que primero se cuenta qué se enseñó
    "carta_ensenada": ("carta_ensenada", P_TURNO),
    "turno_pedir": ("turno_pedir", P_TURNO),
    "confirmacion": ("confirmacion", P_ERROR),
    "no_entendido": ("no_entendido", P_ERROR),
    "showdown": ("showdown", P_TURNO),
    "ventana_robo": ("ventana_robo", P_TURNO),
    "ganador": ("ganador", P_COMENTARIO),
    "empate": ("empate", P_COMENTARIO),
    "recordatorio_carta": ("recordatorio_carta", P_ERROR),
    "recordatorio_orden": ("recordatorio_orden", P_ERROR),
    "modo_degradado": ("modo_degradado", P_ERROR),
    # Eventos que solo narra el modo guiado, que es el crupier que explica cada paso, y sin guion no dicen
    # nada.
    "reparto_pendiente": ("reparto_pendiente", P_TURNO),
    "esperando_carta": ("esperando_carta", P_TURNO),
    "retirada": ("retirada", P_TURNO),
    "carta_revelada": ("carta_revelada", P_TURNO),
}
# Estos eventos descartan cualquier frase de turno que siga pendiente, porque ya no es vigente.
INVALIDAN_TURNOS = {"turno_apuesta", "turno_pedir", "showdown", "ganador", "empate", "reparto", "ventana_robo",
                    "reparto_pendiente", "esperando_carta", "retirada", "carta_revelada"}

# Avisos que hablan de toda la mesa y no de un jugador, así que se guían si hay algún novato, sea de quien sea
# el turno.
EVENTOS_DE_MESA = {"reparto_pendiente", "reparto", "showdown", "ganador", "empate", "carta_revelada"}

# Qué parte del guion repite la ayuda según la fase en la que estamos.
GUION_POR_FASE = {"REPARTO": "reparto_pendiente", "VENTANA": "reparto", "APUESTAS": "turno_apuesta", "APUESTAS_2": "turno_apuesta", "PEDIR": "turno_pedir",
                  "VENTANA_ROBO": "ventana_robo", "ENSEÑAR": "esperando_carta", "SHOWDOWN": "showdown",
                  "FIN_SIN_SHOWDOWN": "retirada", "REVISION": "revision"}


@dataclass(order=True)
class Frase:
    """Aquí represento una frase pendiente de decir."""

    prioridad: int
    orden: int
    texto: str = field(compare=False)
    evento: str = field(compare=False, default="")
    generacion: int = field(compare=False, default=0)
    seat: int | None = field(compare=False, default=None)


def dividir_frases(texto: str) -> list[str]:
    """Parto un texto en frases sueltas para que cada una sea corta y se pueda descartar por separado."""
    partes = re.split(r"(?<=[.!?:])\s+", texto.strip())
    return [p for p in partes if p]


class Fision:
    """Aquí está el plan de fisión del narrador."""

    def __init__(
        self,
        bus: Bus,
        plantillas: dict[str, Any] | None = None,
        max_words: int = 12,
        tiempo: Callable[[], float] = clock.ahora,
    ) -> None:
        self.bus = bus
        self.tiempo = tiempo
        self.max_words = max_words
        if plantillas is None:
            with open(Path(RAIZ) / "config" / "narrator_es.yaml", encoding="utf-8") as f:
                plantillas = yaml.safe_load(f)
        self.eventos = plantillas["eventos"]
        self.guion: dict[str, Any] = plantillas.get("guion", {})
        self._explicado: set[str] = set()      # partes de primera vez del guion que ya se dijeron en esta sesión
        self._cola: list[Frase] = []
        self._n = 0
        self._generacion = 0
        self.hablando = False
        self._hablando_hasta = 0.0
        self.ultima: str = ""
        self.tts_activo = False    # si hay un TTS real, él avisa del fin con NARRATOR_BUSY
        bus.suscribir(T.STATE, self.al_cambiar_estado)
        bus.suscribir(T.NARRATOR_BUSY, self._al_cambiar_ocupado)
        bus.suscribir(T.VOICE_START, self.te_escucho)
        bus.suscribir(T.REJECTED, self._al_rechazo)
        self._ultimo_rechazo: tuple[str, float] = ("", -1e9)

    # A partir de aquí van las entradas.
    def al_cambiar_estado(self, ev: ModalityEvent) -> None:
        """Elijo la frase del narrador a partir del evento de la máquina de estados."""
        v = ev.value if isinstance(ev.value, dict) else {}
        evento = v.get("evento", "")
        if evento == "ayuda":
            self._encolar_ayuda(v)
            return
        if evento == "repetir":
            if self.ultima:
                self._poner(self.ultima, P_ERROR, "repetir", None)
            return
        if evento not in EVENTOS_NARRADOR:
            return
        clave, prioridad = EVENTOS_NARRADOR[evento]
        if evento.startswith("recordatorio") and (self.hablando or self._cola):
            # Todavía estoy explicando el turno, y un "es tu turno" ahora se colaría delante de las
            # instrucciones. La máquina de estados rearma el recordatorio, así que sonará más tarde si sigue
            # haciendo falta.
            return
        if evento in INVALIDAN_TURNOS:
            self._generacion += 1
            self._cola = [f for f in self._cola if f.prioridad != P_TURNO or f.evento == "carta_ensenada"]
        estado = v.get("estado", {})
        seat = v.get("seat") or estado.get("turno")
        guiadas = self._frases_guiadas(evento, v, estado, seat)
        if guiadas is not None:
            for texto in guiadas:
                for frase in dividir_frases(texto):
                    self._poner(frase, prioridad, evento, seat)
            return
        texto = self._plantilla(clave, v, estado, seat)
        for frase in dividir_frases(texto):
            self._poner(frase, prioridad, evento, seat)

    def _al_rechazo(self, ev: ModalityEvent) -> None:
        """Si el jugador dijo algo que ahora no toca, el narrador explica en qué fase estáis y qué se puede
        decir.

        No repito el mismo aviso si acaba de sonar, para no agobiar si alguien insiste o hay ruido de fondo.
        """
        v = ev.value if isinstance(ev.value, dict) else {}
        texto = v.get("narrar")
        if not texto:
            return
        ahora = self.tiempo()
        if texto == self._ultimo_rechazo[0] and ahora - self._ultimo_rechazo[1] < REPETIR_RECHAZO_S:
            return
        self._ultimo_rechazo = (texto, ahora)
        for frase in dividir_frases(texto):
            self._poner(frase, P_ERROR, "rechazo", ev.seat)

    def te_escucho(self, ev: ModalityEvent) -> None:
        """Doy un feedback inmediato, en menos de 100 ms, con un tono corto, y no pasa por la cola porque no
        es una frase.
        """
        self.bus.publicar(ModalityEvent(kind=T.SOUND, value="te_escucho", t_start=self.tiempo()))

    def _al_cambiar_ocupado(self, ev: ModalityEvent) -> None:
        self.hablando = bool(ev.value)
        if not self.hablando:
            self._hablando_hasta = 0.0

    # A partir de aquí va el modo guiado, que es el crupier que lo explica todo.
    @staticmethod
    def _guiado(estado: dict[str, Any], seat: int | None = None) -> bool:
        """Decido si explico paso a paso, y lo hago si el jugador del que hablo es novato, y si el aviso es de
        toda la mesa, si hay algún novato.
        """
        jugadores = estado.get("jugadores", {}) if estado else {}
        if seat in (1, 2) and str(seat) in jugadores:
            return jugadores[str(seat)].get("nivel") == "novato"
        return any(j.get("nivel") == "novato" for j in jugadores.values())

    def _frases_guiadas(self, evento: str, v: dict[str, Any], estado: dict[str, Any], seat: int | None,
                        repetir: bool = False) -> list[str] | None:
        """Devuelvo las frases del guion para este momento, o None si no hay modo guiado o no hay guion para
        él.

        El parámetro repetir, que usa la ayuda, omite las partes de primera vez y no las marca como dichas.
        """
        if not self.guion or not self._guiado(estado, None if evento in EVENTOS_DE_MESA else seat):
            return None
        clave = evento
        if evento == "turno_apuesta":
            if estado.get("apuesta_max"):
                clave = "turno_apuesta_responder"                 # es igual para las dos rondas
            else:
                clave = "turno_apuesta_2_abrir" if estado.get("fase") == "APUESTAS_2" else "turno_apuesta_abrir"
        if evento in ("ganador", "empate"):
            base = self._plantilla(evento, v, estado, seat)
            frases = [base, *self.guion.get("revision", {}).get("frases", [])]
            return [self._rellenar(f, estado, seat) for f in frases]
        bloque = self.guion.get(clave)
        if not bloque:
            return None
        frases = list(bloque.get("frases", []))
        if not repetir and clave not in self._explicado:
            self._explicado.add(clave)
            frases = [*bloque.get("intro", []), *frases, *bloque.get("primera_vez", [])]
        return [self._rellenar(f, estado, seat) for f in frases]

    @staticmethod
    def _rellenar(texto: str, estado: dict[str, Any], seat: int | None) -> str:
        """Sustituyo los huecos de una frase del guion con los datos de la mano."""
        apuesta = int(estado.get("apuesta_max") or 0)
        jugadores = estado.get("jugadores", {})
        faltante = next((s for s in (1, 2) if not jugadores.get(str(s), {}).get("oculta_revelada")), seat or 1)
        datos = {"jugador": seat or "", "otro": (3 - seat) if seat in (1, 2) else "", "apuesta": apuesta,
                 "sube": min(apuesta + 10, 200), "faltante": faltante}
        return texto.format(**datos)

    # A partir de aquí van las plantillas.
    def _plantilla(self, clave: str, v: dict[str, Any], estado: dict[str, Any], seat: int | None) -> str:
        """Relleno los huecos de jugador, carta, suma y opciones según el nivel del jugador."""
        datos_jugador = estado.get("jugadores", {}).get(str(seat), {}) if seat else {}
        nivel = datos_jugador.get("nivel", "novato")
        variante = "novato" if nivel == "novato" else "experto"
        texto = self.eventos[clave][variante]
        carta = ""
        if v.get("carta"):
            carta = desde_codigo(v["carta"]).a_texto_hablado()
        ganador = (estado.get("ganadores") or [seat])[0] if estado else seat
        suma = datos_jugador.get("suma_visible", "")
        if clave in ("ganador",):
            suma = estado.get("sumas_finales", {}).get(str(ganador), "")
            seat = ganador
        guia_corta = estado.get("guia", {}).get("corta", "") if estado else ""
        return texto.format(jugador=seat or "", carta=carta, suma=suma, opciones=v.get("opciones", ""), guia=guia_corta)

    def _encolar_ayuda(self, v: dict[str, Any]) -> None:
        estado = v.get("estado", {})
        seat = v.get("seat") or estado.get("turno")
        evento = GUION_POR_FASE.get(estado.get("fase", ""))
        if evento == "retirada":                           # tras una retirada el aviso habla del jugador que se retiró
            seat = next((s for s in (1, 2) if estado.get("jugadores", {}).get(str(s), {}).get("retirado")), seat)
        elif evento in ("esperando_carta", "ventana_robo"):
            seat = next((s for s in (1, 2) if estado.get("jugadores", {}).get(str(s), {}).get("n_ocultas") == 2), seat)
        guiadas = self._frases_guiadas(evento, v, estado, seat, repetir=True) if evento else None
        if guiadas is not None:
            for texto in guiadas:
                for frase in dividir_frases(texto):
                    self._poner(frase, P_ERROR, "ayuda", seat)
            return
        legales = estado.get("acciones_legales", {}).get(str(seat), [])
        if legales:
            texto = "Puedes decir: " + ", ".join(a["frase"].replace("…", "") .strip() for a in legales[:3]) + "."
            self._poner(texto, P_ERROR, "ayuda", seat)

    def _poner(self, texto: str, prioridad: int, evento: str, seat: int | None) -> None:
        palabras = texto.split()
        if len(palabras) > self.max_words + 4:           # acorto la frase si una plantilla se alarga de más
            texto = " ".join(palabras[: self.max_words]) + "."
        self._n += 1
        self._cola.append(Frase(prioridad, self._n, texto, evento, self._generacion, seat))
        self._cola.sort()

    # A partir de aquí va el bucle de la cola.
    def procesar(self, t: float | None = None) -> ModalityEvent | None:
        """Si el narrador está libre, emito la frase vigente de mayor prioridad, y se llama unas 10 veces por
        segundo.
        """
        t = self.tiempo() if t is None else t
        # Si hay un TTS real, él avisa del final con NARRATOR_BUSY en falso. Pero nunca me fío ciegamente de
        # él, ya que si el motor de voz se cuelga o se olvida de avisar, la cola se bloquearía para siempre.
        # Por eso añado un margen de seguridad de 6 s sobre la duración estimada, y pasado ese tiempo doy la
        # voz por terminada y sigo con la cola.
        margen = 6.0 if self.tts_activo else 0.0
        if self.hablando and t < self._hablando_hasta + margen and (self.tts_activo or t < self._hablando_hasta):
            return None
        self.hablando = False
        while self._cola:
            frase = self._cola.pop(0)
            # Descarto las frases de turno que ya no son vigentes, porque el turno cambió mientras esperaban.
            if frase.prioridad == P_TURNO and frase.generacion != self._generacion and frase.evento != "carta_ensenada":
                continue
            self.ultima = frase.texto
            self.hablando = True
            # Estimo la duración, a 0,4 s por palabra, por si no hay un TTS real que me avise del final.
            self._hablando_hasta = t + 0.5 + 0.4 * len(frase.texto.split())
            ev = ModalityEvent(
                kind=T.NARRATOR, seat=frase.seat, t_start=t,
                value={"texto": frase.texto, "prioridad": frase.prioridad, "evento": frase.evento})
            self.bus.publicar(ev)
            return ev
        return None

    def pendientes(self) -> list[str]:
        return [f.texto for f in self._cola]
