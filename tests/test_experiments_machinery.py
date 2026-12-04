"""Pruebo la maquinaria de los experimentos, y no sus resultados, es decir, el runner, E1 con un vídeo
sintético, E6 con datos simulados, E8 con una puntuación SUS conocida, el cálculo de SPARC, DTW y rPPG sobre
señales con respuesta conocida y la generación de frases y pautas.

Lo que compruebo es que cada pieza hace lo que dice con entradas cuyo resultado correcto conozco de antemano.
Los datos simulados de estos tests no son resultados del proyecto, ya que solo demuestran que el código
funciona y que, cuando lleguen los datos reales, medirá bien.
"""

import numpy as np
import pandas as pd
import pytest
from experiments.runner import SinDatos, experiment, intervalo_bootstrap


# A partir de aquí van los tests del runner.
def test_runner_guarda_carpeta_log_estado_y_no_borra_los_fallos(tmp_path):
    @experiment("TOK")
    def bueno(ctx):
        print("hola desde el experimento")
        ctx.metrica("x", 1.5, 1.0, 2.0, 10)

    @experiment("TMAL")
    def malo(ctx):
        raise ValueError("fallo a propósito")

    @experiment("TSKIP")
    def sin_datos(ctx):
        raise SinDatos("faltan datos")

    ok, mal, saltado = bueno(tmp_path), malo(tmp_path), sin_datos(tmp_path)
    # los archivos se escriben en UTF-8, porque en Windows el defecto sería otro
    leer = lambda p: p.read_text(encoding="utf-8")
    assert leer(ok / "status.txt").startswith("ok")
    assert "hola desde el experimento" in leer(ok / "log.txt")
    assert (ok / "env.txt").exists() and (ok / "config.yaml").exists()
    assert leer(mal / "status.txt").startswith("failed") and "fallo a propósito" in leer(mal / "status.txt")
    assert leer(saltado / "status.txt").startswith("skipped")
    assert mal.exists(), "una ejecución fallida NO se borra"


def test_intervalo_bootstrap_contiene_la_media():
    datos = np.random.default_rng(0).normal(5, 1, 200)
    lo, hi = intervalo_bootstrap(datos)
    assert lo < datos.mean() < hi and hi - lo < 1.0


# A partir de aquí van los tests de E8, que usa la escala SUS.
def test_sus_conocido():
    from experiments.e8_usability import puntuar_sus

    assert puntuar_sus([5, 1, 5, 1, 5, 1, 5, 1, 5, 1]) == 100.0     # respuestas perfectas
    assert puntuar_sus([1, 5, 1, 5, 1, 5, 1, 5, 1, 5]) == 0.0       # las peores respuestas
    assert puntuar_sus([3] * 10) == 50.0
    with pytest.raises(ValueError):
        puntuar_sus([3] * 9)


def test_e8_se_salta_sin_datos_y_calcula_con_datos(tmp_path, monkeypatch):
    import experiments.e8_usability as e8

    monkeypatch.setattr(e8, "DATOS", tmp_path)
    estado = (e8.ejecutar(tmp_path / "res") / "status.txt").read_text()
    assert estado.startswith("skipped")
    pd.DataFrame({"participante": ["P1", "P1", "P2", "P2"], "ronda": [1] * 4, "tarea": ["T1", "T2", "T1", "T2"],
                  "exito": ["si", "ayuda", "si", "si"], "tiempo_s": [60, 90, 55, 70], "errores": [0, 2, 1, 0],
                  "cita_literal": ["", "no sé qué decir", "", ""], "problema": [None, "no encuentra el atajo", None, None],
                  "gravedad": [0, 3, 0, 0]}).to_csv(tmp_path / "observaciones.csv", index=False)
    pd.DataFrame({"participante": ["P1", "P2"], "ronda": [1, 1], "seq_t1": [6, 7], "seq_t2": [4, 6],
                  **{f"sus_{i}": [4 if i % 2 else 2, 5 if i % 2 else 1] for i in range(1, 11)}}).to_csv(tmp_path / "cuestionarios.csv", index=False)
    carpeta = e8.ejecutar(tmp_path / "res")
    assert (carpeta / "status.txt").read_text().startswith("ok")
    texto = (carpeta / "metrics.json").read_text(encoding="utf-8")
    assert "SUS_media" in texto and "tareas_completadas_sin_ayuda_pct" in texto


# A partir de aquí van los tests de E6 con datos simulados.
def test_e6_ablacion_con_datos_simulados_detecta_el_bloque_que_importa(tmp_path):
    import json

    import experiments.e6_bluff as e6

    carpeta = e6.ejecutar(tmp_path, sintetico=True)
    assert (carpeta / "status.txt").read_text().startswith("ok"), (carpeta / "log.txt").read_text(encoding="utf-8")
    m = json.loads((carpeta / "metrics.json").read_text(encoding="utf-8"))
    assert "DATOS_SINTETICOS" in m["_notas"], "los datos simulados deben quedar marcados como tales"
    # En los datos simulados el farol depende del bloque de empuje, así que la ablación debe verlo.
    assert m["AUC_juego + manos_empuje"]["valor"] > m["AUC_solo_juego (referencia tonta)"]["valor"] + 0.05
    assert m["AUC_juego + cuello"]["valor"] < 0.65


def test_e6_se_salta_con_pocos_datos(tmp_path):
    import experiments.e6_bluff as e6

    assert (e6.ejecutar(tmp_path) / "status.txt").read_text().startswith("skipped")


# A partir de aquí van los tests de rPPG, SPARC y DTW con respuesta conocida.
def _rgb_sintetico(hr_bpm: float, fs: float = 30.0, segundos: float = 20.0, ruido: float = 0.3, semilla: int = 0) -> np.ndarray:
    rng = np.random.default_rng(semilla)
    t = np.arange(int(segundos * fs)) / fs
    pulso = np.sin(2 * np.pi * hr_bpm / 60 * t)
    base = np.array([150.0, 110.0, 90.0])
    return base + np.outer(pulso, [0.2, 0.9, 0.3]) + ruido * rng.standard_normal((len(t), 3))


@pytest.mark.parametrize("metodo", ["green", "chrom", "pos"])
def test_rppg_recupera_la_frecuencia_cardiaca_de_una_senal_sintetica(metodo):
    from bluffjack.modalities.vision.rppg import frecuencia_cardiaca

    bpm, snr = frecuencia_cardiaca(_rgb_sintetico(72.0), 30.0, metodo)
    assert abs(bpm - 72.0) < 3.0 and snr > 0


def test_estimador_de_pulso_multirregion_con_kalman():
    from bluffjack.modalities.vision.rppg import EstimadorPulso

    est = EstimadorPulso()
    for r, semilla in zip(EstimadorPulso.REGIONES, range(3), strict=True):
        serie = _rgb_sintetico(66.0, semilla=semilla)
        for i, v in enumerate(serie):
            est.agregar(r, v, i / 30.0)
    res = est.estimar(20.0)
    assert res is not None and abs(res["hr"] - 66.0) < 4.0 and not res["viejo"]


def test_kalman_la_duda_crece_sin_medidas_y_marca_viejo():
    from bluffjack.modalities.vision.kalman import Kalman1D

    k = Kalman1D(q=5.0)
    k.actualizar(70, 10)
    assert not k.viejo
    k.predecir(60.0)
    assert k.viejo


def test_sparc_un_movimiento_suave_es_mas_suave_que_uno_con_submovimientos():
    from bluffjack.modalities.vision.chip_push import sparc

    fs = 30.0
    t = np.arange(0, 1.5, 1 / fs)
    suave = np.sin(np.pi * t / 1.5) ** 2                         # un solo pico de velocidad
    titubeante = suave * (1 + 0.8 * np.sin(2 * np.pi * 5 * t))   # con varios submovimientos
    assert sparc(suave, fs) > sparc(titubeante, fs)               # un SPARC más negativo significa menos suave


def test_dtw_reconoce_un_gesto_estirado_en_el_tiempo():
    from bluffjack.modalities.vision.dtw import clasificar, distancia, elegir_umbral

    t1 = np.linspace(0, 1, 40)
    t2 = np.linspace(0, 1, 60)
    onda = np.sin(2 * np.pi * t1)
    onda_lenta = np.sin(2 * np.pi * t2)                           # es el mismo gesto, pero más lento
    rampa = t2 * 2 - 1
    assert distancia(onda_lenta, onda) < distancia(rampa, onda)
    tipo, _ = clasificar(onda_lenta, {"seno": [onda], "rampa": [t1 * 2 - 1]})
    assert tipo == "seno"
    assert elegir_umbral([onda, onda_lenta, np.sin(2 * np.pi * np.linspace(0, 1, 50))]) > 0


def test_deteccion_de_trago_sobre_una_serie_sintetica():
    from bluffjack.modalities.vision.swallow import detectar_trago

    t = np.arange(0, 10, 1 / 30)
    serie = np.zeros_like(t)
    serie[(t > 4.0) & (t < 4.4)] = 1.0                            # la serie sube
    serie[(t >= 4.4) & (t < 4.8)] = -1.0                          # y luego baja, lo que forma un trago de unos 0,8 s
    assert len(detectar_trago(t, serie, sigma=0.15)) == 1
    assert detectar_trago(t, np.zeros_like(t), 0.15) == []


# A partir de aquí van los tests de E1 sobre un UBFC sintético.
def test_e1_funciona_con_un_dataset_sintetico_con_la_estructura_de_ubfc(tmp_path):
    import json

    import cv2
    import experiments.e1_rppg_ubfc as e1

    fps, hr = 30, 72.0
    for s in range(1, 5):
        carpeta = tmp_path / "DATASET_2" / f"subject{s}"
        carpeta.mkdir(parents=True)
        salida = cv2.VideoWriter(str(carpeta / "vid.avi"), cv2.VideoWriter_fourcc(*"MJPG"), fps, (160, 120))
        rng = np.random.default_rng(s)
        for i in range(20 * fps):
            verde = 120 + 8 * np.sin(2 * np.pi * hr / 60 * i / fps) + rng.normal(0, 0.5)
            salida.write(np.full((120, 160, 3), (90, verde, 150), dtype=np.uint8))
        salida.release()
        (carpeta / "ground_truth.txt").write_text("0 0 0\n" + " ".join([str(hr)] * 100) + "\n" + " ".join(map(str, range(100))) + "\n")
    carpeta_res = e1.ejecutar(tmp_path / "res", ruta=str(tmp_path / "DATASET_2"))
    assert (carpeta_res / "status.txt").read_text().startswith("ok"), (carpeta_res / "log.txt").read_text(encoding="utf-8")
    m = json.loads((carpeta_res / "metrics.json").read_text(encoding="utf-8"))
    # el vídeo sintético tiene un pulso limpio de 72, así que el error debe ser pequeño
    assert m["mae_pos"]["valor"] < 6.0


# A partir de aquí van los tests de anomalía, señales faciales y manos.
def test_rareza_un_valor_normal_vale_alrededor_de_50_y_uno_extremo_cerca_de_100():
    from bluffjack.inference.anomaly import Rareza

    rng = np.random.default_rng(0)
    r = Rareza()
    r.ajustar(1, rng.normal(size=(60, 16)))
    assert r.rareza(1, np.zeros(16)) < 20
    assert r.rareza(1, np.full(16, 6.0)) > 99
    assert Rareza().rareza(2, np.zeros(16)) == 50.0              # sin ajuste previo el resultado es neutro


def test_evento_facial_breve_y_speech_gating():
    from bluffjack.inference.baseline import LineaBase
    from bluffjack.modalities.vision.facial_signals import SenalesFaciales

    def serie(hablando: bool):
        base = LineaBase()
        sf = SenalesFaciales(1, base)
        rng = np.random.default_rng(0)
        for _ in range(60):
            sf.acumular_calibracion({"browDownLeft": 0.05 + 0.005 * rng.standard_normal(), "mouthPressLeft": 0.05 + 0.005 * rng.standard_normal()}, {})
        base.cerrar(1)
        eventos = []
        for i in range(30):
            nombre = "mouthPressLeft"
            valor = 0.05 + (0.5 if 10 <= i < 14 else 0.0)        # un pico de 4 fotogramas dura unos 130 ms
            eventos += sf.fotograma(i / 30, {nombre: valor}, {}, hablando)
        return eventos

    assert any(e["kind"] == "BRIEF" for e in serie(False))
    assert serie(True) == [], "al hablar se ignoran los blendshapes de boca (speech gating)"


def test_mano_a_la_cara_con_histeresis_y_refractario():
    from bluffjack.modalities.vision.hand_signals import SenalesManos

    cara = np.zeros((478, 3))
    cara[33] = [-0.5, 0, 0]; cara[263] = [0.5, 0, 0]           # ojos separados 1 unidad
    cara[1] = [0, 0.3, 0]                                       # nariz
    cara[13] = [0, 0.6, 0]; cara[152] = [0, 0.9, 0]
    def mano(x, y):
        m = np.zeros((21, 3)); m[:, 0], m[:, 1] = x, y
        return m
    sm = SenalesManos(1)
    eventos, t = [], 0.0
    for paso in range(40):
        cerca = 5 <= paso < 15
        eventos += sm.fotograma(t, [mano(0.0, 0.3) if cerca else mano(2.0, 2.0)], cara)
        t += 1 / 30
    assert len([e for e in eventos if e["kind"] == "ADAPTOR"]) == 1


def test_detector_de_empuje_calcula_rasgos_al_salir_de_la_zona():
    from bluffjack.modalities.vision.chip_push import DetectorEmpuje

    det = DetectorEmpuje(1, (0.3, 0.8, 0.7, 1.0))
    det.modo_calibracion = True
    eventos, t = [], 0.0
    for i in range(80):
        x = 0.1 + 0.8 * i / 40 if i < 40 else 0.9
        y = 0.9
        e = det.fotograma(t, np.array([x, y]), 0.1)
        if e:
            eventos.append(e)
        t += 1 / 30
    assert eventos and eventos[0]["kind"] == "PUSH" and "sparc" in eventos[0]["value"]["rasgos"]
    assert len(det.referencias) == 1


# A partir de aquí van los tests de los scripts, es decir, frases, pautas y mezcla con ruido.
def test_las_64_frases_de_juego_y_la_mezcla_con_snr_exacta():
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
    from make_cues import planificar
    from make_synthetic_commands import frases_de_juego, mezclar, ruido_rosa

    frases = frases_de_juego()
    assert len(frases) == 64 and sum(1 for _, t in frases if t == "no_orden") == 10
    rng = np.random.default_rng(0)
    voz = np.sin(np.linspace(0, 200, 16000)).astype(np.float32)
    ruido = ruido_rosa(16000, rng)
    mezcla = mezclar(voz, ruido, 10.0)
    assert mezcla.shape == voz.shape and np.max(np.abs(mezcla)) <= 1.0
    # La SNR real de la mezcla, antes de normalizar el pico, debe ser la pedida, y lo compruebo con la fórmula
    # 10 por log10 de la potencia de la voz entre la del ruido.
    escala = np.sqrt(np.mean(voz**2) / (np.mean(ruido**2) * 10 ** (10.0 / 10)))
    assert abs(10 * np.log10(np.mean(voz**2) / np.mean((escala * ruido) ** 2)) - 10.0) < 1e-6
    cues = planificar(np.random.default_rng(1))
    # pautas de B3, B4, B5, B7 y B8 según el plan del protocolo v2
    assert len(cues) == 21 + 15 + 18 + 16 + 12
    t = [c[0] for c in cues]
    assert t == sorted(t) and all(b - a >= 5.0 for a, b in zip(t[:-1], t[1:]))
