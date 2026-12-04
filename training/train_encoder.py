"""Aquí hago el entrenamiento autosupervisado del encoder del comportamiento, que consiste en tapar y
reconstruir (secciones 5.15 A y 18.9). Tomo los archivos data/sessions/*_frames.npz, que tienen las unas 65
señales por fotograma de cada asiento y las guarda el registro de sesión, y los convierto en ventanas de 120
fotogramas, es decir, 4 s a 30 Hz, cada 30 fotogramas. Tapo el 30 % de los fotogramas de cada ventana en
bloques de 10 y entreno la red para reconstruir lo tapado, con un error cuadrático medido solo en lo tapado,
usando Adam con tasa 0,001, lotes de 64 y hasta 30 épocas con parada temprana tras 5 épocas sin mejorar.
Comparo el encoder convolucional con el transformer pequeño y, como control honesto, con un PCA de 16
componentes, midiendo el error de reconstrucción en validación.

Lo hago así por varios motivos. Hay pocas etiquetas pero muchísimos datos sin etiquetar, y la autosupervisión,
que es la misma idea que wav2vec, aprende cómo se mueve la gente sin necesitar etiquetas de farol. La
separación entre entrenamiento y validación es por sesión y nunca por ventana, ya que dos ventanas solapadas
de la misma sesión se parecen mucho y, si cayeran una a cada lado, la validación saldría falsamente buena, que
es una fuga de datos. Cada asiento se normaliza con su mediana y su MAD, que es una z robusta, y si la
calibración guardó la línea base real se prefiere, aunque aquí uso la de la propia grabación como aproximación
documentada. Si PCA rinde igual que la red, se dice, porque la red solo se justifica si mejora a su versión
lineal. Por último, el fallo, por ejemplo una pérdida que no baja, queda registrado por el ejecutor, ya que la
guía pide recoger los entrenamientos fallidos.

Se usa con python -m training.train_encoder y las opciones --tipo, que puede ser conv o transformer, y
--sintetico.
"""

from __future__ import annotations

import argparse
import time
from pathlib import Path

import numpy as np
import pandas as pd
from experiments.runner import RAIZ, Contexto, SinDatos, experiment

from bluffjack.inference.behavior_encoder import N_FOTOGRAMAS, CodificadorPCA
from bluffjack.inference.schema import N_SENALES

SALTO = 30
PRESENTE = N_SENALES - 1            # índice de la señal cara_presente
FRACCION_TAPADA, BLOQUE = 0.30, 10


def ventanas_de_sesion(ruta: Path) -> list[np.ndarray]:
    """Obtengo ventanas de forma (65, 120) normalizadas de todos los asientos de una sesión, sin cruzar huecos
    sin cara.
    """
    datos = np.load(ruta)
    salida = []
    for seat in (1, 2):
        if f"seat{seat}_x" not in datos:
            continue
        x = datos[f"seat{seat}_x"].astype(np.float32)               # forma (T, 65)
        mediana = np.median(x, axis=0)
        mad = np.median(np.abs(x - mediana), axis=0)
        z = np.clip((x - mediana) / np.maximum(1.4826 * mad, 1e-2), -3.5, 3.5)
        for ini in range(0, len(z) - N_FOTOGRAMAS + 1, SALTO):
            if x[ini: ini + N_FOTOGRAMAS, PRESENTE].mean() >= 0.95:
                salida.append(z[ini: ini + N_FOTOGRAMAS].T)
    return salida


def mascara_aleatoria(lote: int, rng: np.random.Generator) -> np.ndarray:
    """Creo una máscara de forma (lote, 1, 120), con un 1 en los fotogramas tapados, en bloques de 10 hasta
    cubrir más o menos el 30 %.
    """
    n_bloques = N_FOTOGRAMAS // BLOQUE
    k = max(1, round(FRACCION_TAPADA * n_bloques))
    m = np.zeros((lote, 1, N_FOTOGRAMAS), dtype=np.float32)
    for i in range(lote):
        for b in rng.choice(n_bloques, size=k, replace=False):
            m[i, 0, b * BLOQUE: (b + 1) * BLOQUE] = 1.0
    return m


def datos_sinteticos(carpeta: Path, n_sesiones: int = 4, segundos: int = 120, semilla: int = 0) -> None:
    """Genero sesiones simuladas, con ondas con ruido, para comprobar que el código entrena, y no son datos
    reales.
    """
    rng = np.random.default_rng(semilla)
    carpeta.mkdir(parents=True, exist_ok=True)
    t = np.arange(segundos * 30) / 30.0
    for i in range(n_sesiones):
        x = np.stack([np.sin(2 * np.pi * (0.1 + 0.05 * (k % 7)) * t + k) + 0.2 * rng.standard_normal(len(t)) for k in range(N_SENALES)], axis=1)
        x[:, PRESENTE] = 1.0
        np.savez_compressed(carpeta / f"sint{i}_frames.npz", seat1_x=x.astype(np.float32), seat1_t=t.astype(np.float32))


@experiment("ENC", parametros={"tipo": "conv", "epocas": 30, "carpeta": str(RAIZ / "data" / "sessions"), "guardar": True})
def ejecutar(ctx: Contexto) -> None:
    import torch

    from bluffjack.inference.behavior_encoder import Autoencoder, contar_parametros

    if ctx.parametros.get("sintetico"):
        # Si los datos son simulados, lo dejo grabado en las métricas y en el informe, ya que nunca deben
        # pasar por un resultado real.
        ctx.nota("DATOS_SINTETICOS", "Sesiones SIMULADAS (ondas con ruido) para comprobar que el código entrena. NO es un resultado del proyecto.")
    carpeta = Path(ctx.parametros["carpeta"])
    archivos = sorted(carpeta.glob("*_frames.npz"))
    if len(archivos) < 2:
        raise SinDatos(f"Hacen falta ≥ 2 sesiones con *_frames.npz en {carpeta} (una para entrenar y otra para validar). "
                       "Se generan jugando; cada sesión guarda sus señales por fotograma.")
    por_sesion = [ventanas_de_sesion(a) for a in archivos]
    n_val = max(1, len(archivos) // 4)
    tr = [w for s in por_sesion[:-n_val] for w in s]
    va = [w for s in por_sesion[-n_val:] for w in s]
    if len(tr) < 64 or len(va) < 8:
        raise SinDatos(f"Pocas ventanas ({len(tr)} de entrenamiento, {len(va)} de validación): juega más minutos.")
    Xtr, Xva = np.stack(tr).astype(np.float32), np.stack(va).astype(np.float32)
    print(f"{len(archivos)} sesiones · {len(Xtr)} ventanas de entrenamiento · {len(Xva)} de validación (separadas por SESIÓN)")
    rng = ctx.rng()
    torch.manual_seed(ctx.semilla)
    dispositivo = "cuda" if torch.cuda.is_available() else "cpu"
    modelo = Autoencoder(ctx.parametros["tipo"]).to(dispositivo)
    ctx.metrica("parametros", contar_parametros(modelo))
    opt = torch.optim.Adam(modelo.parameters(), lr=1e-3)

    def perdida(x: np.ndarray, entrenar: bool) -> float:
        lotes = []
        orden = rng.permutation(len(x)) if entrenar else np.arange(len(x))
        for i in range(0, len(x), 64):
            xb = torch.as_tensor(x[orden[i: i + 64]], device=dispositivo)
            m = torch.as_tensor(mascara_aleatoria(len(xb), rng), device=dispositivo)
            rec, _ = modelo(xb * (1 - m))                         # la red solo ve lo que no está tapado
            l = (((rec - xb) ** 2) * m).sum() / (m.sum() * xb.shape[1])   # el error se mide solo en lo tapado
            if entrenar:
                opt.zero_grad(); l.backward(); opt.step()
            lotes.append(float(l))
        return float(np.mean(lotes))

    curva, mejor, sin_mejora = [], np.inf, 0
    mejor_estado = None
    for epoca in range(ctx.parametros["epocas"]):
        modelo.train()
        t0 = time.time()
        l_tr = perdida(Xtr, True)
        modelo.eval()
        with torch.no_grad():
            l_va = perdida(Xva, False)
        curva.append({"epoca": epoca + 1, "perdida_entrenamiento": l_tr, "perdida_validacion": l_va})
        print(f"época {epoca + 1:2d}  entrenamiento {l_tr:.4f}  validación {l_va:.4f}  ({time.time() - t0:.1f} s)")
        if l_va < mejor - 1e-4:
            mejor, sin_mejora = l_va, 0
            mejor_estado = {k: v.detach().cpu().clone() for k, v in modelo.state_dict().items()}
        else:
            sin_mejora += 1
            if sin_mejora >= 5:
                print("parada temprana: 5 épocas sin mejorar en validación")
                break
    ctx.tabla("curva_perdida", pd.DataFrame(curva))
    ctx.metrica("perdida_validacion_mejor", mejor, n=len(Xva))
    if curva[-1]["perdida_entrenamiento"] >= curva[0]["perdida_entrenamiento"]:
        raise RuntimeError("La pérdida de entrenamiento NO bajó: entrenamiento fallido (queda registrado)")
    # Es el control honesto, un PCA de 16 componentes con el mismo criterio de error, aunque aquí lo aplico
    # sobre ventanas completas, sin tapar.
    pca = CodificadorPCA().ajustar(Xtr)
    err_pca = pca.error_reconstruccion(Xva)
    ctx.metrica("pca16_error_reconstruccion_validacion", err_pca, n=len(Xva))
    if err_pca <= mejor:
        print("El PCA de 16 componentes reconstruye igual o mejor que la red (medidas no idénticas): se dice en la memoria.")
    ctx.nota("comparacion_PCA", "El error de la red se mide solo en lo tapado (30 %) y el de PCA sobre toda la ventana: no son idénticos; "
                                "se comparan como orden de magnitud y la comparación fuerte es el aporte en E6.")
    if ctx.parametros["guardar"] and mejor_estado is not None:
        destino = RAIZ / "data" / "models" / "behavior_encoder.pt"
        destino.parent.mkdir(parents=True, exist_ok=True)
        torch.save({"tipo": ctx.parametros["tipo"], "estado": mejor_estado}, destino)
        print(f"Pesos guardados en {destino}")
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.style.use(RAIZ / "experiments" / "style.mplstyle")
    fig, ax = plt.subplots()
    ax.plot([c["perdida_entrenamiento"] for c in curva], label="entrenamiento")
    ax.plot([c["perdida_validacion"] for c in curva], label="validación")
    ax.set(xlabel="Época", ylabel="Error cuadrático (solo lo tapado)", title=f"Encoder {ctx.parametros['tipo']} autosupervisado")
    ax.legend()
    ctx.figura("curva_perdida", fig)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--tipo", choices=["conv", "transformer"], default="conv")
    p.add_argument("--sintetico", action="store_true", help="usa sesiones simuladas solo para comprobar que el código entrena")
    a = p.parse_args()
    extra: dict = {"tipo": a.tipo}
    if a.sintetico:
        import tempfile

        tmp = Path(tempfile.mkdtemp())
        datos_sinteticos(tmp)
        extra.update(carpeta=str(tmp), guardar=False, sintetico=True)
    ejecutar(**extra)
