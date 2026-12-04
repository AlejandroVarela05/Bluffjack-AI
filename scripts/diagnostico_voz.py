"""Aquí hago un diagnóstico de la voz con una persona real hablando al micrófono, y no con voz sintética por
los altavoces. El narrador dice "Di" seguido de una frase, suena un pitido y grabo 4 s. Con esa grabación mido
tres cosas. La primera es el nivel del micrófono, con el pico y el RMS, y si es muy bajo Vosk entiende mal por
falta de señal. La segunda es cómo corta el detector de voz la frase con un silencio de cierre de 300 ms, que
es el valor actual, y de 700 ms, porque si corta una frase en trozos, como "rey" y "de corazones", Vosk nunca
la entiende entera. La tercera es qué entiende Vosk, con la gramática de la fase, de cada segmento y de la
grabación entera.

Lo hago así porque, antes de tocar nada, quiero saber si el problema es el nivel, el corte de frases o el
vocabulario, ya que ajustar a ciegas puede empeorarlo. Se usa con python scripts/diagnostico_voz.py, y
conviene cerrar antes el juego.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import numpy as np
import sounddevice as sd

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "src"))

from bluffjack.config import cargar_config  # noqa: E402
from bluffjack.modalities.audio.asr_vosk import ReconocedorVosk  # noqa: E402
from bluffjack.modalities.audio.command_parser import analizar  # noqa: E402
from bluffjack.modalities.audio.vad import SegmentadorVoz, crear_detector  # noqa: E402
from bluffjack.modalities.capture.audio_source import BloqueAudio, resolver_dispositivo  # noqa: E402

FRASES = [
    ("siguiente", "REPARTO"), ("listo", "REPARTO"), ("ya tenemos las cartas", "REPARTO"),
    ("apuesto veinte", "APUESTAS"), ("subo a cincuenta", "APUESTAS"), ("veo la apuesta", "APUESTAS"),
    ("pido carta", "PEDIR"), ("me planto", "PEDIR"),
    ("enseño rey de corazones", "ENSEÑAR"), ("siete de tréboles", "ENSEÑAR"),
]
RATE = 16000


def segmentar(x: np.ndarray, cierre_ms: int, prob) -> list[np.ndarray]:
    """Troceo la grabación igual que lo hace el juego, pero con un silencio de cierre distinto."""
    seg = SegmentadorVoz(prob, 0.5, 0.35, 2, cierre_ms, 8.0, 32)
    trozos: list[np.ndarray] = []
    for k in range(0, len(x) - 511, 512):
        for ev in seg.procesar(BloqueAudio(t=k / RATE, muestras=x[k:k + 512])):
            if ev.value and "audio" in ev.value:
                trozos.append(ev.value["audio"])
    if seg.abierto:
        for ev in seg._cerrar(len(x) / RATE):
            trozos.append(ev.value["audio"])
    return trozos


def main() -> None:
    import winsound

    from piper import PiperVoice

    cfg, _ = cargar_config("cpu")
    dispositivo = resolver_dispositivo(cfg["audio"].get("device"))
    print(f"Micrófono: {dispositivo!r}")
    voz = PiperVoice.load(str(RAIZ / "data" / "models" / "es_ES-voice.onnx"))
    with open(RAIZ / "config" / "grammar_es.json", encoding="utf-8") as f:
        gramatica = json.load(f)
    asr = ReconocedorVosk(RAIZ / "data" / "models" / "vosk-model-small-es-0.42", gramatica)
    asr.preparar()
    prob = crear_detector()
    puntos = {"entera": 0, 300: 0, 700: 0}
    niveles: list[tuple[float, float]] = []
    for frase, fase in FRASES:
        trozos_voz = []
        for chunk in voz.synthesize(f"Di: {frase}"):
            d = getattr(chunk, "audio_int16_array", None)
            if d is None:
                d = np.frombuffer(chunk.audio_int16_bytes, dtype=np.int16)
            trozos_voz.append(np.asarray(d, dtype=np.int16))
            rate = getattr(chunk, "sample_rate", 22050)
        winsound.PlaySound(None, 0)
        sd.play(np.concatenate(trozos_voz), rate)
        sd.wait()
        winsound.Beep(1200, 250)
        grab = sd.rec(int(4.0 * RATE), samplerate=RATE, channels=1, dtype="float32", device=dispositivo)
        sd.wait()
        x = grab[:, 0]
        pico, rms = float(np.abs(x).max()), float(np.sqrt(np.mean(x**2)))
        niveles.append((pico, rms))
        asr.cambiar_fase(fase)
        esperada = analizar(frase, fase).comando
        print(f"\n«{frase}»  (fase {fase})  pico {pico:.3f}  rms {rms:.4f}")

        def acierta(texto: str) -> bool:
            p = analizar(texto, fase) if texto else None
            return bool(p and p.tipo == "orden" and esperada and (p.comando.kind, p.comando.card, p.comando.amount)
                        == (esperada.kind, esperada.card, esperada.amount))

        r = asr.reconocer(x)
        t = r["texto"] if r else ""
        puntos["entera"] += acierta(t)
        print(f"   grabación entera → «{t}» {'OK' if acierta(t) else 'MAL'}")
        for cierre in (300, 700):
            trozos = segmentar(x, cierre, prob)
            textos = []
            for tr in trozos:
                rr = asr.reconocer(tr)
                textos.append(rr["texto"] if rr else "∅")
            # Con el corte en trozos el juego recibe cada trozo por separado, así que solo vale si hay un
            # único trozo y es la orden.
            ok = len(trozos) == 1 and acierta(textos[0])
            puntos[cierre] += ok
            print(f"   cierre {cierre} ms → {len(trozos)} trozo(s): {textos}  {'OK' if ok else 'MAL'}")
        time.sleep(0.3)
    print("\n=== RESUMEN ===")
    print(f"Nivel medio: pico {np.mean([n[0] for n in niveles]):.3f}, rms {np.mean([n[1] for n in niveles]):.4f}")
    print(f"Entendidas (grabación entera): {puntos['entera']} de {len(FRASES)}")
    print(f"Entendidas con cierre 300 ms (valor actual): {puntos[300]} de {len(FRASES)}")
    print(f"Entendidas con cierre 700 ms: {puntos[700]} de {len(FRASES)}")


if __name__ == "__main__":
    main()
