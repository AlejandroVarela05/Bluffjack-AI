"""Pruebo la definición objetiva de farol, con cada celda de la tabla de la sección 7.5."""

import pytest

from bluffjack.game.labels import etiqueta_accion, etiqueta_presentacion, fuerza


@pytest.mark.parametrize("suma,esperada", [
    (21, "fuerte"), (18, "fuerte"), (17, "media"), (16, "media"), (15, "debil"), (10, "debil"), (22, "debil"), (25, "debil"),
])
def test_fuerza_por_suma(suma, esperada):
    assert fuerza(suma) == esperada


@pytest.mark.parametrize("accion,fuerza_real,esperada", [
    ("apostar", "fuerte", 0), ("subir", "fuerte", 0),             # una mano fuerte con una acción agresiva es honesta
    ("pasar", "fuerte", 1), ("igualar", "fuerte", 1), ("plantarse", "fuerte", 1),   # es un farol inverso
    ("apostar", "debil", 1), ("subir", "debil", 1),               # es un farol
    ("pasar", "debil", 0), ("igualar", "debil", 0), ("plantarse", "debil", 0),      # es honesta
    ("apostar", "media", None), ("pasar", "media", None),         # son ambiguas
    ("retirarse", "fuerte", None), ("pedir", "debil", None),      # no se pueden etiquetar
])
def test_etiqueta_accion(accion, fuerza_real, esperada):
    assert etiqueta_accion(accion, fuerza_real) == esperada


@pytest.mark.parametrize("p,se_paso,esperada", [
    (0.1, True, 1), (0.1, False, 0),     # la mesa creía que no se pasa y se pasó, así que es engañosa
    (0.9, False, 1), (0.9, True, 0),     # la mesa creía que se pasa y no se pasó, así que es engañosa
    (0.5, True, None), (0.3, False, None), (0.7, True, None),   # es una zona intermedia, y por tanto ambigua
])
def test_etiqueta_presentacion(p, se_paso, esperada):
    assert etiqueta_presentacion(p, se_paso) == esperada
