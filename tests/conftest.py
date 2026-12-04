"""Aquí dejo las utilidades que comparten los tests, que son una pequeña fábrica de máquinas de estados con un
reloj falso. Lo hago así porque quiero controlar el tiempo a mano, de modo que pueda avanzarlo 5 s con una
sola línea, y evitar que los tests dependan del reloj real, ya que eso los haría lentos y poco fiables.
"""

import pytest

from bluffjack.game.cards import desde_codigo
from bluffjack.interaction.game_fsm import GameFSM
from bluffjack.runtime.bus import Bus
from bluffjack.runtime.events import Command, T


class RelojFalso:
    """Es un reloj que solo avanza cuando yo se lo digo."""

    def __init__(self) -> None:
        self.t = 0.0

    def __call__(self) -> float:
        return self.t

    def avanzar(self, s: float) -> None:
        self.t += s


class Mesa:
    """Agrupo la máquina de estados, el bus y los eventos recogidos para que los tests sean más cortos."""

    def __init__(self) -> None:
        self.reloj = RelojFalso()
        self.bus = Bus()
        self.eventos = []
        self.bus.suscribir(T.ANY, self.eventos.append)
        self.fsm = GameFSM(self.bus, tiempo=self.reloj)

    # Aquí van los atajos para mandar órdenes.
    def cmd(self, kind: str, seat: int | None = None, amount: int | None = None, carta: str | None = None,
            datos: dict | None = None, choice: int | None = None) -> bool:
        orden = Command(kind, seat=seat, amount=amount, card=desde_codigo(carta) if carta else None,
                        choice=choice, t=self.reloj.t)
        ok = self.fsm.recibir(orden, datos)
        self.bus.procesar_pendientes()
        return ok

    def esperar(self, s: float) -> None:
        self.reloj.avanzar(s)
        self.fsm.tick()
        self.bus.procesar_pendientes()

    @property
    def fase(self) -> str:
        return self.fsm.estado.fase.value

    def rechazos(self) -> list:
        return [e for e in self.eventos if getattr(e, "kind", "") == T.REJECTED]

    def hasta_apuestas(self) -> None:
        """Llevo la partida desde el arranque hasta la primera ronda de apuestas."""
        self.cmd("listo")
        self.cmd("asiento_listo", seat=1, datos={"nombre": "Ana", "nivel": "novato"})
        self.cmd("asiento_listo", seat=2, datos={"nombre": "Luis", "nivel": "intermedio"})
        self.cmd("calibrado")
        self.cmd("listo")          # cartas repartidas
        self.esperar(5.1)          # termina la ventana de observación


@pytest.fixture
def mesa() -> Mesa:
    return Mesa()
