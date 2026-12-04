"""Aquí planteo E6, que responde a si las señales predicen algo (ablación por bloques, con validación dejando
un jugador fuera). La pregunta es, usando las partidas reales etiquetadas en el showdown, si las señales
biométricas aportan información sobre si una decisión fue engañosa más allá del contexto de juego. Lo comparo,
con validación dejando un jugador fuera (LOPO), con varias cosas. La primera es el azar, con un AUC de 0,5. La
segunda es el modelo tonto que solo usa el contexto de juego, que es la referencia a batir, y si las señales
biométricas no le añaden nada, se dice. La tercera es cada bloque, que son cara, manos y empuje, cuello, voz y
habla, y embedding, sumado al contexto de juego, que es la ablación. La cuarta es el modelo completo sin y con
embedding. Las métricas son el AUC con intervalo bootstrap, el Brier, un test de permutación, con 1000
permutaciones, del modelo completo y la curva de calibración. No fijé ningún criterio de antemano, y se
informa honestamente, incluido que no se distingue del azar.

Los datos son data/sessions/*.jsonl, con las decisiones con su vector de rasgos más las etiquetas del
showdown. Con menos de 40 eventos etiquetados o menos de 2 jugadores, se salta. Con sintetico=True genero
datos simulados solo para validar el método, que nunca son un resultado, y la nota queda grabada en las
métricas y en el informe.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, roc_auc_score

from bluffjack.inference.schema import BLOQUES, BLOQUES_RASGOS, INDICE_DE_RASGO, N_RASGOS
from bluffjack.storage.session_log import leer_jsonl
from experiments.runner import RAIZ, Contexto, SinDatos, experiment, intervalo_bootstrap

MIN_EVENTOS = 40


def cargar_decisiones(carpeta) -> pd.DataFrame:
    """Uno, por id de acción, el vector de rasgos (inference.decision) con la etiqueta del showdown
    (inference.showdown).
    """
    filas = []
    for ruta in sorted(carpeta.glob("*.jsonl")):
        lineas = leer_jsonl(ruta)
        cabecera = next((d for d in lineas if d.get("type") == "session_start"), {})
        alias = cabecera.get("alias", {})
        vectores = {d["value"]["id_accion"]: d["value"] for d in lineas if d.get("type") == "inference.decision"}
        for d in lineas:
            if d.get("type") != "inference.showdown":
                continue
            for e in d["value"].get("eventos", []):
                v = vectores.get(e["id"])
                if v is None:
                    continue
                filas.append({"sesion": ruta.stem, "jugador": alias.get(str(e["seat"]), f"J{e['seat']}"), "x": np.array(v["x"]),
                              "y": e["etiqueta"], "p_sistema": v["p"]})
    return pd.DataFrame(filas)


def datos_sinteticos(n_jugadores: int = 6, n_por_jugador: int = 40, semilla: int = 0) -> pd.DataFrame:
    """Genero datos simulados, solo para validar el método, en los que el farol depende débilmente del
    contexto y de un bloque de señales.
    """
    rng = np.random.default_rng(semilla)
    filas = []
    i_juego = [INDICE_DE_RASGO[r] for r in BLOQUES_RASGOS["juego"]]
    i_push = [INDICE_DE_RASGO[r] for r in BLOQUES_RASGOS["manos_empuje"]]
    for j in range(n_jugadores):
        for _ in range(n_por_jugador):
            x = rng.normal(size=N_RASGOS)
            logit = 0.8 * x[i_juego[0]] + 0.9 * x[i_push[4]] * (1 if j % 2 else 0.4)
            y = int(rng.random() < 1 / (1 + np.exp(-logit)))
            filas.append({"sesion": "sintetica", "jugador": f"S{j}", "x": x, "y": y, "p_sistema": 0.5})
    return pd.DataFrame(filas)


def _columnas(bloques: list[str]) -> list[int]:
    return [INDICE_DE_RASGO[r] for b in bloques for r in BLOQUES_RASGOS[b]]


def lopo(df: pd.DataFrame, bloques: list[str], c: float = 0.3) -> np.ndarray:
    """Calculo probabilidades fuera de muestra con validación dejando un jugador fuera, y nunca se ajusta
    sobre el jugador evaluado.
    """
    X, y = np.vstack(df["x"])[:, _columnas(bloques)], df["y"].to_numpy()
    p = np.full(len(df), y.mean())
    for jugador in df["jugador"].unique():
        test = (df["jugador"] == jugador).to_numpy()
        if len(set(y[~test])) < 2:
            continue
        p[test] = LogisticRegression(C=c, max_iter=1000).fit(X[~test], y[~test]).predict_proba(X[test])[:, 1]
    return p


def auc_con_ic(y: np.ndarray, p: np.ndarray) -> tuple[float, float, float]:
    auc = roc_auc_score(y, p)
    idx = np.arange(len(y))
    lo, hi = intervalo_bootstrap(idx, lambda i: (lambda ii: roc_auc_score(y[ii], p[ii]) if len(set(y[ii])) > 1 else 0.5)(i.astype(int)), n=1000)
    return float(auc), lo, hi


@experiment("E6", parametros={"sintetico": False}, semilla=7)
def ejecutar(ctx: Contexto) -> None:
    if ctx.parametros["sintetico"]:
        df = datos_sinteticos(semilla=ctx.semilla)
        ctx.nota("DATOS_SINTETICOS", "Datos SIMULADOS para validar el método de ablación. NO son un resultado del proyecto.")
    else:
        df = cargar_decisiones(RAIZ / "data" / "sessions")
    if len(df) < MIN_EVENTOS or df["jugador"].nunique() < 2 or df["y"].nunique() < 2:
        raise SinDatos(f"Hacen falta ≥ {MIN_EVENTOS} eventos etiquetados de ≥ 2 jugadores y con las dos clases (hay {len(df)}). "
                       "Juega más partidas con amigos (el showdown etiqueta cada mano).")
    y = df["y"].to_numpy()
    print(f"{len(df)} eventos etiquetados, {df['jugador'].nunique()} jugadores, {y.mean():.0%} engañosos")
    variantes = {"solo_juego (referencia tonta)": ["juego"]}
    for b in BLOQUES:
        if b != "juego":
            variantes[f"juego + {b}"] = ["juego", b]
    variantes["todos sin embedding"] = [b for b in BLOQUES if b != "embedding"]
    variantes["todos con embedding"] = list(BLOQUES)
    filas, probs = [], {}
    for nombre, bloques in variantes.items():
        p = lopo(df, bloques)
        probs[nombre] = p
        auc, lo, hi = auc_con_ic(y, p)
        brier = brier_score_loss(y, p)
        filas.append({"modelo": nombre, "AUC": auc, "IC95_bajo": lo, "IC95_alto": hi, "Brier": brier})
        ctx.metrica(f"AUC_{nombre}", auc, lo, hi, len(y))
        ctx.metrica(f"Brier_{nombre}", brier, n=len(y))
    ctx.metrica("AUC_azar", 0.5)
    ctx.tabla("ablacion", pd.DataFrame(filas))
    # Hago el test de permutación del modelo completo, para ver cuántas veces el AUC con etiquetas barajadas
    # iguala o supera al real.
    rng = ctx.rng()
    observado = roc_auc_score(y, probs["todos sin embedding"])
    nulos = [roc_auc_score(rng.permutation(y), probs["todos sin embedding"]) for _ in range(1000)]
    p_perm = (1 + sum(n >= observado for n in nulos)) / (1 + len(nulos))
    ctx.metrica("p_permutacion_modelo_completo", p_perm, n=1000)
    base = roc_auc_score(y, probs["solo_juego (referencia tonta)"])
    ctx.metrica("aporte_biometrico_AUC_menos_referencia_tonta", observado - base)
    if observado - base <= 0.02:
        print("Las señales biométricas NO aportan de forma apreciable sobre el contexto de juego: se informa tal cual.")
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.style.use(RAIZ / "experiments" / "style.mplstyle")
    fig, ax = plt.subplots()
    t = pd.DataFrame(filas)
    ax.errorbar(range(len(t)), t["AUC"], yerr=[t["AUC"] - t["IC95_bajo"], t["IC95_alto"] - t["AUC"]], fmt="o", capsize=3)
    ax.axhline(0.5, color="#D55E00", ls="--", label="azar")
    ax.set_xticks(range(len(t)), t["modelo"], rotation=40, ha="right", fontsize=8)
    ax.set(ylabel="AUC (dejando un jugador fuera)", title="E6 · Ablación por bloques")
    ax.legend()
    ctx.figura("ablacion_auc", fig)
    # Dibujo la curva de calibración del modelo completo.
    fig2, ax2 = plt.subplots()
    p = probs["todos sin embedding"]
    bins = np.linspace(0, 1, 6)
    xs, ys = [], []
    for lo, hi in zip(bins[:-1], bins[1:], strict=True):
        m = (p >= lo) & (p <= hi)
        if m.sum() >= 3:
            xs.append(p[m].mean()); ys.append(y[m].mean())
    ax2.plot([0, 1], [0, 1], "--", color="grey"); ax2.plot(xs, ys, "o-")
    ax2.set(xlabel="Probabilidad predicha", ylabel="Frecuencia observada", title="E6 · Calibración del modelo completo")
    ctx.figura("calibracion", fig2)
