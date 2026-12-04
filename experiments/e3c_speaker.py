"""Aquí planteo E3c, que responde a si el sistema sabe quién ha hablado, con labios, voz y fusión. La pregunta
es, con las órdenes de voz de las partidas reales, qué porcentaje se atribuye al asiento correcto usando solo
los labios, solo el embedding de voz (ECAPA-TDNN) o la fusión de ambos. El criterio es que la fusión sea al
menos igual de buena que cada fuente por separado, medido sobre las mismas órdenes, que son aquellas en que
hay labios y voz, y además se mira qué pasa con la cara tapada, que es cuando solo hay voz disponible.

La verdad de referencia es que la orden de apuesta o de carta la dice quien tiene el turno, ya que si no, el
sistema habría preguntado si lo dice el jugador X. Es una verdad aproximada, porque si alguien habló fuera de
su turno, esa orden cuenta como error de atribución sin serlo del todo. Lo declaro como limitación en la
memoria, y la forma limpia es forzar turnos conocidos en la sesión de grabación.

Los datos son data/sessions/*.jsonl y data/sessions_estudio/*.jsonl. Cada orden de voz con dos asientos genera
un evento interaction.speaker con las puntuaciones de labios y de voz por asiento, que son solo números. Con
menos de 20 órdenes atribuidas, el experimento se salta, ya que no invento cifras.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from bluffjack.runtime.events import T
from bluffjack.storage.session_log import leer_jsonl
from experiments.runner import RAIZ, Contexto, SinDatos, experiment, intervalo_bootstrap

MIN_ORDENES = 20


def cargar_ordenes(carpetas) -> pd.DataFrame:
    """Obtengo una fila por orden atribuida, con las puntuaciones de labios y voz, o None, y el asiento del
    turno, que es la verdad.

    Acepta una carpeta o una lista de carpetas, porque leo las partidas con amigos, en data/sessions, y las
    del estudio con usuarios, en data/sessions_estudio, ya que la atribución de hablante depende del asiento y
    no de quién sea la persona.
    """
    carpetas = [carpetas] if not isinstance(carpetas, (list, tuple)) else carpetas
    filas = []
    for ruta in sorted(r for c in carpetas for r in Path(c).glob("*.jsonl")):
        for d in leer_jsonl(ruta):
            if d.get("type") != T.SPEAKER:
                continue
            v = d.get("value") or {}
            if v.get("turno") is None:
                continue
            lab, voz = v.get("labios"), v.get("voz")
            filas.append({"sesion": ruta.stem, "turno": int(v["turno"]), "fusion": int(v["asiento"]),
                          "labios": None if lab is None else (1 if lab["1"] >= lab["2"] else 2),
                          "voz": None if voz is None else (1 if voz["1"] >= voz["2"] else 2)})
    return pd.DataFrame(filas, columns=["sesion", "turno", "fusion", "labios", "voz"])


def aciertos(df: pd.DataFrame, columna: str) -> np.ndarray:
    return (df[columna] == df["turno"]).to_numpy(float)


def comparar(df: pd.DataFrame) -> dict[str, tuple[float, float, float, int]]:
    """Devuelvo un diccionario con el nombre y, para cada fuente y para el caso de cara tapada, el acierto, el
    intervalo de confianza bajo y alto, y n.
    """
    ambas = df.dropna(subset=["labios", "voz"])
    sin_cara = df[df["labios"].isna() & df["voz"].notna()]
    grupos = {"labios_solo (órdenes con ambas fuentes)": (ambas, "labios"), "voz_solo (órdenes con ambas fuentes)": (ambas, "voz"),
              "fusion (órdenes con ambas fuentes)": (ambas, "fusion"), "cara_tapada: voz/fusión": (sin_cara, "fusion")}
    salida = {}
    for nombre, (sub, col) in grupos.items():
        if len(sub) == 0:
            continue
        a = aciertos(sub, col)
        lo, hi = intervalo_bootstrap(a)
        salida[nombre] = (float(a.mean()), lo, hi, len(a))
    return salida


@experiment("E3c")
def ejecutar(ctx: Contexto) -> None:
    carpetas = [c for c in (RAIZ / "data" / "sessions", RAIZ / "data" / "sessions_estudio") if c.exists()]
    df = cargar_ordenes(carpetas) if carpetas else pd.DataFrame()
    if len(df) < MIN_ORDENES:
        raise SinDatos(f"Hacen falta ≥ {MIN_ORDENES} órdenes de voz atribuidas con 2 asientos en data/sessions/ (hay {len(df)}). "
                       "Juega sesiones EN DIRECTO con micrófono y cámara reales: el modo repetición no genera estas puntuaciones.")
    resultado = comparar(df)
    filas = []
    for nombre, (m, lo, hi, n) in resultado.items():
        ctx.metrica(f"acierto_{nombre}", m, lo, hi, n)
        filas.append({"fuente": nombre, "acierto": m, "IC95_bajo": lo, "IC95_alto": hi, "n": n})
    ctx.tabla("atribucion_hablante", pd.DataFrame(filas))
    claves = [k for k in resultado if k.startswith(("labios", "voz", "fusion"))]
    if len(claves) == 3:
        f = resultado["fusion (órdenes con ambas fuentes)"][0]
        mejor_sola = max(resultado["labios_solo (órdenes con ambas fuentes)"][0], resultado["voz_solo (órdenes con ambas fuentes)"][0])
        ctx.metrica("criterio_fusion_ge_cada_fuente", float(f >= mejor_sola))
    ctx.nota("limitacion", "La verdad es quien tiene el turno; una orden dicha fuera de turno cuenta como error. Pocos hablantes.")
