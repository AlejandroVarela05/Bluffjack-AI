"""Aquí hago el reconocimiento de órdenes con Vosk y gramática cerrada (sección 5.8). Cargo una vez el modelo
español de Vosk y, al cambiar de fase del juego, creo un reconocedor nuevo al que le paso la lista cerrada de
frases posibles de esa fase, más las comunes y la palabra [unk]. Pido 3 alternativas (n-best) con su confianza
y los tiempos de cada palabra.

Lo hago así por varios motivos. Con vocabulario cerrado Vosk solo puede devolver frases de esa lista, y por
eso es muy rápido, predecible y da alternativas n-best con confianza, justo lo que necesito para confirmar
cartas dudosas. Si la mejor alternativa es [unk] o está vacía, significa que no es ninguna orden, y entonces
el audio pasa a la ruta de habla de mesa, con faster-whisper, en lugar de forzar una orden equivocada. Un LLM
para entender las órdenes queda descartado, ya que añadiría segundos de latencia y podría inventar una acción,
y con gramática el contexto corrige la acústica (unidad 5.1). Así mismo, Vosk no se reentrena y se adapta
cambiando la gramática, es decir, reescribiendo una línea del JSON. Por último, la confianza de Vosk con
gramática no viene normalizada entre 0 y 1, así que la convierto a probabilidades relativas entre las
alternativas, con un softmax, y la combino con la confianza por palabra, que es una aproximación que el
experimento E3 comprueba contra el acierto real.
"""

from __future__ import annotations

import json
import logging
import math
from pathlib import Path
from typing import Any

import numpy as np

from bluffjack.modalities.audio.command_parser import expandir_gramatica

log = logging.getLogger(__name__)

# Segunda pasada, que llamo fuera de fase. Con la gramática de una sola fase, Vosk no puede entender una frase
# que pertenece a otra fase y devuelve lo más parecido, y por ejemplo "me planto" en ENSEÑAR sale como "me
# levanto". Por eso, cuando la primera pasada no está segura, pruebo con la gramática de todo el juego, de
# modo que reconozco la frase y es la máquina de estados la que explica que ahora no toca eso y toca esto
# otro. Lo hago solo en fases de juego, donde esa explicación tiene sentido.
FASES_DE_JUEGO_VOZ = ("REPARTO", "VENTANA", "APUESTAS", "APUESTAS_2", "PEDIR", "VENTANA_ROBO", "ENSEÑAR", "CONFIRMAR", "SHOWDOWN",
                      "FIN_SIN_SHOWDOWN", "AUDITORIA", "REVISION")
UMBRAL_SEGURO = 0.90           # una frase de la fase con esta confianza o más se acepta sin segunda pasada
UMBRAL_FUERA_DE_FASE = 0.80    # confianza mínima para aceptar una frase de otra fase
# Palabras sueltas que sí admito fuera de su fase, porque el resto de palabras sueltas, como "voy", "veo" o
# "dos", saldrían demasiado en una conversación normal y provocarían avisos de "ahora no toca eso" sin venir a
# cuento.
UNICAS_FUERA_DE_FASE = {"listo", "siguiente", "carta", "paso", "igual"}


def _softmax(valores: list[float]) -> list[float]:
    if not valores:
        return []
    m = max(valores)
    exps = [math.exp(v - m) for v in valores]
    s = sum(exps)
    return [e / s for e in exps]


def _a_pcm16(audio: np.ndarray) -> bytes:
    return (np.clip(audio, -1.0, 1.0) * 32767).astype(np.int16).tobytes()


class ReconocedorVosk:
    """Aquí tengo un reconocedor por fase, sobre un único modelo cargado."""

    def __init__(self, ruta_modelo: Path, gramatica: dict[str, Any], rate: int = 16000) -> None:
        self.ruta = Path(ruta_modelo)
        self.gramatica = gramatica
        self.rate = rate
        self._modelo: Any = None
        self._reconocedores: dict[str, Any] = {}
        self._fase: str | None = None
        self._completas: dict[str, set[str]] = {}
        self._globales: set[str] | None = None
        self._rec_global: Any = None

    def preparar(self) -> None:
        from vosk import Model, SetLogLevel

        if not self.ruta.is_dir():
            raise FileNotFoundError(f"Falta el modelo de Vosk en {self.ruta}: ejecuta scripts/download_models.py")
        SetLogLevel(-1)
        self._modelo = Model(str(self.ruta))
        self.cambiar_fase("APUESTAS")
        self.reconocer(np.zeros(self.rate // 2, dtype=np.float32))      # inferencia en vacío para precalentar

    def cambiar_fase(self, fase: str) -> None:
        """Creo, o reutilizo, el reconocedor con la gramática de esa fase."""
        from vosk import KaldiRecognizer

        if fase not in self._reconocedores:
            frases = expandir_gramatica(self.gramatica, fase)
            rec = KaldiRecognizer(self._modelo, self.rate, json.dumps(frases, ensure_ascii=False))
            rec.SetMaxAlternatives(3)                      # n-best de 3 alternativas
            rec.SetWords(True)                             # con los tiempos y la confianza de cada palabra
            self._reconocedores[fase] = rec
        self._fase = fase

    def es_frase_completa(self, texto: str) -> bool:
        """Compruebo si el texto es una frase entera, ya sea de la fase o de otra fase, y si no lo es, es un
        fragmento como "apuesto".
        """
        if self._fase is None:
            return True
        return self.en_fase(texto) or texto in self.frases_globales()

    def reconocer(self, audio: np.ndarray) -> dict[str, Any] | None:
        """Devuelvo un diccionario con el texto, la confianza, el n-best y los tiempos de inicio y fin, o None
        si no es una orden.
        """
        assert self._fase is not None, "llama a cambiar_fase() antes"
        return self._decodificar(self._reconocedores[self._fase], audio)

    # A partir de aquí va la segunda pasada, con la gramática de todo el juego.
    def frases_globales(self) -> set[str]:
        """Devuelvo todas las frases de las fases de juego, salvo las de CONFIRMAR y las palabras sueltas muy
        corrientes.
        """
        if self._globales is None:
            todas: set[str] = set()
            for fase in self.gramatica["fases"]:
                if fase == "CONFIRMAR":
                    continue
                for frase in expandir_gramatica(self.gramatica, fase):
                    if frase != "[unk]" and (len(frase.split()) >= 2 or frase in UNICAS_FUERA_DE_FASE):
                        todas.add(frase)
            self._globales = todas | {c for c in self.gramatica.get("comunes", [])}
        return self._globales

    def en_fase(self, texto: str) -> bool:
        """Compruebo si el texto es una frase entera de la gramática de la fase actual."""
        return self._fase is not None and texto in self._frases_de_fase(self._fase)

    def _frases_de_fase(self, fase: str) -> set[str]:
        if fase not in self._completas:
            self._completas[fase] = set(expandir_gramatica(self.gramatica, fase))
        return self._completas[fase]

    def reconocer_flexible(self, audio: np.ndarray, usar_global: bool = True) -> dict[str, Any] | None:
        """Hago lo mismo que reconocer pero, si la fase no lo entiende bien, pruebo con las frases de todo el
        juego.

        La primera pasada es la de siempre, con la gramática de la fase, y si sale una frase de la fase con
        confianza alta, se acepta y no cuesta nada más. Si no, hago una segunda pasada con la gramática
        global, y si da una frase entera con confianza suficiente, es la que se dijo aunque ahora no toque, de
        modo que el parser la marcará como ilegal y se le explicará al jugador qué toca. El resultado lleva
        fuera_de_fase en True cuando viene de la segunda pasada.
        """
        primero = self.reconocer(audio)
        if primero is not None and self.en_fase(primero["texto"]) and primero["confianza"] >= UMBRAL_SEGURO:
            return primero
        if not usar_global:
            return primero
        segundo = self._decodificar(self._reconocedor_global(), audio)
        if segundo is None or segundo["texto"] not in self.frases_globales() or segundo["confianza"] < UMBRAL_FUERA_DE_FASE:
            return primero
        if primero is None or not self.en_fase(primero["texto"]) or segundo["confianza"] > primero["confianza"] + 0.02:
            segundo["fuera_de_fase"] = not self.en_fase(segundo["texto"])
            return segundo
        return primero

    def _reconocedor_global(self) -> Any:
        from vosk import KaldiRecognizer

        if self._rec_global is None:
            frases = sorted(self.frases_globales()) + [self.gramatica.get("palabra_comodin", "[unk]")]
            self._rec_global = KaldiRecognizer(self._modelo, self.rate, json.dumps(frases, ensure_ascii=False))
            self._rec_global.SetMaxAlternatives(3)
            self._rec_global.SetWords(True)
        return self._rec_global

    def _decodificar(self, rec: Any, audio: np.ndarray) -> dict[str, Any] | None:
        rec.Reset()
        rec.AcceptWaveform(_a_pcm16(audio))
        resultado = json.loads(rec.FinalResult())
        alternativas = resultado.get("alternatives") or []
        if not alternativas:
            return None
        puntuaciones = [float(a.get("confidence", 0.0)) for a in alternativas]
        probs = _softmax(puntuaciones)
        mejor = alternativas[0]
        texto = (mejor.get("text") or "").strip()
        if not texto or texto == "[unk]" or "[unk]" in texto.split():
            return None
        palabras = mejor.get("result") or []
        conf_palabras = float(np.mean([w.get("conf", 1.0) for w in palabras])) if palabras else probs[0]
        confianza = float(min(1.0, max(0.0, 0.5 * probs[0] + 0.5 * conf_palabras)))
        nbest = tuple((a.get("text", "").strip(), p) for a, p in zip(alternativas, probs, strict=True)
                      if a.get("text", "").strip() and a.get("text") != "[unk]")
        return {"texto": texto, "confianza": confianza, "nbest": nbest,
                "t_ini": palabras[0]["start"] if palabras else 0.0, "t_fin": palabras[-1]["end"] if palabras else 0.0}
