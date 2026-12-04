"""Aquí planteo E8, que responde a si alguien lo usa sin ayuda, con un estudio con usuarios que mide el éxito
por tarea, el tiempo, el SEQ y el SUS. La pregunta es si personas ajenas al grupo completan las tareas T1 a T6
sin ayuda y con una usabilidad aceptable. El criterio de la sección 3.4 es completar al menos un 80 % de las
tareas sin ayuda y un SUS de al menos 68, que es la media del tema 1.4. Las métricas son el éxito por tarea,
que puede ser sí, no o con ayuda, el tiempo, los errores, el SEQ, de 1 a 7, por tarea y el SUS, de 0 a 100,
por persona, con la media y su intervalo.

Como entrada uso dos CSV que se rellenan durante las sesiones, en docs/user_study/datos/. El primero es
observaciones.csv, con participante, ronda, tarea, exito (si, no o ayuda), tiempo_s, errores, cita_literal,
problema y gravedad, de 1 a 4. El segundo es cuestionarios.csv, con participante, ronda, seq_t1 a seq_t6 y
sus_1 a sus_10, donde las respuestas del SUS van de 1 a 5 y los ítems impares son positivos. La puntuación SUS
se calcula restando 1 a la respuesta en los ítems impares, restando la respuesta a 5 en los pares, sumando
todo y multiplicando por 2,5, para dar un valor de 0 a 100.

Es importante, por honestidad, que este script solo calcula lo que haya en los CSV, y si están vacíos el
experimento se salta. Los datos no se inventan, ya que los rellenan las sesiones reales con personas ajenas al
grupo, con un mínimo de 3 y 6 previstas en dos rondas.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from experiments.runner import RAIZ, Contexto, SinDatos, experiment, intervalo_bootstrap

DATOS = RAIZ / "docs" / "user_study" / "datos"
MEDIA_SUS = 68.0


def puntuar_sus(respuestas: list[float]) -> float:
    """Calculo el SUS de una persona a partir de sus 10 respuestas, de 1 a 5, restando 1 en las impares,
    restando la respuesta a 5 en las pares, sumando y multiplicando por 2,5.
    """
    if len(respuestas) != 10:
        raise ValueError("el SUS tiene exactamente 10 ítems")
    # el índice 0 es el ítem 1, que es impar
    return 2.5 * sum((r - 1) if i % 2 == 0 else (5 - r) for i, r in enumerate(respuestas))


def resumen_observaciones(obs: pd.DataFrame) -> pd.DataFrame:
    g = obs.groupby("tarea")
    return pd.DataFrame({
        "participantes": g["participante"].nunique(),
        "exito_sin_ayuda_%": g["exito"].apply(lambda s: 100.0 * (s == "si").mean()),
        "con_ayuda_%": g["exito"].apply(lambda s: 100.0 * (s == "ayuda").mean()),
        "tiempo_medio_s": g["tiempo_s"].mean(),
        "errores_medios": g["errores"].mean()}).reset_index()


@experiment("E8")
def ejecutar(ctx: Contexto) -> None:
    f_obs, f_cues = DATOS / "observaciones.csv", DATOS / "cuestionarios.csv"
    if not (f_obs.exists() and f_cues.exists()):
        raise SinDatos(f"Faltan los CSV del estudio en {DATOS} (observaciones.csv y cuestionarios.csv).")
    obs, cues = pd.read_csv(f_obs), pd.read_csv(f_cues)
    if obs.empty or cues.empty:
        raise SinDatos("Los CSV del estudio están vacíos: todavía no hay sesiones con personas ajenas al grupo.")
    n_personas = obs["participante"].nunique()
    print(f"{n_personas} participantes · {len(obs)} observaciones")
    if n_personas < 3:
        ctx.nota("aviso", f"Solo {n_personas} participantes: el mínimo exigido es 3 personas ajenas al grupo.")
    res = resumen_observaciones(obs)
    ctx.tabla("exito_por_tarea", res)
    exito = (obs["exito"] == "si").astype(float).to_numpy()
    lo, hi = intervalo_bootstrap(exito)
    ctx.metrica("tareas_completadas_sin_ayuda_pct", 100 * exito.mean(), 100 * lo, 100 * hi, len(exito))
    ctx.metrica("criterio_exito_ge_80pct", float(exito.mean() >= 0.8))
    cols_sus = [f"sus_{i}" for i in range(1, 11)]
    if all(c in cues for c in cols_sus):
        sus = np.array([puntuar_sus(list(fila)) for fila in cues[cols_sus].to_numpy()])
        lo, hi = intervalo_bootstrap(sus)
        ctx.metrica("SUS_media", sus.mean(), lo, hi, len(sus))
        ctx.metrica("criterio_SUS_ge_68", float(sus.mean() >= MEDIA_SUS))
        ctx.tabla("sus_por_persona", pd.DataFrame({"participante": cues["participante"], "SUS": sus}))
    cols_seq = [c for c in cues if c.startswith("seq_t")]
    if cols_seq:
        ctx.tabla("seq_por_tarea", cues[cols_seq].mean().rename("SEQ_medio").reset_index().rename(columns={"index": "tarea"}))
        for c in cols_seq:
            ctx.metrica(f"{c}_media", float(cues[c].mean()), n=int(cues[c].count()))
    peores = obs.dropna(subset=["problema"]).sort_values("gravedad", ascending=False).head(10)
    ctx.tabla("problemas_mas_graves", peores[["participante", "tarea", "problema", "gravedad", "cita_literal"]])
