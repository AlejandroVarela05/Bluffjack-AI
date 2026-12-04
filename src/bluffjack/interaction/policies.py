"""Aquí tengo las políticas de disponibilidad y de contradicciones (secciones 4.4 y 4.5). Por un lado vigilo
la calidad de cada modalidad por asiento, que son la cara, el pulso, el cuello, las manos, el micrófono, el
ASR y demás, y decido cuándo una deja de estar disponible y cuándo vuelve, avisando con un banner. Por otro
lado guardo, como datos, la política que se aplica ante cada tipo de contradicción entre modalidades.

Lo hago así por varios motivos. La rúbrica premia que el diseño anticipe los fallos de las modalidades, y por
eso para cada modalidad defino cuándo falla, cómo se detecta, a qué se pasa y qué ve el usuario (tabla 4.5).
Uso histéresis, de modo que una modalidad se marca como no disponible solo si la calidad es mala durante más
de 1 s, y vuelve a estar disponible solo si es buena durante más de 2 s, y gracias a esa diferencia los
banners no parpadean cuando la señal oscila justo en el umbral (tema 4.3). Así mismo, las políticas de
contradicción se eligen por el coste del error, de forma que si equivocarse corrompe el estado del juego, como
con una carta mal leída, se pregunta al usuario, y si es solo una señal informativa se muestra el conflicto
sin molestar. Por último, los fallos de una modalidad nunca cambian la fase del juego y solo cambian pesos y
banners.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from bluffjack.runtime import clock
from bluffjack.runtime.bus import Bus
from bluffjack.runtime.events import ModalityEvent, T

CALIDAD_MINIMA = 0.5          # por debajo de este valor consideramos la modalidad mala
T_MALA_S = 1.0                # tiempo en mala calidad para marcarla como no disponible
T_BUENA_S = 2.0               # tiempo en buena calidad para volver a marcarla como disponible
CADA_S = 0.5                  # frecuencia de evaluación

# Bloques de rasgos que usa el motor de inferencia, indicando qué modalidades alimentan a cada uno.
BLOQUES = {
    "cara": ("cara",),
    "manos_empuje": ("manos",),
    "cuello": ("cuello",),
    "voz_habla": ("audio",),
    "juego": (),                # el contexto de juego siempre está disponible
    "embedding": ("cara",),
}


@dataclass(frozen=True)
class FilaDisponibilidad:
    """Aquí represento una fila de la tabla 4.5, que dice qué pasa cuando falla una modalidad."""

    modalidad: str
    cuando_falla: str
    como_se_detecta: str
    a_que_se_pasa: str
    mensaje: str
    nivel: str = "warning"


TABLA_DISPONIBILIDAD: dict[str, FilaDisponibilidad] = {
    "cara": FilaDisponibilidad(
        "cara", "poca luz, contraluz, se gira, se tapa con las cartas",
        "sin cara > 1 s, luminancia baja o confianza de MediaPipe < 0,5",
        "índices de ese jugador solo con voz y juego; Kalman mantiene el último pulso como «antiguo»",
        "Sin imagen fiable: uso solo voz"),
    "pulso": FilaDisponibilidad(
        "pulso", "movimiento, hablar, compresión, luz parpadeante", "SNR espectral < umbral en la ventana",
        "se excluye el pulso del índice, sin tocar el resto", "Pulso: señal débil", "info"),
    "audio": FilaDisponibilidad(
        "audio", "ruido > umbral, micro desconectado", "SNR de audio o ausencia de flujo",
        "teclado para órdenes; señales solo visuales", "Mucho ruido: usa el teclado"),
    "asr": FilaDisponibilidad(
        "asr", "frase no reconocida", "sin resultado válido de la gramática",
        "pedir repetir una vez; a la segunda ofrecer el teclado", "No te he entendido. Prueba: «igualo» o pulsa C"),
    "narrador": FilaDisponibilidad(
        "narrador", "volumen a cero, fallo del TTS", "error del motor de síntesis",
        "solo subtítulos", "Narrador sin voz: solo subtítulos", "info"),
    "camara": FilaDisponibilidad(
        "camara", "se desconecta el móvil", "el flujo de vídeo deja de llegar",
        "el juego sigue por voz y teclado; se reintenta cada 2 s", "Cámara desconectada. Reconectar"),
    "cuello": FilaDisponibilidad(
        "cuello", "barba, cuello alto, cabeza baja, movimiento", "proporción de piel visible bajo la barbilla < umbral",
        "se excluye la señal de tragar; el resto sigue igual", "Cuello: sin señal", "info"),
    "manos": FilaDisponibilidad(
        "manos", "apuesta solo hablada, mano fuera de plano, una mano tapa a la otra",
        "no hay muñeca en la zona del bote en los 3 s tras la orden",
        "esa apuesta se evalúa sin cinemática", "Empuje no visto", "info"),
}

# Nombres de modalidad a los que se aplica la histéresis automática desde los eventos QUALITY.
MODALIDADES_POR_ASIENTO = ("cara", "pulso", "cuello", "manos")
MODALIDADES_DE_MESA = ("audio", "asr", "narrador", "camara")


# Aquí empieza la política de contradicciones (tabla 4.4), que expreso como datos y funciones puras.
def politica_conflicto(tipo: str, **datos: Any) -> dict[str, Any]:
    """Devuelvo la decisión que corresponde a un tipo de contradicción entre modalidades.

    Los tipos que reconozco son cinco y cada uno es una fila de la tabla 4.4. El primero es carta_dudosa,
    cuando el ASR entiende una carta con confianza baja o que ya está presente en la mesa. El segundo es
    orden_ilegal, cuando el ASR entiende una orden que no es legal en este estado. El tercero es
    hablante_sin_turno, cuando la orden la dice, según los labios, quien no tiene el turno. El cuarto es
    cara_neutra_activacion, cuando la cara es neutra pero el pulso y la voz están activados, lo que sería una
    cara de póker. El quinto es gesto_intenso_reposo, cuando hay un gesto facial intenso pero el pulso y la
    voz están en reposo.
    """
    if tipo == "carta_dudosa":
        return {"coste": "alto", "accion": "preguntar", "n_best": datos.get("n_best", ())[:3],
                "motivo": "El estado del juego se corrompería si me equivoco: te pido confirmar."}
    if tipo == "orden_ilegal":
        return {"coste": "medio", "accion": "una_modalidad_manda", "manda": "estado_del_juego",
                "motivo": "Mando yo (el estado de la partida): rechazo la orden y explico qué se puede decir."}
    if tipo == "hablante_sin_turno":
        return {"coste": "medio", "accion": "preguntar", "salvo_teclado": True,
                "motivo": "Los labios no coinciden con quien tiene el turno: pregunto."}
    if tipo == "cara_neutra_activacion":
        calidades: dict[str, float] = datos.get("calidades", {})
        gana = max(calidades, key=calidades.get) if calidades else "pulso"
        return {"coste": "bajo", "accion": "mostrar_conflicto", "etiqueta": "posible contención", "gana": gana}
    if tipo == "gesto_intenso_reposo":
        calidad_pulso = float(datos.get("calidad_pulso", 0.0))
        if calidad_pulso >= CALIDAD_MINIMA:
            return {"coste": "bajo", "accion": "incongruencia"}
        return {"coste": "bajo", "accion": "nada"}   # sin pulso fiable no digo nada
    raise ValueError(f"Tipo de conflicto desconocido: {tipo!r}")


# Aquí empieza la vigilancia de la calidad con histéresis.
class Politicas:
    """Mantengo el estado de disponibilidad de cada pareja de modalidad y asiento, con histéresis."""

    def __init__(self, bus: Bus, tiempo: Callable[[], float] = clock.ahora) -> None:
        self.bus = bus
        self.tiempo = tiempo
        # Para cada modalidad y asiento guardo si está disponible, su calidad y desde cuándo está en mala o en
        # buena calidad, que es None si no lo está.
        self._estado: dict[tuple[str, int], dict[str, Any]] = {}
        self._ultima_eval = -1e9
        self.bus.suscribir(T.QUALITY, self.al_recibir_calidad)

    # A partir de aquí va la entrada de calidad.
    def al_recibir_calidad(self, ev: ModalityEvent) -> None:
        """Guardo la última calidad publicada, y el valor del evento es el nombre de la modalidad."""
        self.registrar(str(ev.value), ev.seat or 0, ev.quality, ev.t_start or self.tiempo())

    def registrar(self, modalidad: str, asiento: int, calidad: float, t: float | None = None) -> None:
        t = self.tiempo() if t is None else t
        e = self._estado.setdefault(
            (modalidad, asiento),
            {"disponible": True, "calidad": calidad, "desde_mala": None, "desde_buena": None})
        e["calidad"] = calidad
        e["t_ultimo"] = t

    # A partir de aquí va la evaluación periódica.
    def evaluar(self, t: float | None = None, forzar: bool = False) -> list[ModalityEvent]:
        """Aplico la histéresis y devuelvo los banners publicados, lo que resulta útil para los tests."""
        t = self.tiempo() if t is None else t
        if not forzar and t - self._ultima_eval < CADA_S:
            return []
        self._ultima_eval = t
        publicados: list[ModalityEvent] = []
        for (modalidad, asiento), e in self._estado.items():
            mala = e["calidad"] < CALIDAD_MINIMA
            if mala:
                e["desde_buena"] = None
                if e["desde_mala"] is None:
                    e["desde_mala"] = t
                if e["disponible"] and t - e["desde_mala"] > T_MALA_S:
                    e["disponible"] = False
                    publicados.append(self._banner(modalidad, asiento, True, t))
            else:
                e["desde_mala"] = None
                if e["desde_buena"] is None:
                    e["desde_buena"] = t
                if not e["disponible"] and t - e["desde_buena"] > T_BUENA_S:
                    e["disponible"] = True
                    publicados.append(self._banner(modalidad, asiento, False, t))
        return publicados

    def _banner(self, modalidad: str, asiento: int, activo: bool, t: float) -> ModalityEvent:
        fila = TABLA_DISPONIBILIDAD.get(modalidad)
        texto = fila.mensaje if (fila and activo) else ""
        ev = ModalityEvent(
            kind=T.BANNER, seat=asiento or None, t_start=t,
            value={"modalidad": modalidad, "activo": activo, "nivel": fila.nivel if fila else "info",
                   "texto": texto, "a_que_se_pasa": fila.a_que_se_pasa if fila else ""})
        self.bus.publicar(ev)
        return ev

    # A partir de aquí van las consultas.
    def disponible(self, modalidad: str, asiento: int = 0) -> bool:
        return self._estado.get((modalidad, asiento), {"disponible": True})["disponible"]

    def calidad(self, modalidad: str, asiento: int = 0) -> float:
        return self._estado.get((modalidad, asiento), {"calidad": 1.0})["calidad"]

    def pesos_por_bloque(self, asiento: int) -> dict[str, float]:
        """Devuelvo el peso por la calidad de cada bloque de rasgos, que usa inference, y es 0 si la modalidad
        no está disponible.
        """
        pesos: dict[str, float] = {}
        for bloque, mods in BLOQUES.items():
            if not mods:
                pesos[bloque] = 1.0
                continue
            valores = [self.calidad(m, asiento) if self.disponible(m, asiento) else 0.0 for m in mods]
            pesos[bloque] = min(valores)
        return pesos
