"""Aquí compruebo qué micrófono entiende mejor la voz de una persona real, con el mismo reconocedor del juego,
antes de una sesión. Listo las entradas de audio y, para cada micrófono candidato, la voz sintética me pide
una frase, como "apuesto veinte", suena un pitido y grabo 3 segundos mientras hablo. La grabación pasa por el
reconocedor de Vosk con la gramática cerrada del juego y por el parser de órdenes, que es lo mismo que hace la
aplicación, y se cuenta como acierto si el juego haría lo mismo que con la frase pedida. Al final recomiendo
cuál usar y qué línea poner en config/settings.yaml, en audio.device.

Lo hago así porque en este portátil el micrófono por defecto de Windows es el del iPhone (iVCam), que no tiene
por qué ser el mejor. Probar con una voz humana real es lo único fiable, ya que la prueba con los altavoces
del portátil deforma la voz sintética y no demuestra nada.

Se usa con python scripts/probar_microfono.py, hablando en voz normal cuando suene el pitido.
"""

from __future__ import annotations

import json
import sys
import tempfile
import time
import wave
from pathlib import Path

import numpy as np
import sounddevice as sd

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "scripts"))
sys.path.insert(0, str(RAIZ / "src"))

# Cada elemento es la frase que se pide y la fase del juego cuya gramática se usa.
FRASES = [("apuesto veinte", "APUESTAS"), ("igualo", "APUESTAS"), ("subo a cincuenta", "APUESTAS"),
          ("pido carta", "PEDIR"), ("me planto", "PEDIR"), ("enseño reina de picas", "ENSEÑAR")]


def _decir(voz, texto: str) -> None:
    import winsound

    from make_synthetic_commands import sintetizar

    audio = sintetizar(voz, texto, 1.0)
    ruta = Path(tempfile.gettempdir()) / "probar_microfono_voz.wav"
    with wave.open(str(ruta), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes((np.clip(audio, -1, 1) * 32767).astype(np.int16).tobytes())
    winsound.PlaySound(str(ruta), winsound.SND_FILENAME)          # es síncrono, así que espero a que termine antes de grabar


def _candidatos() -> list[tuple[int, str]]:
    """Devuelvo un candidato por nombre de micrófono, que es la primera entrada que abre bien a 16 kHz."""
    vistos, salida = set(), []
    for i, d in enumerate(sd.query_devices()):
        n = d["name"].lower()
        if d["max_input_channels"] < 1 or "mezcla" in n or "asignador" in n or "controlador" in n:
            continue
        clave = d["name"].split("(")[-1].strip(") ").lower() or d["name"]
        if clave in vistos:
            continue
        try:
            sd.check_input_settings(device=i, samplerate=16000, channels=1)
        except Exception:  # noqa: BLE001
            continue
        vistos.add(clave)
        salida.append((i, d["name"]))
    return salida


def main() -> None:
    import winsound

    from piper import PiperVoice

    from bluffjack.modalities.audio.asr_vosk import ReconocedorVosk
    from bluffjack.modalities.audio.command_parser import analizar

    candidatos = _candidatos()
    por_defecto = sd.default.device[0]
    print("Micrófonos que se pueden usar:")
    for i, nombre in candidatos:
        print(f"  {i:>2}: {nombre}" + ("   <- el que usa Windows por defecto" if i == por_defecto else ""))
    voz = PiperVoice.load(str(RAIZ / "data" / "models" / "es_ES-voice.onnx"))
    with open(RAIZ / "config" / "grammar_es.json", encoding="utf-8") as f:
        gramatica = json.load(f)
    asr = ReconocedorVosk(RAIZ / "data" / "models" / "vosk-model-small-es-0.42", gramatica)
    asr.preparar()
    resultados: dict[int, tuple[int, float]] = {}
    for i, nombre in candidatos:
        print(f"\n=== {nombre} (dispositivo {i}) ===")
        _decir(voz, "Ahora probamos un micrófono. Después del pitido, di la frase en voz normal, como en la partida.")
        aciertos, niveles = 0, []
        for frase, fase in FRASES:
            _decir(voz, f"Di: {frase}")
            winsound.Beep(1200, 250)
            rec = sd.rec(int(3.0 * 16000), samplerate=16000, channels=1, dtype="float32", device=i)
            sd.wait()
            x = rec[:, 0]
            rms = float(np.sqrt(np.mean(x**2)))
            asr.cambiar_fase(fase)
            r = asr.reconocer(x)
            texto = r["texto"] if r else ""
            esperada, obtenida = analizar(frase, fase), (analizar(texto, fase) if texto else None)
            bien = bool(obtenida and esperada and obtenida.comando is not None and esperada.comando is not None
                        and (obtenida.comando.kind, obtenida.comando.card, obtenida.comando.amount)
                        == (esperada.comando.kind, esperada.comando.card, esperada.comando.amount))
            aciertos += int(bien)
            niveles.append(rms)
            conf = f"{r['confianza']:.2f}" if r else "-"
            print(f"  «{frase}» → entendió «{texto}» (confianza {conf}, nivel {rms:.3f}) {'✔' if bien else '✘'}")
            time.sleep(0.4)
        resultados[i] = (aciertos, float(np.mean(niveles)))
    if not resultados:
        print("No se pudo abrir ningún micrófono.")
        return
    mejor = max(resultados, key=lambda k: (resultados[k][0], resultados[k][1]))
    print("\nResumen:")
    for i, (a, nivel) in resultados.items():
        print(f"  dispositivo {i} ({dict(candidatos)[i]}): {a} de {len(FRASES)} órdenes entendidas, nivel medio {nivel:.3f}")
    print(f"\nMejor: dispositivo {mejor} ({dict(candidatos)[mejor]}).")
    print(f"Si prefieres ese, en config/settings.yaml pon:   audio:  device: {mejor}")
    if mejor != por_defecto:
        print("(Es distinto del micrófono por defecto de Windows: sin ese cambio el juego usaría el otro.)")


if __name__ == "__main__":
    main()
