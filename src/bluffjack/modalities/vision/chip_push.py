"""Aquí analizo la cinemática del empuje de fichas, que es la señal de los brazos (sección 5.12). Cuando la
muñeca de un jugador entra en la zona del bote, que es un rectángulo en la parte inferior central de la
imagen, guardo su trayectoria y, al salir, calculo rasgos de cómo ha sido el movimiento, que son la duración,
la velocidad máxima, el número de submovimientos (picos de velocidad), la suavidad SPARC, el tiempo en pausa y
si la mano retrocede. Todo se normaliza por el tamaño de la mano y se compara con los tres empujes que cada
jugador hace en la calibración.

Lo hago así porque en el estudio de Slepian et al. (2013), con vídeos de la World Series of Poker, quienes
veían solo la cara de los profesionales acertaban peor que el azar, y quienes veían solo los brazos al apostar
eran los que mejor acertaban, ya que la suavidad del movimiento y la confianza percibida predecían la calidad
de la mano. Es la señal con más respaldo directo en póker. Un empuje suave y directo se parece a la confianza
y uno titubeante se parece a la duda, pero eso no significa que mienta. Mientras la muñeca está en la zona
pido las manos a 30 Hz, a demanda como en el tema 4.1, y después vuelvo a 15 Hz. Si la mano sale de plano o la
tapa la otra, la calidad baja y esa apuesta no usa la señal.
"""

from __future__ import annotations

from collections import deque
from typing import Any

import numpy as np

SPARC_UMBRAL = 0.05           # el arco espectral se corta donde la amplitud normalizada cae por debajo del 5 %
FC_MAX_HZ = 10.0
PAD = 4
PICO_MIN_REL = 0.10           # un submovimiento es un pico de velocidad por encima del 10 % del máximo
SALIDA_EXTRA_S = 0.5          # sigo grabando 0,5 s tras salir de la zona


def sparc(velocidad: np.ndarray, fs: float) -> float:
    """Calculo la suavidad SPARC (Balasubramanian et al., 2015), que es la longitud del arco del espectro de
    amplitud normalizado.

    Cuanto más negativo es el valor, menos suave es el movimiento, es decir, hay más submovimientos y
    correcciones.
    """
    if len(velocidad) < 4 or np.max(velocidad) < 1e-9:
        return 0.0
    n_fft = int(2 ** (np.ceil(np.log2(len(velocidad))) + PAD))
    espectro = np.abs(np.fft.fft(velocidad, n_fft))[: n_fft // 2]
    frec = np.arange(n_fft // 2) * fs / n_fft
    espectro = espectro / espectro.max()
    dentro = frec <= FC_MAX_HZ
    f, v = frec[dentro], espectro[dentro]
    # Me quedo con el tramo hasta donde la amplitud cae por debajo del umbral por última vez.
    superan = np.where(v >= SPARC_UMBRAL)[0]
    corte = superan[-1] + 1 if len(superan) else len(v)
    f, v = f[:corte], v[:corte]
    if len(f) < 2:
        return 0.0
    df = np.diff(f) / max(f[-1] - f[0], 1e-9)
    dv = np.diff(v)
    return float(-np.sum(np.sqrt(df**2 + dv**2)))


def rasgos_de_trayectoria(t: np.ndarray, xy: np.ndarray, tam_mano: float) -> dict[str, float]:
    """Calculo los rasgos cinemáticos de una trayectoria de muñeca, a partir de los instantes t y las
    posiciones xy.
    """
    if len(t) < 4:
        return {}
    dt = np.diff(t)
    dt[dt <= 0] = 1e-3
    v = np.linalg.norm(np.diff(xy, axis=0), axis=1) / dt / max(tam_mano, 1e-6)      # velocidad en manos por segundo
    vmax = float(v.max()) if len(v) else 0.0
    picos = int(np.sum((v[1:-1] > v[:-2]) & (v[1:-1] > v[2:]) & (v[1:-1] > PICO_MIN_REL * vmax))) if len(v) > 2 else 0
    pausa = float(np.sum(dt[v < 0.1 * vmax])) if vmax > 0 else 0.0
    fs = 1.0 / float(np.mean(dt))
    # Cuenta como retroceso si en algún momento la muñeca se mueve en sentido contrario al desplazamiento
    # global.
    avance = xy[-1] - xy[0]
    proyeccion = (np.diff(xy, axis=0) @ avance) if np.linalg.norm(avance) > 1e-9 else np.zeros(len(dt))
    retrocede = float(np.any(proyeccion < -0.2 * np.max(np.abs(proyeccion)))) if len(proyeccion) else 0.0
    return {"duracion": float(t[-1] - t[0]), "vel_max": vmax, "submov": float(picos), "sparc": sparc(v, fs),
            "pausa": pausa, "retrocede": retrocede}


class DetectorEmpuje:
    """Aquí tengo el detector de empujes de un solo asiento."""

    def __init__(self, asiento: int, zona_bote: tuple[float, float, float, float], buffer_s: float = 1.0) -> None:
        self.asiento = asiento
        self.zona = zona_bote                               # zona del bote como x0, y0, x1, y1 en fracción de imagen
        self.buffer_s = buffer_s
        self._buffer: deque[tuple[float, np.ndarray]] = deque()
        self._grabando = False
        self._t_salida: float | None = None
        self._traj: list[tuple[float, np.ndarray]] = []
        self._n_con_mano = 0
        self._n_total = 0
        self.referencias: list[dict[str, float]] = []     # los 3 empujes de calibración
        self.modo_calibracion = False

    @property
    def necesita_30hz(self) -> bool:
        """Es verdadero mientras la muñeca está en la zona, y 1 s antes, porque ahí pido las manos a 30 Hz."""
        return self._grabando

    def _dentro(self, p: np.ndarray) -> bool:
        x0, y0, x1, y1 = self.zona
        return x0 <= p[0] <= x1 and y0 <= p[1] <= y1

    def fotograma(self, t: float, muneca_xy: np.ndarray | None, tam_mano: float) -> dict[str, Any] | None:
        """Devuelvo un evento PUSH cuando termina un empuje, o None."""
        if muneca_xy is not None:
            self._buffer.append((t, muneca_xy.copy()))
        while self._buffer and t - self._buffer[0][0] > self.buffer_s:
            self._buffer.popleft()

        if self._grabando:
            self._n_total += 1
            if muneca_xy is not None:
                self._traj.append((t, muneca_xy.copy()))
                self._n_con_mano += 1
        dentro = muneca_xy is not None and self._dentro(muneca_xy)

        if not self._grabando:
            if dentro:
                # Empieza el empuje, e incluyo el último segundo de trayectoria que ya tenía en el búfer.
                self._grabando = True
                self._traj = list(self._buffer)
                self._n_con_mano, self._n_total = len(self._traj), len(self._traj)
                self._t_salida = None
            return None
        if dentro:
            self._t_salida = None
            return None
        if self._t_salida is None:
            self._t_salida = t
        if t - self._t_salida < SALIDA_EXTRA_S:
            return None
        return self._cerrar(tam_mano)

    def _cerrar(self, tam_mano: float) -> dict[str, Any] | None:
        self._grabando = False
        tiempos = np.array([p[0] for p in self._traj])
        xy = np.array([p[1] for p in self._traj])
        calidad = self._n_con_mano / max(self._n_total, 1)
        rasgos = rasgos_de_trayectoria(tiempos, xy, tam_mano) if len(tiempos) >= 4 else {}
        self._traj = []
        if not rasgos:
            return None
        if self.modo_calibracion:
            self.referencias.append(rasgos)
        return {"kind": "PUSH", "value": {"rasgos": rasgos, "z": self.z(rasgos), "calidad": calidad},
                "quality": calidad}

    def z(self, rasgos: dict[str, float]) -> dict[str, float]:
        """Calculo las puntuaciones z frente a los empujes de calibración, con un suelo de σ para no dividir
        por casi cero.
        """
        if len(self.referencias) < 2:
            return {k: 0.0 for k in rasgos}
        z: dict[str, float] = {}
        for k, v in rasgos.items():
            ref = np.array([r[k] for r in self.referencias if k in r])
            sigma = max(float(ref.std()), 0.1 * max(abs(float(ref.mean())), 1e-3), 1e-3)
            z[k] = float(np.clip((v - ref.mean()) / sigma, -3.5, 3.5))
        return z
