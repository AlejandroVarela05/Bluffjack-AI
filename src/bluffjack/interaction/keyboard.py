"""Aquí tengo la entrada por teclado, que es la alternativa completa a la voz (tabla 18.4). Traduzco las
teclas que manda el navegador a órdenes, y mantengo un pequeño modo para las órdenes de varios pasos, que son
la A o la R seguidas de una cantidad y de Intro para apostar o subir, y la V seguida de un valor y de un palo
para enseñar una carta.

Lo hago así porque la regla de Nielsen que vimos dice que toda entrada debería tener al menos dos formas de
darse. El teclado cubre el ruido, los fallos del ASR y a las personas que no pueden o no quieren hablar, que
es una cuestión de accesibilidad, y por eso todas las órdenes de la voz tienen su tecla.

El mapa de teclas es el mismo que muestra la barra de atajos de la interfaz. Con la barra espaciadora se dice
listo o siguiente, con la K paso, con la C igualo, con la F me retiro, con la H pido carta y con la S me
planto. Con la A más una cantidad e Intro apuesto, con la R más una cantidad e Intro subo a esa cantidad, y
con la N no enseño. Con la V más un valor, que puede ser A, de 2 a 9, 0 o J, Q y K, y un palo, que es 1 para
picas, 2 para corazones, 3 para diamantes y 4 para tréboles, enseño una carta. Las teclas 1, 2 y 3 sirven para
elegir candidata, la O o Esc para pedir otra o cancelar, Ctrl más Z para deshacer, y F1 y F3 para pedir ayuda
y para repetir.
"""

from __future__ import annotations

from typing import Any

from bluffjack.game.cards import Card
from bluffjack.game.state import Fase
from bluffjack.interaction.command_fusion import FusionOrdenes
from bluffjack.interaction.game_fsm import GameFSM
from bluffjack.runtime import clock
from bluffjack.runtime.bus import Bus
from bluffjack.runtime.events import Command, ModalityEvent, T

_TECLAS_SIMPLES = {
    " ": "listo", "k": "pasar", "c": "igualar", "f": "retirarse", "h": "pedir", "s": "plantarse", "n": "no_ensenar",
}
_VALOR_TECLA = {"a": "A", "2": "2", "3": "3", "4": "4", "5": "5", "6": "6", "7": "7", "8": "8", "9": "9",
                "0": "10", "j": "J", "q": "Q", "k": "K"}
_PALO_TECLA = {"1": "S", "2": "H", "3": "D", "4": "C"}


class EntradaTeclado:
    """Traduzco teclas a órdenes, con un buffer para las órdenes de varios pasos."""

    def __init__(self, bus: Bus, fsm: GameFSM, fusion: FusionOrdenes) -> None:
        self.bus = bus
        self.fsm = fsm
        self.fusion = fusion
        self._modo: str | None = None          # modo actual, que puede ser None, cantidad, carta_valor o carta_palo
        self._tipo_cantidad = ""               # tipo de cantidad, que es apostar o subir
        self._buffer = ""
        self._valor = ""
        self.asiento_carta: int | None = None  # se cambia con Tab durante el showdown

    # A partir de aquí va la API.
    def tecla(self, tecla: str, ctrl: bool = False) -> dict[str, Any]:
        """Proceso una tecla y devuelvo información para la interfaz, con el modo y el buffer visibles."""
        self.bus.publicar(ModalityEvent(kind=T.KEY, value=tecla, t_start=clock.ahora()))
        k = tecla.lower() if len(tecla) == 1 else tecla
        estado = self.fsm.estado

        if ctrl and k == "z":
            self._cancelar_modo()
            self._enviar(Command("deshacer"))
            return self._feedback()

        # La pregunta de si lo dice el jugador X se responde con Y o N antes que cualquier otra cosa.
        if self.fusion._pendiente_hablante is not None and k in ("y", "n"):
            self.fusion.confirmar_hablante(k == "y")
            return self._feedback()

        if k == "Escape":
            if estado.fase == Fase.CONFIRMAR:
                self._enviar(Command("cancelar"))
            self._cancelar_modo()
            return self._feedback()
        if k in ("F1", "F3"):
            self._enviar(Command("ayuda" if k == "F1" else "repetir"))
            return self._feedback()
        if k == "Tab":
            self.asiento_carta = 2 if self.asiento_carta != 2 else 1
            return self._feedback()

        # Aquí van los modos de varios pasos.
        if self._modo == "cantidad":
            return self._tecla_cantidad(k)
        if self._modo == "carta_valor":
            if k in _VALOR_TECLA:
                self._valor = _VALOR_TECLA[k]
                self._modo = "carta_palo"
            else:
                self._cancelar_modo()
            return self._feedback()
        if self._modo == "carta_palo":
            if k in _PALO_TECLA:
                self._enviar(Command("carta", seat=self._asiento_para_carta(),
                                     card=Card(self._valor, _PALO_TECLA[k])))
            self._cancelar_modo()
            return self._feedback()

        # Aquí va el modo normal.
        if estado.fase == Fase.CONFIRMAR and k in ("1", "2", "3"):
            self._enviar(Command("confirmar", choice=int(k)))
        elif estado.fase == Fase.CONFIRMAR and k == "o":
            self._enviar(Command("cancelar"))
        elif k in ("a", "r"):
            self._modo, self._tipo_cantidad, self._buffer = "cantidad", "apostar" if k == "a" else "subir", ""
        elif k == "v":
            self._modo = "carta_valor"
        elif k in _TECLAS_SIMPLES:
            self._enviar(Command(_TECLAS_SIMPLES[k]))
        return self._feedback()

    # A partir de aquí van los métodos internos.
    def _tecla_cantidad(self, k: str) -> dict[str, Any]:
        if k.isdigit():
            self._buffer += k
        elif k == "Backspace":
            self._buffer = self._buffer[:-1]
        elif k == "Enter" and self._buffer:
            self._enviar(Command(self._tipo_cantidad, amount=int(self._buffer)))
            self._cancelar_modo()
        elif k == "Enter":
            self._cancelar_modo()
        return self._feedback()

    def _asiento_para_carta(self) -> int | None:
        """En el showdown, si los dos faltan por enseñar, uso el asiento elegido con Tab, que por defecto es
        el 1.
        """
        e = self.fsm.estado
        if e.fase in (Fase.SHOWDOWN, Fase.FIN_SIN_SHOWDOWN):
            pendientes = [s for s in (1, 2) if e.reveladas[s] is None]
            if len(pendientes) == 1:
                return pendientes[0]
            return self.asiento_carta if self.asiento_carta in pendientes else pendientes[0]
        return None   # en las demás fases la máquina usa el asiento del turno

    def _enviar(self, cmd: Command) -> None:
        self.fusion.al_recibir_comando_teclado(cmd)

    def _cancelar_modo(self) -> None:
        self._modo, self._buffer, self._valor, self._tipo_cantidad = None, "", "", ""

    def _feedback(self) -> dict[str, Any]:
        texto = ""
        if self._modo == "cantidad":
            texto = f"{'Apuesto' if self._tipo_cantidad == 'apostar' else 'Subo a'} {self._buffer or '…'}  (Intro)"
        elif self._modo == "carta_valor":
            texto = "Enseño carta: valor (A,2-9,0,J,Q,K)…"
        elif self._modo == "carta_palo":
            texto = f"Enseño {self._valor}: palo (1♠ 2♥ 3♦ 4♣)…"
        return {"modo": self._modo, "buffer": texto, "asiento_carta": self.asiento_carta}
