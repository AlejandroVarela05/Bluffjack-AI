"""Aquí defino los mensajes entre el servidor y el navegador, todos en un único sitio (sección 18.5). Tengo
una función por cada tipo de mensaje, que construye el diccionario con los campos type, seq, t y v, donde v es
la versión del protocolo, y una función que valida lo que llega del navegador y rechaza lo que no reconoce.

Lo hago así por varios motivos. Todo mensaje lleva seq, un contador, y t, el reloj común en segundos, de modo
que el navegador puede detectar mensajes perdidos o desordenados y el servidor mide la latencia hasta el
pintado. El servidor manda siempre el estado completo, en el mensaje state, cuando cambia, y nunca
diferencias, así que una pestaña que se recarga o se reconecta se recupera sola, sin lógica de sincronización.
Así mismo, centralizar los mensajes evita que servidor y navegador se contradigan y hace que el protocolo sea
fácil de documentar y de probar, ya que hay un test que comprueba que cada tipo se construye y que lo inválido
se rechaza. Por último, validar la entrada del navegador es seguridad básica, porque aunque la web sea local
no me fío de lo que llega.
"""

from __future__ import annotations

import itertools
from typing import Any

from bluffjack.runtime import clock

VERSION = 1
_seq = itertools.count(1)

# Tipos que envía el servidor al navegador y los que puede enviar el navegador al servidor.
SERVIDOR_A_NAVEGADOR = {"hello", "state", "signals", "transcript", "narrator", "confirm_request", "banner",
                        "showdown", "profile", "telemetry", "sound", "calibration", "summary", "rejected",
                        "keyboard_feedback", "fault", "gesture_check"}
NAVEGADOR_A_SERVIDOR = {"key", "click", "confirm", "seat_setup", "debug_fault", "paint", "ping"}

ACCIONES_CLICK = {"listo", "siguiente", "terminar", "reintentar", "calibrado", "sin_biometria", "borrar_perfil",
                  "borrar_sesion", "borrar_todo", "salir", "xray", "ver_perfil", "informe", "deshacer", "ayuda",
                  "repetir", "pasar", "igualar", "retirarse", "pedir", "plantarse", "no_ensenar", "reconectar"}


def _base(tipo: str, **carga: Any) -> dict[str, Any]:
    """Cabecera común de todos los mensajes del servidor."""
    return {"type": tipo, "seq": next(_seq), "t": round(clock.ahora(), 4), "v": VERSION, **carga}


# A partir de aquí van los mensajes del servidor al navegador.
def hello(config_publica: dict[str, Any], estado: dict[str, Any]) -> dict[str, Any]:
    return _base("hello", config=config_publica, state=estado)


def state(snapshot: dict[str, Any], evento: str = "", veredicto: dict | None = None, extra: dict | None = None) -> dict[str, Any]:
    return _base("state", evento=evento, state=snapshot, veredicto=veredicto, **(extra or {}))


def signals(datos: dict[str, Any]) -> dict[str, Any]:
    return _base("signals", **datos)


def transcript(texto: str, confianza: float, asiento: int | None, final: bool = True, nbest: list | None = None) -> dict[str, Any]:
    return _base("transcript", texto=texto, confianza=round(confianza, 3), seat=asiento, final=final, nbest=nbest or [])


def narrator(texto: str, asiento: int | None = None, prioridad: int = 1) -> dict[str, Any]:
    return _base("narrator", texto=texto, seat=asiento, prioridad=prioridad)


def confirm_request(candidatas: list[str], motivo: str, asiento: int | None, timeout_s: float = 15.0) -> dict[str, Any]:
    return _base("confirm_request", candidatas=candidatas, motivo=motivo, seat=asiento, timeout_s=timeout_s)


def banner(modalidad: str, nivel: str, texto: str, activo: bool = True, asiento: int | None = None,
           legales: list[str] | None = None) -> dict[str, Any]:
    return _base("banner", modalidad=modalidad, nivel=nivel, texto=texto, activo=activo, seat=asiento, legales=legales or [])


def showdown(datos: dict[str, Any]) -> dict[str, Any]:
    return _base("showdown", **datos)


def profile(datos: dict[str, Any]) -> dict[str, Any]:
    return _base("profile", **datos)


def telemetry(latencias: dict[str, Any], recursos: dict[str, Any], fallos: list[str]) -> dict[str, Any]:
    return _base("telemetry", latencias=latencias, recursos=recursos, fallos=fallos)


def sound(nombre: str) -> dict[str, Any]:
    return _base("sound", nombre=nombre)


def calibration(asiento: int, progreso: float, tramo: str, consejo: str = "", listo: bool = False, paso: int = 1,
                n_pasos: int = 4, resto_s: float = 0.0, turno_lectura: int | None = None) -> dict[str, Any]:
    return _base("calibration", seat=asiento, progreso=round(progreso, 3), tramo=tramo, consejo=consejo, listo=listo,
                 paso=paso, n_pasos=n_pasos, resto_s=round(resto_s, 1), turno_lectura=turno_lectura)


def summary(datos: dict[str, Any]) -> dict[str, Any]:
    return _base("summary", **datos)


def gesture_check(estado: dict[str, Any]) -> dict[str, Any]:
    return _base("gesture_check", **estado)


def rejected(motivo: str, legales: list[str], asiento: int | None, orden: str | None = None) -> dict[str, Any]:
    return _base("rejected", motivo=motivo, legales=legales, seat=asiento, orden=orden)


def keyboard_feedback(datos: dict[str, Any]) -> dict[str, Any]:
    return _base("keyboard_feedback", **datos)


def fault(nombre: str, activo: bool) -> dict[str, Any]:
    return _base("fault", nombre=nombre, activo=activo)


# A partir de aquí van los mensajes del navegador al servidor.
class MensajeInvalido(ValueError):
    """Se lanza cuando el navegador mandó algo que no reconozco."""


def validar_cliente(msg: Any) -> dict[str, Any]:
    """Compruebo que el mensaje es uno permitido y que tiene los campos mínimos, y si no, lanzo
    MensajeInvalido.
    """
    if not isinstance(msg, dict):
        raise MensajeInvalido("el mensaje debe ser un objeto JSON")
    tipo = msg.get("type")
    if tipo not in NAVEGADOR_A_SERVIDOR:
        raise MensajeInvalido(f"tipo de mensaje desconocido: {tipo!r}")
    if tipo == "key":
        if not isinstance(msg.get("key"), str) or not 0 < len(msg["key"]) <= 16:
            raise MensajeInvalido("key necesita una tecla de texto corta")
    elif tipo == "click":
        if msg.get("action") not in ACCIONES_CLICK:
            raise MensajeInvalido(f"acción de click desconocida: {msg.get('action')!r}")
    elif tipo == "confirm":
        if msg.get("choice") not in (1, 2, 3, 0):
            raise MensajeInvalido("confirm necesita choice 0-3")
    elif tipo == "seat_setup":
        if msg.get("seat") not in (1, 2):
            raise MensajeInvalido("seat_setup necesita seat 1 o 2")
        if msg.get("nivel", "novato") not in ("novato", "intermedio", "experto"):
            raise MensajeInvalido("nivel no válido")
        nombre = str(msg.get("nombre", "")).strip()
        if len(nombre) > 32:
            raise MensajeInvalido("el nombre es demasiado largo")
    elif tipo == "debug_fault":
        if msg.get("key") not in ("F5", "F6", "F7", "F8", "F9"):
            raise MensajeInvalido("debug_fault solo acepta F5-F9")
    elif tipo == "paint":
        if not isinstance(msg.get("dt_ms"), (int, float)) or msg["dt_ms"] < 0 or msg["dt_ms"] > 60_000:
            raise MensajeInvalido("paint necesita dt_ms razonable")
    return msg
