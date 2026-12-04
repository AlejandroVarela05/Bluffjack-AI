"""Pruebo el parser de órdenes, con las frases de juego, los sinónimos, las cantidades y lo que no es una
orden.
"""

import json

import pytest

from bluffjack.config import RAIZ
from bluffjack.game.cards import desde_codigo
from bluffjack.game.state import Fase, GameState
from bluffjack.modalities.audio.command_parser import analizar, expandir_gramatica, numero_a_palabras


@pytest.fixture(scope="module")
def gramatica():
    with open(RAIZ / "config" / "grammar_es.json", encoding="utf-8") as f:
        return json.load(f)


def test_numeros_en_letra_ida_y_vuelta():
    assert numero_a_palabras(10) == "diez"
    assert numero_a_palabras(110) == "ciento diez"
    assert numero_a_palabras(200) == "doscientos"


@pytest.mark.parametrize("texto,tipo,cantidad", [
    ("apuesto diez", "apostar", 10),
    ("apuesto cincuenta", "apostar", 50),
    ("Apuesto ciento veinte", "apostar", 120),
    ("subo a doscientos", "subir", 200),
    ("subo a 40", "subir", 40),
])
def test_apuestas_con_cantidades(texto, tipo, cantidad):
    p = analizar(texto, "APUESTAS")
    assert p.tipo == "orden"
    assert p.comando.kind == tipo and p.comando.amount == cantidad


@pytest.mark.parametrize("texto,kind,fase", [
    ("paso", "pasar", "APUESTAS"), ("igualo", "igualar", "APUESTAS"), ("voy", "igualar", "APUESTAS"),
    ("me retiro", "retirarse", "APUESTAS"), ("no voy", "retirarse", "APUESTAS"),
    ("pido carta", "pedir", "PEDIR"), ("carta", "pedir", "PEDIR"), ("me planto", "plantarse", "PEDIR"),
    ("listo", "listo", "REPARTO"), ("siguiente", "listo", "REVISION"),
    ("no enseño", "no_ensenar", "FIN_SIN_SHOWDOWN"),
])
def test_ordenes_simples(texto, kind, fase):
    p = analizar(texto, fase)
    assert p.tipo == "orden" and p.comando.kind == kind


@pytest.mark.parametrize("texto,codigo", [
    ("enseño reina de picas", "QS"), ("enseño dama de picas", "QS"), ("muestro un rey de corazones", "KH"),
    ("tenía una jota de tréboles", "JC"), ("enseño sota de diamantes", "JD"), ("enseño diez de rombos", "10D"),
    ("enseño as de picas", "AS"),
])
def test_cartas_con_sinonimos(texto, codigo):
    p = analizar(texto, "ENSEÑAR")
    assert p.tipo == "orden"
    assert p.comando.card.codigo() == codigo


def test_jugador_uno_ensena():
    p = analizar("jugador dos enseña rey de picas", "SHOWDOWN")
    assert p.comando.seat == 2 and p.comando.card.codigo() == "KS"


def test_orden_ilegal_en_esta_fase_se_devuelve_como_ilegal():
    p = analizar("subo a cincuenta", "PEDIR")
    assert p.tipo == "ilegal" and p.comando.kind == "subir"


@pytest.mark.parametrize("frase", ["qué locura", "mmm no sé", "madre mía qué suerte", "", "tengo hambre"])
def test_frases_que_no_son_ordenes_van_a_habla_de_mesa(frase):
    assert analizar(frase, "APUESTAS").tipo == "no_orden"


def test_carta_repetida_se_marca_como_duplicada():
    estado = GameState(fase=Fase.ENSENAR)
    estado.visibles[1].append(desde_codigo("QS"))
    p = analizar("enseño reina de picas", "ENSEÑAR", estado)
    assert p.tipo == "orden" and p.duplicada


def test_carta_invalida_no_es_orden():
    assert analizar("enseño pepe de picas", "ENSEÑAR").tipo == "no_orden"


def test_confirmaciones():
    assert analizar("dos", "CONFIRMAR").comando.choice == 2
    assert analizar("otra", "CONFIRMAR").comando.kind == "cancelar"


def test_ordenes_comunes_valen_en_cualquier_fase():
    assert analizar("deshacer", "APUESTAS").comando.kind == "deshacer"
    assert analizar("repite", "SHOWDOWN").tipo == "orden"


def test_expansion_de_gramatica_incluye_todas_las_combinaciones(gramatica):
    frases = expandir_gramatica(gramatica, "ENSEÑAR")
    assert "enseño reina de picas" in frases
    assert "tenía rey de tréboles" in frases
    assert "[unk]" in frases and "deshacer" in frases
    assert len(frases) == len(set(frases)), "no debe haber frases repetidas"


def test_gramatica_de_apuestas_contiene_las_veinte_cantidades(gramatica):
    frases = expandir_gramatica(gramatica, "APUESTAS")
    # Con el vocabulario ampliado hay varias formas de apostar, como "apuesto 50" o "apuesto 50 fichas", y lo
    # que importa es que estén las veinte cantidades.
    assert sum(f.startswith("apuesto ") and not f.endswith("fichas") for f in frases) == 20
    assert "subo a ciento veinte" in frases


def test_las_frases_de_la_gramatica_se_analizan_a_una_orden_legal(gramatica):
    """Toda frase que Vosk pueda devolver debe entenderla el parser, porque si no habría órdenes fantasma."""
    for fase in ("REPARTO", "APUESTAS", "APUESTAS_2", "PEDIR", "ENSEÑAR", "CONFIRMAR", "SHOWDOWN", "FIN_SIN_SHOWDOWN", "REVISION"):
        for frase in expandir_gramatica(gramatica, fase):
            if frase == "[unk]":
                continue
            p = analizar(frase, fase)
            assert p.tipo == "orden", (fase, frase, p.tipo)   # en su fase tiene que ser una orden legal y no ilegal


@pytest.mark.parametrize("texto,kind,fase", [
    # En el reparto, decir que ya se tienen las cartas de varias formas.
    ("ya tenemos todos carta", "listo", "REPARTO"), ("ya tenemos las cartas", "listo", "REPARTO"),
    ("ya está", "listo", "REPARTO"), ("ya estamos listos", "listo", "REPARTO"), ("vamos", "listo", "REPARTO"),
    ("cartas repartidas", "listo", "REPARTO"), ("nueva mano", "listo", "REVISION"),
    # Apuestas.
    ("pongo cuarenta fichas", "apostar", "APUESTAS"), ("meto veinte", "apostar", "APUESTAS"),
    ("subo la apuesta a sesenta", "subir", "APUESTAS"), ("subo hasta cien", "subir", "APUESTAS"),
    ("veo la apuesta", "igualar", "APUESTAS"), ("te sigo", "igualar", "APUESTAS"),
    ("acepto", "igualar", "APUESTAS"), ("me rindo", "retirarse", "APUESTAS"), ("no te sigo", "retirarse", "APUESTAS"),
    ("no apuesto", "pasar", "APUESTAS"),
    # Pedir carta y plantarse.
    ("dame otra carta", "pedir", "PEDIR"), ("quiero otra", "pedir", "PEDIR"), ("una más", "pedir", "PEDIR"),
    ("me quedo así", "plantarse", "PEDIR"), ("no quiero más", "plantarse", "PEDIR"),
    ("paso", "plantarse", "PEDIR"),                       # es un alias por fase, ya que en PEDIR, "paso" significa plantarse
    # Cartas, con verbo o sin él.
    ("siete de tréboles", "carta", "ENSEÑAR"), ("es el rey de picas", "carta", "SHOWDOWN"),
    ("jugador uno tiene cinco de corazones", "carta", "SHOWDOWN"), ("me salió la reina de picas", "carta", "ENSEÑAR"),
    ("no la enseño", "no_ensenar", "FIN_SIN_SHOWDOWN"), ("me guardo la carta", "no_ensenar", "FIN_SIN_SHOWDOWN"),
    # Confirmar y órdenes comunes.
    ("la segunda", "confirmar", "CONFIRMAR"), ("correcto", "confirmar", "CONFIRMAR"),
    ("esa no", "cancelar", "CONFIRMAR"), ("me equivoqué", "deshacer", "APUESTAS"),
    ("otra vez", "repetir", "APUESTAS"), ("qué puedo decir", "ayuda", "PEDIR"),
])
def test_vocabulario_ampliado(texto, kind, fase):
    p = analizar(texto, fase)
    assert p.tipo == "orden" and p.comando.kind == kind, (texto, p)


def test_paso_en_apuestas_sigue_siendo_pasar():
    assert analizar("paso", "APUESTAS").comando.kind == "pasar"


def test_la_eleccion_numerica_de_la_confirmacion():
    assert analizar("la segunda", "CONFIRMAR").comando.choice == 2
    assert analizar("opción tres", "CONFIRMAR").comando.choice == 3
    assert analizar("es el rey de picas", "SHOWDOWN").comando.card.codigo() == "KS"


def test_la_segunda_ronda_usa_las_mismas_frases_que_la_primera(gramatica):
    assert set(expandir_gramatica(gramatica, "APUESTAS_2")) == set(expandir_gramatica(gramatica, "APUESTAS"))
    assert analizar("apuesto veinte", "APUESTAS_2").comando.kind == "apostar"
    assert analizar("igual", "APUESTAS_2").tipo == "orden"
    assert analizar("pido carta", "APUESTAS_2").tipo == "ilegal"       # en la segunda ronda ya no se pide carta
