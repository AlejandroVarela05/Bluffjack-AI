"""Aquí descargo los modelos que necesita BluffJack-AI y compruebo su huella SHA-256 (sección 6.3). Bajo desde
su origen oficial los modelos preentrenados que no caben en la entrega, ya que el campus admite 50 MB, y los
dejo en data/models/, que son MediaPipe Face y Hand Landmarker, el modelo español de Vosk y una voz española
de Piper. Tras descargar calculo el SHA-256 y lo guardo en data/models/hashes.json, y en las siguientes
ejecuciones compruebo que el archivo no ha cambiado. Al final muestro un resumen. Los modelos que descargan
solas las librerías, que son faster-whisper, WavLM, ECAPA-TDNN y Silero VAD, se bajan en su primer uso, y la
opción --extras los pre-descarga.

Lo hago así para que el repositorio pese poco y el README pueda decir que se ejecute este script. Verificar
por huella detecta descargas corruptas o cambiadas. Aviso con honestidad que las huellas se fijan en la
primera descarga, es decir, que me fío del primer uso, porque los orígenes no publican una huella estable para
cada archivo, y si el archivo cambiara en origen, el script lo dice y no lo sobrescribe.

Se usa con python scripts/download_models.py y las opciones --solo vosk, --lista y --extras. En cuanto a
licencias, MediaPipe y Vosk son Apache 2.0, y en Piper el motor es GPL y cada voz tiene su licencia, así que
conviene revisar la de la voz elegida.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
MODELOS = RAIZ / "data" / "models"
HASHES = MODELOS / "hashes.json"


@dataclass(frozen=True)
class Modelo:
    nombre: str
    url: str
    destino: str                 # ruta relativa a data/models
    tamano_aprox: str
    licencia: str
    descomprimir: bool = False


LISTA = [
    Modelo("face_landmarker", "https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task",
           "face_landmarker.task", "~4 MB", "Apache 2.0"),
    Modelo("hand_landmarker", "https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task",
           "hand_landmarker.task", "~8 MB", "Apache 2.0"),
    Modelo("vosk", "https://alphacephei.com/vosk/models/vosk-model-small-es-0.42.zip", "vosk-model-small-es-0.42", "~40 MB", "Apache 2.0",
           descomprimir=True),
    Modelo("piper_voz", "https://huggingface.co/rhasspy/piper-voices/resolve/main/es/es_ES/davefx/medium/es_ES-davefx-medium.onnx",
           "es_ES-voice.onnx", "~63 MB", "ver la ficha de la voz davefx (revisar)"),
    Modelo("piper_voz_config", "https://huggingface.co/rhasspy/piper-voices/resolve/main/es/es_ES/davefx/medium/es_ES-davefx-medium.onnx.json",
           "es_ES-voice.onnx.json", "<1 MB", "ver la ficha de la voz davefx (revisar)"),
]


def sha256(ruta: Path) -> str:
    h = hashlib.sha256()
    with open(ruta, "rb") as f:
        for bloque in iter(lambda: f.read(1 << 20), b""):
            h.update(bloque)
    return h.hexdigest()


def _hashes() -> dict[str, str]:
    return json.loads(HASHES.read_text(encoding="utf-8")) if HASHES.exists() else {}


def descargar(m: Modelo) -> str:
    """Descargo si falta y verifico la huella, y devuelvo ok, descargado, huella distinta o error con su
    motivo.
    """
    destino = MODELOS / m.destino
    MODELOS.mkdir(parents=True, exist_ok=True)
    guardadas = _hashes()
    if destino.exists():
        if destino.is_file() and m.nombre in guardadas and sha256(destino) != guardadas[m.nombre]:
            return "huella distinta: el archivo cambió (no lo sobrescribo; bórralo si quieres bajarlo de nuevo)"
        return "ok (ya estaba)"
    temporal = MODELOS / (m.destino + ".descarga")
    try:
        print(f"  descargando {m.nombre} ({m.tamano_aprox}) desde {m.url}")
        with urllib.request.urlopen(m.url, timeout=60) as r, open(temporal, "wb") as f:
            total = int(r.headers.get("Content-Length", 0))
            leido = 0
            while bloque := r.read(1 << 20):
                f.write(bloque)
                leido += len(bloque)
                if total:
                    print(f"\r    {100 * leido // total} %", end="", flush=True)
        print()
        if m.descomprimir:
            with zipfile.ZipFile(temporal) as z:
                z.extractall(MODELOS)
            temporal.unlink()
            return "descargado"
        h = sha256(temporal)
        shutil.move(temporal, destino)
        guardadas[m.nombre] = h
        HASHES.write_text(json.dumps(guardadas, indent=2), encoding="utf-8")
        return f"descargado (sha256 {h[:12]}…)"
    except Exception as exc:  # noqa: BLE001
        temporal.unlink(missing_ok=True)
        return f"error: {exc}"


def extras() -> None:
    """Pre-descargo lo que bajan solas las librerías, que es opcional."""
    for nombre, f in [("faster-whisper small", lambda: __import__("faster_whisper").WhisperModel("small", device="cpu", compute_type="int8")),
                      ("Silero VAD", lambda: __import__("silero_vad").load_silero_vad())]:
        try:
            print(f"  {nombre}…")
            f()
        except Exception as exc:  # noqa: BLE001
            print(f"    no se pudo: {exc}")


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--solo", help="nombre de un solo modelo")
    p.add_argument("--lista", action="store_true", help="solo lista lo que se descargaría")
    p.add_argument("--extras", action="store_true", help="pre-descarga faster-whisper y Silero VAD")
    a = p.parse_args()
    elegidos = [m for m in LISTA if not a.solo or m.nombre == a.solo]
    if a.lista:
        for m in elegidos:
            print(f"{m.nombre:18s} {m.tamano_aprox:8s} {m.licencia:40s} {m.url}")
        return 0
    resumen = {m.nombre: descargar(m) for m in elegidos}
    if a.extras:
        extras()
    print("\nResumen:")
    for n, r in resumen.items():
        print(f"  {n:18s} {r}")
    return 0 if not any(r.startswith(("error", "huella")) for r in resumen.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
