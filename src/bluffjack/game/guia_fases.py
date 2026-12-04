"""Aquí tengo la guía de cada fase, que dice en qué momento de la mano estamos, qué hay que hacer y qué se
puede decir. Para cada fase del juego devuelvo un título corto, una explicación y una versión corta para el
narrador, y lo usan por un lado la barra inferior de la pantalla, que siempre dice "AHORA" seguido de lo que
toca, y por otro lado los avisos de "ahora no toca eso".

Lo hago así porque en las pruebas con una persona se vio que, cuando se decía algo que no tocaba en esa fase,
el sistema no hacía nada o entendía otra cosa, y la persona no sabía ni en qué fase estaba ni qué debía decir.
Me apoyo en dos heurísticas de Nielsen, la visibilidad del estado del sistema y ayudar a reconocer y
recuperarse de los errores, ya que el sistema tiene que decir siempre dónde estás y, si te equivocas, qué
puedes hacer ahora. Son datos puros, sin lógica de juego.
"""

from __future__ import annotations

from typing import Any

# Para cada fase guardo su título, qué hay que hacer, la versión corta para el narrador y unas frases de
# ejemplo. El texto {j} se sustituye por el número del jugador al que le toca, si se sabe.
_GUIA: dict[str, tuple[str, str, str, list[str]]] = {
    "REPARTO": (
        "Mirar vuestras cartas",
        "Los dos habéis puesto 10 fichas de ante en el bote. Cada uno mira su carta oculta. Cuando estéis listos, decid «listo» o «ya tenemos las cartas» (o pulsad Espacio).",
        "Toca mirar vuestras cartas. Cuando estéis listos, decid «listo».",
        ["listo", "ya tenemos las cartas"],
    ),
    "VENTANA": (
        "Observando",
        "Son los segundos de observación: mirad a vuestro rival. En un momento se abren las apuestas.",
        "Un momento: aún estamos observando. Enseguida se abren las apuestas.",
        [],
    ),
    "APUESTAS": (
        "Apuestas",
        "Le toca apostar al jugador {j}: «apuesto veinte» (siempre de diez en diez), «subo a cincuenta», «igual», «paso» o «me retiro».",
        "Toca apostar, jugador {j}: «apuesto veinte», «igual», «paso» o «me retiro».",
        ["apuesto veinte", "subo a cincuenta", "igual", "paso", "me retiro"],
    ),
    "APUESTAS_2": (
        "Segunda ronda de apuestas",
        "Ya os habéis plantado. Le toca al jugador {j}: «apuesto veinte» (de diez en diez), «subo a cincuenta», «igual», «paso» o «me retiro». Es la última ronda antes de enseñar la carta oculta.",
        "Segunda ronda, jugador {j}: «apuesto veinte», «igual», «paso» o «me retiro».",
        ["apuesto veinte", "subo a cincuenta", "igual", "paso", "me retiro"],
    ),
    "PEDIR": (
        "Pedir carta o plantarse",
        "Jugador {j}: decid «pido carta» si queréis otra carta, o «me planto» si no queréis más.",
        "Toca decidir, jugador {j}: «pido carta» o «me planto».",
        ["pido carta", "me planto"],
    ),
    "VENTANA_ROBO": (
        "Mirando la carta nueva",
        "El jugador {j} mira en secreto la carta que ha robado. Enseguida tendrá que decir cuál es.",
        "Un momento: el jugador {j} está mirando su carta nueva.",
        [],
    ),
    "ENSEÑAR": (
        "Enseñar la carta robada",
        "El jugador {j} tiene que decir la carta que ha robado, por ejemplo «enseño siete de tréboles» o solo «siete de tréboles».",
        "Toca decir la carta robada, jugador {j}: por ejemplo «siete de tréboles».",
        ["enseño siete de tréboles", "siete de tréboles"],
    ),
    "CONFIRMAR": (
        "Confirmar la carta",
        "El sistema duda de la carta: elegid «uno», «dos» o «tres» según la pantalla, o «otra» para repetirla.",
        "Elegid una opción de la pantalla: uno, dos o tres.",
        ["uno", "dos", "tres", "otra"],
    ),
    "SHOWDOWN": (
        "Enseñar la carta oculta",
        "Cada jugador enseña su carta oculta: «jugador uno enseña cinco de tréboles», «jugador dos enseña diez de picas».",
        "Toca enseñar la carta oculta: «jugador uno enseña cinco de tréboles».",
        ["jugador uno enseña cinco de tréboles"],
    ),
    "FIN_SIN_SHOWDOWN": (
        "Alguien se retiró",
        "Quien quiera puede enseñar su carta oculta («enseño siete de tréboles») o decir «no enseño».",
        "Podéis enseñar vuestra carta oculta o decir «no enseño».",
        ["enseño siete de tréboles", "no enseño"],
    ),
    "AUDITORIA": (
        "Revisando la mano",
        "El sistema está comprobando la mano. Un momento.",
        "Un momento: estoy comprobando la mano.",
        [],
    ),
    "REVISION": (
        "Mano terminada",
        "La mano ha terminado. Cuando queráis jugar otra, decid «siguiente» (o pulsad Espacio).",
        "La mano terminó. Decid «siguiente» para jugar otra.",
        ["siguiente"],
    ),
}

_SIN_GUIA = ("", "", "", [])


def guia(fase: str, turno: int | None = None, robando: int | None = None) -> dict[str, Any]:
    """Devuelvo el título, la explicación, la frase corta del narrador y los ejemplos de la fase, indicando el
    jugador al que le toca.
    """
    titulo, que_hacer, corta, decir = _GUIA.get(fase, _SIN_GUIA)
    j = robando if fase in ("VENTANA_ROBO", "ENSEÑAR") and robando else turno
    jugador = str(j) if j else "que tenga el turno"
    return {
        "titulo": titulo,
        "que_hacer": que_hacer.replace("{j}", jugador),
        "corta": corta.replace("{j}", jugador),
        "decir": list(decir),
    }


def mensaje_no_toca(fase: str, turno: int | None = None, robando: int | None = None) -> tuple[str, str]:
    """Devuelvo dos textos, uno largo para la pantalla y otro corto para el narrador, para cuando se dice algo
    que ahora no toca.
    """
    g = guia(fase, turno, robando)
    if not g["que_hacer"]:
        return "Eso ahora no se puede hacer.", "Eso ahora no se puede hacer."
    return (f"Eso ahora no toca. Estamos en: {g['titulo']}. {g['que_hacer']}", f"Eso ahora no toca. {g['corta']}")
