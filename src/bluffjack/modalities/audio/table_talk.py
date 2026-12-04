"""Aquí analizo el habla de mesa, que es lo que se dice fuera de las órdenes (sección 5.14). Clasifico un
texto libre como positivo, negativo o neutro según las listas de config/table_talk_es.yaml, cuento las
muletillas, como "eh" o "mmm", y calculo el ritmo de habla, en palabras por segundo. Con eso, y con la
prosodia de la voz, publico un evento audio.table_talk.

Lo hago así porque en póker lo que alguien dice al jugar da información, pero su significado depende del nivel
del jugador (sección 7.10), ya que el novato exclama de verdad cuando le sale algo bueno, el intermedio puede
exclamar precisamente para engañar y el experto directamente no da esas señales. Por eso este módulo solo
extrae hechos, que son la categoría, las muletillas y el ritmo, y es el modelo, con los pesos del nivel, quien
decide cuánto importan. Además, las listas son editables sin tocar código y las iré ampliando tras las
primeras partidas.
"""

from __future__ import annotations

import re
import unicodedata
from pathlib import Path
from typing import Any

import yaml

from bluffjack.config import RAIZ


def _limpiar(texto: str) -> str:
    t = unicodedata.normalize("NFD", texto.lower())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9 ]", " ", t).strip()


class HablaDeMesa:
    def __init__(self, listas: dict[str, list[str]] | None = None, ruta: Path | None = None) -> None:
        if listas is None:
            with open(ruta or RAIZ / "config" / "table_talk_es.yaml", encoding="utf-8") as f:
                listas = yaml.safe_load(f)
        self.positivas = [_limpiar(x) for x in listas.get("positivas", [])]
        self.negativas = [_limpiar(x) for x in listas.get("negativas", [])]
        self.muletillas = {_limpiar(x) for x in listas.get("muletillas", [])}

    def analizar(self, texto: str, duracion_s: float) -> dict[str, Any]:
        """Devuelvo un diccionario con la categoría, las muletillas y el ritmo, y si hay positivas y negativas
        gana la que aparece primero.
        """
        t = _limpiar(texto)
        palabras = t.split()
        pos = [m.start() for f in self.positivas if (m := re.search(rf"\b{re.escape(f)}\b", t))]
        neg = [m.start() for f in self.negativas if (m := re.search(rf"\b{re.escape(f)}\b", t))]
        categoria = "neutra"
        if pos and (not neg or min(pos) < min(neg)):
            categoria = "positiva"
        elif neg:
            categoria = "negativa"
        return {
            "categoria": categoria,
            "muletillas": sum(1 for p in palabras if p in self.muletillas),
            "ritmo": len(palabras) / duracion_s if duracion_s > 0.2 else 0.0,
            "texto": texto,
        }
