"""Compruebo que la verificación del resumen del LLM rechaza los datos inventados y también los datos puestos
en la boca equivocada.
"""

from bluffjack.modalities.output.narrator_llm import verificar

HECHOS = {"mano": 3, "ganador": 2, "suma_ganador": 19, "suma_1": 15, "suma_2": 19,
          "cartas_jugador_1": ["siete de tréboles", "ocho de picas"], "cartas_jugador_2": ["nueve de diamantes", "diez de corazones"],
          "cartas_habladas": ["siete de tréboles", "nueve de diamantes", "ocho de picas", "diez de corazones"]}


def test_carta_atribuida_al_jugador_equivocado_se_rechaza():
    ok, motivo = verificar("Gana el jugador 2 con 19 y se la jugó con el siete de tréboles.", HECHOS)
    assert not ok and "carta atribuida" in motivo


def test_carta_del_jugador_correcto_pasa():
    assert verificar("Gana el jugador 2 con 19 y se la jugó con el nueve de diamantes.", HECHOS)[0]


def test_un_resumen_correcto_pasa():
    assert verificar("En la mano 3 gana el jugador 2 con 19. El jugador 1 sumó 15 y el jugador 2 sumó 19.", HECHOS)[0]


def test_numero_inventado_se_rechaza():
    assert not verificar("Gana el jugador 2 con 20.", HECHOS)[0]


def test_carta_inventada_se_rechaza():
    ok, motivo = verificar("El jugador 2 tenía la reina de picas y gana con 19.", HECHOS)
    assert not ok and "cartas inventadas" in motivo


def test_ganador_equivocado_se_rechaza_aunque_los_numeros_existan():
    ok, motivo = verificar("En la mano 3 gana el jugador 1 con 19.", HECHOS)
    assert not ok and "ganador" in motivo


def test_suma_cambiada_entre_jugadores_se_rechaza():
    ok, motivo = verificar("Gana el jugador 2. El jugador 1 sumó 19 y el jugador 2 sumó 15.", HECHOS)
    assert not ok and "suma" in motivo
