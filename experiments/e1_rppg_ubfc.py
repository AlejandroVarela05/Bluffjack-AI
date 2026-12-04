"""Aquí planteo E1, que responde a qué método de pulso usar y cuánto mejora el nuestro (UBFC-rPPG, con
referencia de pulsioxímetro). La pregunta es qué método de rPPG, entre GREEN, CHROM, ICA y POS, da menor error
frente al pulsioxímetro, y si el POS multirregión con ponderación por SNR y Kalman, que es el nuestro, mejora
al POS estándar. Las métricas son el MAE, el RMSE y la correlación de Pearson, en latidos por minuto. El
criterio de éxito es que el nuestro tenga un MAE menor o igual que el del POS estándar, y puede no cumplirse,
y entonces se informa tal cual.

Sigo las reglas estadísticas de la sección 10.2, de modo que los hiperparámetros del método propio, que son la
ventana, la ponderación y el ruido del Kalman, se ajustan solo con la mitad de los sujetos y se evalúan en la
otra mitad, y nunca se ajusta sobre el test. Aviso con honestidad que al final no ajusté ningún hiperparámetro
del método propio, ya que uso los valores por defecto del diseño, y la mitad de ajuste solo me sirvió para
comparar variantes de extracción en pruebas exploratorias, que no cambiaron el método. Lo que sí cambié tras
ver resultados fue el experimento, con la caja facial, la alineación y el descarte de referencia inválida,
como cuento en la memoria 3.4.

Los datos son UBFC-rPPG (DATASET_2), de descarga libre, en data/datasets/UBFC-rPPG/DATASET_2/subjectN/ con
vid.avi y ground_truth.txt. Sin ellos el experimento se salta y lo dice. Asumo dos limitaciones, que son que
detecto la cara con el clasificador Haar de OpenCV, que es más simple que MediaPipe, y que no comparo aquí las
redes neuronales del rPPG-Toolbox (PhysNet, EfficientPhys y TS-CAN), porque necesitan GPU y se ejecutan con el
propio toolbox.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from bluffjack.modalities.vision.kalman import Kalman1D
from bluffjack.modalities.vision.rppg import frecuencia_cardiaca, media_rgb_piel
from experiments.runner import RAIZ, Contexto, SinDatos, experiment, intervalo_bootstrap

DATASET = RAIZ / "data" / "datasets" / "UBFC-rPPG" / "DATASET_2"
VENTANA_S, PASO_S = 10.0, 2.0


def _media_piel(roi_bgr: np.ndarray) -> np.ndarray:
    """Calculo la media RGB de los píxeles de piel de la región con una máscara YCbCr, y si casi no hay piel
    uso la media sin máscara.
    """
    if roi_bgr.size == 0:
        return np.zeros(3)
    res = media_rgb_piel(roi_bgr)
    return res[0] if res is not None else roi_bgr[..., ::-1].reshape(-1, 3).mean(axis=0)


def _leer_video(ruta: Path, max_s: float = 60.0) -> tuple[np.ndarray, float]:
    """Devuelvo el RGB por región, con forma T por 3 regiones por 3 canales, y los fps, con la media de piel
    de frente y mejillas.
    """
    import subprocess

    import cv2

    # Para empezar leo el vídeo con ffmpeg y no con OpenCV, porque los AVI de UBFC van sin comprimir, en
    # rawvideo, y el lector de OpenCV de este equipo lanzaba una excepción de C++ al leer el primer fotograma.
    cap = cv2.VideoCapture(str(ruta))
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    ancho, alto = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)) or 640, int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)) or 480
    cap.release()
    n_max = int(max_s * fps)
    proc = subprocess.Popen(["ffmpeg", "-v", "error", "-i", str(ruta), "-frames:v", str(n_max), "-f", "rawvideo",
                             "-pix_fmt", "bgr24", "-"], stdout=subprocess.PIPE)
    tam = ancho * alto * 3

    def _siguiente():
        buf = proc.stdout.read(tam)
        if len(buf) < tam:
            return False, None
        return True, np.frombuffer(buf, np.uint8).reshape(alto, ancho, 3)

    class _Cap:                                                      # es lo mínimo para conservar el bucle de abajo
        read = staticmethod(_siguiente)

        @staticmethod
        def release():
            proc.stdout.close()
            proc.wait()

    cap = _Cap()
    detector = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
    caja, series = None, []
    while len(series) < max_s * fps:
        ok, img = cap.read()
        if not ok:
            break
        if caja is None or len(series) % 10 == 0:                   # reviso la cara cada 10 fotogramas
            caras = detector.detectMultiScale(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), 1.1, 5, minSize=(100, 100))
            if len(caras):
                nueva = np.array(max(caras, key=lambda c: c[2] * c[3]), float)
                if caja is None:
                    caja = nueva
                elif np.abs(nueva[:2] - caja[:2]).max() < 0.4 * caja[2]:
                    # suavizo la caja porque la primera versión saltaba y metía ruido
                    caja = 0.8 * caja + 0.2 * nueva
            elif caja is None:
                h, w = img.shape[:2]
                caja = np.array([w // 3, h // 4, w // 3, h // 2], float)    # sin cara detectada uso un recorte central
        x, y, w, h = (int(v) for v in caja)
        regiones = [img[y + int(0.08 * h): y + int(0.25 * h), x + int(0.3 * w): x + int(0.7 * w)],       # frente
                    img[y + int(0.5 * h): y + int(0.75 * h), x + int(0.12 * w): x + int(0.35 * w)],      # mejilla izquierda
                    img[y + int(0.5 * h): y + int(0.75 * h), x + int(0.65 * w): x + int(0.88 * w)]]      # mejilla derecha
        series.append([_media_piel(r) for r in regiones])
    cap.release()
    return np.array(series), float(fps)


def _verdad(ruta: Path, fps: float, n_frames: int) -> np.ndarray:
    """Obtengo el HR de referencia por fotograma. En UBFC la primera línea es el PPG, la segunda es el HR en
    latidos por minuto y la tercera son los tiempos.
    """
    # La primera versión estiraba toda la referencia sobre los fotogramas leídos, que eran solo 60 s de unos
    # 68 s, y la desalineaba, y ahora uso los tiempos de la tercera línea para interpolar la referencia en el
    # instante real de cada fotograma.
    lineas = [l for l in ruta.read_text().splitlines() if l.strip()]
    hr = np.array([float(x) for x in lineas[1].split()])
    tiempos = np.array([float(x) for x in lineas[2].split()])
    return np.interp(np.arange(n_frames) / fps, tiempos, hr)


def referencia_valida(ref: np.ndarray) -> bool:
    """El pulsioxímetro de UBFC a veces se pierde, y da valores de 1 a 30 lpm que no son humanos. Descarto la
    ventana si la referencia sale de 40 a 180 lpm o salta más de 8 lpm de desviación típica, y la regla mira
    solo la referencia y no mi estimación.
    """
    return bool(ref.min() >= 40 and ref.max() <= 180 and ref.std() <= 8)


def estimar(rgb3: np.ndarray, fps: float, metodo: str, hr_ref: np.ndarray, kalman: bool = False) -> tuple[list[float], list[float]]:
    """Hago las estimaciones por ventana deslizante, y el método puede ser green, chrom, ica, pos o pos_snr,
    que es el multirregión ponderado, es decir, el nuestro.
    """
    est, ref = [], []
    n, v, p = len(rgb3), int(VENTANA_S * fps), int(PASO_S * fps)
    kf = Kalman1D()
    for ini in range(0, n - v + 1, p):
        trozo = rgb3[ini: ini + v]
        if metodo == "pos_snr":
            res = [frecuencia_cardiaca(trozo[:, r], fps, "pos") for r in range(3)]
            w = np.array([10 ** (s / 10) for _, s in res])
            bpm = float(np.sum([b * wi for (b, _), wi in zip(res, w)]) / w.sum())
            if kalman:
                kf.predecir(PASO_S)
                bpm = kf.actualizar(bpm, max(s for _, s in res))
        else:
            bpm, _ = frecuencia_cardiaca(trozo.mean(axis=1), fps, metodo)
        # el Kalman ve todas las ventanas, porque no sabe nada de la referencia, y descarto después las de
        # referencia inválida
        if referencia_valida(hr_ref[ini: ini + v]):
            est.append(bpm)
            ref.append(float(np.mean(hr_ref[ini: ini + v])))
    return est, ref


@experiment("E1", parametros={"ruta": str(DATASET), "max_sujetos": 42})
def ejecutar(ctx: Contexto) -> None:
    ruta = Path(ctx.parametros["ruta"])
    sujetos = sorted(p for p in ruta.glob("subject*") if (p / "vid.avi").exists()) if ruta.exists() else []
    if len(sujetos) < 4:
        raise SinDatos(f"UBFC-rPPG no encontrado en {ruta} (hacen falta ≥ 4 sujetos). Descárgalo de la web oficial de UBFC-rPPG.")
    sujetos = sujetos[: ctx.parametros["max_sujetos"]]
    mitad = len(sujetos) // 2
    ajuste, prueba = sujetos[:mitad], sujetos[mitad:]            # mitad para ajustar y mitad para evaluar
    print(f"{len(sujetos)} sujetos: {len(ajuste)} de ajuste y {len(prueba)} de prueba")

    datos: dict[str, dict[str, list[float]]] = {m: {"est": [], "ref": []} for m in ["green", "chrom", "ica", "pos", "pos_snr", "pos_snr_kalman"]}
    ventanas_totales = 0
    for s in prueba:
        rgb3, fps = _leer_video(s / "vid.avi")
        hr = _verdad(s / "ground_truth.txt", fps, len(rgb3))
        ventanas_totales += (len(rgb3) - int(VENTANA_S * fps)) // int(PASO_S * fps) + 1
        for m in datos:
            est, ref = estimar(rgb3, fps, m.replace("_kalman", ""), hr, kalman=m.endswith("kalman"))
            datos[m]["est"] += est
            datos[m]["ref"] += ref
        print(f"  {s.name} procesado")
    ctx.metrica("ventanas_totales", float(ventanas_totales))
    ctx.metrica("ventanas_descartadas_por_referencia_invalida", float(ventanas_totales - len(datos["pos"]["est"])))
    filas = []
    for m, d in datos.items():
        e, r = np.array(d["est"]), np.array(d["ref"])
        err = np.abs(e - r)
        lo, hi = intervalo_bootstrap(err)
        ctx.metrica(f"mae_{m}", err.mean(), lo, hi, len(err))
        ctx.metrica(f"rmse_{m}", float(np.sqrt(np.mean((e - r) ** 2))), n=len(err))
        ctx.metrica(f"pearson_{m}", float(np.corrcoef(e, r)[0, 1]) if len(e) > 2 else float("nan"), n=len(err))
        filas.append({"método": m, "MAE": err.mean(), "RMSE": float(np.sqrt(np.mean((e - r) ** 2))), "n ventanas": len(err)})
    df = pd.DataFrame(filas)
    ctx.tabla("metodos", df)
    mejor_estandar = df.loc[df["método"] == "pos", "MAE"].iloc[0]
    nuestro = df.loc[df["método"] == "pos_snr_kalman", "MAE"].iloc[0]
    ctx.metrica("criterio_nuestro_le_pos_en_mae", float(nuestro <= mejor_estandar))
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.style.use(RAIZ / "experiments" / "style.mplstyle")
    e, r = np.array(datos["pos_snr_kalman"]["est"]), np.array(datos["pos_snr_kalman"]["ref"])
    fig, ax = plt.subplots()
    media, dif = (e + r) / 2, e - r
    ax.scatter(media, dif, s=10)
    ax.axhline(dif.mean(), color="#D55E00", label=f"sesgo {dif.mean():.1f}")
    ax.axhline(dif.mean() + 1.96 * dif.std(), ls="--", color="grey")
    ax.axhline(dif.mean() - 1.96 * dif.std(), ls="--", color="grey", label="±1,96 σ")
    ax.set(xlabel="Media de ambos (lat/min)", ylabel="Estimado − referencia", title="E1 · Bland-Altman del método propio")
    ax.legend()
    ctx.figura("bland_altman", fig)
