"""Pruebo las políticas, con cada fila de las tablas 4.4 y 4.5 y la histéresis de los banners."""

import pytest

from bluffjack.interaction.policies import Politicas, politica_conflicto
from bluffjack.runtime.bus import Bus


def test_politica_carta_dudosa_pregunta_con_n_best():
    p = politica_conflicto("carta_dudosa", n_best=("QS", "KS", "JS", "10S"))
    assert p["accion"] == "preguntar" and p["coste"] == "alto" and len(p["n_best"]) == 3


def test_politica_orden_ilegal_manda_el_estado():
    assert politica_conflicto("orden_ilegal")["manda"] == "estado_del_juego"


def test_politica_hablante_sin_turno_pregunta_salvo_teclado():
    p = politica_conflicto("hablante_sin_turno")
    assert p["accion"] == "preguntar" and p["salvo_teclado"]


def test_cara_neutra_con_activacion_gana_la_modalidad_de_mayor_calidad():
    p = politica_conflicto("cara_neutra_activacion", calidades={"pulso": 0.9, "voz": 0.4})
    assert p["etiqueta"] == "posible contención" and p["gana"] == "pulso"


def test_gesto_intenso_en_reposo_solo_avisa_si_el_pulso_es_fiable():
    assert politica_conflicto("gesto_intenso_reposo", calidad_pulso=0.8)["accion"] == "incongruencia"
    assert politica_conflicto("gesto_intenso_reposo", calidad_pulso=0.2)["accion"] == "nada"


def test_conflicto_desconocido_lanza_error():
    with pytest.raises(ValueError):
        politica_conflicto("inventado")


def _politicas():
    bus = Bus()
    return Politicas(bus, tiempo=lambda: 0.0), bus


def test_un_fallo_de_medio_segundo_no_saca_banner():
    pol, _ = _politicas()
    pol.registrar("cara", 1, 0.9, t=0.0)
    pol.evaluar(0.0, forzar=True)
    pol.registrar("cara", 1, 0.1, t=0.5)          # mala calidad solo medio segundo
    pol.evaluar(0.5, forzar=True)
    pol.registrar("cara", 1, 0.9, t=0.9)
    pol.evaluar(1.0, forzar=True)
    assert pol.disponible("cara", 1)


def test_mala_calidad_mas_de_1s_marca_no_disponible_y_publica_banner():
    pol, _ = _politicas()
    pol.registrar("cara", 1, 0.1, t=0.0)
    pol.evaluar(0.0, forzar=True)
    assert pol.disponible("cara", 1)               # todavía no ha pasado 1 s
    banners = pol.evaluar(1.2, forzar=True)
    assert not pol.disponible("cara", 1)
    assert banners and banners[0].value["activo"] and "voz" in banners[0].value["texto"]


def test_histeresis_vuelve_a_disponible_solo_tras_2s_de_buena_calidad():
    pol, _ = _politicas()
    pol.registrar("pulso", 2, 0.1, t=0.0)
    pol.evaluar(0.0, forzar=True)
    pol.evaluar(1.5, forzar=True)
    assert not pol.disponible("pulso", 2)
    pol.registrar("pulso", 2, 0.9, t=2.0)
    pol.evaluar(2.0, forzar=True)
    pol.evaluar(3.0, forzar=True)                  # solo hay 1 s de buena calidad, así que sigue sin estar disponible
    assert not pol.disponible("pulso", 2)
    banners = pol.evaluar(4.2, forzar=True)        # con más de 2 s de buena calidad, vuelve
    assert pol.disponible("pulso", 2)
    assert banners and not banners[0].value["activo"]


def test_pesos_por_bloque_es_cero_si_la_cara_no_esta_disponible():
    pol, _ = _politicas()
    pol.registrar("cara", 1, 0.1, t=0.0)
    pol.evaluar(0.0, forzar=True)
    pol.evaluar(1.5, forzar=True)
    pesos = pol.pesos_por_bloque(1)
    assert pesos["cara"] == 0.0 and pesos["embedding"] == 0.0
    assert pesos["juego"] == 1.0
