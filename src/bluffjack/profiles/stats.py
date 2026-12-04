"""Aquí guardo las estadísticas de juego y el radar de estilo de cada jugador, que se muestran en la pantalla
P6. Tras cada showdown actualizo, por jugador, cuántas manos lleva, qué proporción de sus acciones
etiquetables fueron engañosas, lo agresivo que es, su latencia media y sus hábitos de habla de mesa. Con eso
construyo un radar de cinco valores de 0 a 100, que son agresividad, farol, expresividad, control y rapidez.

Lo hago así porque el radar hace visible el modelado del usuario (resultado de aprendizaje RA07). Cada valor
se normaliza frente al resto de perfiles guardados, es decir, según su posición dentro del grupo, y si todavía
hay pocos perfiles uso una función de saturación con una referencia razonable para no mostrar números extremos
sin sentido. Es una descripción del estilo de juego y no un diagnóstico de la persona.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from bluffjack.game.state import GameState

AGRESIVAS = {"apostar", "subir"}
PASIVAS = {"pasar", "igualar"}

# Valores de referencia para la saturación cuando no hay suficientes perfiles con los que comparar.
REFERENCIAS = {"agresividad": 0.5, "farol": 0.3, "expresividad": 2.0, "latencia": 4.0}


@dataclass
class Estadisticas:
    """Aquí guardo los acumuladores de un jugador, que se pueden cargar del perfil guardado."""

    manos: int = 0
    acciones_agresivas: int = 0
    acciones_pasivas: int = 0
    etiquetadas: int = 0
    enganosas: int = 0
    suma_latencia: float = 0.0
    n_latencia: int = 0
    eventos_expresivos: int = 0       # gestos faciales breves más habla de mesa
    suma_activacion: float = 0.0
    n_activacion: int = 0
    aciertos_sistema: int = 0
    n_evaluados: int = 0
    habitos_habla: dict[str, int] = field(default_factory=lambda: {"positivas": 0, "negativas": 0, "muletillas": 0})

    # A partir de aquí va la actualización.
    def actualizar(self, estado: GameState, asiento: int, eventos_auditados: list[dict[str, Any]],
                   latencia_s: float | None = None, expresivos: int = 0, activacion: float | None = None) -> None:
        """Se llama una vez por jugador al final de cada mano, tras la auditoría."""
        self.manos += 1
        for e in estado.historial:
            if e["seat"] != asiento:
                continue
            if e["kind"] in AGRESIVAS:
                self.acciones_agresivas += 1
            elif e["kind"] in PASIVAS:
                self.acciones_pasivas += 1
        for ev in eventos_auditados:
            self.etiquetadas += 1
            self.enganosas += int(ev["etiqueta"] == 1)
            if ev["acierto"] is not None:
                self.n_evaluados += 1
                self.aciertos_sistema += int(bool(ev["acierto"]))
        if latencia_s is not None:
            self.suma_latencia += latencia_s
            self.n_latencia += 1
        self.eventos_expresivos += expresivos
        if activacion is not None:
            self.suma_activacion += activacion
            self.n_activacion += 1

    # A partir de aquí van las métricas derivadas.
    @property
    def agresividad(self) -> float:
        total = self.acciones_agresivas + self.acciones_pasivas
        return self.acciones_agresivas / total if total else 0.0

    @property
    def pct_faroles(self) -> float:
        return self.enganosas / self.etiquetadas if self.etiquetadas else 0.0

    @property
    def latencia_media(self) -> float:
        return self.suma_latencia / self.n_latencia if self.n_latencia else 0.0

    @property
    def expresividad(self) -> float:
        return self.eventos_expresivos / self.manos if self.manos else 0.0

    @property
    def activacion_media(self) -> float:
        return self.suma_activacion / self.n_activacion if self.n_activacion else 50.0

    def a_dict(self) -> dict[str, Any]:
        return {"manos": self.manos, "pct_faroles": self.pct_faroles, "agresividad": self.agresividad,
                "latencia_media": self.latencia_media, "habitos_habla": self.habitos_habla,
                "aciertos_sistema": self.aciertos_sistema, "n_evaluados": self.n_evaluados}

    @classmethod
    def desde_perfil(cls, s: dict[str, Any]) -> Estadisticas:
        """Reconstruyo los acumuladores a partir de las métricas guardadas, que es una aproximación suficiente
        para continuar.
        """
        e = cls(manos=int(s["manos"]))
        total_acciones = max(1, e.manos * 3)
        e.acciones_agresivas = round(s["agresividad"] * total_acciones)
        e.acciones_pasivas = total_acciones - e.acciones_agresivas
        e.etiquetadas = total_acciones
        e.enganosas = round(s["pct_faroles"] * total_acciones)
        e.suma_latencia, e.n_latencia = s["latencia_media"] * e.manos, e.manos
        e.aciertos_sistema, e.n_evaluados = int(s.get("aciertos_sistema", 0)), int(s.get("n_evaluados", 0))
        e.habitos_habla = dict(s.get("habitos_habla") or e.habitos_habla)
        return e


def _normalizar(valor: float, otros: list[float], referencia: float, invertir: bool = False) -> float:
    """Devuelvo un valor de 0 a 100, que es la posición entre los otros perfiles si hay al menos 3 y, si no,
    una saturación respecto a una referencia.
    """
    if len(otros) >= 3:
        por_debajo = sum(1 for o in otros if o < valor) + 0.5 * sum(1 for o in otros if o == valor)
        pos = 100.0 * por_debajo / len(otros)
    else:
        pos = 100.0 * valor / (valor + referencia) if (valor + referencia) > 0 else 50.0
    return 100.0 - pos if invertir else pos


def radar(e: Estadisticas, otros: list[Estadisticas] | None = None) -> dict[str, float]:
    """Devuelvo los cinco valores del radar de estilo, de 0 a 100."""
    otros = otros or []
    return {
        "agresividad": round(_normalizar(e.agresividad, [o.agresividad for o in otros], REFERENCIAS["agresividad"]), 1),
        "farol": round(_normalizar(e.pct_faroles, [o.pct_faroles for o in otros], REFERENCIAS["farol"]), 1),
        "expresividad": round(_normalizar(e.expresividad, [o.expresividad for o in otros], REFERENCIAS["expresividad"]), 1),
        # El control es lo bajo que se mantiene su activación media, por eso el valor de 0 a 100 se invierte.
        "control": round(100.0 - e.activacion_media, 1),
        # La rapidez es el inverso de la latencia de decisión, de modo que más latencia significa menos
        # rapidez.
        "rapidez": round(_normalizar(e.latencia_media, [o.latencia_media for o in otros], REFERENCIAS["latencia"], invertir=True), 1),
    }
