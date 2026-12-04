"""Pruebo la calibración guiada, de modo que los pasos cubran todo el tiempo y la frase se lea por turnos,
primero el jugador 1 y luego el jugador 2.
"""

from bluffjack.app import FRASE_FIN, FRASE_INI, FRASE_MITAD, TRAMOS, info_calibracion


def test_los_pasos_son_consecutivos_y_cubren_de_0_a_1():
    assert TRAMOS[0][0] == 0.0 and TRAMOS[-1][1] == 1.0
    for (_, fin, _, _), (ini, _, _, _) in zip(TRAMOS, TRAMOS[1:], strict=False):
        assert fin == ini


def test_cada_jugador_tiene_al_menos_4_segundos_para_leer_la_frase_aunque_ya_sean_conocidos():
    for duracion in (50.0, 30.0):                       # jugadores nuevos y jugadores ya conocidos
        assert (FRASE_MITAD - FRASE_INI) * duracion >= 4.0
        assert (FRASE_FIN - FRASE_MITAD) * duracion >= 4.0


def test_en_el_paso_de_la_frase_lee_primero_el_1_y_despues_el_2():
    assert info_calibracion(FRASE_INI + 0.01, 50.0)["turno_lectura"] == 1
    assert info_calibracion(FRASE_MITAD + 0.01, 50.0)["turno_lectura"] == 2
    assert info_calibracion(0.05, 50.0)["turno_lectura"] is None
    assert info_calibracion(0.9, 50.0)["turno_lectura"] is None


def test_los_segundos_restantes_son_los_del_turno_de_lectura():
    d = 50.0
    uno = info_calibracion(FRASE_INI, d)
    assert abs(uno["resto_s"] - (FRASE_MITAD - FRASE_INI) * d) < 1e-6
    dos = info_calibracion(FRASE_MITAD, d)
    assert abs(dos["resto_s"] - (FRASE_FIN - FRASE_MITAD) * d) < 1e-6


def test_numero_de_paso_y_total():
    assert info_calibracion(0.0, 50.0)["paso"] == 1
    assert info_calibracion(0.5, 50.0)["paso"] == 3
    assert info_calibracion(0.99, 50.0)["paso"] == 4 and info_calibracion(0.99, 50.0)["n_pasos"] == 4
