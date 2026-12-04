"""Aquí hago un ensayo en directo del empuje de fichas, para comprobar que tu muñeca entra en la zona del bote
antes de grabar D2-mini. Abro la cámara, dibujo la mitad izquierda, que es tu asiento, y el rectángulo del
bote, que es el de vision.pot_zone de settings.yaml, y sigo tu mano con MediaPipe. Mientras la muñeca del
asiento 1 está dentro del rectángulo, este se pone rojo, y al final digo cuántas veces entró. Dura 30 s, y con
Esc se sale antes.

Lo hago así porque en la primera grabación de D2-mini la muñeca llegó a x igual a 0,39 con y de unos 0,73, y
la zona del bote va de 0,30 a 0,70 en x y de 0,80 a 1,00 en y, así que no entró ni un fotograma y el detector
de empuje no pudo medirse. El detector se activa por la muñeca, y no por los dedos ni por las fichas, y solo
lo puedo saber probándolo con tu mano delante de la cámara y no a ojo en la vista previa.

Se usa con python scripts/ensayo_empuje.py --indice 1.
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

# MediaPipe escribe avisos INFO por stderr y PowerShell los pinta en rojo como si fueran errores
os.environ.setdefault("GLOG_minloglevel", "2")
os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")

import cv2

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "src"))

from bluffjack.config import cargar_config  # noqa: E402
from bluffjack.modalities.vision.hand_tracker import HandTracker  # noqa: E402


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--indice", type=int, default=1)
    p.add_argument("--segundos", type=float, default=30.0)
    a = p.parse_args()
    config, _ = cargar_config("cpu")
    x0, y0, x1, y1 = config["vision"]["pot_zone"]
    api = cv2.CAP_DSHOW if hasattr(cv2, "CAP_DSHOW") else cv2.CAP_ANY
    cap = cv2.VideoCapture(a.indice, api)
    if not cap.isOpened():
        sys.exit(f"No puedo abrir la cámara {a.indice} (mira scripts/listar_camaras.py).")
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
    manos = HandTracker(RAIZ / "data" / "models" / "hand_landmarker.task")
    manos.preparar()
    print(f"Empuja fichas hacia el centro como harás en la grabación. El rectángulo se pone ROJO cuando tu muñeca entra. {a.segundos:.0f} s.")
    t0, dentro_antes, entradas, fotogramas_dentro, n_con_mano, xmax, ymed = time.perf_counter(), False, 0, 0, 0, 0.0, []
    while time.perf_counter() - t0 < a.segundos:
        ok, img = cap.read()
        if not ok:
            continue
        h, w = img.shape[:2]
        dentro = False
        for m in manos.procesar(img, time.perf_counter() - t0):
            if m.asiento != 1:
                continue
            mx, my = m.puntos[0, 0] / w, m.puntos[0, 1] / h
            n_con_mano += 1
            xmax = max(xmax, mx)
            ymed.append(my)
            cv2.circle(img, (int(m.puntos[0, 0]), int(m.puntos[0, 1])), 10, (0, 255, 255), -1)
            dentro = dentro or (x0 <= mx <= x1 and y0 <= my <= y1)
        entradas += int(dentro and not dentro_antes)
        fotogramas_dentro += int(dentro)
        dentro_antes = dentro
        cv2.line(img, (w // 2, 0), (w // 2, h), (0, 255, 255), 2)
        cv2.rectangle(img, (int(x0 * w), int(y0 * h)), (int(x1 * w), min(int(y1 * h), h - 2)), (0, 0, 255) if dentro else (0, 200, 0), 4 if dentro else 2)
        cv2.putText(img, f"entradas: {entradas}", (20, 40), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (255, 255, 255), 2)
        cv2.imshow("Ensayo de empuje (Esc para salir)", img)
        if cv2.waitKey(1) == 27:
            break
    cap.release()
    cv2.destroyAllWindows()
    mediana_y = sorted(ymed)[len(ymed) // 2] if ymed else float("nan")
    print(f"\nLa muñeca entró en el bote {entradas} veces ({fotogramas_dentro} fotogramas). x máxima alcanzada: {xmax:.2f}; y mediana: {mediana_y:.2f}.")
    if entradas >= 6:
        print("OK: con esta colocación el empuje se podrá medir. Graba sin mover nada.")
    elif n_con_mano == 0:
        print("No he visto tu mano: comprueba la luz y que la mano está en la mitad izquierda de la imagen.")
    else:
        print("REVISAR: la muñeca no llega a la zona. Acerca la mesa o la silla a la cámara, sube un poco el móvil o empuja más al centro-abajo.")


if __name__ == "__main__":
    main()

