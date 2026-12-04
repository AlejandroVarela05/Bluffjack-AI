"""Compruebo que los rasgos entran al modelo acotados, de modo que el índice de farol ya no se satura cerca
del 100 %, un defecto que vi en la primera partida real.

Los vectores de abajo son rasgos en bruto de decisiones reales de esa partida, con dos jugadores de nivel
novato, el 2/12/2026.
"""

import numpy as np
import pytest

from bluffjack.game.state import GameState
from bluffjack.inference.bluff_model import sigmoide
from bluffjack.inference.engine import MotorInferencia
from bluffjack.inference.feature_blocks import acotar, construir
from bluffjack.inference.levels import prior_beta
from bluffjack.inference.schema import ACOTADO_RASGO, INDICE_DE_RASGO, NOMBRES_RASGOS
from bluffjack.interaction.policies import Politicas
from bluffjack.runtime.bus import Bus
from bluffjack.runtime.events import ModalityEvent, T

# Son decisiones reales, con la huella y el contexto en bruto, que antes daban 100 %, 99,9 % y 100 %.
DECISIONES_REALES = [
    {"n_eventos_breves": 13.0, "max_amp_breve": 76.16, "apartar_mirada": 12.0, "asimetria_z": 3.5, "duracion_expresion": 3.34,
     "inquietud_z": -1.89, "latencia_decision_z": 3.5, "apuesta_sobre_bote": 0.5, "es_agresiva": 1.0},
    {"n_eventos_breves": 24.0, "max_amp_breve": 96.55, "apartar_mirada": 9.0, "asimetria_z": 3.5, "duracion_expresion": 6.77,
     "inquietud_z": -1.65, "push_visto": 1.0, "tragos_ventana": 2.0, "latencia_decision_z": 3.5, "apuesta_sobre_bote": 0.42},
    {"n_eventos_breves": 8.0, "max_amp_breve": 27.65, "apartar_mirada": 6.0, "asimetria_z": 3.5, "duracion_expresion": 4.03,
     "inquietud_z": -3.25, "latencia_decision_z": 3.5, "apuesta_sobre_bote": 20.0, "suma_visible_norm": 0.43},
]


def _p(decision: dict[str, float], nivel: str = "novato") -> float:
    huella = {k: v for k, v in decision.items() if k not in ("apuesta_sobre_bote", "suma_visible_norm", "es_agresiva", "p_pasarse")}
    contexto = {k: decision[k] for k in ("apuesta_sobre_bote", "suma_visible_norm", "es_agresiva", "p_pasarse") if k in decision}
    x, _ = construir(huella, contexto, {b: 1.0 for b in ("cara", "manos_empuje", "cuello", "voz_habla", "juego", "embedding")})
    beta = prior_beta(nivel)
    return float(sigmoide(beta[0] + beta[1:] @ x))


@pytest.mark.parametrize("nombre", sorted(ACOTADO_RASGO))
def test_ningun_rasgo_acotado_pasa_de_1_en_valor_absoluto(nombre):
    for bruto in (0.0, 1.0, 50.0, 1e6, -1e6):
        assert -1.0 <= acotar(nombre, bruto) <= 1.0


def test_acotar_conserva_el_orden_y_el_signo():
    assert acotar("n_eventos_breves", 2) < acotar("n_eventos_breves", 8) < acotar("n_eventos_breves", 30)
    assert acotar("latencia_decision_z", -2.0) < 0 < acotar("latencia_decision_z", 2.0)
    assert acotar("rareza", 0.37) == 0.37                       # un rasgo sin regla se devuelve igual


@pytest.mark.parametrize("decision", DECISIONES_REALES)
def test_las_decisiones_reales_que_daban_100_ya_no_se_saturan(decision):
    for nivel in ("novato", "intermedio", "experto"):
        assert 0.10 < _p(decision, nivel) < 0.90, (nivel, _p(decision, nivel))


def test_sin_ninguna_senal_la_sospecha_sigue_siendo_la_del_prior():
    p = _p({"es_agresiva": 0.0})
    assert 0.30 < p < 0.40                                       # el intercepto de menos 0,6 da más o menos un 35 %


def test_la_mirada_esquiva_pesa_una_cuarta_parte_en_el_prior():
    i = INDICE_DE_RASGO["apartar_mirada"] + 1
    # peso de bloque 0,5 por escala 0,5 entre la raíz de 6 rasgos de la cara
    sin_factor = 0.5 * 0.5 / np.sqrt(6)
    assert abs(prior_beta("novato")[i] - 0.25 * sin_factor) < 1e-9
    assert NOMBRES_RASGOS[i - 1] == "apartar_mirada"


class _Mundo:
    def __init__(self):
        self.bus = Bus()
        self.motor = MotorInferencia(self.bus, GameState(), Politicas(self.bus))

    def turno(self, t):
        self.motor._al_estado(ModalityEvent(kind=T.STATE, t_start=t, value={"evento": "turno_apuesta", "seat": 1}))

    def habla(self, evento, t_fin):
        self.motor._al_narrador(ModalityEvent(kind=T.NARRATOR, value={"evento": evento, "texto": "x"}))
        self.motor._al_narrador_ocupado(ModalityEvent(kind=T.NARRATOR_BUSY, value=False, t_start=t_fin))


def test_la_latencia_se_mide_desde_que_el_crupier_acaba_de_explicar_el_turno():
    m = _Mundo()
    m.turno(100.0)
    m.habla("turno_apuesta", 110.0)                              # el crupier tardó 10 s en explicar
    assert m.motor._t_turno_inicio == 110.0


def test_un_recordatorio_o_la_ayuda_no_reinician_el_reloj_de_la_latencia():
    m = _Mundo()
    m.turno(100.0)
    m.habla("turno_apuesta", 108.0)
    m.habla("recordatorio_orden", 120.0)
    m.habla("ayuda", 125.0)
    assert m.motor._t_turno_inicio == 108.0


def test_sin_crupier_hablando_la_latencia_sigue_midiendose_desde_el_inicio_del_turno():
    m = _Mundo()
    m.turno(100.0)
    assert m.motor._t_turno_inicio == 100.0
