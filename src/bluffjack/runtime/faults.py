"""Aquí gestiono los fallos que puedo provocar a voluntad para la demostración y para el experimento E7, con
las teclas F5 a F9. Guardo qué fallos están activos y se los ofrezco a las fuentes de captura, que los aplican
a su señal, por ejemplo cortando la cámara, añadiendo ruido al micrófono, tapando una cara, silenciando el
micro u oscureciendo la imagen.

Lo hago así porque la rúbrica y la defensa, donde la demo en directo vale un 30 %, premian que enseñe qué pasa
cuando falla algo. En lugar de improvisar en la defensa, desenchufando el móvil o tapándome la cara con la
mano, pulso una tecla y el fallo ocurre de forma limpia y repetible. Además, cada fallo se activa y se
desactiva con la misma tecla y se registra como evento fault, para que E7 mida el tiempo de recuperación.
"""

from __future__ import annotations

import threading

# Relación entre cada tecla y el nombre del fallo, según la sección 18.4 y debug_panels.
FALLOS_POR_TECLA = {
    "F5": "camara_cortada",
    "F6": "ruido",
    "F7": "tapar_cara",
    "F8": "micro_silenciado",
    "F9": "oscurecer",
}


class Fallos:
    """Aquí guardo el conjunto de fallos activos, y es seguro entre hilos."""

    def __init__(self) -> None:
        self._activos: set[str] = set()
        self._asiento_tapado = 2        # asiento al que afecta tapar_cara, que por defecto es el 2
        self._cerrojo = threading.Lock()

    def alternar(self, nombre: str) -> bool:
        """Activo el fallo si estaba apagado y lo apago si estaba activo, y devuelvo el estado nuevo."""
        with self._cerrojo:
            if nombre in self._activos:
                self._activos.discard(nombre)
                return False
            self._activos.add(nombre)
            return True

    def activo(self, nombre: str) -> bool:
        with self._cerrojo:
            return nombre in self._activos

    @property
    def asiento_tapado(self) -> int:
        return self._asiento_tapado

    def todos(self) -> list[str]:
        with self._cerrojo:
            return sorted(self._activos)
