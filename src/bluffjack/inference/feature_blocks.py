"""Aquí paso del flujo de eventos al vector de rasgos de cada decisión, agrupado en bloques (sección 7.14). Lo
hago con dos piezas. AcumuladorSenales escucha los eventos de visión y de voz (gestos, parpadeos, empujes,
tragos, prosodia y similares) y los guarda por asiento con su instante, de modo que sabe responder a preguntas
como qué hizo el jugador 2 entre el segundo 31 y el 36. Por otro lado, construir convierte esa huella de una
ventana, más el contexto de juego, en un vector numérico con las columnas de schema.NOMBRES_RASGOS y una
máscara que indica qué bloques están presentes.

Lo hago así porque cada decisión del jugador (apostar, pasar y demás) es un evento con un vector de rasgos,
que recoge lo ocurrido en su ventana de observación, los gestos al anunciar, la latencia de decisión, la
activación vocal y el contexto de juego. Si la calidad de un bloque es demasiado baja, lo pongo a 0 y lo marco
como ausente, de forma que el modelo no se fía de datos que no existen, por ejemplo si el jugador tapó la
cámara. Esto es lo que permite degradar sin reentrenar.
"""

from __future__ import annotations

from collections import defaultdict, deque
from typing import Any

import numpy as np

from bluffjack.inference.schema import ACOTADO_RASGO, BLOQUES, BLOQUES_RASGOS, INDICE_DE_RASGO, N_RASGOS
from bluffjack.runtime.events import ModalityEvent, T

CALIDAD_MINIMA_BLOQUE = 0.25

# Tipos de evento que me interesa guardar por asiento.
TIPOS_GUARDADOS = (T.BRIEF, T.BLINK, T.GAZE, T.ADAPTOR, T.FIDGET, T.PUSH, T.SWALLOW, T.PROSODY, T.AROUSAL,
                   T.TABLE_TALK, T.PULSE, T.LOOK_CARD)


class AcumuladorSenales:
    """Aquí guardo los eventos recientes de cada asiento y calculo la huella de una ventana de tiempo."""

    def __init__(self, bus: Any | None = None, memoria_s: float = 120.0) -> None:
        self.memoria_s = memoria_s
        self._eventos: dict[int, deque[ModalityEvent]] = defaultdict(deque)
        # nombre del rasgo con su z y su calidad
        self.rasgos_actuales: dict[int, dict[str, tuple[float, float]]] = defaultdict(dict)
        self.pulso: dict[int, dict[str, float]] = defaultdict(dict)
        if bus is not None:
            for tipo in TIPOS_GUARDADOS:
                bus.suscribir(tipo, self.registrar)

    def registrar(self, ev: ModalityEvent) -> None:
        if ev.seat is None:
            return
        cola = self._eventos[ev.seat]
        cola.append(ev)
        # Olvido lo viejo para no crecer sin límite durante una sesión larga.
        while cola and ev.t_start - cola[0].t_start > self.memoria_s:
            cola.popleft()
        v = ev.value if isinstance(ev.value, dict) else {}
        if ev.kind == T.PULSE:
            self.pulso[ev.seat] = {"hr": v.get("hr", 0.0), "snr": v.get("snr", 0.0), "viejo": float(v.get("viejo", 0)),
                                   "z": v.get("z", 0.0), "t": ev.t_start}
            self.rasgos_actuales[ev.seat]["pulso_rel_z"] = (v.get("z", 0.0), ev.quality)
        elif ev.kind == T.FIDGET:
            self.rasgos_actuales[ev.seat]["inquietud_z"] = (v.get("z", 0.0), ev.quality)
        elif ev.kind == T.BLINK:
            self.rasgos_actuales[ev.seat]["parpadeo_z"] = (v.get("z", 0.0), ev.quality)
        elif ev.kind == T.PROSODY:
            self.rasgos_actuales[ev.seat]["f0_z"] = (v.get("f0_z", 0.0), ev.quality)
            self.rasgos_actuales[ev.seat]["intensidad_z"] = (v.get("intensidad_z", 0.0), ev.quality)
        elif ev.kind == T.AROUSAL:
            self.rasgos_actuales[ev.seat]["activacion_vocal_z"] = (2.0 * (float(ev.value) - 0.5) * 3.0, ev.quality)

    def _en_ventana(self, asiento: int, t0: float, t1: float, tipo: str) -> list[ModalityEvent]:
        return [e for e in self._eventos[asiento] if e.kind == tipo and t0 <= e.t_start <= t1]

    def huella(self, asiento: int, t0: float, t1: float) -> dict[str, float]:
        """Devuelvo los rasgos de ese asiento en el intervalo entre t0 y t1, y lo que no ocurrió vale 0."""
        h: dict[str, float] = {}
        breves = self._en_ventana(asiento, t0, t1, T.BRIEF)
        h["n_eventos_breves"] = float(len(breves))
        h["max_amp_breve"] = max((float(e.value.get("amp", 0.0)) for e in breves), default=0.0)
        h["asimetria_z"] = max((float(e.value.get("asim_z", 0.0)) for e in breves), default=0.0)
        h["duracion_expresion"] = max((float(e.value.get("dur", 0.0)) for e in breves), default=0.0)
        h["apartar_mirada"] = float(len(self._en_ventana(asiento, t0, t1, T.GAZE)))
        blinks = self._en_ventana(asiento, t0, t1, T.BLINK)
        h["delta_parpadeo_z"] = float(np.mean([e.value.get("z", 0.0) for e in blinks])) if blinks else 0.0
        manos = self._en_ventana(asiento, t0, t1, T.ADAPTOR)
        h["mano_cara_n"] = float(len(manos))
        h["mano_cara_dur"] = float(sum(e.value.get("dur", 0.0) for e in manos))
        fid = self._en_ventana(asiento, t0, t1, T.FIDGET)
        h["inquietud_z"] = float(np.mean([e.value.get("z", 0.0) for e in fid])) if fid else 0.0
        pushes = self._en_ventana(asiento, t0, t1, T.PUSH)
        if pushes:
            p = pushes[-1].value
            h.update(push_duracion_z=p.get("z", {}).get("duracion", 0.0), push_vel_max_z=p.get("z", {}).get("vel_max", 0.0),
                     push_submov_z=p.get("z", {}).get("submov", 0.0), push_sparc_z=p.get("z", {}).get("sparc", 0.0),
                     push_pausa_z=p.get("z", {}).get("pausa", 0.0), push_visto=1.0)
        else:
            h["push_visto"] = 0.0
        tragos = self._en_ventana(asiento, t0, t1, T.SWALLOW)
        h["tragos_ventana"] = float(len(tragos))
        h["trago_al_anunciar"] = float(any(t1 - 1.5 <= e.t_start <= t1 for e in tragos))
        prosodias = self._en_ventana(asiento, t0, t1, T.PROSODY)
        if prosodias:
            h["f0_z"] = float(np.mean([e.value.get("f0_z", 0.0) for e in prosodias]))
            h["intensidad_z"] = float(np.mean([e.value.get("intensidad_z", 0.0) for e in prosodias]))
            h["ritmo_habla"] = float(np.mean([e.value.get("ritmo", 0.0) for e in prosodias]))
        activ = self._en_ventana(asiento, t0, t1, T.AROUSAL)
        h["activacion_vocal"] = float(np.mean([float(e.value) for e in activ])) if activ else 0.0
        habla = self._en_ventana(asiento, t0, t1, T.TABLE_TALK)
        h["exclamacion_pos"] = float(any(e.value.get("categoria") == "positiva" for e in habla))
        h["exclamacion_neg"] = float(any(e.value.get("categoria") == "negativa" for e in habla))
        h["muletillas"] = float(sum(e.value.get("muletillas", 0) for e in habla))
        return h


def acotar(nombre: str, valor: float) -> float:
    """Paso un rasgo en bruto a su versión acotada, según schema.ACOTADO_RASGO, y un rasgo sin regla se
    devuelve igual.
    """
    regla = ACOTADO_RASGO.get(nombre)
    if regla is None:
        return float(valor)
    tipo, s = regla
    if tipo == "tanh":
        return float(np.tanh(valor / s))
    if tipo == "z":
        return float(np.clip(valor, -s, s) / s)
    # recorto al tope y divido entre él para dejar el valor entre menos 1 y 1
    return float(np.clip(valor, -s, s) / s)


def construir(
    huella: dict[str, float],
    contexto: dict[str, float],
    calidades: dict[str, float],
    embedding: np.ndarray | None = None,
    rareza: float = 0.0,
) -> tuple[np.ndarray, dict[str, bool]]:
    """Construyo el vector por bloques y la máscara de bloques presentes.

    calidades tiene una clave por bloque, y si la calidad de un bloque es menor que el mínimo, todas sus
    columnas quedan a 0 y el bloque se marca como ausente, de modo que no aporta nada al modelo.
    """
    x = np.zeros(N_RASGOS)
    presentes: dict[str, bool] = {}
    for bloque in BLOQUES:
        ok = calidades.get(bloque, 1.0) >= CALIDAD_MINIMA_BLOQUE
        if bloque == "embedding" and embedding is None:
            ok = False
        presentes[bloque] = ok
        if not ok:
            continue
        for nombre in BLOQUES_RASGOS[bloque]:
            if bloque == "juego":
                valor = contexto.get(nombre, 0.0)
            elif bloque == "embedding":
                if nombre == "rareza":
                    valor = rareza / 100.0
                else:
                    valor = float(embedding[int(nombre.split("_")[1])])  # type: ignore[index]
            else:
                valor = huella.get(nombre, 0.0)
            x[INDICE_DE_RASGO[nombre]] = acotar(nombre, valor) if bloque != "embedding" else valor
    return x, presentes
