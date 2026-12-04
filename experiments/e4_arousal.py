"""Aquí planteo E4, que responde a si aporta algo un clasificador de activación vocal (RAVDESS, con partición
estricta por actor). La pregunta es qué rasgos y qué clasificador separan mejor la activación vocal alta, que
es enfado, miedo, sorpresa y alegría, de la baja, que es neutral, calma y tristeza, con actores que el modelo
no ha visto, y el asco se excluye por ambiguo. Las alternativas son MFCC con SVM, eGeMAPS con regresión
logística y eGeMAPS con boosting. El criterio es que sea mejor que el azar, con un ECE menor que 0,1 tras
calibrar con Platt. Las métricas son el macro-F1, el AUC, el ECE, que es el error de calibración esperado, y
los milisegundos por frase.

La partición, de la sección 5.9, usa los actores 1 a 16 para entrenamiento, 17 a 20 para validación, que sirve
para calibrar, y 21 a 24 para test, y así evito la fuga de datos entre el mismo actor en entrenamiento y test.
WavLM congelado y su ajuste fino viven en training/finetune_wavlm.py y requieren GPU. El mejor modelo se
guarda en data/models/arousal_egemaps.joblib para arousal_model.py.

Los datos son RAVDESS (Audio_Speech_Actors_01-24) en data/datasets/RAVDESS/Actor_XX/*.wav, de Zenodo y libre.
Sin ellos se salta. Asumo como límite que pasar de actores ingleses a jugadores españoles es un cambio de
dominio, y E4b, con EmoMatchSpanishDB, lo mediría.
"""

from __future__ import annotations

import time
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from scipy.fft import dct
from scipy.io import wavfile
from sklearn.ensemble import GradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import f1_score, roc_auc_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.svm import SVC

from bluffjack.modalities.audio.arousal_model import ModeloCalibrado
from experiments.runner import RAIZ, Contexto, SinDatos, experiment, intervalo_bootstrap

DATOS = RAIZ / "data" / "datasets" / "RAVDESS"
# Son los códigos de emoción de RAVDESS, que son 01 neutral, 02 calma, 03 alegría, 04 tristeza, 05 enfado, 06
# miedo, 07 asco y 08 sorpresa.
ALTA = {3, 5, 6, 8}                        # alegría, enfado, miedo y sorpresa
BAJA = {1, 2, 4}                           # neutral, calma y tristeza, y el 07, que es asco, se excluye por ambiguo


def etiqueta(nombre: str) -> tuple[int | None, int]:
    """Del nombre de un archivo como 03-01-05-01-02-01-12.wav saco la etiqueta, que es 1 si la activación es
    alta, 0 si es baja y None si es asco, y el número de actor.
    """
    partes = [int(x) for x in Path(nombre).stem.split("-")]
    emocion, actor = partes[2], partes[6]
    if emocion in ALTA:
        return 1, actor
    if emocion in BAJA:
        return 0, actor
    return None, actor


def mfcc(audio: np.ndarray, rate: int, n_mfcc: int = 13, n_mel: int = 26) -> np.ndarray:
    """Calculo los MFCC medios y sus desviaciones con numpy y scipy, con un banco de filtros mel y una DCT, y
    salen 26 números por audio.
    """
    n_fft, salto = 512, 160
    ventana = np.hanning(400)
    marcos = np.array([audio[i: i + 400] * ventana for i in range(0, max(1, len(audio) - 400), salto)])
    espectro = np.abs(np.fft.rfft(marcos, n_fft)) ** 2
    mel = lambda f: 2595 * np.log10(1 + f / 700)
    imel = lambda m: 700 * (10 ** (m / 2595) - 1)
    puntos = imel(np.linspace(mel(0), mel(rate / 2), n_mel + 2))
    bins = np.floor((n_fft + 1) * puntos / rate).astype(int)
    banco = np.zeros((n_mel, n_fft // 2 + 1))
    for i in range(1, n_mel + 1):
        banco[i - 1, bins[i - 1]: bins[i]] = np.linspace(0, 1, bins[i] - bins[i - 1], endpoint=False)
        banco[i - 1, bins[i]: bins[i + 1]] = np.linspace(1, 0, bins[i + 1] - bins[i], endpoint=False)
    c = dct(np.log(espectro @ banco.T + 1e-10), type=2, axis=1, norm="ortho")[:, :n_mfcc]
    return np.concatenate([c.mean(axis=0), c.std(axis=0)])


def ece(y: np.ndarray, p: np.ndarray, bins: int = 10) -> float:
    """Calculo el error de calibración esperado, que es la diferencia media entre confianza y frecuencia real,
    ponderada por bin.
    """
    edges = np.linspace(0, 1, bins + 1)
    total = 0.0
    for lo, hi in zip(edges[:-1], edges[1:], strict=True):
        m = (p >= lo) & (p < hi if hi < 1 else p <= hi)
        if m.any():
            total += m.mean() * abs(p[m].mean() - y[m].mean())
    return float(total)


@experiment("E4", parametros={"max_por_actor": 0})
def ejecutar(ctx: Contexto) -> None:
    archivos = sorted(DATOS.glob("Actor_*/*.wav"))
    if len(archivos) < 200:
        raise SinDatos(f"RAVDESS no encontrado en {DATOS} (hacen falta los 1440 audios de voz). Descarga Audio_Speech_Actors_01-24.zip de Zenodo.")
    import opensmile

    smile = opensmile.Smile(feature_set=opensmile.FeatureSet.eGeMAPSv02, feature_level=opensmile.FeatureLevel.Functionals)
    filas = []
    for i, a in enumerate(archivos):
        y, actor = etiqueta(a.name)
        if y is None:
            continue
        rate, x = wavfile.read(a)
        x = x.astype(np.float32) / 32768.0 if x.dtype == np.int16 else x.astype(np.float32)
        # algunos audios de RAVDESS son estéreo, y la primera ejecución falló por esto, así que paso a mono
        if x.ndim > 1:
            x = x.mean(axis=1)
        t0 = time.perf_counter()
        eg = smile.process_signal(x, rate).iloc[0]
        t_eg = (time.perf_counter() - t0) * 1000
        filas.append({"actor": actor, "y": y, "egemaps": eg.to_numpy(), "mfcc": mfcc(x, rate), "ms": t_eg})
        if i % 200 == 0:
            print(f"  {i}/{len(archivos)} audios")
    df = pd.DataFrame(filas)
    nombres = list(eg.index)
    tr, va, te = df[df.actor <= 16], df[(df.actor > 16) & (df.actor <= 20)], df[df.actor > 20]
    print(f"entrenamiento {len(tr)} · validación {len(va)} · test {len(te)} (por actor, sin solapar)")
    modelos = {
        "mfcc_svm": ("mfcc", make_pipeline(StandardScaler(), SVC(kernel="rbf", C=3.0))),
        "egemaps_logistica": ("egemaps", make_pipeline(StandardScaler(), LogisticRegression(C=0.5, max_iter=2000))),
        "egemaps_boosting": ("egemaps", GradientBoostingClassifier(random_state=ctx.semilla)),
    }
    tabla, mejor = [], (None, -1.0, None)
    for nombre, (campo, base) in modelos.items():
        Xtr, Xva, Xte = (np.vstack(d[campo]) for d in (tr, va, te))
        base.fit(Xtr, tr["y"])
        punt = lambda X: base.decision_function(X) if hasattr(base, "decision_function") else base.predict_proba(X)[:, 1]
        platt = LogisticRegression().fit(punt(Xva).reshape(-1, 1), va["y"])          # calibración de Platt con la validación
        cal = ModeloCalibrado(base, platt)
        p = cal.predict_proba(Xte)[:, 1]
        yte = te["y"].to_numpy()
        f1 = f1_score(yte, p > 0.5, average="macro")
        auc = roc_auc_score(yte, p)
        lo, hi = intervalo_bootstrap(np.arange(len(yte)), lambda idx: roc_auc_score(yte[idx.astype(int)], p[idx.astype(int)]) if len(set(yte[idx.astype(int)])) > 1 else 0.5, n=300)
        e = ece(yte, p)
        ctx.metrica(f"{nombre}_macroF1", f1, n=len(yte))
        ctx.metrica(f"{nombre}_AUC", auc, lo, hi, len(yte))
        ctx.metrica(f"{nombre}_ECE", e, n=len(yte))
        tabla.append({"modelo": nombre, "macro-F1": f1, "AUC": auc, "ECE": e, "ms/frase": float(te["ms"].mean())})
        if nombre.startswith("egemaps") and auc > mejor[1]:
            mejor = (nombre, auc, cal)
    ctx.tabla("modelos", pd.DataFrame(tabla))
    if mejor[0]:
        destino = RAIZ / "data" / "models" / "arousal_egemaps.joblib"
        destino.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump({"modelo": mejor[2], "nombres": nombres}, destino)
        print(f"Mejor modelo eGeMAPS ({mejor[0]}, AUC {mejor[1]:.3f}) guardado en {destino}")
        ctx.metrica("criterio_ECE_lt_0_1_y_AUC_gt_0_5", float(ece(te['y'].to_numpy(), mejor[2].predict_proba(np.vstack(te['egemaps']))[:, 1]) < 0.1 and mejor[1] > 0.5))
    ctx.nota("dominio", "RAVDESS son actores ingleses actuando: el acierto NO se traslada directamente a jugadores españoles hablando (E4b lo mediría).")
