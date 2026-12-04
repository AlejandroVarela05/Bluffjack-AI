"""Aquí compruebo en un minuto, más o menos, que la grabación D2-mini es utilizable antes de lanzar E5, que
tarda de 20 a 30 min. Abro data/D2_mini/D2_P01_luzN.mp4, tomo una imagen por segundo y compruebo, bloque a
bloque, lo que más suele salir mal. Miro la duración y los fotogramas por segundo, para saber si se cortó la
grabación, y que tu cara está en la mitad izquierda y que la derecha está vacía, con el detector de caras de
OpenCV, que uso solo para este chequeo. También miro que la luz baja del bloque 6 es de verdad más oscura que
el reposo del bloque 1, y cuántas marcas de equivocación hiciste, con la tecla X.

Lo hago así porque es un filtro de sentido común y no una validación. No sabe si hiciste bien cada gesto, y
solo detecta los fallos gordos, como cámara movida, luz que no bajó, cara fuera de plano o grabación cortada,
para repetir enseguida si hace falta. Un OK aquí no garantiza buenos resultados en E5, y un aviso no significa
que esté inservible, porque es para que decidas con datos.

Se usa con python scripts/verificar_d2.py y, si se quiere, la opción --video con la ruta del mp4.
"""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

import cv2
import numpy as np

RAIZ = Path(__file__).resolve().parents[1]
D2 = RAIZ / "data" / "D2_mini"
DURACION_ESPERADA_S = 21.9 * 60
MAX_MARCAS = 10


def _duracion_plan_fichas() -> float:
    """Calculo la duración del audio del plan corto de fichas, que es el último aviso más 8 s de despedida."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import numpy as np

    from make_cues import BLOQUES_FICHAS, planificar_completo

    return planificar_completo(np.random.default_rng(2027), BLOQUES_FICHAS)[2][-1][0] + 8.0


def leer_bloques() -> list[tuple[str, float, float]]:
    with open(D2 / "D2_blocks.csv", encoding="utf-8", newline="") as f:
        return [(r["bloque"], float(r["t_inicio_s"]), float(r["t_fin_s"])) for r in csv.DictReader(f)]


def analizar_bloque(cap, detector, fps: float, ini: float, fin: float) -> dict[str, float]:
    brillos, izq, der, total = [], 0, 0, 0
    for t in np.arange(ini, fin, 1.0):
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(t * fps))
        ok, img = cap.read()
        if not ok:
            continue
        gris = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        brillos.append(float(gris.mean()))
        caras = detector.detectMultiScale(gris, 1.1, 5, minSize=(60, 60))
        ancho = gris.shape[1]
        total += 1
        izq += int(any((x + w / 2) < ancho / 2 for x, y, w, h in caras))
        der += int(any((x + w / 2) >= ancho / 2 for x, y, w, h in caras))
    return {"n": total, "brillo": float(np.mean(brillos)) if brillos else float("nan"),
            "cara_izq": izq / total if total else float("nan"), "cara_der": der / total if total else float("nan")}


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--parte", choices=["completo", "fichas"], default="completo", help="«fichas» comprueba la grabación corta de data/D2_fichas")
    p.add_argument("--video", default=None)
    a = p.parse_args()
    global D2, DURACION_ESPERADA_S
    if a.parte == "fichas":
        D2 = RAIZ / "data" / "D2_fichas"
        DURACION_ESPERADA_S = _duracion_plan_fichas()
    a.video = a.video or str(D2 / "D2_P01_luzN.mp4")
    video = Path(a.video)
    if not video.exists():
        sys.exit(f"No encuentro {video}. Graba primero con scripts/grabar_d2.py.")
    cap = cv2.VideoCapture(str(video))
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    dur = cap.get(cv2.CAP_PROP_FRAME_COUNT) / fps
    ancho, alto = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    avisos: list[str] = []
    print(f"Vídeo {ancho}x{alto} a {fps:.0f} fps, {dur / 60:.1f} min (esperado ≈ {DURACION_ESPERADA_S / 60:.1f} min)")
    if dur < DURACION_ESPERADA_S - 10:
        avisos.append(f"La grabación dura {dur / 60:.1f} min y debería durar ≈ {DURACION_ESPERADA_S / 60:.1f}: se cortó antes de terminar. Repítela entera.")
    marcas = video.with_name(video.stem + "_marcas.csv")
    n_marcas = max(sum(1 for _ in open(marcas, encoding="utf-8")) - 1, 0) if marcas.exists() else 0
    print(f"Marcas de equivocación: {n_marcas}")
    if n_marcas > MAX_MARCAS:
        avisos.append(f"Hiciste {n_marcas} marcas (más de {MAX_MARCAS}): se excluirían demasiadas pautas. Mejor repetir.")
    detector = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
    print(f"\n{'bloque':<20}{'brillo':>8}{'cara izq.':>11}{'cara der.':>11}")
    res = {}
    for nombre, ini, fin in leer_bloques():
        if ini >= dur:
            continue
        r = res[nombre] = analizar_bloque(cap, detector, fps, ini, min(fin, dur))
        print(f"{nombre:<20}{r['brillo']:>8.0f}{r['cara_izq']:>10.0%}{r['cara_der']:>11.0%}")
    cap.release()
    if "B1_reposo" in res and res["B1_reposo"]["cara_izq"] < 0.7:
        avisos.append("En el reposo tu cara se ve en la mitad izquierda menos del 70 % del tiempo: ¿estás fuera de plano o más cerca del centro?")
    if any(r["cara_der"] > 0.1 for k, r in res.items() if k != "B6_luz_baja"):
        avisos.append("Se detecta una cara en la mitad DERECHA en más del 10 % de las imágenes de algún bloque: ¿hay alguien o un reflejo? Debe estar vacía.")
    if "B1_reposo" in res and "B6_luz_baja" in res and res["B6_luz_baja"]["brillo"] > 0.75 * res["B1_reposo"]["brillo"]:
        avisos.append(f"La luz baja (brillo {res['B6_luz_baja']['brillo']:.0f}) no es claramente más oscura que el reposo ({res['B1_reposo']['brillo']:.0f}): "
                      "ese bloque no sirve como «luz baja». Puedes repetirlo entero o declarar el bloque descartado en la memoria.")
    print()
    if avisos:
        print("REVISAR:")
        for m in avisos:
            print(f"  - {m}")
    else:
        print("OK: la grabación pasa los controles básicos. Puedes lanzar E5. (Esto no comprueba que cada gesto esté bien hecho.)")


if __name__ == "__main__":
    main()


