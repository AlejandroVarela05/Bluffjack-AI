"""Aquí planteo E2, que responde a si el sistema cumple los presupuestos de tiempo, es decir, las latencias
por etapa. La pregunta es cuánto tarda cada etapa desde que llega una orden hasta que se refleja en la mesa.
Los criterios de la sección 3.4 son que la orden se refleje en pantalla en menos de 1 s, en el percentil 95,
desde el final de la frase, que "te escucho" tarde menos de 100 ms y que el peor fotograma de visión, en el
percentil 95, tarde menos de 33 ms.

Digo con honestidad qué mido aquí y qué no. Mido la parte de software sin hardware, que son dos cosas. La
primera es el tiempo que tarda la fusión de órdenes más la máquina de estados en procesar un resultado del
ASR. La segunda es la ida y vuelta completa entre servidor y navegador, que va de la tecla al bus, a la
máquina de estados, al WebSocket y al mensaje state, con un cliente WebSocket en el mismo proceso, y además el
uso de RAM del proceso. No mido aquí las etapas que necesitan el iPhone y el micrófono, que son cara, manos,
rPPG, VAD, ASR y TTS, porque esas se miden en directo con el panel F2 durante una sesión instrumentada de 10
min y su resumen sale en results/sessions/*_latencias.json. El criterio de visión, de 33 ms en el percentil
95, queda pendiente de medir con el hardware real.
"""

from __future__ import annotations

import tempfile
import time
from pathlib import Path

import numpy as np

from experiments.runner import RAIZ, Contexto, experiment, intervalo_bootstrap


def _percentiles(muestras_ms: np.ndarray) -> dict[str, float]:
    return {"p50": float(np.percentile(muestras_ms, 50)), "p95": float(np.percentile(muestras_ms, 95)),
            "max": float(muestras_ms.max())}


def _fusion_y_maquina(n: int) -> np.ndarray:
    """Mido el tiempo de FusionOrdenes.al_recibir_asr más la máquina de estados con un resultado de ASR
    simulado.
    """
    from bluffjack.interaction.command_fusion import FusionOrdenes
    from bluffjack.interaction.game_fsm import GameFSM
    from bluffjack.runtime.bus import Bus
    from bluffjack.runtime.events import Command, ModalityEvent, T

    bus = Bus()
    fsm = GameFSM(bus)
    fusion = FusionOrdenes(bus, fsm)
    for orden, seat, datos in [("listo", None, None), ("asiento_listo", 1, {}), ("asiento_listo", 2, {}),
                               ("calibrado", None, None), ("listo", None, None)]:
        fsm.recibir(Command(orden, seat=seat), datos)
    bus.procesar_pendientes()
    tiempos = np.empty(n)
    for i in range(n):
        ev = ModalityEvent(kind=T.ASR, seat=1, t_start=1.0, t_end=2.0, confidence=0.95, value={"texto": "ayuda"})
        t0 = time.perf_counter()
        fusion.al_recibir_asr(ev)
        bus.procesar_pendientes()
        tiempos[i] = (time.perf_counter() - t0) * 1000
    return tiempos


def _ida_y_vuelta_websocket(n: int, carpeta_tmp: Path) -> np.ndarray:
    """Mido desde que envío la tecla F1, que es la ayuda, por WebSocket hasta que recibo el mensaje state de
    respuesta.
    """
    from fastapi.testclient import TestClient

    from bluffjack.app import Aplicacion
    from bluffjack.config import cargar_config
    from bluffjack.web.server import crear_servidor

    config, h = cargar_config("cpu", sobrescribir={
        "capture": {"source": "replay"}, "paths": {"data": str(carpeta_tmp / "data"), "results": str(carpeta_tmp / "results")},
        "llm": {"enabled": False}, "narrator": {"voice_enabled": False}})
    app = Aplicacion(config, h)
    tiempos = []
    with TestClient(crear_servidor(app)) as cliente, cliente.websocket_connect("/ws") as ws:
        def esperar(pred):
            for _ in range(500):
                m = ws.receive_json()
                if pred(m):
                    return m
            raise TimeoutError("el servidor no respondió")

        esperar(lambda m: m["type"] == "state")
        for seat in (1, 2):
            ws.send_json({"type": "seat_setup", "seat": seat, "nombre": f"Prueba{seat}", "nivel": "novato"})
        esperar(lambda m: m["type"] == "state" and m["state"]["fase"] == "CALIBRACION")
        ws.send_json({"type": "click", "action": "calibrado"})
        esperar(lambda m: m["type"] == "state" and m["state"]["fase"] in ("GESTOS", "REPARTO"))
        # si hay comprobación de gestos la salto, y en REPARTO no hace nada
        ws.send_json({"type": "click", "action": "listo"})
        esperar(lambda m: m["type"] == "state" and m["state"]["fase"] in ("REPARTO", "VENTANA"))
        for _ in range(n):
            t0 = time.perf_counter()
            ws.send_json({"type": "key", "key": "F1"})
            esperar(lambda m: m["type"] == "state" and m.get("evento") == "ayuda")
            tiempos.append((time.perf_counter() - t0) * 1000)
    return np.array(tiempos)


@experiment("E2", parametros={"n_fusion": 2000, "n_websocket": 200})
def ejecutar(ctx: Contexto) -> None:
    n_f, n_w = ctx.parametros["n_fusion"], ctx.parametros["n_websocket"]
    f = _fusion_y_maquina(n_f)
    pf = _percentiles(f)
    lo, hi = intervalo_bootstrap(f, lambda x: float(np.percentile(x, 95)), n=500)
    ctx.metrica("fusion_maquina_p50_ms", pf["p50"], n=n_f)
    ctx.metrica("fusion_maquina_p95_ms", pf["p95"], lo, hi, n_f)

    # En Windows SQLite mantiene abierto profiles.db un instante tras cerrar, así que ignoro el error al
    # limpiar la carpeta temporal. La primera versión de este experimento falló justo por eso y quedó
    # registrada como ejecución fallida en results/E2.
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        w = _ida_y_vuelta_websocket(n_w, Path(tmp))
    pw = _percentiles(w)
    lo, hi = intervalo_bootstrap(w, lambda x: float(np.percentile(x, 95)), n=500)
    ctx.metrica("websocket_ida_vuelta_p50_ms", pw["p50"], n=n_w)
    ctx.metrica("websocket_ida_vuelta_p95_ms", pw["p95"], lo, hi, n_w)

    from bluffjack.telemetry import resources

    r = resources.muestrear()
    if r["ram_proceso_mb"]:
        ctx.metrica("ram_proceso_mb", r["ram_proceso_mb"])
    ctx.metrica("criterio_orden_reflejada_p95_lt_1000ms_parte_software", float(pw["p95"] < 1000.0))
    ctx.nota("alcance", "Solo la parte de SOFTWARE (fusión, máquina de estados y WebSocket en el mismo proceso, sin red real ni "
                        "navegador). Pendiente de medir con hardware: cara, manos, rPPG, VAD, ASR, TTS y pintado en el navegador.")
    import pandas as pd

    ctx.tabla("latencias_software", pd.DataFrame([
        {"etapa": "fusión + máquina de estados", **{k: round(v, 3) for k, v in pf.items()}},
        {"etapa": "WebSocket ida y vuelta", **{k: round(v, 3) for k, v in pw.items()}}]))
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.style.use(RAIZ / "experiments" / "style.mplstyle")
    fig, ax = plt.subplots()
    ax.hist(w, bins=40, color="#0072B2")
    ax.axvline(pw["p95"], color="#D55E00", ls="--", label=f"p95 = {pw['p95']:.1f} ms")
    ax.set_xlabel("Ida y vuelta tecla → estado (ms)")
    ax.set_ylabel("Frecuencia")
    ax.set_title("E2 · Latencia del servidor (parte de software)")
    ax.legend()
    ctx.figura("latencia_websocket", fig)
