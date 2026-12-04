"""Aquí tengo la tubería de visión, que une el seguimiento, las señales y el pulso, y publica eventos en el
bus. Es el componente de visión de MMI y, en un hilo propio, toma el último fotograma de la fuente de vídeo y,
por cada asiento, hace cuatro cosas. Primero sigue la cara, con la malla, los blendshapes y la pose, y las
manos. Después calcula las señales, que son los eventos faciales breves, el parpadeo, la mirada, la mano a la
cara, la inquietud, el empuje de fichas y el tragar, y el pulso (rPPG), y las publica como eventos con su
calidad. En tercer lugar registra la apertura de la boca para saber quién habla y la calidad de cada
modalidad, y por último mide cuánto tarda cada etapa, que es la telemetría para E2.

Lo hago así por varios motivos. El método procesar_fotograma es síncrono y recibe los rastreadores por
inyección, de modo que los tests pueden probar toda la lógica con rastreadores simulados, sin cámara ni
modelos descargados. Los eventos llevan siempre una calidad, y si la cara no se ve o el pulso es ruidoso, el
motor de inferencia los pondera menos o los descarta, lo que es una degradación elegante y no un fallo. Un
asiento que eligió jugar sin análisis biométrico no se procesa en absoluto, así que ni se publican rasgos ni
se registran, lo que respeta de verdad la opción de privacidad y no solo en la interfaz. Durante la
calibración los valores se acumulan en la línea base del jugador en vez de generar eventos. Por último, si
falla una etapa concreta, capturo la excepción y sigo con el siguiente fotograma, de modo que nada tumba la
app.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Any

import numpy as np

from bluffjack.config import ruta_en_raiz
from bluffjack.inference.baseline import LineaBase
from bluffjack.inference.quality import MonitorCalidad, calidad_pulso
from bluffjack.inference.schema import BLENDSHAPES, N_SENALES
from bluffjack.modalities.capture.video_source import VideoSource
from bluffjack.modalities.vision.chip_push import DetectorEmpuje
from bluffjack.modalities.vision.face_tracker import FaceFrame, FaceTracker
from bluffjack.modalities.vision.facial_signals import SenalesFaciales
from bluffjack.modalities.vision.hand_signals import SenalesManos
from bluffjack.modalities.vision.hand_tracker import HandTracker, ManoFrame, debe_ejecutar
from bluffjack.modalities.vision.rppg import EstimadorPulso, media_rgb_piel
from bluffjack.modalities.vision.speaker_lips import ActividadLabios, apertura_boca
from bluffjack.modalities.vision.swallow import DetectorTragar
from bluffjack.runtime import clock
from bluffjack.runtime.bus import Bus
from bluffjack.runtime.events import ModalityEvent, T
from bluffjack.runtime.lifecycle import Componente
from bluffjack.telemetry.latency import Telemetria

log = logging.getLogger(__name__)

# Puntos de la malla de MediaPipe usados para las regiones de piel y del cuello.
FRENTE_SUP, FRENTE_INF, FRENTE_IZQ, FRENTE_DER = 10, 9, 67, 297
MEJILLA_IZQ, MEJILLA_DER, EXT_IZQ, EXT_DER = 205, 425, 234, 454
MENTON, MANDIBULA_IZQ, MANDIBULA_DER = 152, 172, 397
# σ mínima, en latidos por minuto, para normalizar el pulso, y evita z enormes cuando el MAD es casi cero
SIGMA_MIN_HR = 2.0


def regiones_rppg(puntos: np.ndarray) -> dict[str, tuple[int, int, int, int]]:
    """Calculo los rectángulos (x0, y0, x1, y1) de la frente y las dos mejillas, derivados de la malla facial.
    """
    ancho = float(np.linalg.norm(puntos[EXT_IZQ, :2] - puntos[EXT_DER, :2]))
    mx, my = 0.10 * ancho, 0.08 * ancho        # medio ancho y medio alto de cada mejilla, proporcionales a la cara

    def caja(xa: float, ya: float, xb: float, yb: float) -> tuple[int, int, int, int]:
        """Ordeno las esquinas para que (x0, y0) sea siempre la de arriba a la izquierda."""
        return int(min(xa, xb)), int(min(ya, yb)), int(max(xa, xb)), int(max(ya, yb))

    cx_i, cy_i = float(puntos[MEJILLA_IZQ, 0]), float(puntos[MEJILLA_IZQ, 1])
    cx_d, cy_d = float(puntos[MEJILLA_DER, 0]), float(puntos[MEJILLA_DER, 1])
    return {
        "frente": caja(puntos[FRENTE_IZQ, 0], puntos[FRENTE_SUP, 1], puntos[FRENTE_DER, 0], puntos[FRENTE_INF, 1]),
        "mejilla_izq": caja(cx_i - mx, cy_i - my, cx_i + mx, cy_i + my),
        "mejilla_der": caja(cx_d - mx, cy_d - my, cx_d + mx, cy_d + my),
    }


def franja_cuello(puntos: np.ndarray) -> tuple[int, int, int, int]:
    """Calculo la franja bajo la barbilla, construida con los puntos del mentón y la mandíbula, con una altura
    proporcional a la cara.
    """
    x0, x1 = puntos[MANDIBULA_IZQ, 0], puntos[MANDIBULA_DER, 0]
    y0 = puntos[MENTON, 1] + 4
    alto = 0.45 * abs(puntos[FRENTE_SUP, 1] - puntos[MENTON, 1])
    return int(min(x0, x1)), int(y0), int(max(x0, x1)), int(y0 + alto)


def _recorte(frame: np.ndarray, caja: tuple[int, int, int, int]) -> np.ndarray:
    h, w = frame.shape[:2]
    x0, y0, x1, y1 = max(0, caja[0]), max(0, caja[1]), min(w, caja[2]), min(h, caja[3])
    return frame[y0:y1, x0:x1] if x1 > x0 and y1 > y0 else frame[0:0, 0:0]


class VisionComponent(Componente):
    nombre = "vision"
    opcional = True     # sin visión el juego sigue solo con voz, teclado y contexto de juego

    def __init__(
        self,
        bus: Bus,
        config: dict[str, Any],
        fuente: VideoSource,
        labios: ActividadLabios,
        monitor: MonitorCalidad,
        base: LineaBase,
        telemetria: Telemetria | None = None,
        sin_biometria: dict[int, bool] | None = None,
        registro: Any | None = None,
        face_tracker: FaceTracker | None = None,
        hand_tracker: HandTracker | None = None,
    ) -> None:
        super().__init__(bus)
        self.config = config
        self.fuente = fuente
        self.labios = labios
        self.monitor = monitor
        self.base = base
        self.telemetria = telemetria or Telemetria()
        self.sin_biometria = sin_biometria if sin_biometria is not None else {1: False, 2: False}
        self.registro = registro
        modelos = ruta_en_raiz("data/models")
        self.face = face_tracker or FaceTracker(modelos / "face_landmarker.task", config["vision"]["face_min_conf"])
        self.hand = hand_tracker or HandTracker(modelos / "hand_landmarker.task")
        v = config["vision"]
        espejo = bool(v["mirror"])
        self.faciales = {s: SenalesFaciales(s, base, espejo=espejo) for s in (1, 2)}
        self.manos = {s: SenalesManos(s) for s in (1, 2)}
        zona = tuple(v["pot_zone"])
        self.empujes = {s: DetectorEmpuje(s, zona) for s in (1, 2)}      # type: ignore[arg-type]
        self.pulsos = {s: EstimadorPulso(config["rppg"]["method"]) for s in (1, 2)}
        self.tragos = {s: DetectorTragar(s) for s in (1, 2)}
        self._nariz_y: dict[int, float] = {}
        self.calibrando: set[int] = set()
        self.ultimo: dict[int, dict[str, Any]] = {1: {}, 2: {}}          # datos para dibujar el modo rayos X
        self._n = 0
        self._voz_activa = False
        self._t_pulso = {1: 0.0, 2: 0.0}
        self._t_ultimo_cara_perdida = {1: 0.0, 2: 0.0}
        self._t_fidget = {1: 0.0, 2: 0.0}
        self._ultimo_t_procesado = 0.0
        self._hilo: threading.Thread | None = None
        self._corriendo = False
        self._en_ventana = False
        self._hr_calibracion: dict[int, list[float]] = {1: [], 2: []}
        bus.suscribir(T.VOICE_START, lambda e: setattr(self, "_voz_activa", True))
        bus.suscribir(T.VOICE_END, lambda e: setattr(self, "_voz_activa", False))
        bus.suscribir(T.STATE, self._al_estado)

    # A partir de aquí va el ciclo de vida.
    def preparar(self) -> None:
        self.face.preparar()
        self.hand.preparar()

    def iniciar(self) -> None:
        self._corriendo = True
        self._hilo = threading.Thread(target=self._bucle, name="hilo-vision", daemon=True)
        self._hilo.start()

    def parar(self) -> None:
        self._corriendo = False
        if self._hilo is not None:
            self._hilo.join(timeout=2.0)

    def _bucle(self) -> None:
        fps = float(self.config["capture"]["fps"])
        while self._corriendo:
            frame, t = self.fuente.ultimo_fotograma()
            if frame is None or t == self._ultimo_t_procesado:
                time.sleep(0.004)
                continue
            self._ultimo_t_procesado = t
            try:
                self.procesar_fotograma(frame, t, fps)
            # un fotograma malo nunca debe parar la visión
            except Exception:  # noqa: BLE001
                log.exception("Fallo procesando un fotograma")
                self.marcar("degraded", "error en un fotograma")

    def _al_estado(self, ev: ModalityEvent) -> None:
        v = ev.value if isinstance(ev.value, dict) else {}
        if v.get("evento") in ("reparto", "ventana_robo"):
            self._en_ventana = True
        elif v.get("evento") in ("turno_apuesta", "turno_pedir"):
            self._en_ventana = False

    # A partir de aquí va la calibración.
    def iniciar_calibracion(self, asiento: int) -> None:
        self.calibrando.add(asiento)
        self._hr_calibracion[asiento] = []
        self.empujes[asiento].modo_calibracion = True
        self.empujes[asiento].referencias.clear()

    def terminar_calibracion(self, asiento: int, t: float | None = None) -> dict[str, Any]:
        """Cierro la línea base de ese asiento y devuelvo un resumen, que registra la sesión."""
        self.calibrando.discard(asiento)
        self.empujes[asiento].modo_calibracion = False
        self.manos[asiento].calibrar_inquietud(clock.ahora() if t is None else t)
        hrs = self._hr_calibracion[asiento]
        for h in hrs:
            self.base.acumular(asiento, "hr", h)
        self.base.cerrar(asiento)
        resumen = {"base": self.base.exportar(asiento), "n_empujes": len(self.empujes[asiento].referencias),
                   "n_hr": len(hrs)}
        if self.registro is not None:
            self.registro.escribir({"type": "calibration", "seat": asiento, **resumen})
        return resumen

    # A partir de aquí va el procesado de un fotograma.
    def procesar_fotograma(self, frame: np.ndarray, t: float, fps: float = 30.0) -> None:
        """Proceso un fotograma completo. Es síncrono y no tiene efectos ocultos, y es justo lo que prueban
        los tests.
        """
        t0 = time.perf_counter()
        caras = self.face.procesar(frame, t)
        self.telemetria.marcar("cara", t0, time.perf_counter())

        manos: list[ManoFrame] = []
        hz = self.config["vision"]["hands_hz_push"] if any(e.necesita_30hz for e in self.empujes.values()) \
            else self.config["vision"]["hands_hz_idle"]
        if debe_ejecutar(self._n, fps, hz):
            t1 = time.perf_counter()
            manos = self.hand.procesar(frame, t)
            self.telemetria.marcar("manos", t1, time.perf_counter())
        self._n += 1

        for seat in (1, 2):
            if self.sin_biometria.get(seat):
                continue                       # privacidad, ya que este asiento no se analiza ni se registra
            cara = caras.get(seat)
            manos_asiento = [m for m in manos if m.asiento == seat]
            self.monitor.fotograma(seat, cara is not None, bool(manos_asiento))
            if cara is None:
                self._cara_perdida(seat, t)
            else:
                self._procesar_cara(seat, cara, frame, t, manos_asiento)
            self._procesar_manos(seat, cara, manos_asiento, t)
        self.telemetria.marcar("vision_total", t0, time.perf_counter())

    # A partir de aquí va la cara.
    def _cara_perdida(self, seat: int, t: float) -> None:
        self.ultimo[seat] = {}
        if t - self._t_ultimo_cara_perdida[seat] > 1.0:
            self._t_ultimo_cara_perdida[seat] = t
            self._pub(T.FACE_LOST, seat, None, 0.0, t)

    def hablando(self, seat: int, t: float) -> bool:
        """Compruebo si este asiento habla, que ocurre cuando hay voz y es quien más mueve los labios, o el
        único que se ve.
        """
        if not self._voz_activa:
            return False
        mia = self.labios.actividad(seat, t - 0.5, t)
        otra = self.labios.actividad(2 if seat == 1 else 1, t - 0.5, t)
        return mia is not None and (otra is None or mia >= otra)

    def _procesar_cara(self, seat: int, cara: FaceFrame, frame: np.ndarray, t: float, manos: list[ManoFrame]) -> None:
        self.labios.registrar(seat, t, apertura_boca(cara.puntos))
        self.ultimo[seat] = {"puntos": cara.puntos, "manos": manos}
        if self.calibrando and seat in self.calibrando:
            self.faciales[seat].acumular_calibracion(cara.blend, cara.pose)
        habla = self.hablando(seat, t)
        t1 = time.perf_counter()
        for ev in self.faciales[seat].fotograma(t, cara.blend, cara.pose, habla):
            self._pub(getattr(T, ev["kind"]), seat, ev["value"], 1.0, t)
        self.telemetria.marcar("senales_faciales", t1, time.perf_counter())
        self._pulso(seat, cara, frame, t, habla)
        self._tragar(seat, cara, frame, t, habla)
        if self.registro is not None:
            self.registro.escribir_fotograma(seat, t, self._vector_fotograma(cara, t, seat))

    def _pulso(self, seat: int, cara: FaceFrame, frame: np.ndarray, t: float, habla: bool) -> None:
        t1 = time.perf_counter()
        est = self.pulsos[seat]
        piel = 0.0
        for nombre, caja in regiones_rppg(cara.puntos).items():
            r = media_rgb_piel(_recorte(frame, caja))
            if r is not None:
                est.agregar(nombre, r[0], t)
                piel = max(piel, r[1])
        if t - self._t_pulso[seat] >= 1.0:                      # una estimación por segundo
            self._t_pulso[seat] = t
            res = est.estimar(t, hablando=habla)
            if res is not None:
                calidad = calidad_pulso(res["snr"])
                if seat in self.calibrando:
                    self._hr_calibracion[seat].append(res["hr"])
                med = self.base.mediana(seat, "hr")
                sigma = max(1.4826 * self.base._mad.get((seat, "hr"), 0.0), SIGMA_MIN_HR)
                z = float(np.clip((res["hr"] - med) / sigma, -3.5, 3.5)) if self.base.tiene(seat, "hr") else 0.0
                self.monitor.publicar(seat, "pulso", calidad)
                self._pub(T.PULSE, seat, {**res, "z": z}, calidad, t)
        self.telemetria.marcar("rppg", t1, time.perf_counter())

    def _tragar(self, seat: int, cara: FaceFrame, frame: np.ndarray, t: float, habla: bool) -> None:
        """Alimento el detector de tragar saliva con la franja bajo la barbilla. Lo hallé con E5, ya que antes
        nunca se llamaba.

        Para empezar recorto la franja del cuello y la reduzco siempre al mismo tamaño, porque el flujo óptico
        necesita fotogramas comparables. Después le resto al flujo el cabeceo, medido con el movimiento
        vertical de la nariz pasado a la escala de la franja reducida, y le paso la proporción de piel
        visible. Con barba o cuello tapado la calidad baja y no publica nada.
        """
        try:
            import cv2

            caja = franja_cuello(cara.puntos)
            franja = _recorte(frame, caja)
            if franja.size == 0 or franja.shape[0] < 4 or franja.shape[1] < 4:
                return
            piel = media_rgb_piel(franja)
            proporcion = piel[1] if piel is not None else 0.0
            gris = cv2.cvtColor(cv2.resize(franja, (64, 32)), cv2.COLOR_BGR2GRAY)
            nariz_y = float(cara.puntos[1, 1])
            previa = self._nariz_y.get(seat)
            self._nariz_y[seat] = nariz_y
            # paso de píxeles originales a píxeles de la franja reducida
            escala = 32.0 / max(franja.shape[0], 1)
            mov_nariz = (nariz_y - previa) * escala if previa is not None else 0.0
            ev = self.tragos[seat].fotograma(t, gris, proporcion, mov_nariz, cara.blend.get("jawOpen", 0.0), habla)
            if ev is not None:
                self._pub(T.SWALLOW, seat, ev["value"], ev["quality"], t)
        # una etapa que falla no debe tumbar el resto, como explico en la docstring del módulo
        except Exception:  # noqa: BLE001
            log.exception("Fallo en el detector de tragar saliva (asiento %s)", seat)

    def _vector_fotograma(self, cara: FaceFrame, t: float, seat: int) -> np.ndarray:
        """Devuelvo las 65 señales por fotograma que se guardan para entrenar el encoder, y nunca se guardan
        imágenes.
        """
        v = np.zeros(N_SENALES, dtype=np.float32)
        for i, nombre in enumerate(BLENDSHAPES):
            v[i] = cara.blend.get(nombre, 0.0)
        n = len(BLENDSHAPES)
        v[n: n + 3] = (cara.pose["yaw"], cara.pose["pitch"], cara.pose["roll"])
        h, vv = SenalesFaciales._mirada(cara.blend)
        v[n + 3], v[n + 4] = h, vv
        v[n + 8] = apertura_boca(cara.puntos)
        p = self.pulsos[seat].ultimo or {}
        v[n + 9], v[n + 10] = p.get("hr", 0.0), p.get("snr", 0.0)
        v[n + 11], v[n + 12] = cara.ancho_cara_px, 1.0
        return v

    # A partir de aquí van las manos y el empuje.
    def _procesar_manos(self, seat: int, cara: FaceFrame | None, manos: list[ManoFrame], t: float) -> None:
        sm = self.manos[seat]
        puntos_cara = cara.puntos if cara is not None else None
        for ev in sm.fotograma(t, [m.puntos for m in manos], puntos_cara, self._en_ventana):
            self._pub(getattr(T, ev["kind"]), seat, ev["value"], 1.0, t)
        if manos:
            self._pub_si_cambia_inquietud(seat, sm.inquietud(t), t)
        ancho, alto = self.config["capture"]["width"], self.config["capture"]["height"]
        muneca = None
        tam = 1.0
        if manos:
            m = manos[0]
            muneca = np.array([m.puntos[0, 0] / ancho, m.puntos[0, 1] / alto])
            tam = m.tam_mano / ancho
        ev = self.empujes[seat].fotograma(t, muneca, tam)
        if ev is not None:
            self._pub(T.PUSH, seat, ev["value"], ev["quality"], t)

    def _pub_si_cambia_inquietud(self, seat: int, valor: float, t: float) -> None:
        if t - self._t_fidget[seat] < 0.5:        # a 2 Hz basta, porque a 30 Hz inundaría el bus sin aportar nada
            return
        self._t_fidget[seat] = t
        z = float(np.clip(np.log(max(valor, 1e-3)) * 1.5, -3.5, 3.5))   # paso de razón de energías a una escala tipo z
        self._pub(T.FIDGET, seat, {"z": z, "energia_rel": valor}, 1.0, t)

    # A partir de aquí va la publicación de eventos.
    def _pub(self, tipo: str, seat: int, valor: Any, calidad: float, t: float) -> None:
        self.bus.publicar(ModalityEvent(kind=tipo, seat=seat, value=valor, quality=float(calidad), t_start=t, t_end=t))
