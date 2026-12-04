"""Aquí planteo E5, que responde a si los detectores de gestos detectan bien (D2-mini, con etiquetas
automáticas por pautas). La pregunta es, en la única grabación propia, que es D2-mini, de unos 20 min, solo
yo, siguiendo un audio de pautas, qué precisión y recall tienen los detectores de mano a la cara, eventos
faciales breves, mirada, tragar saliva y empuje de fichas, y cuántos falsos positivos por minuto dan en
reposo, hablando y con luz baja. El criterio de la sección 10.1 es una mano a la cara con F1 de al menos 0,8,
y además miro la separación de empujes seguros y titubeantes, con el AUC de la suavidad SPARC.

Las etiquetas salen solas (sección 6B.2). Cada pauta del audio abre una ventana de 0,3 a 4 s tras el aviso, y
si el detector dispara dentro de ella es un acierto, si no dispara es un fallo, y si dispara fuera de las
ventanas de sus pautas es un falso positivo. Los bloques B1, de reposo, B2, hablando, y B6, de luz baja, no
tienen pautas, así que ahí cualquier disparo es un falso positivo y se da por minuto.

Los datos están en data/D2_mini/. D2_P01_luzN.mp4 se graba con scripts/grabar_d2.py, y el instante 0 del vídeo
es el del audio de pautas. D2_cues.csv tiene t_s, bloque y pauta, y D2_blocks.csv tiene bloque, t_inicio_s y
t_fin_s, y los dos se generan con scripts/make_cues.py. Sin la grabación, se salta.

Lo digo con honestidad, no ajusto ningún umbral con la grabación, ya que uso los valores por defecto del
diseño, y es una sola persona sentada en el asiento 1, que es la mitad izquierda de la imagen, así que no se
puede afirmar que generalice.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from bluffjack.runtime.events import T
from experiments.runner import RAIZ, Contexto, SinDatos, experiment

D2 = RAIZ / "data" / "D2_mini"
# Es la ventana de acierto, en segundos desde el pitido de la pauta, en el protocolo v2, ya que la primera
# grabación usaba de 0,3 a 4,0 desde que empezaba la voz. La fijé antes de grabar la segunda vez y no se
# cambia después de ver resultados, aunque se puede sobrescribir con los parámetros ventana_*_s.
VENTANA_ACIERTO_S = (0.0, 3.5)
BLOQUES_SIN_PAUTAS = ("B1_reposo", "B2_hablando", "B6_luz_baja")

# Cada detector lleva el tipo de evento del bus, las pautas que lo deben activar y las pautas neutras cuyos
# disparos no se cuentan como falsos positivos. Lo corregí tras la primera ejecución, que está en
# results/E5/2026-11-30_145512_nogit, leyendo el código de los detectores y no mirando umbrales. LOOK_CARD
# mide el cabeceo hacia abajo, así que su pauta es "mira la carta con la cabeza baja" y no "coge una carta",
# que es una mano con carta cerca de la cara y el diseño la descarta en la ventana de observación, y esa pauta
# tampoco es de GAZE, que es la mirada esquiva. Además, si el diseño descarta una mano con carta cerca de la
# cara, sus disparos de mano a la cara en esas pautas no son un falso positivo.
DETECTORES = {
    "mano_a_la_cara": (T.ADAPTOR, ["toca la nariz", "toca la boca", "toca el cuello", "tócate el pelo"],
                       ["coge una carta y mírala cerca de la cara"]),
    "mirar_carta": (T.LOOK_CARD, ["mira la carta con la cabeza baja"], []),
    "evento_breve": (T.BRIEF, ["frunce el ceño, rápido", "aprieta los labios, rápido", "sube las cejas, rápido"], []),
    "mirada": (T.GAZE, ["mira al asiento dos", "aparta la mirada a un lado"], []),
    "tragar_saliva": (T.SWALLOW, ["traga saliva"], []),
    "empuje_fichas": (T.PUSH, ["empuja las fichas seguro y directo", "empuja las fichas dudando"], []),
}
# Es lo que usó la primera ejecución, que era el protocolo original, y lo conservo para poder reproducirla con
# protocolo="original".
DETECTORES_ORIGINAL = {
    "mano_a_la_cara": (T.ADAPTOR, ["toca la nariz", "toca la boca", "toca el cuello", "tócate el pelo"], []),
    "mirar_carta": (T.LOOK_CARD, ["coge una carta y mírala cerca de la cara"], []),
    "evento_breve": (T.BRIEF, ["frunce el ceño, rápido", "aprieta los labios, rápido", "sube las cejas, rápido"], []),
    "mirada": (T.GAZE, ["mira al asiento dos", "aparta la mirada a un lado", "mira la carta con la cabeza baja"], []),
    "tragar_saliva": (T.SWALLOW, ["traga saliva"], []),
    "empuje_fichas": (T.PUSH, ["empuja las fichas seguro y directo", "empuja las fichas dudando"], []),
}


def instante_de_inicio(t_publicacion: float, valor) -> float:
    """Los detectores de mano a la cara, eventos breves y mirada publican el evento al terminar el gesto, y
    dur dice cuánto duró.

    Comparar con la ventana de la pauta el instante de publicación penaliza los gestos que duran 2 s más el
    retardo de reacción, ya que en la primera ejecución la mediana de publicación fue 4,9 s tras la pauta, con
    una ventana de 4 s. El instante que corresponde a cuándo hice el gesto es el de inicio, que es la
    publicación menos la duración.
    """
    # en el empuje cuenta la trayectoria más 0,5 s de salida
    if isinstance(valor, dict) and isinstance(valor.get("rasgos"), dict) and "duracion" in valor["rasgos"]:
        return float(t_publicacion - valor["rasgos"]["duracion"] - 0.5)
    dur = valor.get("dur") if isinstance(valor, dict) else None
    return float(t_publicacion - dur) if isinstance(dur, (int, float)) else float(t_publicacion)


def periodos_de_habla(cues: pd.DataFrame, bloques: pd.DataFrame) -> list[tuple[float, float]]:
    """Obtengo los intervalos en los que, según el guion de la grabación, estoy hablando, que son el bloque 2,
    las frases del bloque 6 y "di una palabra corta".

    Para empezar le doy al detector el estado de voz que en la aplicación le da el detector de actividad de
    voz. El vídeo no lleva audio, y sin él el speech gating, que ignora la boca mientras se habla, nunca se
    activaba y la boca disparaba eventos breves sin parar. Es un VAD de oráculo, porque sale del guion y no de
    medir la voz, así que evalúa los detectores suponiendo un VAD perfecto, y el VAD real se mide aparte, en
    E3. Lo declaro como limitación.
    """
    def bloque(nombre: str) -> tuple[float, float]:
        f = bloques[bloques["bloque"] == nombre]
        return (float(f["t_inicio_s"].iloc[0]), float(f["t_fin_s"].iloc[0])) if not f.empty else (0.0, 0.0)

    periodos = [bloque("B2_hablando")]
    ini6, _ = bloque("B6_luz_baja")
    try:
        import sys

        sys.path.insert(0, str(RAIZ / "scripts"))
        from guion_d2 import DURACION_FRASE_B6_S, FRASES_B6

        periodos += [(ini6 + off, ini6 + off + DURACION_FRASE_B6_S) for off, _ in FRASES_B6] if ini6 else []
    except ImportError:
        pass
    periodos += [(float(t), float(t) + 2.5) for t in cues.loc[cues["pauta"] == "di una palabra corta", "t_s"]]
    return periodos


def evaluar_eventos(cues: pd.DataFrame, disparos: list[float], pautas: list[str]) -> dict[str, float]:
    """Comparo los instantes de disparo con las ventanas de las pautas indicadas y cuento aciertos, fallos y
    falsos positivos.

    Un falso positivo es cualquier disparo fuera de todas las ventanas de esas pautas, en cualquier bloque.
    """
    t_cues = cues.loc[cues["pauta"].isin(pautas), "t_s"].to_numpy(float)
    ventanas = [(t + VENTANA_ACIERTO_S[0], t + VENTANA_ACIERTO_S[1]) for t in t_cues]
    disparos = np.asarray(disparos, dtype=float)
    aciertos = sum(1 for a, b in ventanas if np.any((disparos >= a) & (disparos <= b)))
    dentro = np.zeros(len(disparos), dtype=bool)
    for a, b in ventanas:
        dentro |= (disparos >= a) & (disparos <= b)
    fp = int((~dentro).sum())
    precision = aciertos / (aciertos + fp) if (aciertos + fp) else 0.0
    recall = aciertos / len(ventanas) if ventanas else 0.0
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0
    return {"aciertos": aciertos, "pautas": len(ventanas), "falsos_positivos": fp, "precision": precision, "recall": recall, "f1": f1}


# una marca de "me equivoqué", que es la tecla X al grabar, excluye la pauta que la precede por poco
MARCA_ANTES_S, MARCA_DESPUES_S = 3.5, 7.0


def excluir_pautas_marcadas(cues: pd.DataFrame, marcas: list[float]) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Quito las pautas que el propio autor marcó como mal hechas al grabar, y devuelvo las pautas válidas y
    las excluidas.

    Para empezar aplico un criterio fijado antes de ver ningún resultado y que no depende de lo que detecte el
    sistema, de modo que una pauta se excluye si hay una marca entre 3,5 s antes del pitido, que es el inicio
    de la preparación, y 7 s después. Así una equivocación mía, como hacer otro gesto o reírme, no cuenta como
    fallo del detector, pero el número de pautas excluidas se informa siempre.
    """
    m = np.asarray(marcas, dtype=float)
    if m.size == 0:
        return cues, cues.iloc[0:0]
    t = cues["t_s"].to_numpy(float)
    malas = np.array([bool(np.any((m >= ti - MARCA_ANTES_S) & (m <= ti + MARCA_DESPUES_S))) for ti in t])
    return cues[~malas].reset_index(drop=True), cues[malas].reset_index(drop=True)


def quitar_disparos_en_pautas(disparos: list[float], excluidas: pd.DataFrame) -> list[float]:
    """Quito los disparos que caen en la ventana de una pauta excluida, para que no cuenten como falsos
    positivos.
    """
    if excluidas.empty:
        return list(disparos)
    ventanas = [(t + VENTANA_ACIERTO_S[0], t + MARCA_DESPUES_S) for t in excluidas["t_s"].to_numpy(float)]
    return [d for d in disparos if not any(a <= d <= b for a, b in ventanas)]


def quitar_disparos_en_bloques_neutros(disparos: list[float], bloques: pd.DataFrame, prefijo: str = "B9", margen_fin_s: float = 1.0) -> list[float]:
    """Quito los disparos que caen en bloques neutros, que son los que empiezan por el prefijo, por ejemplo
    B9a_recoger, que es recoger las fichas del bote.

    Está declarado en el plan de grabación antes de grabar, porque ahí la mano tiene que entrar en la zona del
    bote y no es ni un empuje ni un falso positivo del detector. Se alarga margen_fin_s porque el evento de
    empuje se publica 0,5 s después de que la muñeca salga.
    """
    neutros = bloques[bloques["bloque"].astype(str).str.startswith(prefijo)]
    ventanas = [(float(r.t_inicio_s), float(r.t_fin_s) + margen_fin_s) for r in neutros.itertuples()]
    return [d for d in disparos if not any(a <= d <= b for a, b in ventanas)]


def falsos_por_minuto(bloques: pd.DataFrame, disparos: list[float], nombre_bloque: str) -> tuple[float, float]:
    """Calculo los disparos por minuto dentro de un bloque sin pautas, en el que todo disparo es un falso
    positivo, y devuelvo los falsos por minuto y los minutos.
    """
    fila = bloques[bloques["bloque"] == nombre_bloque]
    if fila.empty:
        return float("nan"), 0.0
    a, b = float(fila["t_inicio_s"].iloc[0]), float(fila["t_fin_s"].iloc[0])
    d = np.asarray(disparos, dtype=float)
    return float(((d >= a) & (d <= b)).sum() / max((b - a) / 60.0, 1e-9)), (b - a) / 60.0


RASGOS_EMPUJE = ("duracion", "vel_max", "submov", "sparc", "pausa", "retrocede")


def auc_exploratorio_por_rasgo(cues: pd.DataFrame, empujes: list[tuple[float, dict]], bloques: pd.DataFrame,
                               n_bootstrap: int = 2000) -> pd.DataFrame | None:
    """Este análisis es exploratorio. Calculo el AUC de cada rasgo del empuje para separar "dudando", que es
    1, de "seguro y directo", que es 0, con un intervalo bootstrap al 95 %.

    Para empezar emparejo cada pauta con el primer empuje cuyo inicio, que es la publicación menos la duración
    menos 0,5 s, cae en la ventana de acierto, con la misma regla que los aciertos, y descarto los empujes de
    los tramos neutros de recoger. El AUC oficial de este experimento usa solo la suavidad (SPARC) y empareja
    por instante de publicación sin excluir los tramos neutros, y lo conservo, pero al mirar los datos vi que
    no cubría la medida más obvia de lo que se pide, que es que el que duda tarda más. Como compruebo seis
    rasgos a la vez, un AUC alto puede salir por casualidad, así que es un análisis post hoc y no sustituye al
    declarado de antemano.

    El parámetro empujes lleva t_publicacion y rasgos, y devuelvo None si hay menos de 3 empujes emparejados
    de cada tipo.
    """
    from sklearn.metrics import roc_auc_score

    neutros = bloques[bloques["bloque"].astype(str).str.startswith("B9")]
    zonas_neutras = [(float(r.t_inicio_s), float(r.t_fin_s) + 1.0) for r in neutros.itertuples()]
    validos = [(t, r) for t, r in empujes if r and "duracion" in r and not any(a <= t <= b for a, b in zonas_neutras)]
    filas = []
    for pauta, t_pitido in zip(cues["pauta"], cues["t_s"], strict=True):
        if not str(pauta).startswith("empuja"):
            continue
        cand = sorted(((t - r["duracion"] - 0.5, r) for t, r in validos
                       if t_pitido + VENTANA_ACIERTO_S[0] <= t - r["duracion"] - 0.5 <= t_pitido + VENTANA_ACIERTO_S[1]), key=lambda x: x[0])
        if cand:
            filas.append({**cand[0][1], "dudando": int("dudando" in str(pauta))})
    df = pd.DataFrame(filas)
    if df.empty or df["dudando"].sum() < 3 or (1 - df["dudando"]).sum() < 3:
        return None
    rng = np.random.default_rng(0)
    salida = []
    for k in RASGOS_EMPUJE:
        auc = float(roc_auc_score(df["dudando"], df[k]))
        remuestras = []
        for _ in range(n_bootstrap):
            i = rng.integers(0, len(df), len(df))
            b = df.iloc[i]
            if b["dudando"].nunique() == 2:
                remuestras.append(roc_auc_score(b["dudando"], b[k]))
        lo, hi = np.percentile(remuestras, [2.5, 97.5]) if remuestras else (float("nan"), float("nan"))
        salida.append({"rasgo": k, "auc_dudando": round(auc, 3), "ic95_inf": round(float(lo), 3), "ic95_sup": round(float(hi), 3),
                       "n_dudando": int(df["dudando"].sum()), "n_seguro": int((1 - df["dudando"]).sum()),
                       "media_dudando": round(float(df.loc[df["dudando"] == 1, k].mean()), 3),
                       "media_seguro": round(float(df.loc[df["dudando"] == 0, k].mean()), 3)})
    return pd.DataFrame(salida)


def auc_empuje(cues: pd.DataFrame, empujes: list[tuple[float, float]]) -> tuple[float, int, int] | None:
    """Calculo el AUC para separar empujes titubeantes de seguros con menos SPARC. El parámetro empujes es una
    lista de t y sparc, y devuelvo None si hay pocos.
    """
    from sklearn.metrics import roc_auc_score

    pos, neg = [], []
    for pauta, lista in (("empuja las fichas dudando", pos), ("empuja las fichas seguro y directo", neg)):
        for t in cues.loc[cues["pauta"] == pauta, "t_s"].to_numpy(float):
            candidatos = [s for (te, s) in empujes if t + VENTANA_ACIERTO_S[0] <= te <= t + 6.0]
            if candidatos:
                lista.append(-candidatos[0])
    if len(pos) < 3 or len(neg) < 3:
        return None
    return float(roc_auc_score([1] * len(pos) + [0] * len(neg), pos + neg)), len(pos), len(neg)


@experiment("E5", parametros={"carpeta": str(D2), "protocolo": "corregido", "ventana_inicio_s": 0.0, "ventana_fin_s": 3.5, "solo": None})
def ejecutar(ctx: Contexto) -> None:
    global VENTANA_ACIERTO_S
    VENTANA_ACIERTO_S = (float(ctx.parametros["ventana_inicio_s"]), float(ctx.parametros["ventana_fin_s"]))
    ctx.nota("ventana_de_acierto_s", f"{VENTANA_ACIERTO_S[0]}-{VENTANA_ACIERTO_S[1]} s desde el instante t_s del CSV")
    carpeta = Path(ctx.parametros["carpeta"])
    video, f_cues, f_bloques = carpeta / "D2_P01_luzN.mp4", carpeta / "D2_cues.csv", carpeta / "D2_blocks.csv"
    if not (video.exists() and f_cues.exists() and f_bloques.exists()):
        raise SinDatos(f"Falta la grabación D2-mini ({video.name}, {f_cues.name} y {f_bloques.name} en {carpeta}). Se graba una vez "
                       "(~20 min) con python scripts/grabar_d2.py, que reproduce el audio de pautas de scripts/make_cues.py y sincroniza el vídeo solo.")
    import cv2

    from bluffjack.config import cargar_config
    from bluffjack.inference.baseline import LineaBase
    from bluffjack.inference.quality import MonitorCalidad
    from bluffjack.modalities.capture.video_source import ReplaySource
    from bluffjack.modalities.vision.pipeline import VisionComponent
    from bluffjack.modalities.vision.speaker_lips import ActividadLabios
    from bluffjack.runtime.bus import Bus

    cues, bloques = pd.read_csv(f_cues), pd.read_csv(f_bloques)
    # lo escribe grabar_d2.py con la tecla X, y si no existe es que no hubo marcas
    f_marcas = video.with_name(video.stem + "_marcas.csv")
    marcas = pd.read_csv(f_marcas)["t_s"].astype(float).tolist() if f_marcas.exists() else []
    cues, cues_excluidas = excluir_pautas_marcadas(cues, marcas)
    ctx.metrica("pautas_excluidas_por_error_del_autor", len(cues_excluidas), n=len(cues) + len(cues_excluidas))
    cap = cv2.VideoCapture(str(video))
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    ancho, alto = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    config, _ = cargar_config("cpu")
    # las coordenadas de la muñeca se normalizan con esto
    config["capture"]["width"], config["capture"]["height"] = ancho, alto
    corregido = ctx.parametros["protocolo"] != "original"
    detectores = DETECTORES if corregido else DETECTORES_ORIGINAL
    # por ejemplo la grabación corta de fichas solo evalúa el detector de empuje
    if ctx.parametros["solo"]:
        detectores = {k: v for k, v in detectores.items() if k in ctx.parametros["solo"]}
    habla = periodos_de_habla(cues, bloques) if corregido else []
    ctx.nota("protocolo", "corregido: gestos comparados por su instante de INICIO, pautas asignadas según el código de cada detector, "
                          "estado de voz tomado del guion (VAD de oráculo) y detector de tragar saliva conectado al pipeline."
             if corregido else "original (primera ejecución): instante de publicación, asignación inicial de pautas, sin estado de voz.")
    bus, base = Bus(), LineaBase()
    disparos: dict[str, list[float]] = {k: [] for k in detectores}
    # instante de publicación, como lo medía la primera ejecución
    publicados: dict[str, list[float]] = {k: [] for k in detectores}
    empujes: list[tuple[float, float]] = []
    for nombre, (tipo, _, _) in detectores.items():
        bus.suscribir(tipo, lambda e, n=nombre: (publicados[n].append(e.t_start),
                                                 disparos[n].append(instante_de_inicio(e.t_start, e.value) if corregido else e.t_start)))
    empujes_valor: list[tuple[float, dict]] = []
    bus.suscribir(T.PUSH, lambda e: empujes.append(
        (e.t_start, float(((e.value or {}).get("rasgos") or {}).get("sparc", np.nan)))))
    bus.suscribir(T.PUSH, lambda e: empujes_valor.append((e.t_start, dict((e.value or {}).get("rasgos") or {}))))
    vision = VisionComponent(bus, config, ReplaySource(bus, config), ActividadLabios(), MonitorCalidad(bus), base,
                             sin_biometria={1: False, 2: True})
    vision.preparar()
    t_fin_reposo = float(bloques.loc[bloques["bloque"] == "B1_reposo", "t_fin_s"].iloc[0])
    vision.iniciar_calibracion(1)
    n, calibrado = 0, False
    print(f"Vídeo {ancho}x{alto} a {fps:.1f} fps; la línea base se calibra con el bloque de reposo (hasta {t_fin_reposo:.0f} s)")
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        t = n / fps
        if not calibrado and t >= t_fin_reposo:
            vision.terminar_calibracion(1, t)
            calibrado = True
        # estado de voz según el guion, y solo en el protocolo corregido
        vision._voz_activa = any(a <= t <= b for a, b in habla)
        vision.procesar_fotograma(frame, t, fps)
        bus.procesar_pendientes()
        n += 1
        if n % 3000 == 0:
            print(f"  {n / fps / 60:.1f} min procesados")
    cap.release()
    for nombre, (_, _, neutras) in detectores.items():
        # pautas que el diseño descarta a propósito, y sus disparos no son falsos positivos
        neutras_df = cues[cues["pauta"].isin(neutras)]
        for lista in (disparos, publicados):
            lista[nombre] = quitar_disparos_en_bloques_neutros(
                quitar_disparos_en_pautas(quitar_disparos_en_pautas(lista[nombre], cues_excluidas), neutras_df), bloques)
    filas = []
    for nombre, (_, pautas, _) in detectores.items():
        r = evaluar_eventos(cues, disparos[nombre], pautas)
        for k, v in r.items():
            ctx.metrica(f"{nombre}_{k}", v)
        # es la medida de la primera ejecución, para ver cuánto cambió
        if corregido:
            ctx.metrica(f"{nombre}_f1_por_publicacion", evaluar_eventos(cues, publicados[nombre], pautas)["f1"])
        filas.append({"detector": nombre, **r})
    ctx.tabla("detectores", pd.DataFrame(filas))
    # Aquí calculo los falsos positivos por minuto en los bloques sin pautas, para todos los detectores.
    filas_fp = []
    for bloque in BLOQUES_SIN_PAUTAS:
        for nombre in detectores:
            fpm, minutos = falsos_por_minuto(bloques, disparos[nombre], bloque)
            if minutos > 0:
                ctx.metrica(f"fp_por_min_{nombre}_{bloque}", fpm)
                filas_fp.append({"bloque": bloque, "detector": nombre, "minutos": round(minutos, 1), "fp_por_min": round(fpm, 2)})
    ctx.tabla("falsos_positivos_por_minuto", pd.DataFrame(filas_fp))
    res = auc_empuje(cues, [e for e in empujes if not np.isnan(e[1])])
    if res is None:
        ctx.nota("auc_empuje", "Pocos empujes detectados en las ventanas de las pautas para calcular el AUC seguro/titubeante.")
    else:
        auc, n_dudando, n_seguro = res
        ctx.metrica("auc_empuje_seguro_vs_titubeante", auc, n=n_dudando + n_seguro)
    explor = auc_exploratorio_por_rasgo(cues, empujes_valor, bloques) if "empuje_fichas" in detectores else None
    if explor is not None:
        ctx.tabla("auc_exploratorio_por_rasgo", explor)
        for r in explor.itertuples():
            ctx.metrica(f"auc_exploratorio_{r.rasgo}", r.auc_dudando, n=r.n_dudando + r.n_seguro)
        ctx.nota("exploratorio", "AUC por rasgo POST HOC (6 rasgos a la vez, puede haber casualidades); el AUC declarado de antemano es el de SPARC.")
    if "mano_a_la_cara" in detectores:
        ctx.metrica("criterio_mano_a_la_cara_f1_ge_0_8", float(ctx.metricas.get("mano_a_la_cara_f1", {}).get("valor", 0) >= 0.8))
    ctx.nota("limitacion", "Una sola persona (el autor), sin ajustar umbrales: no se puede afirmar que generalicen.")


