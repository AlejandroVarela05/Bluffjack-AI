"""Aquí calculo la probabilidad pública de pasarse (sección 7.8). Dadas las cartas visibles de un jugador y
todas las cartas boca arriba de la mesa, obtengo la probabilidad de que la siguiente carta le haga pasarse de
21.

Lo hago así porque es combinatoria pura y no hace falta ningún dataset ni modelo. Enumero una a una las cartas
que quedan en la baraja y cuento cuántas le harían pasarse, de modo que el resultado es exacto para un
observador que no sabe nada más. Un aviso importante, que también anoto en la memoria, es que el jugador elige
qué carta esconde, así que su carta oculta no es aleatoria, y esa diferencia es justo lo que mide la
presentación engañosa de labels.py.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence

from bluffjack.game.cards import Card, baraja_completa
from bluffjack.game.rules import LIMITE, mejor_suma


def restantes(vistas_en_la_mesa: Iterable[Card]) -> list[Card]:
    """Devuelvo la baraja completa menos todas las cartas que ya están visibles."""
    vistas = set(vistas_en_la_mesa)
    return [c for c in baraja_completa() if c not in vistas]


def p_pasarse(visibles_del_jugador: Sequence[Card], vistas_en_la_mesa: Iterable[Card]) -> float:
    """Calculo la fracción de cartas no vistas que hacen que el jugador se pase de 21.

    Si no queda ninguna carta, que es un caso límite, devuelvo 0.0 en vez de dividir por cero.
    """
    resto = restantes(vistas_en_la_mesa)
    if not resto:
        return 0.0
    malas = sum(1 for c in resto if mejor_suma([*visibles_del_jugador, c]) > LIMITE)
    return malas / len(resto)


def cuenta_pasarse(visibles_del_jugador: Sequence[Card], vistas_en_la_mesa: Iterable[Card]) -> tuple[int, int]:
    """Hago lo mismo que p_pasarse, pero devolviendo cuántas cartas son malas y cuántas hay en total, para
    poder pintar algo como "33 de 49".
    """
    resto = restantes(vistas_en_la_mesa)
    malas = sum(1 for c in resto if mejor_suma([*visibles_del_jugador, c]) > LIMITE)
    return malas, len(resto)
