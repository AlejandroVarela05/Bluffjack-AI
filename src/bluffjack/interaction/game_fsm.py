"""Aquí tengo la máquina de estados del juego, que es el corazón del gestor de interacción (sección 18.3).
Recibo órdenes ya interpretadas, los Command, y decido, según la fase en la que estamos, si son válidas y a
qué fase pasamos. Es la única pieza que cambia el GameState, ya que las modalidades solo perciben y emiten
eventos, y la interfaz solo pinta lo que el servidor le dice.

Lo hago así por varios motivos. El flujo está escrito como una tabla, donde la fase actual y el tipo de orden
apuntan a un manejador y a las fases posibles, y gracias a eso puedo generar el diagrama de estados
automáticamente desde el propio código, con diagrama_mermaid, y demostrar que el diseño entregado coincide con
el sistema real. Una orden que no encaja en la fase actual nunca se ignora en silencio, sino que se rechaza
con una explicación de qué se puede decir ahora, siguiendo Nielsen 9 de ayudar a reconocer y recuperarse de
errores. Así mismo, los temporizadores no usan hilos, porque el servidor llama a tick(t) varias veces por
segundo y la máquina comprueba si venció alguno, lo que hace que los tests sean deterministas, ya que paso un
tiempo falso, y que no haya temporizadores fantasma tras cambiar de estado. Por último, deshacer guarda una
copia del estado antes de cada acción de juego y la restaura durante 5 s.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from bluffjack.game.cards import Card
from bluffjack.game.guia_fases import mensaje_no_toca
from bluffjack.game.state import AccionIlegal, Fase, GameState
from bluffjack.runtime import clock
from bluffjack.runtime.bus import Bus
from bluffjack.runtime.events import Command, ModalityEvent, T

log = logging.getLogger(__name__)

# Duraciones de los temporizadores (sección 18.3).
VENTANA_S = 5.0          # ventana de observación del reparto y del robo
ESPERA_CARTA_S = 8.0     # si no hay carta tras mirar, el narrador recuerda qué falta
ESPERA_ORDEN_S = 10.0    # si no hay orden, se da un recordatorio, pero nunca se avanza solo
VENTANA_DESHACER_S = 5.0

ACCIONES_JUEGO = {"apostar", "subir", "pasar", "igualar", "retirarse", "pedir", "plantarse", "carta"}


@dataclass(frozen=True)
class Fila:
    """Aquí represento una fila de la tabla de transiciones, que indica qué manejador la ejecuta y a qué fases
    puede llevar.
    """

    manejador: str
    siguientes: tuple[Fase, ...]
    descripcion: str = ""


# Órdenes que genera el sistema y no el jugador, de modo que si llegan en una fase en la que ya no valen se
# ignoran sin avisar.
ORDENES_INTERNAS = {"calibrado", "fin_ventana"}


class GameFSM:
    """Aquí tengo la máquina de estados finita de la partida."""

    def __init__(
        self,
        bus: Bus,
        estado: GameState | None = None,
        auditor: Callable[[GameState], dict[str, Any] | None] | None = None,
        tiempo: Callable[[], float] = clock.ahora,
        comprobar_gestos: bool = False,
    ) -> None:
        self.bus = bus
        # si vale True, tras la calibración hay una pantalla opcional de comprobación de gestos
        self.comprobar_gestos = comprobar_gestos
        self.estado = estado or GameState()
        self.auditor = auditor
        self.tiempo = tiempo
        self.veredicto: dict[str, Any] | None = None
        self.sin_biometria: dict[int, bool] = {1: False, 2: False}
        self.asientos_listos: set[int] = set()
        self.recordar: dict[int, bool] = {1: False, 2: False}
        # Contexto de una confirmación pendiente, con las candidatas y la fase a la que volver.
        self._conf: dict[str, Any] | None = None
        self._pila_deshacer: list[tuple[float, GameState]] = []
        self._ultima_frase: dict[str, Any] | None = None
        # Temporizador activo, con su instante de vencimiento y su nombre, y solo hay uno a la vez.
        self._vence: tuple[float, str] | None = None

    # Aquí empieza la tabla de transiciones.
    TABLA: dict[tuple[Fase, str], Fila] = {
        (Fase.INICIO, "listo"): Fila("_h_inicio", (Fase.ENTRADA,), "modelos cargados"),
        (Fase.ENTRADA, "asiento_listo"): Fila("_h_asiento_listo", (Fase.ENTRADA, Fase.CALIBRACION), "un asiento acepta"),
        (Fase.CALIBRACION, "calibrado"): Fila("_h_calibrado", (Fase.REPARTO, Fase.GESTOS), "calibración terminada"),
        (Fase.CALIBRACION, "listo"): Fila("_h_calibrado", (Fase.REPARTO, Fase.GESTOS), "atajo de teclado"),
        (Fase.GESTOS, "listo"): Fila("_h_fin_gestos", (Fase.REPARTO,), "gestos comprobados o saltados"),
        (Fase.CALIBRACION, "sin_biometria"): Fila("_h_calibrado", (Fase.REPARTO,), "jugar sin biometría"),
        (Fase.CALIBRACION, "reintentar"): Fila("_h_reintentar", (Fase.CALIBRACION,), "repetir calibración"),
        (Fase.REPARTO, "listo"): Fila("_h_reparto", (Fase.VENTANA,), "cartas repartidas"),
        (Fase.VENTANA, "fin_ventana"): Fila("_h_fin_ventana_reparto", (Fase.APUESTAS,), "termina la observación"),
        (Fase.APUESTAS, "apostar"): Fila("_h_apuesta", (Fase.APUESTAS, Fase.PEDIR, Fase.FIN_SIN_SHOWDOWN)),
        (Fase.APUESTAS, "subir"): Fila("_h_apuesta", (Fase.APUESTAS, Fase.PEDIR, Fase.FIN_SIN_SHOWDOWN)),
        (Fase.APUESTAS, "pasar"): Fila("_h_apuesta", (Fase.APUESTAS, Fase.PEDIR, Fase.FIN_SIN_SHOWDOWN)),
        (Fase.APUESTAS, "igualar"): Fila("_h_apuesta", (Fase.APUESTAS, Fase.PEDIR, Fase.FIN_SIN_SHOWDOWN)),
        (Fase.APUESTAS, "retirarse"): Fila("_h_apuesta", (Fase.APUESTAS, Fase.PEDIR, Fase.FIN_SIN_SHOWDOWN)),
        # Segunda ronda de apuestas, que tiene la misma mecánica salvo que al igualarse pasa al showdown en
        # vez de a pedir carta.
        (Fase.APUESTAS_2, "apostar"): Fila("_h_apuesta", (Fase.APUESTAS_2, Fase.SHOWDOWN, Fase.FIN_SIN_SHOWDOWN)),
        (Fase.APUESTAS_2, "subir"): Fila("_h_apuesta", (Fase.APUESTAS_2, Fase.SHOWDOWN, Fase.FIN_SIN_SHOWDOWN)),
        (Fase.APUESTAS_2, "pasar"): Fila("_h_apuesta", (Fase.APUESTAS_2, Fase.SHOWDOWN, Fase.FIN_SIN_SHOWDOWN)),
        (Fase.APUESTAS_2, "igualar"): Fila("_h_apuesta", (Fase.APUESTAS_2, Fase.SHOWDOWN, Fase.FIN_SIN_SHOWDOWN)),
        (Fase.APUESTAS_2, "retirarse"): Fila("_h_apuesta", (Fase.APUESTAS_2, Fase.SHOWDOWN, Fase.FIN_SIN_SHOWDOWN)),
        (Fase.PEDIR, "pedir"): Fila("_h_pedir", (Fase.VENTANA_ROBO,), "pide carta"),
        (Fase.PEDIR, "plantarse"): Fila("_h_pedir", (Fase.PEDIR, Fase.APUESTAS_2), "se planta"),
        (Fase.VENTANA_ROBO, "fin_ventana"): Fila("_h_fin_ventana_robo", (Fase.ENSENAR,), "termina la observación"),
        (Fase.ENSENAR, "carta"): Fila("_h_carta_ensenada", (Fase.PEDIR,), "enseña una carta"),
        (Fase.CONFIRMAR, "confirmar"): Fila("_h_confirmar", (Fase.ENSENAR, Fase.PEDIR, Fase.SHOWDOWN, Fase.FIN_SIN_SHOWDOWN, Fase.REVISION)),
        (Fase.CONFIRMAR, "cancelar"): Fila("_h_cancelar_confirmacion", (Fase.ENSENAR, Fase.SHOWDOWN, Fase.FIN_SIN_SHOWDOWN)),
        (Fase.SHOWDOWN, "carta"): Fila("_h_revelar", (Fase.SHOWDOWN, Fase.REVISION), "descubre su carta"),
        (Fase.FIN_SIN_SHOWDOWN, "carta"): Fila("_h_revelar", (Fase.FIN_SIN_SHOWDOWN, Fase.REVISION)),
        (Fase.FIN_SIN_SHOWDOWN, "no_ensenar"): Fila("_h_no_ensenar", (Fase.REVISION,), "no enseña"),
        (Fase.REVISION, "listo"): Fila("_h_siguiente_mano", (Fase.REPARTO,), "siguiente mano"),
        (Fase.REVISION, "terminar"): Fila("_h_terminar", (Fase.RESUMEN,), "terminar la sesión"),
        (Fase.RESUMEN, "salir"): Fila("_h_salir", (Fase.RESUMEN,), "salir"),
        (Fase.RESUMEN, "borrar"): Fila("_h_borrar", (Fase.RESUMEN,), "borrar datos"),
    }
    # El estado AUDITORIA no aparece como fila porque es automático, ya que se ejecuta al terminar el showdown
    # y pasa solo a REVISION (ver _auditoria).

    FASES_DE_JUEGO = {
        Fase.REPARTO, Fase.VENTANA, Fase.APUESTAS, Fase.APUESTAS_2, Fase.PEDIR, Fase.VENTANA_ROBO,
        Fase.ENSENAR, Fase.CONFIRMAR, Fase.SHOWDOWN, Fase.FIN_SIN_SHOWDOWN, Fase.REVISION,
    }

    # Aquí empieza la entrada pública.
    def recibir(self, cmd: Command, datos: dict[str, Any] | None = None) -> bool:
        """Proceso una orden y devuelvo True si se aceptó y False si se rechazó, en cuyo caso se da una
        explicación.
        """
        fase = self.estado.fase
        # Las órdenes globales valen en cualquier fase de juego y no pasan por la tabla.
        if cmd.kind in ("deshacer", "repetir", "ayuda"):
            return self._global(cmd, fase)
        fila = self.TABLA.get((fase, cmd.kind))
        if fila is None and cmd.kind in ORDENES_INTERNAS:
            # la generó el propio sistema, por ejemplo con el fin automático de la calibración, y llegó tarde,
            # así que no es del jugador
            return False
        if fila is None:
            # Si no toca decir eso ahora, explico en qué fase estamos y qué se puede hacer, tanto en la
            # pantalla como con el narrador.
            largo, corto = mensaje_no_toca(fase.value, self.estado.turno, self.estado.robando)
            self._rechazar(largo, cmd.seat, narrar=corto, orden=f"{cmd.kind} ({cmd.source})")
            return False
        if cmd.kind in ACCIONES_JUEGO:
            copia = self.estado.copia()
        else:
            copia = None
        try:
            getattr(self, fila.manejador)(cmd, datos or {})
        except AccionIlegal as exc:
            self._rechazar(str(exc), cmd.seat)
            return False
        if copia is not None:
            self._pila_deshacer.append((self.tiempo(), copia))
            del self._pila_deshacer[:-5]
        return True

    # Aquí empiezan los temporizadores.
    def tick(self, t: float | None = None) -> None:
        """Compruebo si venció el temporizador de la fase actual, y el servidor lo llama unas 10 veces por
        segundo.
        """
        t = self.tiempo() if t is None else t
        if self._vence is None or t < self._vence[0]:
            return
        _, nombre = self._vence
        self._vence = None
        fase = self.estado.fase
        if nombre == "ventana":
            self.recibir(Command("fin_ventana", source="timer", t=t))
        elif nombre == "carta" and fase == Fase.ENSENAR:
            self._publicar("recordatorio_carta", seat=self.estado.robando)
            self._armar("carta", ESPERA_CARTA_S)
        elif nombre == "orden" and fase in (Fase.APUESTAS, Fase.APUESTAS_2, Fase.PEDIR):
            # Con el recordatorio nunca avanzo solo, y simplemente vuelvo a avisar y rearmo el temporizador.
            self._publicar("recordatorio_orden", seat=self.estado.turno)
            self._armar("orden", ESPERA_ORDEN_S)

    def _armar(self, nombre: str, segundos: float) -> None:
        self._vence = (self.tiempo() + segundos, nombre)

    def _desarmar(self) -> None:
        self._vence = None

    # Aquí empiezan los manejadores de cada fase.
    def _h_inicio(self, cmd: Command, datos: dict) -> None:
        self._ir(Fase.ENTRADA, "entrada")

    def _h_asiento_listo(self, cmd: Command, datos: dict) -> None:
        if cmd.seat not in (1, 2):
            raise AccionIlegal("Dime qué asiento (1 o 2) acepta.")
        s = cmd.seat
        self.estado.nombres[s] = datos.get("nombre") or f"Jugador {s}"
        self.estado.niveles[s] = datos.get("nivel", "novato")
        self.sin_biometria[s] = bool(datos.get("sin_biometria", False))
        self.recordar[s] = bool(datos.get("recordar", False))
        self.asientos_listos.add(s)
        if self.asientos_listos == {1, 2}:
            self._ir(Fase.CALIBRACION, "calibracion")
        else:
            self._publicar("asiento_listo", seat=s)

    def _h_calibrado(self, cmd: Command, datos: dict) -> None:
        if cmd.kind == "sin_biometria" and cmd.seat in (1, 2):
            self.sin_biometria[cmd.seat] = True
        # Comprobación opcional de gestos, que solo se hace si alguien se deja analizar y no se saltó la
        # calibración sin biometría.
        if self.comprobar_gestos and cmd.kind != "sin_biometria" and not all(self.sin_biometria.values()):
            self._ir(Fase.GESTOS, "comprobar_gestos")
            return
        self._nueva_mano()

    def _h_fin_gestos(self, cmd: Command, datos: dict) -> None:
        self._nueva_mano()

    def _h_reintentar(self, cmd: Command, datos: dict) -> None:
        self._publicar("calibracion", seat=cmd.seat)

    def _nueva_mano(self) -> None:
        self.estado.nueva_mano()
        self.veredicto = None
        self._pila_deshacer.clear()
        self._ir(Fase.REPARTO, "reparto_pendiente")

    def _h_reparto(self, cmd: Command, datos: dict) -> None:
        self._ir(Fase.VENTANA, "reparto")
        self._armar("ventana", VENTANA_S)

    def _h_fin_ventana_reparto(self, cmd: Command, datos: dict) -> None:
        self.estado.empezar_apuestas()
        self._ir(Fase.APUESTAS, "turno_apuesta", seat=self.estado.turno)
        self._armar("orden", ESPERA_ORDEN_S)

    def _h_apuesta(self, cmd: Command, datos: dict) -> None:
        seat = self._resolver_asiento(cmd, self.estado.turno)
        ronda = self.estado.fase                      # APUESTAS si es la primera ronda o APUESTAS_2 si es la segunda
        resultado = self.estado.aplicar_apuesta(seat, cmd.kind, cmd.amount)
        self._registrar_comando(cmd, seat)
        if resultado == "retirada":
            self.estado.resolver_retirada(seat)
            self._ir(Fase.FIN_SIN_SHOWDOWN, "retirada", seat=seat)
        elif resultado == "igualadas":
            if ronda == Fase.APUESTAS_2:
                self._ir(Fase.SHOWDOWN, "showdown")   # acabó la segunda ronda, así que toca enseñar la carta oculta
            else:
                self.estado.empezar_pedir()
                self._ir(Fase.PEDIR, "turno_pedir", seat=self.estado.turno)
                self._armar("orden", ESPERA_ORDEN_S)
        else:
            self._ir(ronda, "turno_apuesta", seat=self.estado.turno)
            self._armar("orden", ESPERA_ORDEN_S)

    def _h_pedir(self, cmd: Command, datos: dict) -> None:
        seat = self._resolver_asiento(cmd, self.estado.turno)
        resultado = self.estado.aplicar_pedir(seat, cmd.kind)
        self._registrar_comando(cmd, seat)
        if resultado == "robo":
            self._ir(Fase.VENTANA_ROBO, "ventana_robo", seat=seat)
            self._armar("ventana", VENTANA_S)
        elif resultado == "todos_plantados":
            # los dos se han plantado, así que hay una segunda ronda de apuestas antes del showdown
            self.estado.empezar_segunda_ronda()
            self._ir(Fase.APUESTAS_2, "turno_apuesta", seat=self.estado.turno)
            self._armar("orden", ESPERA_ORDEN_S)
        else:
            self._ir(Fase.PEDIR, "turno_pedir", seat=self.estado.turno)
            self._armar("orden", ESPERA_ORDEN_S)

    def _h_fin_ventana_robo(self, cmd: Command, datos: dict) -> None:
        self._ir(Fase.ENSENAR, "esperando_carta", seat=self.estado.robando)
        self._armar("carta", ESPERA_CARTA_S)

    def _h_carta_ensenada(self, cmd: Command, datos: dict) -> None:
        seat = self._resolver_asiento(cmd, self.estado.robando)
        carta = self._carta_obligatoria(cmd)
        self.estado.aplicar_carta_ensenada(seat, carta)
        self._registrar_comando(cmd, seat)
        self._ir(Fase.PEDIR, "carta_ensenada", seat=seat, carta=carta.codigo())
        self._ir(Fase.PEDIR, "turno_pedir", seat=self.estado.turno, silencioso=False)
        self._armar("orden", ESPERA_ORDEN_S)

    def _h_revelar(self, cmd: Command, datos: dict) -> None:
        carta = self._carta_obligatoria(cmd)
        seat = cmd.seat
        if seat not in (1, 2):
            pendientes = [s for s in (1, 2) if self.estado.reveladas[s] is None]
            if len(pendientes) != 1:
                raise AccionIlegal("Dime de qué jugador es la carta (por ejemplo: «jugador uno enseña…»).")
            seat = pendientes[0]
        self.estado.aplicar_revelar(seat, carta)
        self._registrar_comando(cmd, seat)
        if self.estado.fase == Fase.SHOWDOWN:
            if self.estado.todas_reveladas():
                self.estado.resolver_showdown()
                self._auditoria()
            else:
                self._publicar("carta_revelada", seat=seat, carta=carta.codigo())
        else:  # en el caso de FIN_SIN_SHOWDOWN basta con que enseñe quien ganó
            if seat in self.estado.ganadores or self.estado.todas_reveladas():
                self._auditoria()
            else:
                self._publicar("carta_revelada", seat=seat, carta=carta.codigo())

    def _h_no_ensenar(self, cmd: Command, datos: dict) -> None:
        self._auditoria()

    def _h_siguiente_mano(self, cmd: Command, datos: dict) -> None:
        self._nueva_mano()

    def _h_terminar(self, cmd: Command, datos: dict) -> None:
        self._ir(Fase.RESUMEN, "resumen")

    def _h_salir(self, cmd: Command, datos: dict) -> None:
        self._publicar("salir")

    def _h_borrar(self, cmd: Command, datos: dict) -> None:
        self._publicar("borrar")

    # Aquí empieza la confirmación n-best.
    def pedir_confirmacion(self, cmd_base: Command, candidatas: list[Card], motivo: str = "baja confianza") -> None:
        """El gestor de fusión llama a esto cuando una carta es dudosa, y yo paso a CONFIRMAR, que es la
        pantalla P3.
        """
        if not candidatas:
            raise AccionIlegal("No tengo candidatas que ofrecer.")
        self._conf = {
            "cmd": cmd_base, "candidatas": candidatas[:3], "volver": self.estado.fase, "motivo": motivo,
        }
        self._desarmar()
        self.estado.fase = Fase.CONFIRMAR
        self.bus.publicar(ModalityEvent(
            kind=T.CONFIRM_REQUEST, seat=cmd_base.seat, t_start=self.tiempo(),
            value={"candidatas": [c.codigo() for c in candidatas[:3]], "motivo": motivo,
                   "opciones_habladas": " o ".join(c.a_texto_hablado() for c in candidatas[:3]),
                   "timeout_s": 15.0},
        ))
        self._publicar("confirmacion", seat=cmd_base.seat,
                       opciones=" o ".join(c.a_texto_hablado() for c in candidatas[:2]))

    def _h_confirmar(self, cmd: Command, datos: dict) -> None:
        ctx = self._conf
        if ctx is None:
            raise AccionIlegal("No hay nada que confirmar.")
        k = (cmd.choice or 0) - 1
        if not 0 <= k < len(ctx["candidatas"]):
            raise AccionIlegal("Elige 1, 2 o 3 (o «otra» para repetir la carta).")
        carta = ctx["candidatas"][k]
        origen: Fase = ctx["volver"]
        base: Command = ctx["cmd"]
        self._conf = None
        self.estado.fase = origen
        # Aplico la carta como si la hubiera dicho el jugador con confianza total.
        self.recibir(Command("carta", seat=base.seat, card=carta, confidence=1.0, source="keyboard", t=self.tiempo()))

    def _h_cancelar_confirmacion(self, cmd: Command, datos: dict) -> None:
        ctx = self._conf
        self._conf = None
        origen = ctx["volver"] if ctx else Fase.ENSENAR
        self._ir(origen, "esperando_carta", seat=ctx["cmd"].seat if ctx else None)
        if origen == Fase.ENSENAR:
            self._armar("carta", ESPERA_CARTA_S)

    # Aquí empieza la auditoría automática.
    def _auditoria(self) -> None:
        """En el estado AUDITORIA comparo lo sospechado con la verdad y actualizo el modelo, y después paso a
        REVISION.
        """
        self.estado.fase = Fase.AUDITORIA
        self.veredicto = None
        if self.auditor is not None:
            try:
                self.veredicto = self.auditor(self.estado)
            # Capturo cualquier fallo porque la auditoría no debe tumbar la partida.
            except Exception:  # noqa: BLE001
                log.exception("Falló la auditoría; sigo sin veredicto")
        ganadores = list(self.estado.ganadores)
        evento = "empate" if len(ganadores) > 1 else "ganador"
        self._ir(Fase.REVISION, evento, seat=ganadores[0] if ganadores else None, veredicto=self.veredicto)

    # Aquí empiezan las órdenes globales.
    def _global(self, cmd: Command, fase: Fase) -> bool:
        if fase not in self.FASES_DE_JUEGO:
            self._rechazar("Esa orden solo vale durante la partida.", cmd.seat)
            return False
        if cmd.kind == "repetir":
            self._publicar("repetir")
            return True
        if cmd.kind == "ayuda":
            self._publicar("ayuda", seat=cmd.seat)
            return True
        # Con deshacer restauro la copia más reciente, siempre que no haya pasado la ventana de 5 s.
        if not self._pila_deshacer:
            self._rechazar("No hay nada que deshacer.", cmd.seat)
            return False
        t_accion, copia = self._pila_deshacer[-1]
        if self.tiempo() - t_accion > VENTANA_DESHACER_S:
            self._rechazar("Ya pasaron más de 5 segundos: no se puede deshacer.", cmd.seat)
            return False
        self._pila_deshacer.pop()
        # Restauro los campos en el sitio, en vez de sustituir el objeto, porque otros módulos, como el motor
        # de inferencia, guardan una referencia a este mismo GameState y no deben quedarse con uno obsoleto.
        for campo, valor in copia.__dict__.items():
            setattr(self.estado, campo, valor)
        self._conf = None
        self._ir(self.estado.fase, "deshecho")
        return True

    # Aquí empiezan las utilidades internas.
    def _carta_obligatoria(self, cmd: Command) -> Card:
        if cmd.card is None:
            raise AccionIlegal("Dime la carta: por ejemplo «enseño reina de picas».")
        return cmd.card

    def _resolver_asiento(self, cmd: Command, esperado: int | None) -> int:
        """Si la orden no trae asiento uso el del turno, y si trae otro distinto la rechazo explicando por
        qué.
        """
        seat = cmd.seat if cmd.seat in (1, 2) else esperado
        if seat is None:
            raise AccionIlegal("Dime qué jugador eres.")
        if esperado is not None and seat != esperado:
            raise AccionIlegal(f"Ahora le toca al jugador {esperado}, no al {seat}.")
        return seat

    def _ir(self, fase: Fase, evento: str, **extra: Any) -> None:
        """Cambio de fase, reinicio el temporizador y publico la instantánea completa."""
        self._desarmar()
        self.estado.fase = fase
        self._publicar(evento, **extra)

    def _publicar(self, evento: str, **extra: Any) -> None:
        """Publico el estado entero, nunca solo las diferencias, junto con el nombre del evento que lo
        provocó.
        """
        valor = {
            "evento": evento,
            "estado": self.estado.instantanea(),
            "veredicto": self.veredicto,
            "sin_biometria": {str(k): v for k, v in self.sin_biometria.items()},
            **extra,
        }
        self._ultima_frase = valor
        self.bus.publicar(ModalityEvent(kind=T.STATE, value=valor, t_start=self.tiempo()))

    def _registrar_comando(self, cmd: Command, seat: int) -> None:
        """Dejo constancia en el bus de la orden aceptada, que usan el registro de sesión y la auditoría."""
        self.bus.publicar(ModalityEvent(
            kind=T.COMMAND, seat=seat, t_start=cmd.t or self.tiempo(),
            confidence=cmd.confidence,
            value={"kind": cmd.kind, "amount": cmd.amount, "card": cmd.card.codigo() if cmd.card else None,
                   "source": cmd.source, "id_accion": self.estado.historial[-1]["id"] if self.estado.historial else None},
        ))

    def _rechazar(self, motivo: str, seat: int | None, narrar: str | None = None, orden: str | None = None) -> None:
        legales = []
        for s in ((seat,) if seat in (1, 2) else (1, 2)):
            legales += [f"{a['frase']} ({a['tecla']})" for a in self.estado.acciones_legales(s)]
        self.bus.publicar(ModalityEvent(
            kind=T.REJECTED, seat=seat, t_start=self.tiempo(),
            value={"motivo": motivo, "legales": legales[:6], "narrar": narrar, "orden": orden},
        ))

    @staticmethod
    def _nombre_fase(fase: Fase) -> str:
        return fase.value.lower().replace("_", " ")

    # Aquí empieza el diagrama de estados.
    @classmethod
    def diagrama_mermaid(cls) -> str:
        """Genero el diagrama de estados en formato Mermaid recorriendo la tabla de transiciones.

        Lo escribo en docs/diagrams_v2/ y así el diagrama entregado es, literalmente, el código.
        """
        lineas = ["stateDiagram-v2", "    [*] --> INICIO"]
        vistos: set[str] = set()
        for (fase, evento), fila in cls.TABLA.items():
            for siguiente in fila.siguientes:
                texto = f"    {fase.name} --> {siguiente.name}: {evento}"
                if texto not in vistos:
                    vistos.add(texto)
                    lineas.append(texto)
        # Añado a mano los estados automáticos que no tienen fila propia en la tabla.
        lineas += [
            "    SHOWDOWN --> AUDITORIA: ambas cartas descubiertas",
            "    FIN_SIN_SHOWDOWN --> AUDITORIA: carta del ganador o no_enseñar",
            "    AUDITORIA --> REVISION: automático",
            "    RESUMEN --> [*]",
        ]
        return "\n".join(lineas) + "\n"


# Este atajo sirve para regenerar el diagrama v2, y por eso lo excluyo de la cobertura.
if __name__ == "__main__":  # pragma: no cover
    from pathlib import Path

    destino = Path(__file__).resolve().parents[3] / "docs" / "diagrams_v2" / "estados_juego.mmd"
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(GameFSM.diagrama_mermaid(), encoding="utf-8")
    print(f"Diagrama escrito en {destino}")
