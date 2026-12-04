"""Aquí grabo D2-mini, es decir, reproduzco el audio de pautas y guardo el vídeo de la cámara sincronizado con
él (sección 6B.2). Abro la cámara por la misma vía que usa el juego, que es OpenCV con DirectShow, con el
mismo índice y la misma resolución, reproduzco data/D2_mini/D2_cues.wav por los altavoces del portátil y
escribo data/D2_mini/D2_P01_luzN.mp4 con los fotogramas colocados en su instante real, medido desde que
empieza el audio. Así el segundo t del vídeo es el segundo t de D2_cues.csv y no hace falta palmada ni
recortar nada a mano. La hora de cada fotograma sale del reloj y no del contador de fotogramas de la cámara,
que en móviles varía.

Además muestro arriba de la ventana el guion en pantalla (guion_d2.py), con la pauta exacta del momento, cómo
hacerla, el texto que hay que leer en bloques de hablar y la cuenta atrás. Ese rótulo solo se dibuja en la
vista previa, y el vídeo que se guarda es la imagen limpia de la cámara. Si te equivocas en una pauta, pulsa
X, que anota el segundo en D2_P01_luzN_marcas.csv, y E5 excluye esa pauta y se cuenta aparte.

Lo hago así porque grabar con la app de cámara del móvil cambiaría la calidad respecto a lo que ve el juego,
ya que iVCam y Camo comprimen, y E5 mediría otra cosa. Esta es una grabación propia, solo del autor, para
medir los detectores, y no es parte del juego, que sigue sin guardar vídeo jamás. El vídeo queda en data/, que
Git ignora.

Se usa desde la carpeta del proyecto, con el entorno activado. Con python scripts/grabar_d2.py --guion se
escribe data/D2_mini/D2_guion.txt, con todo el guion y su minuto, y sale. Con --indice 1 --prueba se hacen 15
s para encuadrar y ver el rótulo, sin audio ni grabación. Con --indice 1 sola se hace la grabación real, de
unos 20 min. Por último, con --archivo prueba.mp4 --sin-audio --segundos 20 se ensaya el propio script sin
cámara.
"""

from __future__ import annotations

import argparse
import csv
import math
import sys
import time
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

RAIZ = Path(__file__).resolve().parents[1]
D2 = RAIZ / "data" / "D2_mini"
sys.path.insert(0, str(Path(__file__).resolve().parent))
from guion_d2 import Segmento, construir_guion, duracion_total, segmento_en, texto_plano  # noqa: E402

TITULO_VENTANA = "D2-mini (Esc para parar, X si te equivocas)"
# Cada valor es el color de fondo y el color del texto en RGB para cada tipo de segmento, y en la luz baja
# atenúo todo para no iluminar la escena.
COLORES = {"espera": ((40, 40, 70), (255, 255, 255)), "aviso": ((190, 115, 0), (255, 255, 255)),
           "pauta": ((0, 125, 60), (255, 255, 255)), "prepara": ((170, 90, 0), (255, 255, 255)), "tarea": ((30, 60, 115), (255, 255, 255)),
           "descanso": ((45, 45, 45), (220, 220, 220)), "fin": ((95, 35, 125), (255, 255, 255))}
COLOR_OSCURO = ((6, 6, 6), (95, 95, 95))
FUENTES = [r"C:\Windows\Fonts\segoeui.ttf", r"C:\Windows\Fonts\arial.ttf"]
FUENTES_NEGRITA = [r"C:\Windows\Fonts\segoeuib.ttf", r"C:\Windows\Fonts\arialbd.ttf"]


def abrir_camara(indice: int, ancho: int, alto: int, fps: int):
    api = cv2.CAP_DSHOW if hasattr(cv2, "CAP_DSHOW") and Path("C:/Windows").exists() else cv2.CAP_ANY
    cap = cv2.VideoCapture(indice, api)
    if not cap.isOpened():
        sys.exit(f"No puedo abrir la cámara {indice}. Ejecuta primero: python scripts/listar_camaras.py")
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, ancho)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, alto)
    cap.set(cv2.CAP_PROP_FPS, fps)
    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    return cap


def dibujar_guia(img: np.ndarray, texto: str) -> np.ndarray:
    """Hago una copia con la línea del medio, de modo que tú estás en la mitad izquierda, que es el asiento 1,
    con la zona del bote y el texto. No se graba.
    """
    v = img.copy()
    h, w = v.shape[:2]
    cv2.line(v, (w // 2, 0), (w // 2, h), (0, 255, 255), 2)
    cv2.rectangle(v, (int(0.30 * w), int(0.80 * h)), (int(0.70 * w), h - 2), (0, 200, 0), 2)
    cv2.putText(v, "ASIENTO 1: ponte en esta mitad", (20, 40), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 255, 255), 2)
    cv2.putText(v, "bote", (int(0.31 * w), int(0.80 * h) - 8), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 200, 0), 2)
    cv2.putText(v, texto, (20, h - 20), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (255, 255, 255), 2)
    return v


@lru_cache(maxsize=32)
def _fuente(tam: int, negrita: bool):
    """Para escribir tildes y la eñe necesito una fuente TrueType, porque las de OpenCV no las dibujan, así
    que uso las de Windows y, si no están, la de Pillow.
    """
    for ruta in (FUENTES_NEGRITA if negrita else FUENTES):
        if Path(ruta).exists():
            return ImageFont.truetype(ruta, tam)
    return ImageFont.load_default(tam)


def _partir(draw: ImageDraw.ImageDraw, texto: str, fuente, ancho_max: int) -> list[str]:
    """Reparto el texto en líneas que caben en ancho_max píxeles, y lo hago por palabras."""
    lineas, actual = [], ""
    for palabra in texto.split():
        prueba = f"{actual} {palabra}".strip()
        if actual and draw.textlength(prueba, font=fuente) > ancho_max:
            lineas.append(actual)
            actual = palabra
        else:
            actual = prueba
    return lineas + [actual] if actual else lineas


def _mmss(t: float) -> str:
    t = max(int(round(t)), 0)
    return f"{t // 60}:{t % 60:02d}"


class Rotulo:
    """Dibujo el guion en pantalla encima de la vista previa, que es solo la vista previa y nunca lo que se
    graba.

    Redibujo el rótulo una vez por segundo o cuando cambia el segmento, y no en cada fotograma, para no gastar
    CPU en la grabación.
    """

    def __init__(self, guion: list[Segmento], ancho: int, alto: int) -> None:
        self.guion, self.ancho, self.alto = guion, ancho, alto
        self.total = duracion_total(guion)
        self._clave: tuple | None = None
        self._banner: np.ndarray | None = None

    def _dibujar(self, seg: Segmento, t: float) -> np.ndarray:
        W, H = self.ancho, self.alto
        fondo, color = COLOR_OSCURO if seg.oscuro else COLORES[seg.modo]
        margen = int(0.02 * W)
        medidor = ImageDraw.Draw(Image.new("RGB", (1, 1)))
        f_peq, f_ayuda = _fuente(int(H * 0.034), False), _fuente(int(H * 0.04), False)
        # el texto largo, como el aviso o la frase a leer, baja de tamaño hasta caber en 3 líneas
        for k in (0.075, 0.062, 0.052, 0.044):
            f_grande = _fuente(int(H * k), True)
            lineas = _partir(medidor, seg.texto, f_grande, W - 2 * margen)
            if len(lineas) <= 3:
                break
        ayuda = _partir(medidor, seg.ayuda, f_ayuda, W - 2 * margen) if seg.ayuda else []
        alto_peq, alto_gr, alto_ay = int(H * 0.034 * 1.35), int(f_grande.size * 1.25), int(H * 0.04 * 1.3)
        alto_banner = margen + alto_peq + len(lineas) * alto_gr + len(ayuda) * alto_ay + alto_peq + margen
        img = Image.new("RGB", (W, alto_banner), fondo)
        d = ImageDraw.Draw(img)
        y = margen // 2
        d.text((margen, y), seg.titulo, font=f_peq, fill=color)
        tiempo = f"{_mmss(t)} / {_mmss(self.total)}"
        d.text((W - margen - d.textlength(tiempo, font=f_peq), y), tiempo, font=f_peq, fill=color)
        y += alto_peq
        for linea in lineas:
            d.text((margen, y), linea, font=f_grande, fill=color)
            y += alto_gr
        for linea in ayuda:
            d.text((margen, y), linea, font=f_ayuda, fill=color)
            y += alto_ay
        pie = seg.progreso
        if seg.t_cuenta is not None:
            resto = math.ceil(seg.t_cuenta - t)
            if seg.modo in ("aviso", "prepara"):
                cuenta = f"{'empieza' if seg.modo == 'aviso' else 'pitido'} en {resto} s"
            else:
                cuenta = f"quedan {_mmss(resto)} de este bloque"
            pie += ("   ·   " if pie else "") + cuenta
        d.text((margen, alto_banner - margen // 2 - alto_peq), pie, font=f_peq, fill=color)
        return cv2.cvtColor(np.asarray(img), cv2.COLOR_RGB2BGR)

    def aplicar(self, vista: np.ndarray, t: float, marca_reciente: bool = False) -> np.ndarray:
        seg = segmento_en(self.guion, t)
        if seg is not None:
            clave = (id(seg), int(t))
            if clave != self._clave:
                self._clave, self._banner = clave, self._dibujar(seg, t)
            alto = min(self._banner.shape[0], vista.shape[0])
            # es opaco, porque con transparencia se colaba el texto de la guía por detrás y se leía peor
            vista[:alto] = self._banner[:alto]
        if marca_reciente:
            cv2.putText(vista, "MARCA GUARDADA (esa pauta se excluira)", (20, vista.shape[0] - 60), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 0, 255), 2)
        return vista


def cargar_guion(parte: str = "completo") -> list[Segmento]:
    """Regenero el plan con la misma semilla que make_cues.py y compruebo que coincide con D2_cues.csv, porque
    si no el texto iría desfasado del audio.
    """
    from make_cues import BLOQUES_FICHAS, planificar_completo

    if parte == "fichas":
        pautas, bloques, avisos = planificar_completo(np.random.default_rng(2027), BLOQUES_FICHAS)
    else:
        pautas, bloques, avisos = planificar_completo(np.random.default_rng(2026))
    ruta = D2 / "D2_cues.csv"
    if not ruta.exists():
        sys.exit(f"Falta {ruta}. Ejecuta antes: python scripts/make_cues.py")
    with open(ruta, encoding="utf-8", newline="") as f:
        leidas = [(round(float(r["t_s"]), 2), r["bloque"], r["pauta"]) for r in csv.DictReader(f)]
    if leidas != [(round(t, 2), b, p) for t, b, p in pautas]:
        sys.exit("D2_cues.csv no coincide con el plan de make_cues.py (¿lo regeneraste con otra semilla?). Ejecuta python scripts/make_cues.py "
                 "y vuelve a probar: así el texto de pantalla y el audio dicen lo mismo.")
    return construir_guion(pautas, bloques, avisos)


def guion_de_prueba() -> list[Segmento]:
    """Son 15 s de demostración del protocolo v2, con aviso, preparación, ya y descanso, para comprobar el
    tamaño y la legibilidad desde donde te sientas.
    """
    ayuda = "Toca la nariz una vez, con calma, y baja la mano a la mesa. Puedes acabar durante el descanso."
    return [Segmento(0, 3, "aviso", "A CONTINUACIÓN · BLOQUE 3 de 8 · MANOS", "Así verás los avisos antes de cada bloque.", t_cuenta=3),
            Segmento(3, 6, "prepara", "BLOQUE 3 de 8 · MANOS", "PREPÁRATE: TOCA LA NARIZ", ayuda, "pauta 1 de 21", 6),
            Segmento(6, 9.5, "pauta", "BLOQUE 3 de 8 · MANOS", "¡YA! TOCA LA NARIZ", ayuda, "pauta 1 de 21", 15),
            Segmento(9.5, 15.5, "descanso", "BLOQUE 3 de 8 · MANOS", "Relájate", "Baja el brazo del todo, manos en la mesa y cara tranquila. Sin prisa.",
                     "pauta 1 de 21 hecha", 15)]

def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--indice", type=int, default=0, help="índice de la cámara (míralo con listar_camaras.py)")
    p.add_argument("--ancho", type=int, default=1280)
    p.add_argument("--alto", type=int, default=720)
    p.add_argument("--fps", type=int, default=30)
    p.add_argument("--prueba", action="store_true", help="solo 15 s de vista previa para encuadrar: no graba ni reproduce")
    p.add_argument("--parte", choices=["completo", "fichas"], default="completo", help="«fichas» = grabación corta solo de empuje de fichas (data/D2_fichas)")
    p.add_argument("--guion", action="store_true", help="escribe data/D2_mini/D2_guion.txt con todo el guion y sale (no usa la cámara)")
    p.add_argument("--archivo", help="en vez de cámara, usa este vídeo (solo para ensayar el script)")
    p.add_argument("--sin-audio", action="store_true")
    p.add_argument("--segundos", type=float, default=None, help="limita la duración (por defecto, toda la grabación)")
    a = p.parse_args()
    global D2
    if a.parte == "fichas":
        D2 = RAIZ / "data" / "D2_fichas"

    if a.guion:
        guion = cargar_guion(a.parte)
        destino = D2 / "D2_guion.txt"
        destino.write_text(texto_plano(guion), encoding="utf-8")
        print(f"Guion de {duracion_total(guion) / 60:.1f} min escrito en {destino}")
        return
    guion = guion_de_prueba() if a.prueba else cargar_guion(a.parte)
    wav = D2 / "D2_cues.wav"
    if not a.prueba and not a.sin_audio and not wav.exists():
        sys.exit(f"Falta {wav}. Ejecuta antes: python scripts/make_cues.py")
    duracion = a.segundos if a.segundos is not None else duracion_total(guion)
    if a.prueba:
        duracion = 15.0

    cap = cv2.VideoCapture(a.archivo) if a.archivo else abrir_camara(a.indice, a.ancho, a.alto, a.fps)
    ok, img = cap.read()
    if not ok:
        sys.exit("La cámara no entrega imágenes.")
    alto, ancho = img.shape[:2]
    print(f"Cámara abierta: {ancho}x{alto}. Duración prevista: {duracion / 60:.1f} min.")
    rotulo = Rotulo(guion, ancho, alto)
    salida = None
    ruta_marcas = None
    if not a.prueba:
        D2.mkdir(parents=True, exist_ok=True)
        destino = D2 / "D2_P01_luzN.mp4"
        if destino.exists():
            sys.exit(f"Ya existe {destino}. Muévelo o renómbralo a mano (y su _marcas.csv): no sobrescribo grabaciones.")
        ruta_marcas = destino.with_name(destino.stem + "_marcas.csv")
        # unas marcas antiguas aplicadas a un vídeo nuevo excluirían pautas que no tocan
        ruta_marcas.unlink(missing_ok=True)
        salida = cv2.VideoWriter(str(destino), cv2.VideoWriter_fourcc(*"mp4v"), float(a.fps), (ancho, alto))
        if not salida.isOpened():
            sys.exit("No puedo crear el archivo de vídeo.")
    cv2.namedWindow(TITULO_VENTANA, cv2.WINDOW_NORMAL)
    cv2.resizeWindow(TITULO_VENTANA, 1100, int(1100 * alto / ancho))
    print("Tienes 5 segundos para colocarte. Esc = parar. X = me equivoqué en una pauta. Empiezo a grabar y a reproducir las pautas...")
    t_fin_espera = time.perf_counter() + (0 if a.archivo else 5.0)
    while time.perf_counter() < t_fin_espera:
        ok, img = cap.read()
        if ok:
            cv2.imshow(TITULO_VENTANA, dibujar_guia(img, f"empiezo en {t_fin_espera - time.perf_counter():.0f} s"))
        if cv2.waitKey(1) == 27:
            sys.exit("Cancelado antes de empezar.")
    if not a.prueba and not a.sin_audio:
        import winsound

        winsound.PlaySound(str(wav), winsound.SND_FILENAME | winsound.SND_ASYNC)
    t0 = time.perf_counter()
    escritos, ultimo = 0, img
    perdidos = 0
    marcas: list[float] = []
    while True:
        t = time.perf_counter() - t0
        if t >= duracion:
            break
        ok, img = cap.read()
        if not ok:
            if a.archivo:
                break
            perdidos += 1
            if perdidos > 90:
                print("La cámara dejó de entregar imágenes: paro aquí.")
                break
            continue
        ultimo = img
        if salida is not None:
            objetivo = int(t * a.fps)            # fotograma de salida que le toca a este instante real
            while escritos <= objetivo:          # si la cámara fue lenta, repito el último fotograma para no desincronizar
                salida.write(img)                # se escribe la imagen limpia, y el rótulo solo va en la vista previa
                escritos += 1
        vista = rotulo.aplicar(dibujar_guia(ultimo, f"{t / 60:4.1f} / {duracion / 60:.1f} min"), t,
                               marca_reciente=bool(marcas) and t - marcas[-1] < 2.0)
        cv2.imshow(TITULO_VENTANA, vista)
        tecla = cv2.waitKey(1) & 0xFF
        if tecla == 27:
            print("Parada manual.")
            break
        if tecla in (ord("x"), ord("X")) and not a.prueba:
            marcas.append(round(t, 2))
            print(f"  marca en t={t:.1f} s")
    if a.prueba or a.archivo is None:
        try:
            import winsound

            winsound.PlaySound(None, winsound.SND_PURGE)
        except Exception:  # noqa: BLE001
            pass
    cap.release()
    if salida is not None:
        salida.release()
        # siempre lo escribo, vacío si no hubo marcas, para que no quede uno viejo
        with open(ruta_marcas, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["t_s"])
            w.writerows([[m] for m in marcas])
        print(f"Grabación terminada: {escritos / a.fps / 60:.1f} min en {D2 / 'D2_P01_luzN.mp4'} ({len(marcas)} marcas de equivocación)")
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()



