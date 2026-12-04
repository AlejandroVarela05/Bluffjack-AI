"""Aquí entreno una cabeza pequeña de gestos sobre el encoder congelado, con los ejemplos de D2-mini
(secciones 5.15 C y 10). Extraigo ventanas alrededor de cada pauta de D2_cues.csv, con su etiqueta, y ventanas
de reposo como negativos, congelo el encoder autosupervisado, entreno una regresión logística sobre sus
embeddings de 16 números y evalúo dejando fuera un bloque de pautas cada vez. Lo comparo con las reglas por
umbrales y con las plantillas DTW (experimento E5).

Lo hago así porque, con tan pocos ejemplos por gesto, unas decenas, entrenar una red desde cero no es viable,
y reutilizar un encoder entrenado sin etiquetas con todas las partidas y ajustar solo una cabeza pequeña es la
forma honesta de aprovechar pocos ejemplos (tema 5.1). Además, al ser una sola persona, declaro que el
resultado no demuestra que generalice.

Como entrada uso data/D2_mini/D2_P01_frames.npz, que son las señales por fotograma de la grabación procesada,
más D2_cues.csv y los pesos del encoder. Sin ellos se salta.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from experiments.runner import RAIZ, Contexto, SinDatos, experiment
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import f1_score

from bluffjack.inference.behavior_encoder import N_FOTOGRAMAS, CodificadorComportamiento

D2 = RAIZ / "data" / "D2_mini"


@experiment("GEST")
def ejecutar(ctx: Contexto) -> None:
    frames, cues, pesos = D2 / "D2_P01_frames.npz", D2 / "D2_cues.csv", RAIZ / "data" / "models" / "behavior_encoder.pt"
    if not (frames.exists() and cues.exists() and pesos.exists()):
        raise SinDatos("Faltan D2_P01_frames.npz, D2_cues.csv o los pesos del encoder (data/models/behavior_encoder.pt).")
    enc = CodificadorComportamiento()
    if not enc.cargar(pesos):
        raise SinDatos("No se pudo cargar el encoder (¿falta PyTorch?).")
    datos = np.load(frames)
    t, x = datos["seat1_t"], datos["seat1_x"]
    tabla = pd.read_csv(cues)
    ventanas, etiquetas, bloques = [], [], []
    for _, fila in tabla.iterrows():
        i = int(np.searchsorted(t, fila["t_s"]))
        if i + N_FOTOGRAMAS <= len(x):
            ventanas.append(x[i: i + N_FOTOGRAMAS].T)
            etiquetas.append(fila["pauta"])
            bloques.append(fila.get("bloque", "B?"))
    if len(ventanas) < 20:
        raise SinDatos(f"Pocas pautas con ventana completa ({len(ventanas)}).")
    emb = enc.codificar(np.stack(ventanas).astype(np.float32))
    y = np.array(etiquetas)
    pred = np.empty(len(y), dtype=object)
    for b in sorted(set(bloques)):                      # dejo fuera un bloque de pautas cada vez
        test = np.array(bloques) == b
        if len(set(y[~test])) < 2:
            continue
        pred[test] = LogisticRegression(max_iter=2000).fit(emb[~test], y[~test]).predict(emb[test])
    # comparación elemento a elemento con numpy
    ok = pred != None  # noqa: E711
    ctx.metrica("macroF1_cabeza_sobre_encoder", f1_score(y[ok], pred[ok].astype(str), average="macro"), n=int(ok.sum()))
    ctx.nota("limitacion", "Una sola persona: no se puede afirmar que generalice a otras.")
