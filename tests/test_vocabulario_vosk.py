"""Compruebo que cada palabra de la gramática existe en el vocabulario del modelo Vosk.

Lo hago porque Vosk con gramática cerrada no puede reconocer una palabra que no conoce, y eso pasó con
"igualo", cuya frase nunca se reconocía. Si el modelo no está descargado, el test se salta.
"""

import json

import pytest

from bluffjack.config import RAIZ
from bluffjack.modalities.audio.command_parser import expandir_gramatica

RUTA = RAIZ / "data" / "models" / "vosk-model-small-es-0.42"


@pytest.mark.skipif(not RUTA.is_dir(), reason="modelo Vosk no descargado")
def test_todas_las_palabras_de_la_gramatica_estan_en_el_vocabulario_de_vosk():
    from vosk import Model, SetLogLevel

    SetLogLevel(-1)
    modelo = Model(str(RUTA))
    with open(RAIZ / "config" / "grammar_es.json", encoding="utf-8") as f:
        gramatica = json.load(f)
    faltan: set[str] = set()
    for fase in gramatica["fases"]:
        for frase in expandir_gramatica(gramatica, fase):
            for palabra in frase.split():
                if palabra != "[unk]" and modelo.vosk_model_find_word(palabra) == -1:
                    faltan.add(palabra)
    assert not faltan, f"Palabras que Vosk no conoce: {sorted(faltan)}"
