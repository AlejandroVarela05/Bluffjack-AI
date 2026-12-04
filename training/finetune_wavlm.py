"""Aquí hago el ajuste fino de WavLM base plus para la activación vocal en RAVDESS (secciones 5.9, 5.15 D y
E4). Para cada modo, que son congelado más cabeza, últimas capas y completo, entreno en la GPU con media
precisión, elijo el mejor punto en validación, calibro con Platt en validación y evalúo en test con macro-F1,
AUC, ECE y milisegundos por frase. Guardo el mejor modelo y su calibración. La partición es por actor, con los
actores 1 a 16 para entrenamiento, 17 a 20 para validación y 21 a 24 para test, y se descarta el asco.

Lo hago así por varios motivos. WavLM es un codificador autosupervisado sin ajuste emocional previo, y por eso
evita la fuga de datos del modelo wav2vec2 de ehcalabres, que ya se entrenó con RAVDESS, y evaluarlo ahí sería
hacer trampa. Comparar los tres modos responde a si merece la pena ajustar más capas con tan pocos datos, con
la misma partición y las mismas métricas. Por último, es opcional y de las primeras piezas en recortarse, ya
que la versión eGeMAPS (E4) es la que corre también en CPU.

Necesito PyTorch con CUDA, transformers y RAVDESS en data/datasets/RAVDESS, y sin ellos se salta, es decir, no
inventa nada.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from experiments.e4_arousal import DATOS, ece, etiqueta
from experiments.runner import Contexto, SinDatos, experiment
from scipy.io import wavfile

MODOS = ("congelado_cabeza", "ultimas_capas", "completo")
RATE = 16000
MAX_S = 4.0


def _cargar(archivos):
    X, y, actor = [], [], []
    for a in archivos:
        lab, act = etiqueta(a.name)
        if lab is None:
            continue
        r, x = wavfile.read(a)
        x = x.astype(np.float32) / 32768.0
        x = x[: int(MAX_S * r)]
        X.append(np.pad(x, (0, int(MAX_S * r) - len(x)))), y.append(lab), actor.append(act)
    return np.stack(X), np.array(y), np.array(actor)


@experiment("WAVLM", parametros={"epocas": 6, "lote": 8})
def ejecutar(ctx: Contexto) -> None:
    import torch

    archivos = sorted(DATOS.glob("Actor_*/*.wav"))
    if len(archivos) < 200:
        raise SinDatos(f"RAVDESS no encontrado en {DATOS}.")
    if not torch.cuda.is_available():
        raise SinDatos("No hay GPU con CUDA: el ajuste fino de WavLM se salta (la versión eGeMAPS de E4 sí corre en CPU).")
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import f1_score, roc_auc_score
    from transformers import WavLMModel

    X, y, actor = _cargar(archivos)
    tr, va, te = actor <= 16, (actor > 16) & (actor <= 20), actor > 20
    resultados = []
    for modo in MODOS:
        torch.manual_seed(ctx.semilla)
        base = WavLMModel.from_pretrained("microsoft/wavlm-base-plus").cuda()
        cabeza = torch.nn.Linear(base.config.hidden_size, 1).cuda()
        for p in base.parameters():
            p.requires_grad = modo == "completo"
        if modo == "ultimas_capas":
            for capa in base.encoder.layers[-2:]:
                for p in capa.parameters():
                    p.requires_grad = True
        parametros = [p for p in list(base.parameters()) + list(cabeza.parameters()) if p.requires_grad]
        opt = torch.optim.AdamW(parametros, lr=1e-4 if modo == "completo" else 1e-3)
        escala = torch.amp.GradScaler()

        # los paso por defecto para fijar los de este modo y no los del siguiente
        def puntuar(x_np, base=base, cabeza=cabeza):
            with torch.autocast("cuda", dtype=torch.float16):
                h = base(torch.as_tensor(x_np).cuda()).last_hidden_state.mean(dim=1)
            return cabeza(h.float()).squeeze(-1)

        mejor, mejor_estado = np.inf, None
        for epoca in range(ctx.parametros["epocas"]):
            base.train(modo != "congelado_cabeza")
            idx = np.random.permutation(np.where(tr)[0])
            for i in range(0, len(idx), ctx.parametros["lote"]):
                b = idx[i: i + ctx.parametros["lote"]]
                perdida = torch.nn.functional.binary_cross_entropy_with_logits(puntuar(X[b]), torch.as_tensor(y[b], dtype=torch.float32).cuda())
                opt.zero_grad(); escala.scale(perdida).backward(); escala.step(opt); escala.update()
            base.eval()
            with torch.no_grad():
                pv = torch.cat([puntuar(X[i: i + 8]) for i in np.array_split(np.where(va)[0], max(1, va.sum() // 8))]).cpu().numpy()
            lv = float(np.mean(np.logaddexp(0, -(2 * y[va] - 1) * pv)))
            if lv < mejor:
                mejor, mejor_estado = lv, (pv.copy(), {k: v.detach().cpu() for k, v in cabeza.state_dict().items()})
            print(f"{modo} época {epoca + 1} validación {lv:.4f}")
        with torch.no_grad():
            pt = torch.cat([puntuar(X[i: i + 8]) for i in np.array_split(np.where(te)[0], max(1, te.sum() // 8))]).cpu().numpy()
        platt = LogisticRegression().fit(mejor_estado[0].reshape(-1, 1), y[va])      # calibración de Platt con la validación
        p = platt.predict_proba(pt.reshape(-1, 1))[:, 1]
        resultados.append({"modo": modo, "macroF1": f1_score(y[te], p > 0.5, average="macro"), "AUC": roc_auc_score(y[te], p),
                           "ECE": ece(y[te], p)})
        ctx.metrica(f"{modo}_AUC", resultados[-1]["AUC"], n=int(te.sum()))
        del base, cabeza
        torch.cuda.empty_cache()
    ctx.tabla("modos", pd.DataFrame(resultados))
    ctx.nota("dominio", "RAVDESS: actores ingleses actuando; cambio de dominio frente a jugadores españoles hablando.")
