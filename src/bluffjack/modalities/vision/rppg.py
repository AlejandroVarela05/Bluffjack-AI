"""Aquí estimo el pulso sin contacto (rPPG) con POS multirregión, SNR espectral y Kalman (secciones 5.6 y
18.9). Calculo la frecuencia cardíaca mirando los pequeños cambios de color de la piel de la cara, y lo hago
en seis pasos. Primero tomo tres regiones de piel, que son la frente y las dos mejillas, filtradas con un
umbral de piel en YCbCr. Después calculo la media RGB de cada región por fotograma y aplico el método POS
(proyección ortogonal al tono de piel, Wang et al. 2017) en ventanas de 1,6 s solapadas. A continuación aplico
un filtro paso banda de 0,7 a 3,0 Hz, que son de 42 a 180 latidos por minuto, y calculo el espectro de Welch
en 10 s. Cada región se pondera por su SNR espectral, y mientras el jugador habla las mejillas pesan 0 y solo
cuenta la frente. Por último, un filtro de Kalman suaviza el resultado usando el SNR como ruido de medida.

Lo hago así por varios motivos. Un método clásico, sin GPU, es explicable, y la mejora propia, que es
multirregión más SNR más Kalman, se puede medir contra el POS estándar en UBFC-rPPG (experimento E1). Asumo
desde el diseño un límite honesto, que es que el pulso necesita ventanas de unos 10 s, así que no puede cazar
una reacción de medio segundo al mirar una carta y sirve como tendencia de activación a lo largo de la mano.
En una mesa a 1,2 m con webcam a 720p o 1080p la señal puede ser mala, por eso se publica siempre con su
calidad y, si es mala, se excluye del índice. Así mismo, incluyo también GREEN, CHROM e ICA para poder
compararlos en E1 sin depender de otra librería.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass

import numpy as np
from scipy.signal import butter, sosfiltfilt, welch

from bluffjack.modalities.vision.kalman import Kalman1D

BANDA_HZ = (0.7, 3.0)
VENTANA_POS_S = 1.6
VENTANA_WELCH_S = 10.0
MIN_DATOS_S = 6.0               # con menos datos no estimo, porque el espectro no resolvería bien el pico


# A partir de aquí van los métodos de extracción de la señal de pulso.
def green(rgb: np.ndarray, fs: float) -> np.ndarray:
    """Es el método más simple, que usa solo el canal verde, que es el que más absorbe la hemoglobina."""
    g = rgb[:, 1]
    return g - g.mean()


def chrom(rgb: np.ndarray, fs: float) -> np.ndarray:
    """CHROM (de Haan y Jeanne, 2013), que es una combinación de crominancias normalizada."""
    medias = rgb.mean(axis=0)
    n = rgb / np.where(medias == 0, 1, medias)
    x = 3 * n[:, 0] - 2 * n[:, 1]
    y = 1.5 * n[:, 0] + n[:, 1] - 1.5 * n[:, 2]
    alfa = np.std(x) / max(np.std(y), 1e-9)
    s = x - alfa * y
    return s - s.mean()


def pos(rgb: np.ndarray, fs: float, ventana_s: float = VENTANA_POS_S) -> np.ndarray:
    """Aquí implemento POS (Wang et al., 2017). Para cada ventana de 1,6 s normalizo cada canal por su media y
    calculo dos señales, S1 como G menos B y S2 como G más B menos dos veces R. Después obtengo h como S1 más
    alfa por S2, con alfa igual a la desviación típica de S1 dividida entre la de S2. Por último, sumo las
    ventanas solapadas con una ventana de Hann para que no haya saltos en los empalmes.
    """
    n = len(rgb)
    ventana = max(8, int(round(ventana_s * fs)))
    if n < ventana:
        return np.zeros(n)
    salida = np.zeros(n)
    hann = np.hanning(ventana)
    for inicio in range(0, n - ventana + 1):
        trozo = rgb[inicio: inicio + ventana]
        medias = trozo.mean(axis=0)
        c = trozo / np.where(medias == 0, 1, medias)
        s1 = c[:, 1] - c[:, 2]
        s2 = c[:, 1] + c[:, 2] - 2 * c[:, 0]
        alfa = np.std(s1) / max(np.std(s2), 1e-9)
        h = s1 + alfa * s2
        salida[inicio: inicio + ventana] += (h - h.mean()) * hann
    return salida


def ica(rgb: np.ndarray, fs: float) -> np.ndarray:
    """Con ICA separo tres fuentes y me quedo con la de mayor pico espectral dentro de la banda del pulso."""
    from sklearn.decomposition import FastICA

    X = (rgb - rgb.mean(axis=0)) / np.where(rgb.std(axis=0) == 0, 1, rgb.std(axis=0))
    fuentes = FastICA(n_components=3, random_state=0, max_iter=500, whiten="unit-variance").fit_transform(X)
    mejor, mejor_pico = fuentes[:, 0], -1.0
    for k in range(3):
        _, snr = pico_espectral(fuentes[:, k], fs)
        if snr > mejor_pico:
            mejor, mejor_pico = fuentes[:, k], snr
    return mejor


METODOS = {"green": green, "chrom": chrom, "pos": pos, "ica": ica}


# A partir de aquí van el espectro, el pico y el SNR.
def pasa_banda(senal: np.ndarray, fs: float, banda: tuple[float, float] = BANDA_HZ, orden: int = 2) -> np.ndarray:
    """Aplico un Butterworth de orden 2 hacia delante y hacia atrás, de modo que no añade desfase."""
    nyq = fs / 2.0
    if len(senal) < 3 * (orden * 2 + 1) or banda[1] >= nyq:
        return senal
    sos = butter(orden, [banda[0] / nyq, banda[1] / nyq], btype="band", output="sos")
    return sosfiltfilt(sos, senal)


def pico_espectral(senal: np.ndarray, fs: float, banda: tuple[float, float] = BANDA_HZ) -> tuple[float, float]:
    """Devuelvo la frecuencia del pico, en Hz, y el SNR, en dB, con el espectro de Welch.

    El SNR es la energía alrededor del pico y de su armónico, con un margen de 0,1 Hz, frente a la energía del
    resto de la banda.
    """
    nperseg = int(min(len(senal), VENTANA_WELCH_S * fs))
    if nperseg < 16:
        return 0.0, -20.0
    f, pxx = welch(senal, fs=fs, nperseg=nperseg, nfft=max(nperseg, 4096))
    en_banda = (f >= banda[0]) & (f <= banda[1])
    if not en_banda.any() or pxx[en_banda].sum() <= 0:
        return 0.0, -20.0
    f_b, p_b = f[en_banda], pxx[en_banda]
    f_pico = float(f_b[np.argmax(p_b)])
    senal_mask = (np.abs(f_b - f_pico) <= 0.1) | (np.abs(f_b - 2 * f_pico) <= 0.1)
    e_senal = p_b[senal_mask].sum()
    e_ruido = max(p_b[~senal_mask].sum(), 1e-12)
    return f_pico, float(10 * np.log10(max(e_senal, 1e-12) / e_ruido))


def frecuencia_cardiaca(rgb: np.ndarray, fs: float, metodo: str = "pos") -> tuple[float, float]:
    """Devuelvo los latidos por minuto y el SNR en dB de una serie RGB de una región."""
    senal = pasa_banda(METODOS[metodo](rgb, fs), fs)
    f, snr = pico_espectral(senal, fs)
    return f * 60.0, snr


# A partir de aquí van la piel y las regiones.
def mascara_piel_ycbcr(roi_bgr: np.ndarray) -> np.ndarray:
    """Calculo la máscara de píxeles de piel en YCbCr, con los rangos clásicos Cr de 133 a 173 y Cb de 77 a
    127, y devuelvo un array booleano.
    """
    import cv2

    ycrcb = cv2.cvtColor(roi_bgr, cv2.COLOR_BGR2YCrCb)
    cr, cb = ycrcb[..., 1], ycrcb[..., 2]
    return (cr >= 133) & (cr <= 173) & (cb >= 77) & (cb <= 127)


def media_rgb_piel(roi_bgr: np.ndarray, minimo_px: int = 30) -> tuple[np.ndarray, float] | None:
    """Calculo la media RGB, en orden R, G, B, de los píxeles de piel de una región y la fracción de piel
    encontrada.

    Devuelvo None si hay muy pocos píxeles de piel para que la media tenga sentido.
    """
    if roi_bgr.size == 0:
        return None
    m = mascara_piel_ycbcr(roi_bgr)
    if m.sum() < minimo_px:
        return None
    px = roi_bgr[m]
    return px[:, ::-1].mean(axis=0), float(m.mean())


@dataclass
class _Region:
    t: deque
    rgb: deque


class EstimadorPulso:
    """Aquí calculo el pulso de un asiento a partir de las medias RGB de sus tres regiones, que son la frente
    y las mejillas izquierda y derecha.
    """

    REGIONES = ("frente", "mejilla_izq", "mejilla_der")

    def __init__(self, metodo: str = "pos", ventana_s: float = VENTANA_WELCH_S, fs_objetivo: float = 30.0) -> None:
        self.metodo = metodo
        self.ventana_s = ventana_s
        self.fs = fs_objetivo
        maxlen = int((ventana_s + 4) * fs_objetivo * 1.5)
        self._r = {r: _Region(deque(maxlen=maxlen), deque(maxlen=maxlen)) for r in self.REGIONES}
        self.kalman = Kalman1D()
        self._t_ultimo = 0.0
        self.ultimo: dict[str, float] | None = None

    def agregar(self, region: str, rgb: np.ndarray, t: float) -> None:
        self._r[region].t.append(t)
        self._r[region].rgb.append(np.asarray(rgb, dtype=float))

    def _serie_uniforme(self, region: str, t_actual: float) -> np.ndarray | None:
        """Remuestreo la región a una fs constante, ya que los fotogramas reales no llegan a intervalos
        exactos.
        """
        r = self._r[region]
        if len(r.t) < 10:
            return None
        t = np.array(r.t)
        dentro = t >= t_actual - self.ventana_s
        if dentro.sum() < 10 or (t[dentro][-1] - t[dentro][0]) < MIN_DATOS_S:
            return None
        t, x = t[dentro], np.array(r.rgb)[dentro]
        rejilla = np.arange(t[0], t[-1], 1.0 / self.fs)
        return np.stack([np.interp(rejilla, t, x[:, c]) for c in range(3)], axis=1)

    def estimar(self, t_actual: float, hablando: bool = False) -> dict[str, float] | None:
        """Hago la estimación combinada, que se llama una vez por segundo, y devuelvo None si aún no hay datos
        suficientes.
        """
        resultados: dict[str, tuple[float, float]] = {}
        for region in self.REGIONES:
            if hablando and region != "frente":
                # al hablar las mejillas se mueven, así que su peso es 0 y solo cuenta la frente
                continue
            serie = self._serie_uniforme(region, t_actual)
            if serie is None:
                continue
            resultados[region] = frecuencia_cardiaca(serie, self.fs, self.metodo)
        self.kalman.predecir(t_actual - self._t_ultimo)
        self._t_ultimo = t_actual
        if not resultados:
            return self.ultimo
        pesos = {r: 10 ** (snr / 10.0) for r, (_, snr) in resultados.items()}
        total = sum(pesos.values())
        fc = sum(pesos[r] * bpm for r, (bpm, _) in resultados.items()) / total
        snr_comb = max(snr for _, snr in resultados.values())
        suave = self.kalman.actualizar(fc, snr_comb)
        self.ultimo = {"hr": float(suave), "hr_cruda": float(fc), "snr": float(snr_comb),
                       "viejo": float(self.kalman.viejo), "regiones": float(len(resultados))}
        return self.ultimo
