"""Aquí están las reglas del juego (sección 3.3 de la arquitectura). Calculo la mejor suma de una mano, si se
pasa de 21, quién gana, y compruebo la regla invariante de que hay una carta boca abajo y el resto boca
arriba.

Lo hago así porque son funciones puras, es decir, sin estado, y eso las hace muy fáciles de testear con todas
las combinaciones de ases, empates y dobles pasadas.
"""

from __future__ import annotations

from collections.abc import Sequence

from bluffjack.game.cards import Card, puntos

LIMITE = 21


def mejor_suma(cartas: Sequence[Card]) -> int:
    """Calculo la mejor suma posible sin pasarme, si se puede.

    Cuento todos los ases como 1 y, si hay al menos un as y sumando 10 no me paso de 21, convierto un solo as
    en 11, ya que dos ases de 11 suman 22 y por tanto nunca puede valer 11 más de uno.
    """
    total = sum(puntos(c) for c in cartas)
    ases = sum(1 for c in cartas if c.valor == "A")
    if ases > 0 and total + 10 <= LIMITE:
        total += 10
    return total


def se_ha_pasado(cartas: Sequence[Card]) -> bool:
    """Devuelvo verdadero si incluso la mejor suma supera 21."""
    return mejor_suma(cartas) > LIMITE


def ganadores(manos: dict[int, Sequence[Card]]) -> list[int]:
    """Devuelvo los asientos ganadores, que son varios si hay empate y entonces se reparte el bote.

    Gana la mejor suma que no supere 21, y si todos se pasan gana quien se pase por menos.
    """
    sumas = {asiento: mejor_suma(cartas) for asiento, cartas in manos.items()}
    validas = {a: s for a, s in sumas.items() if s <= LIMITE}
    if validas:
        mejor = max(validas.values())
        return sorted(a for a, s in validas.items() if s == mejor)
    # Si todos se han pasado, gana el que tenga el menor exceso sobre 21.
    menor_exceso = min(s - LIMITE for s in sumas.values())
    return sorted(a for a, s in sumas.items() if s - LIMITE == menor_exceso)


def regla_una_oculta(visibles: Sequence[Card], n_ocultas: int, pidiendo: bool = False) -> bool:
    """Compruebo la regla invariante de que siempre hay exactamente una carta oculta.

    Durante el instante en que alguien ha pedido carta y aún no ha enseñado una, el jugador tiene
    temporalmente dos ocultas, y con pidiendo=True lo permito para no marcarlo como error.
    """
    esperado = 2 if pidiendo else 1
    return n_ocultas == esperado
