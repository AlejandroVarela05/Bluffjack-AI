"""Aquí genero las 64 frases de juego con voces de Piper, mezcladas con ruido (sección 18.11). Sintetizo cada
una de las 64 frases de la lista de juego, que son órdenes, cartas, confirmaciones y 10 frases que no son
órdenes, con todas las voces es_ES de Piper disponibles y 3 velocidades, que son 0,9, 1,0 y 1,1. Mezclo cada
audio con ruido a 20, 10 y 5 dB de relación señal-ruido, donde el SNR es 10 por el logaritmo en base 10 de la
potencia de la voz entre la del ruido, y añado una copia sin ruido. Lo guardo a 16 kHz mono con un nombre que
codifica frase, voz, velocidad y SNR, como f012_v0_s1.0_snr10.wav.

Lo hago así porque es el conjunto de prueba del experimento E3, que compara motores de órdenes, sin depender
de grabar a nadie. Aviso con honestidad que las voces sintéticas son más limpias que las reales, y por eso E3
decide el motor pero E3b, que es el registro de partidas reales, da el acierto que de verdad importa. El ruido
es el corpus DEMAND si está en data/datasets/DEMAND/ y, si no, un ruido rosa sintético, y se anota cuál en
manifest.csv.

Se usa con python scripts/make_synthetic_commands.py y, si se quiere, la opción --voces con las rutas de las
voces, como data/models/es_ES-voice.onnx.
"""

from __future__ import annotations

import argparse
import csv
import wave
from pathlib import Path

import numpy as np

RAIZ = Path(__file__).resolve().parents[1]
DESTINO = RAIZ / "data" / "synthetic_commands"
SNRS = (20, 10, 5, None)          # None significa sin ruido
VELOCIDADES = (0.9, 1.0, 1.1)
RATE = 16000


def frases_de_juego() -> list[tuple[str, str]]:
    """Devuelvo las 64 frases como texto y tipo, y el tipo es orden, carta, confirmacion o no_orden."""
    ordenes = ["listo", "siguiente", "paso", "igual", "voy", "me retiro", "no voy", "pido carta", "me planto", "deshacer",
               "repite", "ayuda", "apuesto diez", "apuesto veinte", "apuesto treinta", "apuesto cincuenta", "apuesto cien",
               "subo a cuarenta", "subo a sesenta", "subo a ochenta", "subo a ciento veinte", "subo a doscientos"]
    valores = ["as", "dos", "tres", "cuatro", "cinco", "seis", "siete", "ocho", "nueve", "diez", "sota", "reina", "rey"]
    palos = ["picas", "corazones", "diamantes", "treboles"]
    cartas = [f"enseño {v} de {palos[(i + k) % 4]}" for k in (0, 2) for i, v in enumerate(valores)]
    confirmaciones = ["uno", "dos", "tres", "otra", "sí", "no"]
    no_ordenes = ["qué locura", "madre mía", "vaya suerte", "mmm no sé", "toma ya", "venga ya", "tengo hambre",
                  "qué calor hace", "a ver qué sale", "bueno vamos allá"]
    lista = ([(t, "orden") for t in ordenes] + [(t, "carta") for t in cartas] + [(t, "confirmacion") for t in confirmaciones]
             + [(t, "no_orden") for t in no_ordenes])
    assert len(lista) == 64, len(lista)
    return lista


def ruido_rosa(n: int, rng: np.random.Generator) -> np.ndarray:
    """Genero ruido rosa, de tipo 1 entre f, sintético, con un filtro en el dominio de la frecuencia sobre
    ruido blanco.
    """
    blanco = np.fft.rfft(rng.standard_normal(n))
    f = np.arange(len(blanco)); f[0] = 1
    r = np.fft.irfft(blanco / np.sqrt(f), n)
    return (r / np.std(r)).astype(np.float32)


def mezclar(voz: np.ndarray, ruido: np.ndarray, snr_db: float) -> np.ndarray:
    """Escalo el ruido para que el SNR, que es 10 por el logaritmo en base 10 de la potencia de la voz entre
    la del ruido, valga snr_db, y lo sumo a la voz.
    """
    ruido = np.resize(ruido, len(voz))
    p_voz, p_ruido = np.mean(voz**2), np.mean(ruido**2)
    escala = np.sqrt(p_voz / (p_ruido * 10 ** (snr_db / 10)))
    mezcla = voz + escala * ruido
    return np.clip(mezcla / max(1.0, np.max(np.abs(mezcla))), -1, 1)


def guardar_wav(ruta: Path, x: np.ndarray) -> None:
    with wave.open(str(ruta), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(RATE)
        w.writeframes((np.clip(x, -1, 1) * 32767).astype(np.int16).tobytes())


def sintetizar(voz, texto: str, velocidad: float) -> np.ndarray:
    """Obtengo el audio del texto con una voz de Piper, compatible con las dos APIs de la biblioteca, y lo
    remuestreo a 16 kHz.
    """
    from scipy.signal import resample_poly

    try:
        from piper import SynthesisConfig

        cfg = SynthesisConfig(length_scale=1.0 / velocidad)
        trozos = [np.frombuffer(c.audio_int16_bytes, dtype=np.int16) for c in voz.synthesize(texto, syn_config=cfg)]
    except ImportError:
        trozos = [np.frombuffer(c.audio_int16_bytes, dtype=np.int16) for c in voz.synthesize(texto)]
    audio = np.concatenate(trozos).astype(np.float32) / 32768.0
    tasa = voz.config.sample_rate
    return resample_poly(audio, RATE, tasa).astype(np.float32) if tasa != RATE else audio


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--voces", nargs="+", default=[str(RAIZ / "data" / "models" / "es_ES-voice.onnx")])
    args = p.parse_args()
    from piper import PiperVoice

    rng = np.random.default_rng(1)
    DESTINO.mkdir(parents=True, exist_ok=True)
    demand = sorted((RAIZ / "data" / "datasets" / "DEMAND").glob("**/*.wav"))
    filas = []
    for v_idx, ruta_voz in enumerate(args.voces):
        voz = PiperVoice.load(ruta_voz)
        for i, (texto, tipo) in enumerate(frases_de_juego()):
            for vel in VELOCIDADES:
                limpio = sintetizar(voz, texto, vel)
                for snr in SNRS:
                    ruido_tipo = "ninguno"
                    audio = limpio
                    if snr is not None:
                        ruido_tipo = "DEMAND" if demand else "rosa_sintetico"
                        ruido = ruido_rosa(len(limpio), rng) if not demand else np.resize(
                            __import__("soundfile").read(str(demand[rng.integers(len(demand))]), dtype="float32")[0], len(limpio))
                        audio = mezclar(limpio, ruido, snr)
                    nombre = f"f{i:03d}_v{v_idx}_s{vel}_snr{'clean' if snr is None else snr}.wav"
                    guardar_wav(DESTINO / nombre, audio)
                    filas.append({"archivo": nombre, "texto": texto, "tipo": tipo, "voz": ruta_voz, "velocidad": vel,
                                  "snr_db": "" if snr is None else snr, "ruido": ruido_tipo})
        print(f"voz {v_idx} lista")
    with open(DESTINO / "manifest.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(filas[0]))
        w.writeheader(); w.writerows(filas)
    print(f"{len(filas)} audios en {DESTINO}")


if __name__ == "__main__":
    main()

