"""Aquí calculo las señales faciales que sí se pueden medir (sección 5.4). A partir de las series de
blendshapes, que son los 52 coeficientes de expresión de MediaPipe, de un asiento calculo, fotograma a
fotograma, los eventos faciales breves, con inicio, pico y final de menos de 500 ms y su amplitud. También
calculo la asimetría de gestos, que compara izquierda y derecha respecto a la asimetría basal, y la duración
de la expresión, para saber si se sostiene más de 1,5 s. Así mismo calculo el parpadeo, con histéresis 0,5 y
0,3 y una duración de 50 a 500 ms, y su tasa por minuto, la mirada esquiva, que es una desviación de la mirada
mayor que k veces σ basal, y el mirar la carta, que es un cabeceo hacia abajo. Además aplico el speech gating,
de modo que mientras el jugador habla se ignoran los blendshapes de boca y mandíbula.

Lo hago así por varios motivos. Un evento facial breve es movimiento facial rápido y no una emoción, ya que la
expresión facial no da emociones, da caras (tema 4.2), y localizar microexpresiones reales sigue sin estar
resuelto, porque en el reto MEGC 2025 el mejor equipo apenas superó un F1 de 0,1. Por eso hablo de eventos
faciales breves y mido sus falsos positivos por minuto en reposo. Todo se normaliza con la línea base del
propio jugador, con k veces σ y k igual a 3, y usa histéresis, con un umbral de entrada alto y uno de salida
bajo, para que el ruido alrededor de un único umbral no genere decenas de eventos falsos (tema 4.3). Por
último, si la imagen llega en espejo, los blendshapes izquierdo y derecho se intercambian, y lo corrijo con
vision.mirror en la configuración y no en el código.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from bluffjack.inference.baseline import LineaBase
from bluffjack.inference.schema import BLENDSHAPES_BOCA, BLENDSHAPES_TENSION, PARES_ASIMETRIA

K_SIGMA = 3.0                # entrada al evento cuando la derivada supera 3σ basal
SALIDA_SIGMA = 1.0           # salida cuando el valor vuelve a menos de 1σ de la basal
DURACION_BREVE_S = 0.5
DURACION_SOSTENIDA_S = 1.5
PARPADEO_ENTRADA, PARPADEO_SALIDA = 0.5, 0.3
PARPADEO_MIN_S, PARPADEO_MAX_S = 0.05, 0.5
MIRADA_ESQUIVA_S = 0.3
CABECEO_GRADOS = 15.0        # cuánto bajar la cabeza respecto a la basal para considerar que mira la carta


def intercambiar_izq_der(blend: dict[str, float]) -> dict[str, float]:
    """Corrijo la imagen en espejo intercambiando los blendshapes Left y Right."""
    salida = dict(blend)
    for nombre, valor in blend.items():
        if nombre.endswith("Left"):
            otro = nombre[:-4] + "Right"
            if otro in blend:
                salida[nombre], salida[otro] = blend[otro], valor
    return salida


@dataclass
class _EventoAbierto:
    t_inicio: float
    pico: float = 0.0
    blend: str = ""


@dataclass
class SenalesFaciales:
    """Aquí tengo el detector de señales faciales de un solo asiento, y base es la línea base compartida."""

    asiento: int
    base: LineaBase
    espejo: bool = False
    _previo: dict[str, float] = field(default_factory=dict)
    _abiertos: dict[str, _EventoAbierto] = field(default_factory=dict)
    _parpadeo_t0: float | None = None
    _parpadeos: list[float] = field(default_factory=list)       # instantes de parpadeos válidos del último minuto
    _mirada_t0: float | None = None
    _mira_carta: bool = False

    # A partir de aquí va la calibración.
    def acumular_calibracion(self, blend: dict[str, float], pose: dict[str, float]) -> None:
        """Durante la calibración guardo en la línea base lo que hace normalmente este jugador."""
        if self.espejo:
            blend = intercambiar_izq_der(blend)
        for nombre in BLENDSHAPES_TENSION:
            self.base.acumular(self.asiento, nombre, blend.get(nombre, 0.0))
        for izq, der in PARES_ASIMETRIA:
            self.base.acumular(self.asiento, f"asim_{izq}", abs(blend.get(izq, 0.0) - blend.get(der, 0.0)))
        self.base.acumular(self.asiento, "gaze_h", self._mirada(blend)[0])
        self.base.acumular(self.asiento, "gaze_v", self._mirada(blend)[1])
        self.base.acumular(self.asiento, "head_pitch", pose.get("pitch", 0.0))

    # A partir de aquí va el procesado por fotograma.
    def fotograma(self, t: float, blend: dict[str, float], pose: dict[str, float], hablando: bool = False) -> list[dict[str, Any]]:
        """Proceso un fotograma y devuelvo los eventos detectados como diccionarios con kind, value y demás
        campos.
        """
        if self.espejo:
            blend = intercambiar_izq_der(blend)
        eventos: list[dict[str, Any]] = []
        eventos += self._eventos_breves(t, blend, hablando)
        eventos += self._parpadeo(t, blend)
        eventos += self._mirada_esquiva(t, blend)
        eventos += self._mira_la_carta(t, pose)
        self._previo = dict(blend)
        return eventos

    # A partir de aquí van los eventos breves con speech gating.
    def _eventos_breves(self, t: float, blend: dict[str, float], hablando: bool) -> list[dict[str, Any]]:
        salida: list[dict[str, Any]] = []
        for nombre in BLENDSHAPES_TENSION:
            if hablando and nombre in BLENDSHAPES_BOCA:
                # Es el speech gating, ya que al hablar la boca se mueve por articular y no por tensión, así
                # que lo ignoro.
                self._abiertos.pop(nombre, None)
                continue
            valor = blend.get(nombre, 0.0)
            previo = self._previo.get(nombre, valor)
            sigma = self.base.escala(self.asiento, nombre)
            derivada = (valor - previo) / sigma                    # cambio respecto al fotograma anterior, en σ
            exceso = (valor - self.base.mediana(self.asiento, nombre)) / sigma
            abierto = self._abiertos.get(nombre)
            if abierto is None:
                if derivada > K_SIGMA:
                    self._abiertos[nombre] = _EventoAbierto(t, exceso, nombre)
                continue
            abierto.pico = max(abierto.pico, exceso)                # sigo el pico mientras dure
            if exceso < SALIDA_SIGMA:                               # si vuelve cerca de la basal, cierro el evento
                dur = t - abierto.t_inicio
                del self._abiertos[nombre]
                if dur < DURACION_BREVE_S or dur >= DURACION_SOSTENIDA_S:
                    salida.append({"kind": "BRIEF", "value": {
                        "blend": nombre, "dur": dur, "amp": float(abierto.pico),
                        "asim_z": self._asimetria_z(blend), "sostenida": dur >= DURACION_SOSTENIDA_S}})
            elif t - abierto.t_inicio > 10.0:                       # evento atascado, así que lo descarto
                del self._abiertos[nombre]
        return salida

    def _asimetria_z(self, blend: dict[str, float]) -> float:
        """Calculo la máxima asimetría izquierda-derecha de los pares de gestos, en σ respecto a la asimetría
        basal.
        """
        mejor = 0.0
        for izq, der in PARES_ASIMETRIA:
            clave = f"asim_{izq}"
            mejor = max(mejor, self.base.z(self.asiento, clave, abs(blend.get(izq, 0.0) - blend.get(der, 0.0))))
        return float(mejor)

    # A partir de aquí va el parpadeo con histéresis.
    def _parpadeo(self, t: float, blend: dict[str, float]) -> list[dict[str, Any]]:
        v = 0.5 * (blend.get("eyeBlinkLeft", 0.0) + blend.get("eyeBlinkRight", 0.0))
        salida: list[dict[str, Any]] = []
        if self._parpadeo_t0 is None:
            if v > PARPADEO_ENTRADA:                                # umbral de entrada alto
                self._parpadeo_t0 = t
        elif v < PARPADEO_SALIDA:                                   # umbral de salida bajo, que es la histéresis
            dur = t - self._parpadeo_t0
            self._parpadeo_t0 = None
            if PARPADEO_MIN_S <= dur <= PARPADEO_MAX_S:             # solo cuenta si dura entre 50 y 500 ms
                self._parpadeos.append(t)
                self._parpadeos = [x for x in self._parpadeos if t - x <= 60.0]
                tasa = len(self._parpadeos) * 60.0 / max(min(60.0, t - self._parpadeos[0] + 1e-3), 10.0)
                salida.append({"kind": "BLINK", "value": {"dur": dur, "tasa": tasa,
                                                          "z": self.base.z(self.asiento, "tasa_parpadeo", tasa)}})
        return salida

    # A partir de aquí va la mirada.
    @staticmethod
    def _mirada(blend: dict[str, float]) -> tuple[float, float]:
        """Calculo la dirección aproximada de la mirada, en horizontal y vertical, a partir de los blendshapes
        de los ojos.
        """
        h = 0.5 * ((blend.get("eyeLookOutLeft", 0.0) - blend.get("eyeLookInLeft", 0.0))
                   + (blend.get("eyeLookInRight", 0.0) - blend.get("eyeLookOutRight", 0.0)))
        v = 0.5 * ((blend.get("eyeLookUpLeft", 0.0) - blend.get("eyeLookDownLeft", 0.0))
                   + (blend.get("eyeLookUpRight", 0.0) - blend.get("eyeLookDownRight", 0.0)))
        return h, v

    def _mirada_esquiva(self, t: float, blend: dict[str, float]) -> list[dict[str, Any]]:
        h, v = self._mirada(blend)
        zh, zv = abs(self.base.z(self.asiento, "gaze_h", h)), abs(self.base.z(self.asiento, "gaze_v", v))
        fuera = max(zh, zv) > K_SIGMA
        if fuera and self._mirada_t0 is None:
            self._mirada_t0 = t
        elif not fuera and self._mirada_t0 is not None:
            dur = t - self._mirada_t0
            self._mirada_t0 = None
            if dur >= MIRADA_ESQUIVA_S:
                return [{"kind": "GAZE", "value": {"dur": dur, "tipo": "esquiva"}}]
        return []

    # A partir de aquí va el mirar la carta.
    def _mira_la_carta(self, t: float, pose: dict[str, float]) -> list[dict[str, Any]]:
        pitch = pose.get("pitch", 0.0)                              # grados respecto a la cámara
        # Uso el valor absoluto del cambio respecto a la basal, de modo que no dependo del signo con el que
        # MediaPipe exprese el cabeceo, algo que se verifica con la cámara real el primer día. Cualquier
        # cabeceo grande en la ventana de observación cuenta como mirar la carta.
        bajada = abs(pitch - self.base.mediana(self.asiento, "head_pitch"))
        mira = bajada > CABECEO_GRADOS
        if mira and not self._mira_carta:
            self._mira_carta = True
            return [{"kind": "LOOK_CARD", "value": {"bajada": bajada, "t": t}}]
        if not mira:
            self._mira_carta = False
        return []
