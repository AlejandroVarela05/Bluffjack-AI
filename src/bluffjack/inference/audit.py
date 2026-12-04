"""Aquí hago la auditoría del showdown, que consiste en comparar lo que el sistema sospechó con la verdad
(sección 7.9). Cuando los dos jugadores descubren su carta oculta, el sistema conoce por fin la suma real de
cada uno, y entonces hace cinco cosas. Primero etiqueta cada decisión de la mano con game/labels.py como
engañosa, honesta o ambigua. Después empareja cada etiqueta con la predicción que el sistema guardó en el
momento de esa decisión. A continuación actualiza el modelo de farol de cada jugador con las nuevas etiquetas,
anota el marcador de IA contra rival y, por último, publica un veredicto con las tres señales que más pesaron
y si el sistema acertó.

Lo hago así porque esta es la parte más interesante del sistema y la que quiero vender en la defensa, ya que
se trata de un sistema multimodal que se equivoca, lo sabe, lo dice y aprende. Cada mano termina con una
verdad objetiva, las cartas, contra la que se mide, y la interfaz enseña esa incertidumbre en lugar de
esconderla. De paso, el registro acumula precisión, Brier y curva de calibración, que alimentan directamente
el experimento E6.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

import numpy as np

from bluffjack.game import labels, rules
from bluffjack.game.state import GameState
from bluffjack.inference.bluff_model import ModeloFarol
from bluffjack.inference.explain import top_contribuciones
from bluffjack.inference.human_vs_ai import MarcadorHumanoIA
from bluffjack.runtime import clock
from bluffjack.runtime.bus import Bus
from bluffjack.runtime.events import ModalityEvent, T

log = logging.getLogger(__name__)


class Auditoria:
    """Guardo las predicciones y las contrasto con la verdad cuando llega el showdown."""

    def __init__(
        self,
        bus: Bus,
        modelos: dict[int, ModeloFarol],
        marcador: MarcadorHumanoIA | None = None,
        al_actualizar_stats: Callable[[int, GameState, list[dict[str, Any]]], None] | None = None,
    ) -> None:
        self.bus = bus
        self.modelos = modelos
        self.marcador = marcador or MarcadorHumanoIA()
        self.al_actualizar_stats = al_actualizar_stats
        self.predicciones: dict[str, dict[str, Any]] = {}
        self.historico: list[dict[str, Any]] = []     # todos los eventos auditados de la sesión

    # A partir de aquí van los métodos de las predicciones.
    def registrar_prediccion(self, id_accion: str, seat: int, p: float, contribuciones: dict[str, float],
                             x: np.ndarray, presentes: dict[str, bool] | None = None) -> None:
        """Guardo lo que el sistema sospechaba en el momento de la decisión, para compararlo después."""
        self.predicciones[id_accion] = {"seat": seat, "p": float(p), "contrib": contribuciones, "x": x,
                                        "presentes": presentes or {}}
        # Dejo en el registro el vector de rasgos de la decisión, ya que es lo que reutiliza el experimento E6
        # (ablación por bloques) junto con la etiqueta del showdown, sin tener que volver a calcular nada. Son
        # números, nunca imágenes.
        self.bus.publicar(ModalityEvent(
            kind=T.DECISION, seat=seat, t_start=clock.ahora(),
            value={"id_accion": id_accion, "x": x.tolist(), "presentes": presentes or {}, "p": float(p)}))
        self.bus.publicar(ModalityEvent(
            kind=T.STATE, seat=seat, t_start=clock.ahora(),
            value={"evento": "prediccion", "id_accion": id_accion, "p": float(p)}))

    # A partir de aquí van los métodos del showdown.
    def __call__(self, estado: GameState) -> dict[str, Any] | None:
        """Se usa como auditor de la máquina de estados."""
        return self.al_showdown(estado)

    def al_showdown(self, estado: GameState) -> dict[str, Any]:
        sumas_reales: dict[int, int] = {}
        for s in (1, 2):
            if estado.reveladas[s] is not None:
                sumas_reales[s] = rules.mejor_suma(estado.mano_final(s))

        # Cada respuesta del rival a una apuesta es una lectura humana para el marcador de IA contra rival.
        self._anotar_lecturas_humanas(estado)

        eventos: list[dict[str, Any]] = []
        nuevos: dict[int, tuple[list[np.ndarray], list[int]]] = {1: ([], []), 2: ([], [])}
        for entrada in estado.historial:
            s = entrada["seat"]
            if s not in sumas_reales:
                continue                                  # no enseñó su carta, así que no hay verdad para etiquetar
            suma = sumas_reales[s]
            if entrada["kind"] == "carta":
                etiqueta = labels.etiqueta_presentacion(entrada["p_pasarse"], suma > rules.LIMITE)
                tipo = "presentacion"
            else:
                etiqueta = labels.etiqueta_accion(entrada["kind"], labels.fuerza(suma))
                tipo = "accion"
            if etiqueta is None:
                continue
            pred = self.predicciones.get(entrada["id"])
            veredicto = {
                "id": entrada["id"], "seat": s, "accion": entrada["kind"], "tipo": tipo, "etiqueta": etiqueta,
                "suma_real": suma, "p": pred["p"] if pred else None,
                "top3": top_contribuciones(pred["contrib"]) if pred else [],
                "acierto": (int(pred["p"] > 0.5) == etiqueta) if pred else None,
            }
            eventos.append(veredicto)
            if pred is not None:
                nuevos[s][0].append(pred["x"])
                nuevos[s][1].append(etiqueta)
                self.marcador.comparar(entrada["id"], etiqueta, pred["p"])

        # Actualizo el modelo de cada jugador con sus eventos etiquetados.
        for s, (X, y) in nuevos.items():
            if y and s in self.modelos:
                self.modelos[s].actualizar(X, y)
        self.historico.extend(eventos)
        if self.al_actualizar_stats:
            for s in (1, 2):
                self.al_actualizar_stats(s, estado, [e for e in eventos if e["seat"] == s])

        resultado = {"eventos": eventos, "sumas_reales": {str(k): v for k, v in sumas_reales.items()},
                     "marcador": self.marcador.resumen(), "sesion": self.resumen()}
        self.bus.publicar(ModalityEvent(kind=T.SHOWDOWN, t_start=clock.ahora(), value=resultado))
        return resultado

    def _anotar_lecturas_humanas(self, estado: GameState) -> None:
        """Emparejo cada respuesta (igualar, subir o retirarse) con la apuesta del rival a la que responde."""
        ultima_apuesta: dict[int, str] = {}     # asiento que apostó y el identificador de su última apuesta o subida
        for e in estado.historial:
            if e["kind"] in ("apostar", "subir"):
                otro = GameState.otro(e["seat"])
                if otro in ultima_apuesta and e["kind"] == "subir":
                    # Subir es a la vez una lectura, del tipo "no te creo", sobre la apuesta anterior del
                    # rival.
                    self.marcador.anotar_respuesta(ultima_apuesta[otro], "subir")
                ultima_apuesta[e["seat"]] = e["id"]
            elif e["kind"] in ("igualar", "retirarse"):
                otro = GameState.otro(e["seat"])
                if otro in ultima_apuesta:
                    self.marcador.anotar_respuesta(ultima_apuesta[otro], e["kind"])

    # A partir de aquí va el resumen de la sesión.
    def resumen(self) -> dict[str, Any]:
        """Devuelvo los aciertos, el Brier y la curva de calibración de todos los eventos auditados que tienen
        predicción.
        """
        con_pred = [e for e in self.historico if e["p"] is not None]
        n = len(con_pred)
        if n == 0:
            return {"n": 0, "aciertos": 0, "precision": None, "brier": None, "calibracion": []}
        p = np.array([e["p"] for e in con_pred])
        y = np.array([e["etiqueta"] for e in con_pred])
        bins = np.linspace(0, 1, 6)
        calibracion = []
        for lo, hi in zip(bins[:-1], bins[1:], strict=True):
            m = (p >= lo) & (p < hi if hi < 1 else p <= hi)
            if m.any():
                calibracion.append({"p_media": float(p[m].mean()), "frecuencia": float(y[m].mean()), "n": int(m.sum())})
        return {"n": n, "aciertos": int(((p > 0.5) == (y == 1)).sum()), "precision": float(((p > 0.5) == (y == 1)).mean()),
                "brier": float(np.mean((p - y) ** 2)), "calibracion": calibracion}

    def acierto_jugador(self, seat: int) -> tuple[int, int]:
        """Devuelvo los aciertos y el total del sistema con un jugador, que es el "acierta 7 de 11" que se
        enseña junto al índice.
        """
        mios = [e for e in self.historico if e["seat"] == seat and e["acierto"] is not None]
        return sum(1 for e in mios if e["acierto"]), len(mios)
