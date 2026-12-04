"""Aquí tengo la comprobación de gestos, que es una pantalla justo después de la calibración que pide gestos
uno a uno y los marca con un ✓ cuando el sistema los detecta. Mientras la partida está en la fase GESTOS
escucho los eventos que ya publican los detectores de visión, que son mano a la cara, gesto facial breve de
cejas, mirada esquiva, tragar saliva y empuje de fichas, y apunto por jugador cuáles se han visto. Cada vez
que cambia algo, publico el estado de la comprobación para que la pantalla pinte los ✓.

Lo hago así porque antes de jugar la persona quiere saber, en medio minuto, si el sistema la detecta con su
cara, su luz y su cámara. Es solo una comprobación, de modo que no cambia la línea base ni se guarda como dato
de ningún experimento, y se puede saltar. Si un gesto no sale tras intentarlo varias veces no pasa nada y se
continúa igualmente, ya que algunos, como tragar saliva, son poco fiables.
"""

from __future__ import annotations

from typing import Any

from bluffjack.game.state import Fase
from bluffjack.runtime.bus import Bus
from bluffjack.runtime.events import ModalityEvent, T

# Cada gesto lleva su clave, el texto que se le pide a la persona y el tipo de evento que lo confirma.
GESTOS: list[tuple[str, str, str]] = [
    ("mano_cara", "Tócate la nariz o la boca con la mano", T.ADAPTOR),
    ("cejas", "Levanta las cejas de golpe, exagerando un poco", T.BRIEF),
    ("mirada", "Mira hacia otro lado y vuelve a mirar a la mesa", T.GAZE),
    ("saliva", "Traga saliva, despacio y exagerándolo", T.SWALLOW),
    ("ficha", "Empuja una ficha hacia el bote", T.PUSH),
]


class ComprobacionGestos:
    """Apunto qué gestos ha detectado el sistema de cada jugador durante la fase de comprobación."""

    def __init__(self, bus: Bus, estado_juego: Any) -> None:
        self.bus = bus
        self.estado_juego = estado_juego                      # el GameState, del que solo leo la fase
        self.hechos: dict[int, set[str]] = {1: set(), 2: set()}
        bus.suscribir(T.STATE, self._al_estado)
        for tipo in {t for _, _, t in GESTOS}:
            bus.suscribir(tipo, self._al_gesto)

    # A partir de aquí van las entradas.
    def _al_estado(self, ev: ModalityEvent) -> None:
        """Al entrar en la fase de gestos empiezo de cero y envío la lista a la pantalla."""
        if isinstance(ev.value, dict) and ev.value.get("evento") == "comprobar_gestos":
            self.hechos = {1: set(), 2: set()}
            self._publicar()

    def _al_gesto(self, ev: ModalityEvent) -> None:
        if self.estado_juego.fase != Fase.GESTOS or ev.seat not in (1, 2):
            return
        for clave, _, tipo in GESTOS:
            if ev.kind != tipo or not self._cuenta(clave, ev):
                continue
            if clave not in self.hechos[ev.seat]:
                self.hechos[ev.seat].add(clave)
                self._publicar()

    @staticmethod
    def _cuenta(clave: str, ev: ModalityEvent) -> bool:
        """Los gestos faciales breves solo cuentan como cejas si son de la familia de las cejas."""
        if clave == "cejas":
            valor = ev.value if isinstance(ev.value, dict) else {}
            return str(valor.get("blend", "")).lower().startswith("brow")
        if clave == "mirada":
            valor = ev.value if isinstance(ev.value, dict) else {}
            return valor.get("tipo", "esquiva") == "esquiva"
        return True

    # A partir de aquí va la salida.
    def estado(self) -> dict[str, Any]:
        return {"gestos": [{"clave": c, "texto": t} for c, t, _ in GESTOS],
                "hechos": {str(s): sorted(self.hechos[s]) for s in (1, 2)}}

    def _publicar(self) -> None:
        self.bus.publicar(ModalityEvent(kind=T.GESTURE_CHECK, value=self.estado()))
