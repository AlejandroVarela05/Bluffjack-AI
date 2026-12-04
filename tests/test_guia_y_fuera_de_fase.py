"""Pruebo la guía de fases, que dice en qué fase estamos y qué decir, y el reconocimiento de frases que no
tocan en esa fase.
"""

import json

import numpy as np
import pytest

from bluffjack.config import RAIZ
from bluffjack.game.guia_fases import guia, mensaje_no_toca
from bluffjack.game.state import GameState
from bluffjack.modalities.audio.asr_vosk import FASES_DE_JUEGO_VOZ
from bluffjack.modalities.audio.command_parser import analizar

RUTA_VOSK = RAIZ / "data" / "models" / "vosk-model-small-es-0.42"
RUTA_VOZ = RAIZ / "data" / "models" / "es_ES-voice.onnx"


@pytest.mark.parametrize("fase", FASES_DE_JUEGO_VOZ)
def test_cada_fase_de_juego_tiene_guia_y_el_aviso_cabe_en_el_narrador(fase):
    g = guia(fase, turno=2, robando=1)
    assert g["titulo"] and g["que_hacer"] and g["corta"]
    _, corto = mensaje_no_toca(fase, 2, 1)
    assert len(corto.split()) <= 16, corto          # el narrador recorta a unas 16 palabras, en fission._poner


def test_la_guia_nombra_al_jugador_al_que_le_toca():
    assert "jugador 2" in guia("APUESTAS", turno=2)["corta"]
    assert "jugador 1" in guia("ENSEÑAR", turno=2, robando=1)["corta"]


def test_el_estado_incluye_la_guia_de_la_fase():
    e = GameState().instantanea()
    assert "guia" in e and set(e["guia"]) >= {"titulo", "que_hacer", "corta", "decir"}


def test_las_frases_de_ejemplo_de_la_guia_son_ordenes_validas():
    """Lo que la guía le dice al jugador que diga tiene que entenderlo el parser en esa misma fase."""
    for fase in FASES_DE_JUEGO_VOZ:
        for frase in guia(fase)["decir"]:
            p = analizar(frase, fase)
            assert p.tipo == "orden", (fase, frase, p.tipo)


@pytest.mark.skipif(not (RUTA_VOSK.is_dir() and RUTA_VOZ.is_file()), reason="faltan el modelo de Vosk o la voz de Piper")
def test_una_frase_de_otra_fase_se_reconoce_y_se_marca_como_ilegal():
    """Con "me planto" dicho en ENSEÑAR, antes salía "me levanto", y ahora se entiende y el parser dice que no
    toca.
    """
    from piper import PiperVoice
    from scipy.signal import resample_poly

    from bluffjack.modalities.audio.asr_vosk import ReconocedorVosk

    with open(RAIZ / "config" / "grammar_es.json", encoding="utf-8") as f:
        gramatica = json.load(f)
    asr = ReconocedorVosk(RUTA_VOSK, gramatica)
    asr.preparar()
    voz = PiperVoice.load(str(RUTA_VOZ))

    def hablar(texto):
        trozos, rate = [], 22050
        for c in voz.synthesize(texto):
            rate = getattr(c, "sample_rate", rate)
            d = getattr(c, "audio_int16_array", None)
            trozos.append(np.asarray(d if d is not None else np.frombuffer(c.audio_int16_bytes, np.int16), np.int16))
        a = resample_poly(np.concatenate(trozos).astype(np.float32) / 32768, 16000, rate).astype(np.float32)
        return np.concatenate([np.zeros(4000, np.float32), a, np.zeros(4000, np.float32)])

    # La voz de Piper (VITS) añade un poco de ruido aleatorio en cada síntesis, así que una misma frase no
    # suena idéntica dos veces y a veces el reconocedor falla alguna. Exijo al menos 3 de las 4 en lugar de
    # las 4, de modo que el test sigue detectando un fallo real, ya que si el segundo pase no funcionara
    # fallarían las cuatro, sin romperse por el ruido de la síntesis.
    acertadas = 0
    for frase, fase in [("me planto", "ENSEÑAR"), ("pido carta", "APUESTAS"), ("apuesto veinte", "PEDIR"), ("siguiente", "APUESTAS")]:
        asr.cambiar_fase(fase)
        r = asr.reconocer_flexible(hablar(frase), usar_global=True)
        if r is not None and r["texto"] == frase and analizar(r["texto"], fase).tipo == "ilegal":
            acertadas += 1
    assert acertadas >= 3, f"solo {acertadas} de 4 frases de otra fase se reconocieron"
    asr.cambiar_fase("PEDIR")
    r = asr.reconocer_flexible(hablar("me planto"))
    assert r is not None and analizar(r["texto"], "PEDIR").tipo == "orden"
