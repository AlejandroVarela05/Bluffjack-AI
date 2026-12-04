"""Aquí tengo el servidor web local, que sirve la mesa y se comunica con el navegador (sección 8.1). Levanto
una aplicación FastAPI que hace cuatro cosas. Sirve la carpeta frontend como archivos estáticos, sin paso de
compilación, ofrece un WebSocket en /ws por el que baja el estado de la mesa y las señales a 10 Hz y por el
que el navegador devuelve teclas y clics como eventos, ofrece el vídeo de cada asiento en /video/1 y /video/2
como MJPEG desde memoria, y ejecuta en segundo plano el bus de eventos y el bucle periódico de la aplicación a
20 Hz.

Lo hago así por varios motivos. Una web local da más libertad visual, con CSS 3D, animaciones e imágenes,
accesibilidad del navegador, con ARIA y zoom, y una separación limpia entre vista y lógica. El coste es un
salto de red local entre la lógica y la pantalla, que mido en E2 desde el evento hasta el pintado, y por eso
descarté PySide6, que es menos visual, pygame, que tiene texto y accesibilidad pobres, y React con Vite, que
añade Node y un paso de compilación que complica reproducir. Además, el servidor es la única autoridad, ya que
el navegador nunca decide nada del juego y solo pinta lo que le dicen y envía las teclas. Todo funciona sin
internet y sin instalar Node, porque las librerías necesarias van dentro del repositorio. Por último, cuando
se desconecta un cliente, cancelo sus tareas pero no paro el juego, de modo que se puede recargar la página.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from typing import Any

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from bluffjack.app import Aplicacion
from bluffjack.config import RAIZ
from bluffjack.runtime.events import ModalityEvent, Status, T
from bluffjack.web import protocol
from bluffjack.web.debug_panels import alternar_fallo, mensaje_telemetria
from bluffjack.web.video_stream import generador_mjpeg

log = logging.getLogger(__name__)
FRONTEND = RAIZ / "frontend"
HZ_TICK = 20
HZ_SENALES = 10

# Relaciono el nombre del componente con la modalidad que ve el usuario en el banner.
MODALIDAD_DE_COMPONENTE = {"camara": "camara", "vision": "camara", "microfono": "audio", "audio": "audio",
                           "narrador": "narrador"}


class PuenteWeb:
    """Traduzco eventos del bus a mensajes del protocolo y los reparto a todos los navegadores conectados."""

    def __init__(self, app: Aplicacion) -> None:
        self.app = app
        self.clientes: set[WebSocket] = set()
        self._cola: asyncio.Queue[dict[str, Any]] | None = None
        for tipo, funcion in (
            (T.STATE, self._estado), (T.NARRATOR, self._narrador), (T.ASR, self._transcripcion),
            (T.CONFIRM_REQUEST, self._confirmacion), (T.BANNER, self._banner), (T.SHOWDOWN, self._showdown),
            (T.SOUND, self._sonido), (T.STATUS, self._status), (T.REJECTED, self._rechazo),
            (T.CALIBRATION, self._calibracion), (T.VOICE_START, self._voz), (T.GESTURE_CHECK, self._gestos),
        ):
            app.bus.suscribir(tipo, funcion)

    # A partir de aquí va el envío.
    def emitir(self, msg: dict[str, Any]) -> None:
        """Guardo el mensaje para enviarlo, y se puede llamar desde el bucle de eventos."""
        if self._cola is not None:
            self._cola.put_nowait(msg)

    async def bucle_envio(self) -> None:
        self._cola = asyncio.Queue()
        while True:
            msg = await self._cola.get()
            muertos = []
            for c in list(self.clientes):
                try:
                    await c.send_json(msg)
                # Capturo cualquier fallo porque un cliente roto no debe afectar a los demás.
                except Exception:  # noqa: BLE001
                    muertos.append(c)
            for c in muertos:
                self.clientes.discard(c)

    # A partir de aquí va la traducción de eventos.
    def _estado(self, ev: ModalityEvent) -> None:
        v = ev.value if isinstance(ev.value, dict) else {}
        if "estado" not in v:
            return
        if v.get("evento") == "prediccion":
            return
        extra = {k: v[k] for k in ("sin_biometria", "seat", "carta", "opciones", "ofrecer_teclado") if k in v}
        self.emitir(protocol.state(v["estado"], v.get("evento", ""), v.get("veredicto"), extra))
        if v.get("evento") == "resumen":
            self.emitir(protocol.summary(self.app.resumen_sesion()))

    def _narrador(self, ev: ModalityEvent) -> None:
        v = ev.value
        self.emitir(protocol.narrator(v["texto"], ev.seat, v.get("prioridad", 1)))

    def _transcripcion(self, ev: ModalityEvent) -> None:
        v = ev.value if isinstance(ev.value, dict) else {}
        self.emitir(protocol.transcript(v.get("texto", ""), ev.confidence, ev.seat, True,
                                        [list(x) for x in ev.nbest]))

    def _voz(self, ev: ModalityEvent) -> None:
        self.emitir(protocol.transcript("…", 0.0, None, False))          # subtítulo provisional para el aviso de te escucho

    def _confirmacion(self, ev: ModalityEvent) -> None:
        v = ev.value
        self.emitir(protocol.confirm_request(v["candidatas"], v["motivo"], ev.seat, v.get("timeout_s", 15.0)))

    def _banner(self, ev: ModalityEvent) -> None:
        v = ev.value
        self.emitir(protocol.banner(v["modalidad"], v["nivel"], v["texto"], v["activo"], ev.seat))

    def _showdown(self, ev: ModalityEvent) -> None:
        self.emitir(protocol.showdown(ev.value))

    def _sonido(self, ev: ModalityEvent) -> None:
        self.emitir(protocol.sound(ev.value))

    def _calibracion(self, ev: ModalityEvent) -> None:
        v = ev.value
        self.emitir(protocol.calibration(ev.seat or 0, v["progreso"], v["tramo"], v["consejo"], v["listo"], v.get("paso", 1),
                                         v.get("n_pasos", 4), v.get("resto_s", 0.0), v.get("turno_lectura")))

    def _gestos(self, ev: ModalityEvent) -> None:
        self.emitir(protocol.gesture_check(ev.value))

    def _rechazo(self, ev: ModalityEvent) -> None:
        v = ev.value
        self.emitir(protocol.rejected(v["motivo"], v["legales"], ev.seat, v.get("orden")))

    def _status(self, st: Status) -> None:
        """Si un componente cambió de estado y falla, muestro un banner con lo que se pasa a hacer."""
        modalidad = MODALIDAD_DE_COMPONENTE.get(st.component)
        if modalidad is None:
            return
        activo = st.state != "ok"
        nivel = "error" if st.state == "error" else "warning"
        self.emitir(protocol.banner(modalidad, nivel, st.message, activo))


def crear_servidor(app: Aplicacion) -> FastAPI:
    """Construyo la aplicación FastAPI conectada a la aplicación del juego."""
    puente = PuenteWeb(app)
    tareas: list[asyncio.Task] = []

    @contextlib.asynccontextmanager
    async def ciclo(_fastapi: FastAPI):
        tareas.append(asyncio.create_task(app.bus.bucle_reparto()))
        tareas.append(asyncio.create_task(puente.bucle_envio()))
        tareas.append(asyncio.create_task(_bucle_periodico(app, puente)))
        await asyncio.sleep(0)
        # La carga de modelos es lenta y bloqueante, por eso la hago en un hilo, para no congelar el servidor.
        await asyncio.get_running_loop().run_in_executor(None, app.arrancar)
        yield
        for t in tareas:
            t.cancel()
        await asyncio.get_running_loop().run_in_executor(None, app.parar)

    api = FastAPI(title="BluffJack-AI", lifespan=ciclo)

    @api.websocket("/ws")
    async def ws(websocket: WebSocket) -> None:
        await websocket.accept()
        puente.clientes.add(websocket)
        # Al conectar mando el estado completo, así una página recargada se recupera sola.
        await websocket.send_json(protocol.hello(app.config_publica(), app.estado.instantanea()))
        await websocket.send_json(protocol.state(app.estado.instantanea(), "reconexion"))
        # lista de gestos y ✓ de la comprobación de gestos
        await websocket.send_json(protocol.gesture_check(app.gestos.estado()))
        try:
            while True:
                bruto = await websocket.receive_json()
                try:
                    msg = protocol.validar_cliente(bruto)
                except protocol.MensajeInvalido as exc:
                    log.warning("Mensaje rechazado del navegador: %s", exc)
                    continue
                await _procesar_mensaje(app, puente, msg)
        except WebSocketDisconnect:
            pass
        finally:
            puente.clientes.discard(websocket)

    @api.get("/video/{asiento}")
    async def video(asiento: int):
        if asiento not in (1, 2):
            return JSONResponse({"error": "asiento 1 o 2"}, status_code=404)
        return StreamingResponse(generador_mjpeg(app, asiento),
                                 media_type="multipart/x-mixed-replace; boundary=cuadro")

    @api.get("/api/informe")
    async def informe():
        if app.ruta_resumen is None:
            app.finalizar_sesion()
        if app.ruta_resumen is None:
            return JSONResponse({"error": "todavía no hay informe"}, status_code=404)
        return FileResponse(app.ruta_resumen[1], media_type="text/html")

    @api.get("/api/estado")
    async def estado():
        return {"estado": app.estado.instantanea(), "config": app.config_publica()}

    if FRONTEND.exists():
        api.mount("/", StaticFiles(directory=FRONTEND, html=True), name="frontend")
    return api


async def _procesar_mensaje(app: Aplicacion, puente: PuenteWeb, msg: dict[str, Any]) -> None:
    """Proceso un mensaje ya validado del navegador."""
    tipo = msg["type"]
    if tipo == "key":
        fb = app.teclado.tecla(msg["key"], bool(msg.get("ctrl")))
        puente.emitir(protocol.keyboard_feedback(fb))
    elif tipo == "click":
        app.al_click(msg["action"], msg.get("seat"))
        if msg["action"] == "ver_perfil":
            for s in (1, 2):
                puente.emitir(protocol.profile(app.perfil_publico(s)))
    elif tipo == "confirm":
        from bluffjack.runtime.events import Command

        cmd = Command("confirmar", choice=msg["choice"]) if msg["choice"] else Command("cancelar")
        app.fusion.al_recibir_comando_teclado(cmd)
    elif tipo == "seat_setup":
        conocido = app.al_seat_setup(msg["seat"], str(msg.get("nombre", "")), msg.get("nivel", "novato"),
                                     bool(msg.get("recordar")), bool(msg.get("sin_biometria")))
        if conocido:
            puente.emitir(protocol.profile(app.perfil_publico(msg["seat"])))
    elif tipo == "debug_fault":
        puente.emitir(alternar_fallo(msg["key"], app.fallos, app.bus))
    elif tipo == "paint":
        # El navegador mide cuánto tardó en pintar un estado, y lo guardo como latencia de la etapa de
        # pintado.
        app.telemetria.marcar("pintado_navegador", 0.0, float(msg["dt_ms"]) / 1000.0)
    # El tipo ping solo sirve para mantener viva la conexión, así que no hace falta responder nada.


async def _bucle_periodico(app: Aplicacion, puente: PuenteWeb) -> None:
    """Hago el tick de la aplicación a 20 Hz, las señales a 10 Hz y la telemetría a 1 Hz, esta última solo si
    hay clientes.
    """
    n = 0
    while True:
        await asyncio.sleep(1.0 / HZ_TICK)
        n += 1
        try:
            app.tick()
            if puente.clientes and n % (HZ_TICK // HZ_SENALES) == 0:
                puente.emitir(protocol.signals(app.engine.senales()))
            if puente.clientes and n % HZ_TICK == 0:
                puente.emitir(mensaje_telemetria(app.telemetria, app.fallos))
            if n % (HZ_TICK // 2) == 0:
                app.monitor.publicar_todas()
        # Capturo cualquier fallo porque el bucle periódico no debe morir nunca.
        except Exception:  # noqa: BLE001
            log.exception("Error en el bucle periódico")
