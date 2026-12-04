"""Pruebo la probabilidad pública de pasarse, con el caso de 33 de 49 y la enumeración contra una simulación.
"""

import random

from bluffjack.game.cards import baraja_completa, desde_codigo
from bluffjack.game.probability import cuenta_pasarse, p_pasarse
from bluffjack.game.rules import mejor_suma


def test_ejemplo_de_la_interfaz_33_de_49():
    # Uso el ejemplo del mockup v2, en el que un jugador enseña 7♦ y Q♠, que son 17 visibles, y el otro enseña
    # 8♥. Hay 3 cartas visibles, así que quedan 49 sin ver, y 33 de ellas hacen pasarse al de 17, porque valen
    # 5 o más.
    visibles_j1 = [desde_codigo("7D"), desde_codigo("QS")]
    vistas = visibles_j1 + [desde_codigo("8H")]
    malas, total = cuenta_pasarse(visibles_j1, vistas)
    assert total == 49
    assert malas == 33
    assert round(p_pasarse(visibles_j1, vistas), 2) == 0.67


def test_enumeracion_coincide_con_simulacion_monte_carlo():
    # Comparo el cálculo exacto con una simulación aleatoria. Uso una semilla para que el test no sea
    # aleatorio de una ejecución a otra, pero el cálculo exacto es el que manda.
    rng = random.Random(7)
    visibles = [desde_codigo("9S"), desde_codigo("5H")]
    exacta = p_pasarse(visibles, visibles)
    resto = [c for c in baraja_completa() if c not in visibles]
    n = 20_000
    malas = sum(1 for _ in range(n) if mejor_suma([*visibles, rng.choice(resto)]) > 21)
    assert abs(exacta - malas / n) < 0.01


def test_sin_cartas_restantes_no_divide_por_cero():
    todas = baraja_completa()
    assert p_pasarse([], todas) == 0.0


def test_mano_vacia_nunca_se_pasa_con_una_carta():
    assert p_pasarse([], []) == 0.0
