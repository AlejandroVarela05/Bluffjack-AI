"""Aquí hago la fusión A, que pasa de lo que se oyó a una orden segura (sección 4.3). Combino tres fuentes
para convertir una frase del ASR en una orden de juego. La primera es lo reconocido, es decir, el texto, las
alternativas n-best y la confianza. La segunda es quién habla, que obtengo del movimiento de labios de cada
asiento cruzado con el parecido de la voz. La tercera es el estado del juego, o sea, de quién es el turno y
qué órdenes son legales.

Lo hago así por varios motivos. Es una fusión tardía, a nivel de decisión, ya que la voz y la imagen no están
sincronizadas fotograma a fotograma y cada una trae su propia confianza, y además me permite quitar una
modalidad sin reentrenar. La ventana temporal T para mirar los labios es el intervalo de la frase con 300 ms
de margen por cada lado, y se adapta por jugador con una media móvil, que es el umbral adaptativo del tema
2.3, de forma que si un jugador suele mover los labios algo antes o después, su ventana se ajusta sola. Así
mismo, la política de errores depende del coste de equivocarse (ver policies.politica_conflicto), de modo que
una carta mal leída corrompe el juego y por eso se confirma, mientras que una orden de apuesta se acepta salvo
que los labios contradigan quién tiene el turno. Por último, el teclado nunca necesita confirmación, ya que
entra directo con confianza 1.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any, Protocol

from bluffjack.game.cards import Card
from bluffjack.game.state import GameState
from bluffjack.interaction.game_fsm import GameFSM
from bluffjack.interaction.policies import politica_conflicto
from bluffjack.modalities.audio.command_parser import analizar
from bluffjack.runtime import clock
from bluffjack.runtime.bus import Bus
from bluffjack.runtime.events import Command, ModalityEvent, T

log = logging.getLogger(__name__)

VENTANA_BASE_S = 0.300
VENTANA_MIN_S = 0.200
VENTANA_MAX_S = 0.600
MARGEN_MINIMO = 0.15            # diferencia mínima entre el mejor y el segundo asiento para fiarme
DIFERENCIA_NBEST = 0.10         # si la segunda alternativa está tan cerca de la primera, también confirmo
ORDENES_IMPORTANTES = {"apostar", "subir", "pasar", "igualar", "retirarse", "pedir", "plantarse", "carta"}


class ProveedorLabios(Protocol):
    """Aquí defino quién sabe cuánto mueve los labios cada asiento, que es vision/speaker_lips.py."""

    def actividad(self, asiento: int, t_inicio: float, t_fin: float) -> float | None: ...


class FusionOrdenes:
    """Convierto resultados del ASR y teclas en órdenes para la máquina de estados."""

    def __init__(
        self,
        bus: Bus,
        fsm: GameFSM,
        confirm_below: float = 0.92,
        labios: ProveedorLabios | None = None,
        similitud_voz: Callable[[Any], dict[int, float] | None] | None = None,
        tiempo: Callable[[], float] = clock.ahora,
    ) -> None:
        self.bus = bus
        self.fsm = fsm
        self.confirm_below = confirm_below
        self.labios = labios
        self.similitud_voz = similitud_voz
        self.tiempo = tiempo
        self._ventana_s: dict[int, float] = {1: VENTANA_BASE_S, 2: VENTANA_BASE_S}
        self._fallos_seguidos = 0
        self._pendiente_hablante: Command | None = None
        bus.suscribir(T.ASR, self.al_recibir_asr)

    # A partir de aquí van los métodos de la voz.
    def al_recibir_asr(self, ev: ModalityEvent) -> None:
        """Proceso un resultado del reconocedor, siguiendo el pseudocódigo de la sección 4 del documento de
        esquemas.
        """
        estado: GameState = self.fsm.estado
        texto = str(ev.value.get("texto", "")) if isinstance(ev.value, dict) else str(ev.value)
        nbest = ev.nbest or ((texto, ev.confidence),)
        fase = estado.fase.value

        # Si estoy esperando que alguien confirme quién habló, un "sí" o un "no" resuelven esa duda.
        if self._pendiente_hablante is not None and texto.strip().lower() in ("si", "sí", "no"):
            self.confirmar_hablante(texto.strip().lower() != "no")
            return

        parseo = analizar(texto, fase, estado, ev.confidence)
        if parseo.tipo == "no_orden":
            self._no_entendido(ev)
            return
        self._fallos_seguidos = 0
        cmd = parseo.comando
        assert cmd is not None

        if parseo.tipo == "ilegal":
            # Manda una sola modalidad, que es el estado del juego, y la máquina rechazará la orden y lo
            # explicará.
            self.fsm.recibir(cmd)
            return

        # Aquí averiguo quién habló, combinando labios y voz para atribuir un asiento.
        asiento, margen = self._atribuir(ev)
        if cmd.seat is None and asiento is not None and margen >= MARGEN_MINIMO:
            cmd = self._con(cmd, seat=asiento)

        # Con las cartas pido confirmación si la confianza es baja, si está repetida o si las alternativas
        # están muy cerca.
        if cmd.kind == "carta" and self._carta_dudosa(ev, parseo.duplicada, nbest):
            candidatas = self._candidatas(nbest, estado) or ([cmd.card] if cmd.card else [])
            politica = politica_conflicto("carta_dudosa", n_best=tuple(candidatas))
            log.info("Carta dudosa (%s): %s", politica["accion"], [c.codigo() for c in candidatas])
            if not candidatas:
                self._no_entendido(ev)
                return
            self.fsm.pedir_confirmacion(cmd, candidatas, "baja confianza" if not parseo.duplicada else "carta repetida")
            return

        # Con las otras órdenes importantes, si los labios dicen que habló quien no tiene el turno, pregunto.
        turno = estado.turno
        if (cmd.kind in ORDENES_IMPORTANTES and cmd.kind != "carta" and asiento is not None
                and margen >= MARGEN_MINIMO and turno is not None and asiento != turno and cmd.source == "voice"):
            self._pendiente_hablante = self._con(cmd, seat=turno)
            self.bus.publicar(ModalityEvent(
                kind=T.STATE, t_start=self.tiempo(),
                value={"evento": "pregunta_hablante", "seat": asiento, "estado": estado.instantanea()}))
            return

        self.fsm.recibir(cmd)

    def confirmar_hablante(self, si: bool) -> None:
        """Resuelvo la pregunta de si lo dice el jugador X, que puede responderse por voz o por teclado."""
        cmd, self._pendiente_hablante = self._pendiente_hablante, None
        if cmd is not None and si:
            self.fsm.recibir(cmd)

    # A partir de aquí van los métodos del teclado.
    def al_recibir_comando_teclado(self, cmd: Command, datos: dict | None = None) -> bool:
        """El teclado entra directo con confianza 1 y no necesita confirmación."""
        self._pendiente_hablante = None
        return self.fsm.recibir(self._con(cmd, confidence=1.0, source="keyboard"), datos)

    # A partir de aquí van los métodos internos.
    @staticmethod
    def _con(cmd: Command, **cambios: Any) -> Command:
        """Los Command son inmutables, así que modificar uno consiste en crear otro nuevo con los cambios."""
        campos = {f: getattr(cmd, f) for f in cmd.__dataclass_fields__}
        campos.update(cambios)
        return Command(**campos)

    def _carta_dudosa(self, ev: ModalityEvent, duplicada: bool, nbest: tuple) -> bool:
        if ev.confidence < self.confirm_below or duplicada:
            return True
        # Si la segunda alternativa es de otra carta y está muy cerca de la primera, también dudo.
        if len(nbest) >= 2:
            primera, segunda = nbest[0], nbest[1]
            if primera[0] != segunda[0] and abs(primera[1] - segunda[1]) < DIFERENCIA_NBEST:
                return True
        return False

    def _candidatas(self, nbest: tuple, estado: GameState) -> list[Card]:
        """Devuelvo las 2 o 3 mejores cartas distintas de las alternativas, descartando las que ya están en la
        mesa.
        """
        vistas = set(estado.cartas_vistas())
        candidatas: list[Card] = []
        for texto, _conf in nbest:
            p = analizar(str(texto), estado.fase.value, estado)
            if p.comando is not None and p.comando.card is not None:
                carta = p.comando.card
                if carta not in vistas and carta not in candidatas:
                    candidatas.append(carta)
            if len(candidatas) == 3:
                break
        return candidatas

    def _atribuir(self, ev: ModalityEvent) -> tuple[int | None, float]:
        """Devuelvo el asiento que habló y el margen, que es cuánta ventaja tiene sobre el otro."""
        t0 = ev.t_start - self._ventana_s[1]
        t1 = ev.t_end + self._ventana_s[1]
        puntos = {1: 0.0, 2: 0.0}
        fuentes = 0
        labios_por_asiento: dict[int, float] | None = None      # None significa que no se veía alguna de las dos caras
        # None significa que la voz tenía baja confianza o que no hay embedding
        voz_por_asiento: dict[int, float] | None = None
        if self.labios is not None:
            act = {s: self.labios.actividad(s, t0, t1) for s in (1, 2)}
            if all(v is not None for v in act.values()):
                total = sum(act.values()) or 1.0  # type: ignore[arg-type]
                labios_por_asiento = {s: float(act[s] / total) for s in (1, 2)}  # type: ignore[operator]
                for s in (1, 2):
                    puntos[s] += labios_por_asiento[s]
                fuentes += 1
        if self.similitud_voz is not None and isinstance(ev.value, dict) and ev.value.get("audio") is not None:
            sims = self.similitud_voz(ev.value["audio"])
            if sims:
                voz_por_asiento = {s: max(0.0, float(sims.get(s, 0.0))) for s in (1, 2)}
                for s in (1, 2):
                    puntos[s] += voz_por_asiento[s]
                fuentes += 1
        if fuentes == 0:
            return None, 0.0
        for s in (1, 2):
            puntos[s] /= fuentes
        mejor = 1 if puntos[1] >= puntos[2] else 2
        # Dejo constancia de las puntuaciones de cada fuente por separado, que son solo números y nunca audio,
        # así E3c puede comparar después solo labios, solo voz y la fusión con la verdad que da el turno.
        self.bus.publicar(ModalityEvent(
            kind=T.SPEAKER, t_start=ev.t_start, t_end=ev.t_end,
            value={"labios": labios_por_asiento, "voz": voz_por_asiento, "turno": self.fsm.estado.turno,
                   "asiento": mejor, "margen": abs(puntos[1] - puntos[2])}))
        return mejor, abs(puntos[1] - puntos[2])

    def _no_entendido(self, ev: ModalityEvent) -> None:
        """La primera vez pido que repita y, a la segunda, ofrezco el teclado, que es la estrategia del tema
        1.4.
        """
        self._fallos_seguidos += 1
        self.bus.publicar(ModalityEvent(
            kind=T.STATE, t_start=self.tiempo(),
            value={"evento": "no_entendido", "seat": self.fsm.estado.turno,
                   "ofrecer_teclado": self._fallos_seguidos >= 2,
                   "estado": self.fsm.estado.instantanea()}))

    def ajustar_ventana(self, asiento: int, desfase_s: float) -> None:
        """Hago una media móvil exponencial del desfase observado entre la voz y los labios de un jugador."""
        actual = self._ventana_s[asiento]
        objetivo = min(VENTANA_MAX_S, max(VENTANA_MIN_S, VENTANA_BASE_S + abs(desfase_s)))
        self._ventana_s[asiento] = 0.8 * actual + 0.2 * objetivo

    def ventana_s(self, asiento: int) -> float:
        return self._ventana_s[asiento]
