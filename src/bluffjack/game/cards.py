"""Aquí represento las cartas de la baraja francesa y las convierto a texto y desde texto. Una carta se
compone de un valor y un palo, y sabe escribirse de forma corta ("Q♠"), de forma hablada ("reina de picas",
para el narrador) y leerse desde lo que devuelve el parser ("reina", "dama", "picas" y similares).

Lo hago así porque el jugador dice las cartas en voz alta, de modo que necesito normalizar los sinónimos (dama
es lo mismo que reina, jota lo mismo que sota y rombos lo mismo que diamantes) en un único sitio. Si cada
módulo lo hiciera por su cuenta, acabarían contradiciéndose.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass

# Valores y palos con su código interno. Uso letras para los palos (S para picas, por spades, y así con el
# resto) porque son cortas, no tienen tildes y se pueden escribir con el teclado.
VALORES = ["A", "2", "3", "4", "5", "6", "7", "8", "9", "10", "J", "Q", "K"]
PALOS = ["S", "H", "D", "C"]

SIMBOLO_PALO = {"S": "♠", "H": "♥", "D": "♦", "C": "♣"}
NOMBRE_PALO = {"S": "picas", "H": "corazones", "D": "diamantes", "C": "tréboles"}
NOMBRE_VALOR = {
    "A": "as", "2": "dos", "3": "tres", "4": "cuatro", "5": "cinco", "6": "seis", "7": "siete",
    "8": "ocho", "9": "nueve", "10": "diez", "J": "sota", "Q": "reina", "K": "rey",
}

# Tablas de sinónimos que usa el parser, todas en minúsculas y sin tildes.
_SINONIMOS_VALOR = {
    "as": "A", "a": "A", "uno": "A", "1": "A",
    "dos": "2", "2": "2", "tres": "3", "3": "3", "cuatro": "4", "4": "4", "cinco": "5", "5": "5",
    "seis": "6", "6": "6", "siete": "7", "7": "7", "ocho": "8", "8": "8", "nueve": "9", "9": "9",
    "diez": "10", "10": "10", "0": "10",
    "sota": "J", "jota": "J", "j": "J",
    "reina": "Q", "dama": "Q", "q": "Q",
    "rey": "K", "k": "K",
}
_SINONIMOS_PALO = {
    "picas": "S", "pica": "S", "s": "S", "1": "S",
    "corazones": "H", "corazon": "H", "h": "H", "2": "H",
    "diamantes": "D", "diamante": "D", "rombos": "D", "rombo": "D", "d": "D", "3": "D",
    "treboles": "C", "trebol": "C", "c": "C", "4": "C",
}


def _limpiar(texto: str) -> str:
    """Paso el texto a minúsculas y le quito las tildes, por ejemplo "tréboles" queda como "treboles", para
    comparar sin sorpresas.
    """
    sin_tildes = unicodedata.normalize("NFD", texto.strip().lower())
    return "".join(c for c in sin_tildes if unicodedata.category(c) != "Mn")


@dataclass(frozen=True)
class Card:
    """Aquí defino una carta, que es inmutable (frozen) y por tanto se puede usar en conjuntos y como clave de
    un diccionario.
    """

    valor: str   # uno de los valores de VALORES
    palo: str    # uno de los palos de PALOS

    def __post_init__(self) -> None:
        if self.valor not in VALORES or self.palo not in PALOS:
            raise ValueError(f"Carta no válida: {self.valor!r} {self.palo!r}")

    def __str__(self) -> str:
        return self.a_texto_corto()

    def a_texto_corto(self) -> str:
        """Devuelvo la carta en texto corto, por ejemplo Q♠, que es lo que se pinta en pantalla."""
        return f"{self.valor}{SIMBOLO_PALO[self.palo]}"

    def a_texto_hablado(self) -> str:
        """Devuelvo la carta en texto hablado, por ejemplo reina de picas, que es lo que lee el narrador."""
        return f"{NOMBRE_VALOR[self.valor]} de {NOMBRE_PALO[self.palo]}"

    def codigo(self) -> str:
        """Devuelvo un código ASCII compacto, por ejemplo QS o 10H, que uso para el registro y para la web."""
        return f"{self.valor}{self.palo}"

    def puntos(self) -> int:
        """Devuelvo los puntos de la carta contando el As como 1, y si debe valer 11 lo decide mejor_suma en
        el módulo rules.
        """
        return puntos(self)


def puntos(carta: Card) -> int:
    """Devuelvo 1 para el As, el propio número para las cartas de 2 a 10 y 10 para las figuras J, Q y K."""
    if carta.valor == "A":
        return 1
    if carta.valor in ("J", "Q", "K"):
        return 10
    return int(carta.valor)


def baraja_completa() -> list[Card]:
    """Devuelvo las 52 cartas en un orden fijo y sin barajar, ya que la baraja real la baraja el humano."""
    return [Card(v, p) for p in PALOS for v in VALORES]


def desde_texto(valor: str, palo: str) -> Card:
    """Construyo una carta a partir de lo que dijo el jugador, aceptando sinónimos.

    Lanzo ValueError si no reconozco el valor o el palo, de esta forma quien llama decide qué hacer, y el
    parser, por ejemplo, lo trata como que eso no es una carta.
    """
    v = _SINONIMOS_VALOR.get(_limpiar(valor))
    p = _SINONIMOS_PALO.get(_limpiar(palo).replace("♠", "s").replace("♥", "h").replace("♦", "d").replace("♣", "c"))
    if v is None or p is None:
        raise ValueError(f"No reconozco la carta {valor!r} de {palo!r}")
    return Card(v, p)


def desde_codigo(codigo: str) -> Card:
    """Es la inversa de Card.codigo(), de modo que "QS" se convierte en la carta con valor Q y palo S."""
    return Card(codigo[:-1], codigo[-1])
