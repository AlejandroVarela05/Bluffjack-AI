"""Aquí genero replays/demo_session.jsonl, que es la partida de demostración para el modo repetición. Escribo
un registro JSONL con una mano completa, que tiene el reparto, las apuestas, pedir carta con confirmación
n-best, plantarse, la segunda ronda de apuestas y el showdown, como si viniera de la cámara y el micrófono.
Incluye eventos de voz (asr.command), gestos, parpadeos, empuje de fichas y pulso, con sus tiempos relativos
al inicio de la primera mano.

Lo hago así porque el modo repetición existe para que un tercero, o el profesor, pueda ejecutar el escenario
de demostración sin móvil, sin cámara y sin vídeo crudo. Hay que advertir con honestidad que este archivo es
sintético, ya que lo genero con este script y no es una grabación real de personas, y lo declaro así en su
primera línea, en origen, y en el README. Las partidas reales de las sesiones con amigos y del estudio con
usuarios quedan en data/sessions/, que Git ignora, porque son datos biométricos de otras personas.

Los tiempos están pensados para encajar con los temporizadores de la máquina de estados, que son ventanas de 5
s, y un test, tests/test_replay_demo.py, comprueba que la mano llega de verdad hasta el showdown con el
ganador esperado.

Se usa con python scripts/make_demo_replay.py.
"""

from __future__ import annotations

import json
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
DESTINO = RAIZ / "replays" / "demo_session.jsonl"


def asr(t: float, seat: int, texto: str, conf: float, nbest: list[tuple[str, float]] | None = None) -> list[dict]:
    """Genero un voice.start seguido del resultado del reconocedor, como en una intervención real."""
    return [
        {"type": "voice.start", "t": round(t - 0.9, 3), "seat": seat},
        {"type": "asr.command", "t": round(t, 3), "t_end": round(t + 1.0, 3), "seat": seat, "confidence": conf,
         "value": {"texto": texto}, "nbest": nbest or [[texto, conf]]},
    ]


def evento(t: float, tipo: str, seat: int, valor: dict, calidad: float = 0.9) -> dict:
    return {"type": tipo, "t": t, "t_end": t, "seat": seat, "value": valor, "quality": calidad}


def construir() -> list[dict]:
    lineas: list[dict] = [{
        "type": "session_start", "version_formato": 1, "origen": "SINTÉTICO: generado por scripts/make_demo_replay.py (no es una grabación real)",
        "alias": {"1": "J1", "2": "J2"},
    }]
    ev = lineas.append
    # Aquí va la ventana de observación del reparto, de 0 a 5 s, en la que ambos miran sus cartas.
    ev(evento(1.0, "vision.brief_event", 1, {"blend": "browInnerUp", "dur": 0.28, "amp": 3.4, "asim_z": 0.6, "sostenida": False}))
    ev(evento(2.2, "vision.blink", 2, {"dur": 0.15, "tasa": 14.0, "z": 0.3}))
    ev(evento(3.0, "rppg.hr", 1, {"hr": 78.0, "snr": 4.0, "z": 0.4, "viejo": 0}, 0.78))
    ev(evento(3.0, "rppg.hr", 2, {"hr": 71.0, "snr": 5.5, "z": 0.1, "viejo": 0}, 0.85))
    # Aquí van las apuestas, desde t igual a 5 s en adelante, en las que el jugador 1 empuja fichas con un
    # movimiento titubeante y apuesta 20.
    ev(evento(5.8, "vision.chip_push", 1, {"rasgos": {"duracion": 1.4, "vel_max": 1.1}, "z": {"duracion": 1.6, "vel_max": -1.2,
       "submov": 1.9, "sparc": -1.4, "pausa": 1.1}, "calidad": 0.9}, 0.9))
    for l in asr(6.8, 1, "apuesto veinte", 0.94):
        ev(l)
    ev(evento(7.2, "audio.table_talk", 1, {"categoria": "positiva", "muletillas": 0, "ritmo": 2.8, "texto": "toma ya"}, 0.8))
    ev(evento(7.5, "rppg.hr", 1, {"hr": 84.0, "snr": 3.0, "z": 1.3, "viejo": 0}, 0.7))
    # Aquí el jugador 2 iguala.
    ev(evento(10.0, "vision.adaptor", 2, {"zona": "boca", "dur": 0.7, "dist_min": 0.2}))
    for l in asr(11.5, 2, "igualo", 0.91):
        ev(l)
    # Aquí va la fase de pedir, en la que el jugador 1 pide carta, con una ventana de robo de 5 s, de t igual
    # a 14,9 a 19,9.
    for l in asr(14.9, 1, "pido carta", 0.93):
        ev(l)
    ev(evento(16.0, "vision.adaptor", 1, {"zona": "nariz", "dur": 0.8, "dist_min": 0.25}))
    ev(evento(17.5, "vision.gaze", 1, {"dur": 0.6, "tipo": "esquiva"}))
    ev(evento(18.0, "vision.fidget", 1, {"z": 1.8, "energia_rel": 3.2}))
    # Aquí enseña la reina de picas con confianza baja y alternativas muy parecidas, así que el sistema pide
    # confirmación (n-best).
    for l in asr(23.0, 1, "enseño reina de picas", 0.52, [("enseño reina de picas", 0.52), ("enseño rey de picas", 0.41),
                                                           ("enseño sota de picas", 0.07)]):
        ev(l)
    # Aquí el jugador elige la opción 1 hablando.
    for l in asr(27.0, 1, "uno", 0.9):
        ev(l)
    # Aquí es el turno del jugador 2, que se planta, y luego el jugador 1 también.
    for l in asr(30.0, 2, "me planto", 0.95):
        ev(l)
    for l in asr(33.0, 1, "me planto", 0.94):
        ev(l)
    # Aquí va la segunda ronda de apuestas, con los dos plantados, en la que abre el jugador 2, por ser la
    # mano 1, y pasa, y el 1 apuesta 30 y el 2 iguala.
    for l in asr(36.0, 2, "paso", 0.93):
        ev(l)
    for l in asr(39.0, 1, "apuesto treinta", 0.94):
        ev(l)
    for l in asr(42.0, 2, "igual", 0.92):
        ev(l)
    # Aquí va el showdown, en el que cada uno enseña su carta oculta.
    for l in asr(46.0, 1, "jugador uno enseña tres de corazones", 0.96):
        ev(l)
    for l in asr(50.0, 2, "jugador dos enseña nueve de diamantes", 0.95):
        ev(l)
    lineas[1:] = sorted(lineas[1:], key=lambda d: d["t"])
    for i, d in enumerate(lineas, 1):
        d["seq"] = i
    return lineas


def main() -> None:
    DESTINO.parent.mkdir(parents=True, exist_ok=True)
    lineas = construir()
    DESTINO.write_text("\n".join(json.dumps(d, ensure_ascii=False) for d in lineas) + "\n", encoding="utf-8")
    print(f"Escribí {len(lineas)} líneas en {DESTINO}")


if __name__ == "__main__":
    main()
