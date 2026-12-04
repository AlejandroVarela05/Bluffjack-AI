"""Aquí paso del texto reconocido a una orden, un Command, y expando la gramática para Vosk. Por un lado,
expandir_gramatica sustituye los huecos de las plantillas de config/grammar_es.json (cantidad, valor, palo y
demás) por todas las combinaciones posibles, y devuelve la lista cerrada de frases que Vosk podrá reconocer en
la fase actual. Por otro lado, analizar normaliza lo que se oyó, pasando a minúsculas, quitando tildes,
convirtiendo los números en letra a cifra y quitando las palabras de relleno, lo compara con los patrones de
órdenes y lo valida contra el estado del juego.

Lo hago así porque elegí un parser determinista en lugar de un LLM, ya que el vocabulario es cerrado, la
latencia tiene que ser mínima y un LLM podría inventar una acción, como dice la unidad 5.1, donde la versión
clásica falla de forma predecible y la actual de forma creativa. Asimismo, validar contra el estado hace que
el contexto corrija la acústica, de modo que una carta que ya está en la mesa no puede repetirse.
"""

from __future__ import annotations

import itertools
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any

from bluffjack.game.cards import Card, desde_texto
from bluffjack.game.state import GameState
from bluffjack.runtime.events import Command

# Números en letra, ya que la gramática usa cantidades de 10 en 10, entre 10 y 200 (sección 18.4).
_DECENAS = {
    10: "diez", 20: "veinte", 30: "treinta", 40: "cuarenta", 50: "cincuenta",
    60: "sesenta", 70: "setenta", 80: "ochenta", 90: "noventa",
}


def numero_a_palabras(n: int) -> str:
    """Paso un número a palabras, por ejemplo 10 a diez, 110 a ciento diez y 200 a doscientos, y solo admito
    múltiplos de 10 entre 10 y 200.
    """
    if n == 100:
        return "cien"
    if n == 200:
        return "doscientos"
    if 110 <= n <= 190:
        return "ciento " + _DECENAS[n - 100]
    return _DECENAS[n]


# Es la inversa, de palabras a número, para interpretar lo que reconoce el ASR.
_PALABRAS_A_NUMERO = {numero_a_palabras(n): n for n in range(10, 201, 10)}

PALABRAS_RELLENO = {"eh", "pues", "vale", "por", "favor", "el", "la", "los", "un", "una", "mi", "oye", "bueno"}


def _normalizar(texto: str) -> str:
    """Paso a minúsculas, quito tildes, signos y relleno, y convierto ciento diez en 110 cuando es una
    cantidad.
    """
    t = unicodedata.normalize("NFD", texto.lower())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    t = re.sub(r"[^a-z0-9 ]", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    # Sustituyo primero las cantidades compuestas más largas, para que ciento diez no se lea como diez.
    for palabras, n in sorted(_PALABRAS_A_NUMERO.items(), key=lambda kv: -len(kv[0])):
        t = re.sub(rf"\b{palabras}\b", str(n), t)
    palabras_utiles = [p for p in t.split() if p not in PALABRAS_RELLENO]
    return " ".join(palabras_utiles)


# Aquí empieza la expansión de la gramática para Vosk.
def expandir_gramatica(gramatica: dict[str, Any], fase: str) -> list[str]:
    """Devuelvo todas las frases posibles de la fase, más las comunes y la palabra comodín [unk].

    Vosk necesita la lista ya expandida, porque no entiende huecos, y por eso lo hago al arrancar y al cambiar
    de fase. Con la palabra comodín [unk], Vosk puede decir que esto no es ninguna de estas frases, en lugar
    de forzar la más parecida.
    """
    voc = gramatica["vocabulario"]
    valores = [sinonimo for lista in voc["valores"].values() for sinonimo in lista]
    palos = [sinonimo for lista in voc["palos"].values() for sinonimo in lista]
    cantidades = [numero_a_palabras(n) for n in voc["cantidades"]]
    jugadores = [sinonimo for lista in voc["jugadores"].values() for sinonimo in lista]
    opciones = {"cantidad": cantidades, "valor": valores, "palo": palos, "jugador": jugadores}

    frases: list[str] = []
    fase = gramatica.get("alias_fases", {}).get(fase, fase)      # APUESTAS_2 usa las mismas frases que APUESTAS
    for plantilla in gramatica["fases"].get(fase, []):
        huecos = re.findall(r"\{(\w+)\}", plantilla)
        if not huecos:
            frases.append(plantilla)
            continue
        for combinacion in itertools.product(*(opciones[h] for h in huecos)):
            frase = plantilla
            for hueco, valor in zip(huecos, combinacion, strict=True):
                frase = frase.replace("{" + hueco + "}", valor, 1)
            frases.append(frase)
    frases += gramatica.get("comunes", [])
    frases.append(gramatica.get("palabra_comodin", "[unk]"))
    # Vosk solo conoce palabras de su vocabulario y con tilde, así que treboles pasa a tréboles. Igualo no
    # existe en su vocabulario, por eso la gramática usa igual.
    frases = [f.replace("treboles", "tréboles") for f in frases]
    return list(dict.fromkeys(frases))   # quito duplicados conservando el orden


# Aquí empieza el análisis de una frase.
_V = r"(?:as|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez|10|sota|jota|reina|dama|rey)"
_P = r"(?:picas|corazones|diamantes|rombos|treboles)"
# Formas naturales de decir que tengo esta carta, con verbo, como enseño, muestro, tenía o es, o sin verbo,
# como siete de tréboles.
_VERBO = r"(?:ensen[oa]|muestr[oa]|tiene|tenia|tengo|es|carta es|era|me salio|saque|levanto|descubro)"

# Los patrones trabajan sobre el texto ya normalizado, sin tildes ni relleno, es decir, sin la, el, mi, un,
# una y similares. Esta es la versión 2, con muchos sinónimos por orden. Cada frase de config/grammar_es.json
# tiene que casar con uno de estos patrones, lo que comprueba tests/test_parser.py, porque si no Vosk podría
# devolver una frase que el parser no entiende.
_PATRONES: list[tuple[str, str]] = [
    ("listo", r"(?:listos?|siguiente(?: mano)?|(?:nueva|otra) mano|adelante|vamos|seguimos|dale|empezamos|empieza|"
              r"podemos empezar|todo listo|cartas (?:repartidas|listas)|"
              r"ya (?:esta|estamos(?: listos| todos)?|(?:tengo|tenemos)(?: todos)?(?: todas)?(?: las)?(?: cartas?)?|"
              r"(?:he |hemos )?(?:visto|mirado)(?: carta)?|(?:vi|mire)(?: carta)?))"),
    ("apostar", r"(?:apuesto|pongo|meto) (?P<n>\d+)(?: fichas)?"),
    ("subir", r"(?:subo|aumento|elevo)(?: apuesta)?(?: a| hasta)? (?P<n>\d+)(?: fichas)?"),
    ("pasar", r"(?:paso(?: turno)?|no apuesto|no subo)"),
    ("igualar", r"(?:igual(?:o|ar)?(?: apuesta)?|voy|veo(?: apuesta)?|te sigo|sigo|acepto(?: apuesta)?|"
                r"pago(?: apuesta)?|me apunto)"),
    ("retirarse", r"(?:me retiro|no voy|me voy|me rindo|abandono|me bajo|me tiro|tiro las cartas|me descarto|"
                  r"no te sigo|no veo|no acepto|fuera)"),
    ("pedir", r"(?:pido carta|carta|otra carta|dame (?:otra )?carta|dame otra|dame mas|quiero (?:otra )?carta|"
              r"quiero otra|pido otra(?: carta)?|pido mas|robo(?: carta)?|mas)"),
    ("plantarse", r"(?:me planto|plantado|me quedo(?: asi| con (?:estas|esto|esta))?|no quiero (?:carta|mas)|"
                  r"no pido(?: carta)?)"),
    ("carta", rf"(?:jugador (?P<j>uno|dos) )?(?:{_VERBO} )?(?P<v>{_V}) de (?P<p>{_P})"),
    ("no_ensenar", r"(?:no ensen[oa]|no muestro|no quiero ensenar|prefiero no ensenar|me guardo carta)"),
    ("confirmar", r"(?:opcion )?(?P<e>uno|dos|tres|primera|segunda|tercera|si|correcto|exacto|eso es)"),
    ("cancelar", r"(?:otra|no|esa no|ninguna|incorrecto|no es esa)"),
    ("deshacer", r"(?:deshacer|atras|vuelve atras|me (?:he )?equivoque|me he equivocado)"),
    ("repetir", r"(?:repite|repitelo|otra vez)"),
    ("ayuda", r"(?:ayuda|ayudame|que puedo decir|que hago|opciones)"),
]

# Alias que dependen de la fase, de modo que en la fase de pedir carta, paso, como en el blackjack, significa
# plantarse.
ALIAS_POR_FASE: dict[tuple[str, str], str] = {("pasar", "PEDIR"): "plantarse"}

# Qué tipos de orden son legales en cada fase, que son los mismos que admite la máquina de estados.
LEGALES_POR_FASE: dict[str, set[str]] = {
    "REPARTO": {"listo"},
    "APUESTAS": {"apostar", "subir", "pasar", "igualar", "retirarse"},
    "APUESTAS_2": {"apostar", "subir", "pasar", "igualar", "retirarse"},
    "PEDIR": {"pedir", "plantarse"},
    "ENSEÑAR": {"carta"},
    "CONFIRMAR": {"confirmar", "cancelar"},
    "SHOWDOWN": {"carta"},
    "FIN_SIN_SHOWDOWN": {"carta", "no_ensenar"},
    "REVISION": {"listo"},
}
COMUNES = {"deshacer", "repetir", "ayuda"}


@dataclass
class Parseo:
    """Aquí guardo el resultado de analizar una frase."""

    tipo: str                         # el tipo puede ser orden, ilegal o no_orden
    comando: Command | None = None
    texto: str = ""                   # texto normalizado
    motivo: str = ""                  # explicación si es ilegal o inválida
    duplicada: bool = False           # la carta ya está en la mesa
    carta_texto: tuple[str, str] | None = None   # valor y palo tal y como se dijo
    extras: dict[str, Any] = field(default_factory=dict)


def analizar(texto: str, fase: str, estado: GameState | None = None, confianza: float = 1.0) -> Parseo:
    """Convierto el texto en una orden o digo por qué no lo es.

    Hay tres resultados posibles. El primero es no_orden, que ocurre cuando no encaja con ningún patrón, y
    entonces es habla de mesa o no se entendió. El segundo es ilegal, que es una orden reconocida pero que no
    vale en esta fase, y se devuelve igualmente el Command para que la máquina de estados la rechace
    explicando qué se puede decir ahora. El tercero es orden, que es reconocida y válida, y si es una carta
    repetida lo marco con duplicada en True.
    """
    t = _normalizar(texto)
    for tipo, patron in _PATRONES:
        m = re.fullmatch(patron, t)
        if m is None:
            continue
        tipo = ALIAS_POR_FASE.get((tipo, fase), tipo)
        legal = tipo in COMUNES or tipo in LEGALES_POR_FASE.get(fase, set())
        cmd, extras = _construir(tipo, m, confianza, estado)
        if cmd is None:
            return Parseo("no_orden", None, t, extras.get("motivo", ""), carta_texto=extras.get("carta_texto"))
        duplicada = False
        if cmd.kind == "carta" and cmd.card is not None and estado is not None:
            duplicada = cmd.card in estado.cartas_vistas()
        if not legal:
            return Parseo("ilegal", cmd, t, f"La orden «{tipo}» no vale en la fase {fase.lower()}.", duplicada)
        # Una cantidad mayor que las fichas del jugador es una orden mal formada y no una no-orden.
        return Parseo("orden", cmd, t, duplicada=duplicada, extras=extras)
    return Parseo("no_orden", None, t)


def _construir(tipo: str, m: re.Match[str], confianza: float, estado: GameState | None) -> tuple[Command | None, dict]:
    """Creo el Command a partir de los huecos extraídos por la expresión regular."""
    if tipo in ("apostar", "subir"):
        cantidad = int(m.group("n"))
        return Command(tipo, amount=cantidad, confidence=confianza), {}
    if tipo == "carta":
        jugador, valor, palo = m.group("j"), m.group("v"), m.group("p")
        seat = {"uno": 1, "dos": 2}.get(jugador or "")
        try:
            carta: Card = desde_texto(valor, palo)
        except ValueError as exc:
            return None, {"motivo": str(exc), "carta_texto": (valor, palo)}
        return Command("carta", seat=seat, card=carta, confidence=confianza), {"carta_texto": (valor, palo)}
    if tipo == "confirmar":
        eleccion = {"uno": 1, "primera": 1, "si": 1, "correcto": 1, "exacto": 1, "eso es": 1,
                    "dos": 2, "segunda": 2, "tres": 3, "tercera": 3}[m.group("e")]
        return Command("confirmar", choice=eleccion, confidence=confianza), {}
    if tipo == "cancelar":
        return Command("cancelar", confidence=confianza), {}
    return Command(tipo, confidence=confianza), {}

