"""Pruebo la comprobación de gestos tras la calibración, que es una fase opcional, con ✓ por jugador y sin
tocar datos.
"""

from bluffjack.interaction.game_fsm import GameFSM
from bluffjack.interaction.gesture_check import GESTOS, ComprobacionGestos
from bluffjack.runtime.bus import Bus
from bluffjack.runtime.events import Command, ModalityEvent, T


class Mesa:
    def __init__(self, comprobar=True):
        self.bus = Bus()
        self.fsm = GameFSM(self.bus, comprobar_gestos=comprobar)
        self.gestos = ComprobacionGestos(self.bus, self.fsm.estado)
        self.publicados = []
        self.bus.suscribir(T.GESTURE_CHECK, self.publicados.append)

    def cmd(self, kind, datos=None, **kw):
        ok = self.fsm.recibir(Command(kind, **kw), datos)
        self.bus.procesar_pendientes()
        return ok

    def arrancar(self):
        self.cmd("listo")
        self.cmd("asiento_listo", seat=1, datos={"nombre": "A", "nivel": "novato"})
        self.cmd("asiento_listo", seat=2, datos={"nombre": "B", "nivel": "novato"})
        self.cmd("calibrado")

    def gesto(self, evento, seat, **valor):
        self.bus.publicar(ModalityEvent(kind=evento, seat=seat, value=valor))
        self.bus.procesar_pendientes()


def test_tras_la_calibracion_hay_comprobacion_de_gestos_y_se_sale_con_listo():
    m = Mesa()
    m.arrancar()
    assert m.fsm.estado.fase.value == "GESTOS"
    assert m.cmd("listo")
    assert m.fsm.estado.fase.value == "REPARTO"


def test_se_puede_desactivar_y_entonces_va_directo_al_reparto():
    m = Mesa(comprobar=False)
    m.arrancar()
    assert m.fsm.estado.fase.value == "REPARTO"


def test_si_los_dos_juegan_sin_biometria_no_hay_comprobacion():
    m = Mesa()
    m.cmd("listo")
    m.cmd("asiento_listo", seat=1, datos={"nombre": "A", "nivel": "novato", "sin_biometria": True})
    m.cmd("asiento_listo", seat=2, datos={"nombre": "B", "nivel": "novato", "sin_biometria": True})
    m.cmd("calibrado")
    assert m.fsm.estado.fase.value == "REPARTO"


def test_cada_gesto_detectado_marca_un_check_del_jugador_que_lo_hizo():
    m = Mesa()
    m.arrancar()
    m.gesto(T.ADAPTOR, 1, zona="nariz")
    m.gesto(T.BRIEF, 2, blend="browInnerUp")
    m.gesto(T.PUSH, 1)
    ultimo = m.publicados[-1].value
    assert ultimo["hechos"] == {"1": ["ficha", "mano_cara"], "2": ["cejas"]}
    assert len(ultimo["gestos"]) == len(GESTOS) == 5


def test_un_gesto_facial_de_la_boca_no_cuenta_como_cejas_y_la_mirada_solo_si_es_esquiva():
    m = Mesa()
    m.arrancar()
    m.gesto(T.BRIEF, 1, blend="mouthPucker")
    m.gesto(T.GAZE, 1, tipo="fija")
    assert m.gestos.hechos[1] == set()
    m.gesto(T.GAZE, 1, tipo="esquiva")
    assert m.gestos.hechos[1] == {"mirada"}


def test_los_gestos_fuera_de_la_fase_de_comprobacion_no_se_apuntan():
    m = Mesa()
    m.arrancar()
    m.cmd("listo")                                   # sale de la comprobación y reparte
    m.gesto(T.ADAPTOR, 1, zona="nariz")
    assert m.gestos.hechos[1] == set()


def test_al_volver_a_entrar_se_empieza_de_cero():
    m = Mesa()
    m.arrancar()
    m.gesto(T.ADAPTOR, 1, zona="nariz")
    m.fsm.estado.fase = type(m.fsm.estado.fase).CALIBRACION
    m.cmd("calibrado")
    assert m.gestos.hechos == {1: set(), 2: set()}
