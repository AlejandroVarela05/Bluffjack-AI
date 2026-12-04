"""Aquí tengo un único reloj para todo el sistema, que me da los segundos transcurridos desde el arranque
medidos con un reloj monotónico, es decir, uno que solo avanza y nunca salta hacia atrás.

Lo hago así porque la hora del sistema, la de time.time, puede dar un salto si Windows se sincroniza por
internet o si el usuario cambia la hora, y eso rompería cualquier medición de intervalos, por ejemplo la
ventana de 300 ms hacia cada lado que uso para emparejar la voz con los labios. Así mismo, al tener un único
reloj, los eventos de la cámara, del micrófono y del teclado se pueden comparar entre sí sin problemas.
"""

from __future__ import annotations

import threading
import time

# Guardo el instante de arranque una sola vez, al importar el módulo, para que todas las medidas partan del
# mismo origen.
_t0 = time.monotonic()
_ultimo_ms = 0
_cerrojo = threading.Lock()


def ahora() -> float:
    """Devuelvo los segundos, con decimales, que han pasado desde que arrancó el programa."""
    return time.monotonic() - _t0


def a_ms_mediapipe(t: float) -> int:
    """Convierto un instante en milisegundos enteros y estrictamente crecientes.

    MediaPipe, en modo vídeo, rechaza una marca de tiempo igual o menor que la anterior, y como dos fotogramas
    pueden caer en el mismo milisegundo, si el valor no supera al último le sumo 1. Además uso un cerrojo, ya
    que dos instancias de MediaPipe, una por asiento, pueden llamar a la vez desde hilos distintos.
    """
    global _ultimo_ms
    with _cerrojo:
        ms = int(t * 1000)
        if ms <= _ultimo_ms:
            ms = _ultimo_ms + 1
        _ultimo_ms = ms
        return ms
