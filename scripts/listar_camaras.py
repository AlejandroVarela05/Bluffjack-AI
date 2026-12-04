"""Aquí listo las cámaras que ve Windows y guardo una foto de cada una, para saber cuál es el iPhone, con
iVCam o Camo, y cuál es la webcam.

Se usa con python scripts/listar_camaras.py. Pruebo los índices de 0 a 5, abro cada cámara un instante, hago
una foto y la guardo en data/camaras/camara_N.jpg, que es una carpeta ignorada por Git. Después hay que abrir
las fotos, y la que muestra la imagen del móvil da el valor de capture.device_index en config/settings.yaml.
Cuando se termine se puede borrar la carpeta data/camaras si no se quieren conservar las fotos.
"""

from __future__ import annotations

from pathlib import Path

import cv2

RAIZ = Path(__file__).resolve().parents[1]


def main() -> None:
    destino = RAIZ / "data" / "camaras"
    destino.mkdir(parents=True, exist_ok=True)
    api = cv2.CAP_DSHOW if hasattr(cv2, "CAP_DSHOW") and Path("C:/Windows").exists() else cv2.CAP_ANY
    encontradas = 0
    for i in range(6):
        cap = cv2.VideoCapture(i, api)
        if not cap.isOpened():
            print(f"índice {i}: no hay cámara")
            cap.release()
            continue
        # las primeras imágenes suelen salir negras mientras se ajusta la exposición
        for _ in range(10):
            ok, img = cap.read()
        if ok and img is not None:
            ruta = destino / f"camara_{i}.jpg"
            cv2.imwrite(str(ruta), img)
            print(f"índice {i}: cámara de {img.shape[1]}x{img.shape[0]} → foto en {ruta}")
            encontradas += 1
        else:
            print(f"índice {i}: se abre pero no entrega imagen (¿la app del móvil está en marcha y conectada?)")
        cap.release()
    if not encontradas:
        print("No he encontrado ninguna cámara con imagen. Abre iVCam/Camo en el PC y en el móvil y vuelve a ejecutar.")


if __name__ == "__main__":
    main()
