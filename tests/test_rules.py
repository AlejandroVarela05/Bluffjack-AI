"""Pruebo las reglas del juego (sección 18.14), que son los ases, pasarse, los empates y la regla de una carta
oculta.

Lo que compruebo es que mejor_suma y ganadores dan lo esperado en todos los casos raros de los ases, porque es
justo ahí donde un error de reglas pasaría desapercibido durante una partida.
"""

import pytest

from bluffjack.game.cards import Card, baraja_completa, desde_codigo, desde_texto
from bluffjack.game.rules import ganadores, mejor_suma, regla_una_oculta, se_ha_pasado


def c(texto: str) -> Card:
    """Es un atajo para escribir cartas en los tests, de modo que c('AS') es el as de picas y c('10H') es el
    diez de corazones.
    """
    return desde_codigo(texto)


def test_as_y_rey_suman_21():
    assert mejor_suma([c("AS"), c("KH")]) == 21


def test_dos_ases_y_nueve_suman_21():
    # Un as vale 11 y el otro 1, así que 11 más 1 más 9 son 21.
    assert mejor_suma([c("AS"), c("AH"), c("9D")]) == 21


def test_tres_ases_y_ocho_suman_21():
    assert mejor_suma([c("AS"), c("AH"), c("AD"), c("8C")]) == 21


def test_se_pasa_con_diez_nueve_cinco():
    assert se_ha_pasado([c("10S"), c("9S"), c("5S")])
    assert mejor_suma([c("10S"), c("9S"), c("5S")]) == 24


def test_as_no_cuenta_once_si_se_pasa():
    # Con 10 más 6 más el as, si el as valiera 11 serían 27, así que vale 1 y la suma es 17.
    assert mejor_suma([c("10S"), c("6H"), c("AD")]) == 17


def test_gana_la_mejor_suma_valida():
    assert ganadores({1: [c("10S"), c("8H")], 2: [c("10D"), c("9H")]}) == [2]


def test_empate_devuelve_los_dos():
    assert ganadores({1: [c("10S"), c("8H")], 2: [c("9D"), c("9H")]}) == [1, 2]


def test_uno_pasado_pierde_contra_uno_valido():
    assert ganadores({1: [c("10S"), c("9H"), c("5D")], 2: [c("2D"), c("3H")]}) == [2]


def test_los_dos_pasados_gana_el_que_se_pasa_menos():
    manos = {1: [c("10S"), c("9H"), c("5D")], 2: [c("10D"), c("9D"), c("3C")]}
    assert ganadores(manos) == [2]   # gana el 22 contra el 24


def test_los_dos_pasados_con_el_mismo_exceso_empatan():
    manos = {1: [c("10S"), c("9H"), c("4D")], 2: [c("10D"), c("9D"), c("4C")]}
    assert ganadores(manos) == [1, 2]


def test_regla_una_oculta():
    assert regla_una_oculta([], 1)
    assert not regla_una_oculta([], 2)
    assert regla_una_oculta([], 2, pidiendo=True)


def test_ida_y_vuelta_texto_carta_para_las_52():
    baraja = baraja_completa()
    assert len(baraja) == 52 == len(set(baraja))
    for carta in baraja:
        assert desde_codigo(carta.codigo()) == carta
        # Compruebo también que el texto hablado vuelve a la misma carta pasando por el parser de sinónimos.
        valor, _, palo = carta.a_texto_hablado().partition(" de ")
        assert desde_texto(valor, palo) == carta


@pytest.mark.parametrize("valor,palo,esperada", [
    ("dama", "rombos", "QD"), ("jota", "treboles", "JC"), ("as", "picas", "AS"), ("rey", "corazones", "KH"),
])
def test_sinonimos(valor, palo, esperada):
    assert desde_texto(valor, palo).codigo() == esperada


def test_carta_invalida_lanza_error():
    with pytest.raises(ValueError):
        desde_texto("pepe", "picas")
