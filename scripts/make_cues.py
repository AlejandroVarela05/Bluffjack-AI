"""Aquí genero el audio de pautas de D2-mini y sus listas de tiempos, D2_cues.csv y D2_blocks.csv (secciones
6B.2 y 18.11). Cada pauta, como "toca la nariz" o "frunce el ceño, rápido", se sintetiza con Piper, y un
programa las coloca en el orden y con los silencios de la tabla de bloques, con orden aleatorio dentro de cada
bloque y unos 10 s por pauta. En el protocolo v2 la voz dice la pauta, 3 s después suena un pitido, que es el
"ya", y de ahí cuenta la ventana de acierto. Escribo tres archivos. El primero es D2_cues.csv, con t_s, bloque
y pauta, que da el segundo exacto del pitido de cada pauta, ya que la voz suena T_PREP_S igual a 3 s antes. El
segundo es D2_blocks.csv, con bloque, t_inicio_s y t_fin_s, que dice dónde empieza y acaba cada bloque, porque
los de reposo, hablando y luz baja no tienen pautas y, sin estos límites, E5 no sabría en qué minutos medir
los falsos positivos. El tercero es D2_cues.wav, para reproducirlo desde el portátil mientras grabo el vídeo
con el iPhone, que empieza con un pitido en t igual a 1 s, donde se da la palmada que sincroniza vídeo y
audio, y antes de cada bloque una voz lo anuncia y explica qué hacer.

Lo hago así para que las etiquetas salgan solas de los tiempos de las pautas, sin anotar nada a mano. Cada
pauta abre una ventana de 0 a 3,5 s desde el pitido, y si el detector dispara dentro es un acierto, si no es
un fallo, y si dispara fuera es un falso positivo (E5). Se graba una vez, solo yo, y por eso no hacen falta
hojas de consentimiento.

Si no está la voz de Piper, genero solo los CSV y aviso, para poder revisar el guion de tiempos. Se usa con
python scripts/make_cues.py.
"""

from __future__ import annotations

import csv
import sys
import wave
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from guion_d2 import T_PREP_S  # noqa: E402

RAIZ = Path(__file__).resolve().parents[1]
DESTINO = RAIZ / "data" / "D2_mini"
RATE = 16000
T_PITIDO_S = 1.0           # instante del pitido, que también es el de la palmada, respecto al inicio del audio
T_PRIMER_AVISO_S = 3.0     # el primer anuncio de bloque empieza aquí
# segundos entre el pitido de una pauta y el aviso de la siguiente, y es aleatorio
PERIODO_DESPUES_DEL_PITIDO_S = (6.5, 8.5)

# Cada bloque tiene el nombre, la duración mínima en segundos y las pautas con su número de repeticiones. En
# el protocolo v2 hay menos repeticiones pero con mucho más tiempo por pauta, unos 10 s, que son 3 s de
# preparación, el pitido, 3,5 s de ventana y el descanso, porque con 5 a 8 s la primera grabación fue muy
# difícil de seguir.
BLOQUES = [
    ("B1_reposo", 60, []),
    ("B2_hablando", 60, []),
    ("B3_manos", 200, [("toca la nariz", 5), ("toca la boca", 5), ("toca el cuello", 5), ("tócate el pelo", 3),
                       ("coge una carta y mírala cerca de la cara", 3)]),
    ("B4_gestos_breves", 150, [("frunce el ceño, rápido", 5), ("aprieta los labios, rápido", 5), ("sube las cejas, rápido", 5)]),
    ("B5_mirada", 180, [("mira al asiento dos", 6), ("aparta la mirada a un lado", 6), ("mira la carta con la cabeza baja", 6)]),
    ("B6_luz_baja", 180, []),
    ("B7_tragar", 160, [("traga saliva", 8), ("asiente con la cabeza", 4), ("di una palabra corta", 4)]),
    ("B8_empujar_fichas", 130, [("empuja las fichas seguro y directo", 6), ("empuja las fichas dudando", 6)]),
]

# Esta es una grabación corta solo de empuje de fichas, la parte de fichas, que hice después de ver que en la
# grabación completa la muñeca no llegaba a la zona del bote. Es el mismo tipo de pauta, con las mismas
# ventanas y los mismos umbrales, y solo cambia que hay más empujes y que antes se comprueba con
# ensayo_empuje.py que la mano entra. La versión 2, ya que la primera, de 16 empujes, se archivó en
# data/D2_fichas_intento1, tiene 4 tandas de 6 empujes, con 3 "seguro y directo" y 3 "dudando" mezclados, con
# una ficha por empuje y, entre tandas, un tramo neutro, B9_recoger, para recoger las fichas del bote. En la
# primera versión recoger las fichas metía la mano en la zona y generaba un segundo evento de empuje por
# pauta, que eran falsos positivos de mi protocolo, y ahora ese tramo está declarado de antemano y E5 no
# cuenta como falsos positivos los eventos que caen dentro de él.
_TANDA = [("empuja las fichas seguro y directo", 3), ("empuja las fichas dudando", 3)]
BLOQUES_FICHAS = [
    ("B1_reposo", 60, []),
    ("B8a_empujar_fichas", 60, _TANDA), ("B9a_recoger", 30, []),
    ("B8b_empujar_fichas", 60, _TANDA), ("B9b_recoger", 30, []),
    ("B8c_empujar_fichas", 60, _TANDA), ("B9c_recoger", 30, []),
    ("B8d_empujar_fichas", 60, _TANDA), ("B9d_recoger", 30, []),
]

# Aquí dejo lo que dice la voz antes de cada bloque y cuántos segundos de margen hay hasta que empieza, que
# son más si hay que tocar la luz.
ANUNCIOS = {
    "B1_reposo": ("Bloque uno, reposo. Quédate quieto, mirando a la pantalla, sin hablar. Un minuto.", 12.0),
    "B2_hablando": ("Bloque dos, hablando. Lee en voz alta el texto de la pantalla. Un minuto.", 12.0),
    "B3_manos": ("Bloque tres, manos. Te digo qué viene; cuando suene el pitido, hazlo con calma y baja la mano del todo.", 12.0),
    "B4_gestos_breves": ("Bloque cuatro, gestos de la cara. Cuando suene el pitido, haz el gesto.", 12.0),
    "B5_mirada": ("Bloque cinco, mirada. Cuando suene el pitido, mira donde te diga y vuelve a la pantalla.", 12.0),
    "B6_luz_baja": ("Bloque seis, luz baja. Baja ahora la luz de la habitación. Después quédate quieto y lee en voz alta las frases que salgan. "
                    "Tres minutos.", 30.0),
    "B7_tragar": ("Bloque siete. Sube otra vez la luz de la habitación. Después, cuando suene el pitido, haz lo que te diga.", 30.0),
    "B8_empujar_fichas": ("Bloque ocho, fichas. Cuando suene el pitido, empuja las fichas hasta que tu mano entre en el rectángulo verde.", 12.0),
}
# Esta es la parte de fichas de la v2, con una ficha por empuje y, tras cada tanda, un tramo para recoger las
# fichas del bote.
for _i, _n in enumerate(("uno", "dos", "tres", "cuatro")):
    _l = "abcd"[_i]
    ANUNCIOS[f"B8{_l}_empujar_fichas"] = (f"Empujes, tanda {_n}. Cuando suene el pitido, desliza una ficha hasta el bote, como te diga la voz. "
                                          "Después saca la mano del rectángulo.", 9.0)
    ANUNCIOS[f"B9{_l}_recoger"] = ("Ahora recoge las fichas del bote. Treinta segundos." if _l != "d"
                                   else "Última pausa: recoge las fichas del bote. Treinta segundos.", 6.0)

def planificar_completo(rng: np.random.Generator, bloques_plan: list | None = None) -> tuple[list[tuple[float, str, str]], list[tuple[str, float, float]],
                                                           list[tuple[float, str]]]:
    """Devuelvo las pautas, los bloques y los avisos.

    Las pautas llevan t_s, bloque y pauta, en orden aleatorio dentro de cada bloque y con 5 a 8 s entre
    avisos. Los bloques llevan el bloque, t_inicio y t_fin, y cada bloque dura al menos lo que dice la tabla.
    Los avisos llevan t_s y el texto, que es el anuncio hablado que precede a cada bloque, y el del fin.
    """
    filas, bloques, avisos = [], [], []
    t = T_PRIMER_AVISO_S
    for bloque, duracion, pautas in (BLOQUES if bloques_plan is None else bloques_plan):
        texto, margen = ANUNCIOS[bloque]
        avisos.append((round(t, 2), texto))
        t += margen
        inicio = t
        lista = [p for p, n in pautas for _ in range(n)]
        rng.shuffle(lista)
        for pauta in lista:
            filas.append((round(t + T_PREP_S, 2), bloque, pauta))      # el t_s es el del pitido, tras la preparación
            t += T_PREP_S + rng.uniform(*PERIODO_DESPUES_DEL_PITIDO_S)
        t = max(t, inicio + duracion)
        bloques.append((bloque, round(inicio, 2), round(t, 2)))
        t += 1.0
    avisos.append((round(t, 2), "Fin de la grabación. Gracias."))
    return filas, bloques, avisos


def planificar(rng: np.random.Generator) -> list[tuple[float, str, str]]:
    """Devuelvo solo las pautas, con t_s, bloque y pauta."""
    return planificar_completo(rng)[0]


def _escribir_csv(ruta: Path, cabecera: list[str], filas: list) -> None:
    with open(ruta, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(cabecera)
        w.writerows(filas)


def main(parte: str = "completo") -> None:
    destino = DESTINO if parte == "completo" else RAIZ / "data" / "D2_fichas"
    plan = BLOQUES if parte == "completo" else BLOQUES_FICHAS
    destino.mkdir(parents=True, exist_ok=True)
    filas, bloques, avisos = planificar_completo(np.random.default_rng(2026 if parte == "completo" else 2027), plan)
    _escribir_csv(destino / "D2_cues.csv", ["t_s", "bloque", "pauta"], filas)
    _escribir_csv(destino / "D2_blocks.csv", ["bloque", "t_inicio_s", "t_fin_s"], bloques)
    duracion = avisos[-1][0] + 5
    print(f"{len(filas)} pautas y {len(bloques)} bloques en {destino} (duración ~{duracion / 60:.1f} min)")
    try:
        import sys

        sys.path.insert(0, str(RAIZ / "scripts"))
        from piper import PiperVoice

        from make_synthetic_commands import sintetizar

        voz = PiperVoice.load(str(RAIZ / "data" / "models" / "es_ES-voice.onnx"))
    except Exception as exc:  # noqa: BLE001
        print(f"No genero el audio (falta la voz de Piper: {exc}). Ejecuta scripts/download_models.py y vuelve a lanzar.")
        return
    total = np.zeros(int(duracion * RATE), dtype=np.float32)

    def colocar(t: float, audio: np.ndarray) -> None:
        i = int(t * RATE)
        n = min(len(audio), len(total) - i)
        total[i: i + n] += audio[:n]

    # Hago el pitido de sincronización, de 1 kHz y 0,2 s, y aquí se da la palmada.
    tt = np.arange(int(0.2 * RATE)) / RATE
    colocar(T_PITIDO_S, (0.6 * np.sin(2 * np.pi * 1000 * tt)).astype(np.float32))
    cache: dict[str, np.ndarray] = {}
    tt_ya = np.arange(int(0.18 * RATE)) / RATE
    ya = (0.7 * np.sin(2 * np.pi * 1500 * tt_ya)).astype(np.float32)       # el pitido del ya es más agudo que el del inicio
    for t, _, pauta in filas:
        colocar(t - T_PREP_S, cache.setdefault(pauta, sintetizar(voz, pauta, 1.0)))   # la voz dice qué viene
        colocar(t, ya)                                                                   # y el pitido dice cuándo
    huecos = {a: m for a, (_, m) in zip((a for a, _ in avisos[:-1]), (ANUNCIOS[b] for b, _, _ in plan), strict=True)}
    for t, texto in avisos:
        audio = sintetizar(voz, texto, 1.0)
        colocar(t, audio)
        if t in huecos and len(audio) / RATE > huecos[t] - 0.5:
            print(f"AVISO: el anuncio de t={t} dura {len(audio) / RATE:.1f} s y el margen es {huecos[t]} s: acórtalo.")
    with wave.open(str(destino / "D2_cues.wav"), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(RATE)
        w.writeframes((np.clip(total, -1, 1) * 32767).astype(np.int16).tobytes())
    print(f"Audio de pautas en {destino / 'D2_cues.wav'}")


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--parte", choices=["completo", "fichas"], default="completo", help="«fichas» = grabación corta solo de empuje de fichas (data/D2_fichas)")
    main(ap.parse_args().parte)




