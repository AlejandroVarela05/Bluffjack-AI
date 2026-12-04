"""Pruebo de extremo a extremo que la mano de demostración en modo repetición llega hasta el showdown con el
ganador esperado.

Lo que compruebo es que el registro sintético de replays/demo_session.jsonl encaja con los temporizadores de
la máquina de estados y con la fusión de órdenes, incluida la confirmación n-best de la carta dudosa, con un
reloj falso. Así sé que el escenario de demostración del README funciona de principio a fin sin cámara ni
micrófono.
"""

import subprocess
import sys

from bluffjack.config import RAIZ
from bluffjack.inference.audit import Auditoria
from bluffjack.inference.bluff_model import ModeloFarol
from bluffjack.inference.levels import prior_beta
from bluffjack.interaction.command_fusion import FusionOrdenes
from bluffjack.interaction.game_fsm import GameFSM
from bluffjack.runtime.bus import Bus
from bluffjack.runtime.events import Command, T
from bluffjack.storage.session_log import LectorRepeticion

RUTA = RAIZ / "replays" / "demo_session.jsonl"


class Reloj:
    t = 100.0

    def __call__(self):
        return self.t


def test_la_mano_de_demostracion_llega_al_showdown():
    subprocess.run([sys.executable, str(RAIZ / "scripts" / "make_demo_replay.py")], check=True, capture_output=True)
    reloj, bus = Reloj(), Bus()
    modelos = {1: ModeloFarol(prior_beta("novato")), 2: ModeloFarol(prior_beta("intermedio"))}
    auditoria = Auditoria(bus, modelos)
    fsm = GameFSM(bus, auditor=auditoria, tiempo=reloj)
    FusionOrdenes(bus, fsm, 0.65, tiempo=reloj)
    lector = LectorRepeticion(RUTA, bus, tiempo=reloj)
    bus.suscribir(T.STATE, lambda e: e.value.get("evento") == "reparto" and not lector.activo and lector.arrancar(reloj.t))

    for orden, seat, datos in [("listo", None, None), ("asiento_listo", 1, {"nombre": "A", "nivel": "novato"}),
                               ("asiento_listo", 2, {"nombre": "B", "nivel": "intermedio"}), ("calibrado", None, None),
                               ("listo", None, None)]:
        fsm.recibir(Command(orden, seat=seat), datos)
    bus.procesar_pendientes()

    fases = []
    for _ in range(600):                       # hasta 60 s simulados, en pasos de 0,1 s
        reloj.t += 0.1
        fsm.tick()
        lector.avanzar()
        bus.procesar_pendientes()
        if not fases or fases[-1] != fsm.estado.fase.value:
            fases.append(fsm.estado.fase.value)
        if fsm.estado.fase.value == "REVISION":
            break
    assert "CONFIRMAR" in fases, f"debía pedir confirmación de la carta dudosa: {fases}"
    assert fases[-1] == "REVISION", fases
    assert fsm.estado.ganadores == [1]
    assert fsm.estado.sumas_finales == {1: 13, 2: 9}
    # La auditoría etiquetó el farol del jugador 1, que apostó 20 con 13, una mano débil.
    etiquetas = {(e["seat"], e["accion"]): e["etiqueta"] for e in fsm.veredicto["eventos"]}
    assert etiquetas[(1, "apostar")] == 1
    assert etiquetas[(2, "igualar")] == 0
