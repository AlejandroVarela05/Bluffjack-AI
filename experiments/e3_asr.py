"""Aquí planteo E3, que responde a qué motor de órdenes elegir, entre Vosk con gramática y faster-whisper más
parser. La pregunta es, con las 64 frases de juego sintetizadas con voces de Piper y ruido a 20, 10 y 5 dB, y
sin ruido, qué motor da más acierto de orden, de carta y menor latencia. El criterio de la sección 3.4 es al
menos un 95 % de órdenes y cartas correctas sin ruido y al menos un 85 % con ruido, y que ninguna carta con
confianza baja pase en silencio, de modo que en E3 y E7 el 100 % de las dudosas pidan confirmación. Las
métricas son el acierto de orden, con la frase exacta, el acierto de carta, el porcentaje que pide
confirmación y la latencia p50 y p95.

Los datos son data/synthetic_commands/, generado con scripts/make_synthetic_commands.py, que necesita voces de
Piper. Los modelos son Vosk español y, para la comparativa, faster-whisper. Sin ellos el experimento se salta
y lo dice. Aviso que las voces sintéticas son más limpias que las reales, y por eso E3 decide el motor y E3b,
que es el registro de partidas, da el acierto real.
"""

from __future__ import annotations

import csv
import json
import time
import wave
from pathlib import Path

import numpy as np
import pandas as pd

from bluffjack.config import RAIZ as RAIZ_APP
from bluffjack.modalities.audio.asr_vosk import ReconocedorVosk
from bluffjack.modalities.audio.command_parser import analizar
from experiments.runner import RAIZ, Contexto, SinDatos, experiment, intervalo_bootstrap

DATOS = RAIZ / "data" / "synthetic_commands"
VOSK = RAIZ / "data" / "models" / "vosk-model-small-es-0.42"
# Es la fase del juego en la que tendría sentido cada tipo de frase, y determina la gramática de Vosk.
FASE_DE_TIPO = {"orden": "APUESTAS", "carta": "ENSEÑAR", "confirmacion": "CONFIRMAR", "no_orden": "APUESTAS"}
# es el mismo umbral que usa la app
UMBRAL_CONFIRMAR = __import__('bluffjack.config', fromlist=['x']).cargar_config('cpu')[0]['asr']['confirm_below']
CIERTA = {"listo", "siguiente", "deshacer", "repite", "ayuda"}   # son órdenes que valen en cualquier fase


def _leer_wav(ruta: Path) -> np.ndarray:
    with wave.open(str(ruta), "rb") as w:
        return np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0


def _normalizar(t: str) -> str:
    from bluffjack.modalities.audio.command_parser import _normalizar as n

    return n(t)


def _misma_orden(obtenida, esperada, texto: str, texto_esperado: str) -> bool:
    """Compruebo si el sistema haría lo mismo con lo que entendió que con la frase dicha, y para eso comparo
    las órdenes, con su tipo, carta, cantidad y asiento.

    En la primera versión comparaba el texto literal y contaba como error "enseña diez de corazones" frente a
    "enseño diez de corazones", que el parser interpreta como la misma orden, ya que lo que importa es la
    orden y no las palabras exactas. Si el parser no entiende la frase esperada, vuelvo a comparar el texto.
    """
    if esperada is None or esperada.tipo != "orden" or esperada.comando is None or obtenida.comando is None:
        return _normalizar(texto) == _normalizar(texto_esperado)
    a, b = obtenida.comando, esperada.comando
    return (a.kind, a.card, a.amount, a.seat, a.choice) == (b.kind, b.card, b.amount, b.seat, b.choice)


def _evaluar(motor: str, filas: list[dict], reconocer) -> pd.DataFrame:
    res = []
    for f in filas:
        audio = _leer_wav(DATOS / f["archivo"])
        fase = FASE_DE_TIPO[f["tipo"]]
        t0 = time.perf_counter()
        r = reconocer(audio, fase)
        ms = (time.perf_counter() - t0) * 1000
        texto, conf = (r["texto"], r["confianza"]) if r else ("", 0.0)
        esperado_orden = f["tipo"] != "no_orden"
        p = analizar(texto, fase) if texto else None
        correcta = (p is not None and p.tipo == "orden" and _misma_orden(p, analizar(f["texto"], fase), texto, f["texto"])) \
            if esperado_orden else (p is None or p.tipo != "orden")    # una no-orden se acierta si no se toma por orden
        res.append({"motor": motor, "tipo": f["tipo"], "snr": f["snr_db"] or "limpio", "correcta": bool(correcta), "ms": ms,
                    "confianza": conf, "pide_confirmacion": bool(conf < UMBRAL_CONFIRMAR and f["tipo"] == "carta")})
    return pd.DataFrame(res)


@experiment("E3", parametros={"max_audios": 0})
def ejecutar(ctx: Contexto) -> None:
    manifest = DATOS / "manifest.csv"
    if not manifest.exists():
        raise SinDatos(f"Faltan los audios sintéticos en {DATOS}: ejecuta scripts/make_synthetic_commands.py (necesita voces de Piper).")
    if not VOSK.is_dir():
        raise SinDatos(f"Falta el modelo de Vosk en {VOSK}: ejecuta scripts/download_models.py.")
    with open(manifest, encoding="utf-8") as f:
        filas = list(csv.DictReader(f))
    if ctx.parametros["max_audios"]:
        filas = filas[: ctx.parametros["max_audios"]]
    with open(RAIZ_APP / "config" / "grammar_es.json", encoding="utf-8") as f:
        gramatica = json.load(f)
    vosk = ReconocedorVosk(VOSK, gramatica)
    vosk.preparar()

    def reconocer_vosk(audio, fase):
        vosk.cambiar_fase(fase)
        return vosk.reconocer(audio)

    tablas = [_evaluar("vosk_gramatica", filas, reconocer_vosk)]
    try:
        from bluffjack.modalities.audio.asr_whisper import TranscriptorWhisper

        for tam in ("tiny", "base"):
            w = TranscriptorWhisper(tam, "cpu")
            w.preparar()
            tablas.append(_evaluar(f"whisper_{tam}", filas, lambda a, fase, w=w: w.transcribir(a) if len(a) else None))
    # faster-whisper es opcional para la comparativa
    except Exception as exc:  # noqa: BLE001
        ctx.nota("whisper", f"comparativa con faster-whisper omitida: {exc}")
    df = pd.concat(tablas, ignore_index=True)
    resumen = df.groupby(["motor", "snr"]).agg(acierto=("correcta", "mean"), p50_ms=("ms", lambda x: np.percentile(x, 50)),
                                               p95_ms=("ms", lambda x: np.percentile(x, 95)), n=("correcta", "size")).reset_index()
    ctx.tabla("acierto_por_motor_y_snr", resumen)
    for motor, g in df.groupby("motor"):
        for limpio, sub in (("sin_ruido", g[g.snr == "limpio"]), ("con_ruido", g[g.snr != "limpio"])):
            if len(sub):
                lo, hi = intervalo_bootstrap(sub["correcta"].to_numpy(float))
                ctx.metrica(f"{motor}_acierto_{limpio}", sub["correcta"].mean(), lo, hi, len(sub))
        ctx.metrica(f"{motor}_latencia_p95_ms", float(np.percentile(g["ms"], 95)), n=len(g))
    cartas = df[(df.motor == "vosk_gramatica") & (df.tipo == "carta")]
    dudosas = cartas[(~cartas.correcta)]
    if len(dudosas):
        ctx.metrica("cartas_erroneas_que_piden_confirmacion", float(dudosas["pide_confirmacion"].mean()), n=len(dudosas))
