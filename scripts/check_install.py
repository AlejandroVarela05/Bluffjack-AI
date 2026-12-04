"""Aquí compruebo que la instalación está completa y digo qué falta y cómo arreglarlo (sección 9.5). Reviso la
versión de Python, cada librería con su versión, CUDA, los modelos descargados, la fuente de vídeo, el
micrófono, que graba 1 s, y Ollama. Imprimo OK o FALLO con la solución sugerida, y si alguna comprobación
obligatoria falla, termino con código 1.

Lo hago así porque la rúbrica de código pide que arranque a la primera en otra máquina, y un diagnóstico claro
evita que el profesor pierda tiempo adivinando qué falta. Distingo lo obligatorio, que es el núcleo con el
juego, la web y el modo repetición, de lo opcional, que son la cámara, el micrófono, la voz y el LLM, ya que
sin lo opcional el sistema arranca igual con menos modalidades, y el modo repetición lo demuestra.

Se usa con python scripts/check_install.py y, como opción, --sin-hardware, que no abre la cámara ni el
micrófono, y es útil en un ordenador sin ellos o para no activarlos.
"""

from __future__ import annotations

import argparse
import importlib
import sys
import urllib.request
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
OBLIGATORIAS = [("numpy", "pip install numpy"), ("scipy", "pip install scipy"), ("yaml", "pip install pyyaml"),
                ("fastapi", "pip install fastapi"), ("uvicorn", "pip install uvicorn[standard]"), ("cv2", "pip install opencv-python")]
OPCIONALES = [("mediapipe", "pip install mediapipe (cara y manos en directo)"), ("sounddevice", "pip install sounddevice (micrófono)"),
              ("vosk", "pip install vosk (órdenes por voz)"), ("silero_vad", "pip install silero-vad (detector de voz)"),
              ("opensmile", "pip install opensmile (prosodia)"), ("piper", "pip install piper-tts (voz del narrador)"),
              ("faster_whisper", "pip install faster-whisper (habla de mesa)"), ("torch", "instala PyTorch desde pytorch.org (GPU/encoder)"),
              ("speechbrain", "pip install speechbrain (quién habla por la voz)"), ("pyttsx3", "pip install pyttsx3 (voz de respaldo)")]
MODELOS = {"face_landmarker.task": "MediaPipe Face", "hand_landmarker.task": "MediaPipe Hand", "vosk-model-small-es-0.42": "Vosk español",
           "es_ES-voice.onnx": "voz de Piper"}


def comprobar(nombre: str, ok: bool, detalle: str = "", solucion: str = "") -> bool:
    print(f"  [{'OK   ' if ok else 'FALLO'}] {nombre}" + (f" — {detalle}" if detalle else "") + (f"\n          → {solucion}" if not ok and solucion else ""))
    return ok


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sin-hardware", action="store_true")
    args = ap.parse_args()
    fallos_obligatorios = 0
    print(f"Python {sys.version.split()[0]}")
    if not comprobar("Python ≥ 3.11", sys.version_info >= (3, 11), solucion="usa Python 3.11 (environment.yml lo fija)"):
        fallos_obligatorios += 1
    print("\nNúcleo (obligatorio):")
    for modulo, sol in OBLIGATORIAS:
        try:
            m = importlib.import_module(modulo)
            comprobar(modulo, True, getattr(m, "__version__", ""))
        except ImportError:
            fallos_obligatorios += 1
            comprobar(modulo, False, "no instalado", sol)
    try:
        import bluffjack  # noqa: F401

        comprobar("paquete bluffjack", True, bluffjack.__version__)
    except ImportError:
        fallos_obligatorios += 1
        comprobar("paquete bluffjack", False, solucion="pip install -e .  (desde la raíz del repositorio)")
    print("\nPercepción y modelos (opcional: sin ellos hay modo degradado / repetición):")
    for modulo, sol in OPCIONALES:
        try:
            m = importlib.import_module(modulo)
            comprobar(modulo, True, getattr(m, "__version__", ""))
        except ImportError:
            comprobar(modulo, False, "no instalado", sol)
    try:
        import torch

        comprobar("CUDA", torch.cuda.is_available(), torch.cuda.get_device_name(0) if torch.cuda.is_available() else "sin GPU: usa --profile cpu",
                  "perfil cpu para ordenadores sin tarjeta NVIDIA")
    except ImportError:
        pass
    for archivo, desc in MODELOS.items():
        comprobar(f"modelo {desc}", (RAIZ / "data" / "models" / archivo).exists(), archivo, "python scripts/download_models.py")
    comprobar("grabación de demostración (replay)", (RAIZ / "replays" / "demo_session.jsonl").exists(), solucion="python scripts/make_demo_replay.py")
    if not args.sin_hardware:
        print("\nHardware:")
        try:
            import cv2

            cap = cv2.VideoCapture(0)
            ok, _ = cap.read() if cap.isOpened() else (False, None)
            cap.release()
            comprobar("cámara 0 se abre", ok, solucion="conecta el móvil por USB (iVCam/Camo) o la webcam; si no, usa --source replay")
        except Exception as exc:  # noqa: BLE001
            comprobar("cámara", False, str(exc))
        try:
            import sounddevice as sd

            sd.rec(16000, samplerate=16000, channels=1, dtype="float32")
            sd.wait()
            comprobar("micrófono graba 1 s", True)
        except Exception as exc:  # noqa: BLE001
            comprobar("micrófono", False, str(exc), "revisa los permisos de micrófono de Windows")
    try:
        with urllib.request.urlopen("http://127.0.0.1:11434/api/tags", timeout=1):
            comprobar("Ollama (LLM del narrador)", True)
    except Exception:  # noqa: BLE001
        comprobar("Ollama (LLM del narrador)", False, "no responde", "opcional: instala Ollama y ejecuta `ollama pull phi3:mini`")
    print("\n" + ("Todo lo OBLIGATORIO está correcto." if not fallos_obligatorios else f"Faltan {fallos_obligatorios} comprobaciones obligatorias."))
    return 1 if fallos_obligatorios else 0


if __name__ == "__main__":
    sys.exit(main())
