"""Aquí monto la aplicación, creando y conectando todos los componentes según la configuración y el perfil. La
clase Aplicacion es el pegamento, y construye el bus, la máquina de estados, la fusión de órdenes, la fisión
del narrador, el motor de inferencia, los perfiles, el registro de sesión y los componentes de modalidad
(cámara, visión, micrófono, audio y narrador) que el perfil permita. También coordina la calibración, el
arranque de la repetición y el cierre de la sesión.

Lo hago así por varios motivos. Ningún módulo importa a otro de forma circular, ya que solo aquí se conocen
entre sí, y eso es lo que hace que cada módulo tenga una única responsabilidad clara (rúbrica de calidad del
código). Un componente que falla al cargar, por ejemplo si falta el modelo de Vosk o el LLM, no tumba la
aplicación, porque el gestor de ciclo de vida lo marca como no disponible, se muestra un banner y el juego
sigue con las demás modalidades, y en el peor caso se juega solo con el teclado, que es una alternativa
completa. Así mismo, el perfil cpu y la fuente replay permiten ejecutar todo el escenario de demostración en
cualquier ordenador, sin tarjeta NVIDIA, sin móvil y sin cámara.
"""

from __future__ import annotations

import json
import logging
import threading
from pathlib import Path
from typing import Any

import yaml

from bluffjack.config import RAIZ, ruta_en_raiz
from bluffjack.game.state import Fase, GameState
from bluffjack.inference.engine import MotorInferencia
from bluffjack.inference.quality import MonitorCalidad
from bluffjack.interaction.command_fusion import MARGEN_MINIMO, FusionOrdenes
from bluffjack.interaction.fission import Fision
from bluffjack.interaction.game_fsm import GameFSM
from bluffjack.interaction.gesture_check import ComprobacionGestos
from bluffjack.interaction.keyboard import EntradaTeclado
from bluffjack.interaction.policies import Politicas
from bluffjack.modalities.audio.arousal_model import ModeloActivacion
from bluffjack.modalities.audio.asr_vosk import ReconocedorVosk
from bluffjack.modalities.audio.asr_whisper import TranscriptorWhisper
from bluffjack.modalities.audio.pipeline import AudioComponent
from bluffjack.modalities.audio.prosody import Prosodia
from bluffjack.modalities.audio.speaker_embed import EmbeddingVoz
from bluffjack.modalities.capture.audio_source import AudioSource
from bluffjack.modalities.capture.video_source import crear_fuente
from bluffjack.modalities.output.narrator_llm import NarradorLLM
from bluffjack.modalities.output.sounds import Sonidos
from bluffjack.modalities.output.tts_piper import NarradorTTS
from bluffjack.modalities.vision.pipeline import VisionComponent
from bluffjack.modalities.vision.speaker_lips import ActividadLabios
from bluffjack.profiles.stats import Estadisticas, radar
from bluffjack.profiles.store import PerfilStore
from bluffjack.runtime import clock, devices
from bluffjack.runtime.bus import Bus
from bluffjack.runtime.events import Command, ModalityEvent, T
from bluffjack.runtime.faults import Fallos
from bluffjack.runtime.lifecycle import GestorCiclo
from bluffjack.storage import privacy
from bluffjack.storage.session_log import LectorRepeticion, RegistroSesion
from bluffjack.storage.session_report import escribir_resumen, intervalo_beta
from bluffjack.telemetry.latency import Telemetria

log = logging.getLogger(__name__)

# Tramos de la calibración (sección 18.8), cada uno con su fracción de la duración total y un consejo por si
# falla. La frase se lee por turnos, de modo que la primera mitad de su tramo es del jugador 1 y la segunda
# del jugador 2, y así se aprende la voz de cada uno.
TRAMOS = [(0.00, 0.14, "colocacion", "Colócate en la silueta: cara, cuello y manos a la vista"),
          (0.14, 0.34, "reposo", "Quieto, mirando la mesa"),
          (0.34, 0.66, "frase", "Lee la frase en voz alta"),
          (0.66, 1.00, "empuje", "Empuja fichas al bote 3 veces")]
FRASE_INI, FRASE_FIN = TRAMOS[2][0], TRAMOS[2][1]
FRASE_MITAD = (FRASE_INI + FRASE_FIN) / 2
DURACION_REPLAY_S = 6.0           # en modo repetición no hay nada que medir, así que la calibración es corta


def info_calibracion(progreso: float, duracion: float) -> dict[str, Any]:
    """Devuelvo en qué paso está la calibración, cuántos segundos le quedan y, en el paso de la frase, a quién
    le toca leer.

    Lo calculo aquí, y no en la página, para que la pantalla solo pinte, ya que la página nunca decide nada.
    """
    n = next((k for k, (a, b, _, _) in enumerate(TRAMOS) if a <= progreso < b), len(TRAMOS) - 1)
    a, b, nombre, consejo = TRAMOS[n]
    turno = None
    fin = b
    if nombre == "frase":
        turno = 1 if progreso < FRASE_MITAD else 2
        fin = FRASE_MITAD if turno == 1 else b
    return {"tramo": nombre, "consejo": consejo, "paso": n + 1, "n_pasos": len(TRAMOS),
            "resto_s": max(0.0, (fin - progreso) * duracion), "turno_lectura": turno}


class Calibracion:
    """Aquí hago la calibración (P1) de los dos asientos a la vez, con un progreso para el anillo de la
    interfaz.
    """

    def __init__(self, app: Aplicacion) -> None:
        self.app = app
        self.activa = False
        self.t0 = 0.0
        self.duracion = 30.0
        self._ultimo_aviso = -1.0
        self.audio_frase: dict[int, list] = {1: [], 2: []}

    def iniciar(self, t: float, conocidos: dict[int, bool]) -> None:
        cfg = self.app.config["calibration"]
        self.duracion = cfg["seconds_known"] if all(conocidos.values()) else cfg["seconds_new"]
        if self.app.config["capture"]["source"] == "replay":
            self.duracion = DURACION_REPLAY_S
        self.t0, self.activa, self._ultimo_aviso = t, True, -1.0
        self.audio_frase = {1: [], 2: []}
        if self.app.vision is not None:
            for s in (1, 2):
                if not self.app.fsm.sin_biometria[s]:
                    self.app.vision.iniciar_calibracion(s)

    def tick(self, t: float) -> None:
        if not self.activa or t - self._ultimo_aviso < 0.25:
            return
        self._ultimo_aviso = t
        progreso = min(1.0, (t - self.t0) / self.duracion)
        info = info_calibracion(progreso, self.duracion)
        for s in (1, 2):
            self.app.bus.publicar(ModalityEvent(kind=T.CALIBRATION, seat=s, t_start=t,
                                                value={"progreso": progreso, "listo": progreso >= 1.0, **info}))
        if progreso >= 1.0:
            self.terminar(t)

    def al_audio_de_frase(self, ev: ModalityEvent) -> None:
        """Durante el tramo de la frase guardo el audio, y la primera mitad es del asiento 1 y la segunda del
        2.
        """
        if not self.activa:
            return
        progreso = (ev.t_start - self.t0) / self.duracion
        if FRASE_INI <= progreso < FRASE_FIN and isinstance(ev.value, dict) and ev.value.get("audio") is not None:
            seat = 1 if progreso < FRASE_MITAD else 2
            self.audio_frase[seat].append(ev.value["audio"])

    def terminar(self, t: float) -> None:
        self.activa = False
        for s in (1, 2):
            if self.app.vision is not None and not self.app.fsm.sin_biometria[s]:
                self.app.vision.terminar_calibracion(s, t)
            if self.app.embedding is not None and self.audio_frase[s]:
                import numpy as np

                self.app.embedding.inscribir(s, np.concatenate(self.audio_frase[s]))
        self.app.fsm.recibir(Command("calibrado", t=t))


class Aplicacion:
    """Aquí tengo todo el sistema conectado."""

    def __init__(self, config: dict[str, Any], config_hash: str = "") -> None:
        self.config = config
        self.config_hash = config_hash
        self.perfil = config["profile"]
        self.bus = Bus()
        self.fallos = Fallos()
        self.telemetria = Telemetria()
        self.xray = False
        self.dispositivo = devices.elegir(config)
        self.problemas_privacidad = privacy.comprobar_al_arrancar(config, ruta_en_raiz(config["paths"]["data"]))

        # Aquí monto los componentes que todos van a leer, como el almacén de perfiles, el monitor de calidad,
        # el estado de la partida y el motor de inferencia.
        raiz_datos = ruta_en_raiz(config["paths"]["data"])
        self.store = PerfilStore(raiz_datos / "profiles.db")
        self.politicas = Politicas(self.bus)
        self.monitor = MonitorCalidad(self.bus, fps=config["capture"]["fps"])
        self.labios = ActividadLabios()
        self.estado = GameState()
        with open(ruta_en_raiz(config["levels"]["priors"]), encoding="utf-8") as f:
            tau = float(yaml.safe_load(f).get("tau", 1.0))
        self.engine = MotorInferencia(self.bus, self.estado, self.politicas, self.store, tau)

        # Aquí monto el gestor de interacción, que es el que decide, con la máquina de estados, la
        # comprobación de gestos, la fusión de órdenes, el teclado, la fisión, los sonidos y el registro de
        # sesión.
        self.fsm = GameFSM(self.bus, self.estado, auditor=self.engine.auditoria,
                           comprobar_gestos=bool(config["calibration"].get("gesture_check", True)))
        self.gestos = ComprobacionGestos(self.bus, self.estado)
        self.embedding: EmbeddingVoz | None = None
        self.fusion = FusionOrdenes(self.bus, self.fsm, config["asr"]["confirm_below"], self.labios,
                                    similitud_voz=self._similitud_voz)
        self.teclado = EntradaTeclado(self.bus, self.fsm, self.fusion)
        self.fission = Fision(self.bus, max_words=config["narrator"]["max_words"])
        self.sonidos = Sonidos(self.bus)
        self.registro = RegistroSesion(raiz_datos / "sessions")
        self.calibracion = Calibracion(self)
        self.llm: NarradorLLM | None = None
        self.replay: LectorRepeticion | None = None
        self.vision: VisionComponent | None = None
        self.audio: AudioComponent | None = None
        self.conocidos: dict[int, bool] = {1: False, 2: False}
        self.confirmaciones = 0
        self.deshacer = 0
        self.ruta_resumen: tuple[Path, Path] | None = None
        self._sesion_abierta = False
        self._hilos_llm: list[threading.Thread] = []

        # Aquí monto los componentes de modalidad, que son los que perciben o emiten, y que dependen de la
        # fuente de captura y del perfil.
        self.video = crear_fuente(self.bus, config, self.fallos)
        componentes: list[Any] = [self.video]
        if config["capture"]["source"] != "replay":
            self.vision = VisionComponent(self.bus, config, self.video, self.labios, self.monitor, self.engine.base,
                                          self.telemetria, self.fsm.sin_biometria, self.registro)
            audio_src = AudioSource(self.bus, config, self.fallos)
            self.audio = AudioComponent(
                self.bus, config, audio_src, lambda: self.estado.fase.value, self._atribuir_hablante,
                vosk=self._crear_vosk(), whisper=self._crear_whisper(), prosodia=Prosodia(self.engine.base),
                activacion=ModeloActivacion(), telemetria=self.telemetria)
            componentes += [self.vision, audio_src, self.audio]
            # El perfil cpu desactiva el embedding de voz (ECAPA) para ahorrar CPU, y con él la atribución de
            # hablante por voz, de modo que todas las órdenes salían con la puntuación de voz vacía y E3c no
            # habría podido comparar solo la voz. Con --voz-hablante se activa igualmente.
            if config["profile"] != "cpu" or config["audio"].get("speaker_voice", False):
                self.embedding = EmbeddingVoz()
        self.tts = NarradorTTS(self.bus, config, self.telemetria)
        componentes.append(self.tts)
        self.ciclo = GestorCiclo(componentes)
        if config["llm"]["enabled"]:
            plantillas = yaml.safe_load(open(RAIZ / "config" / "narrator_es.yaml", encoding="utf-8"))
            self.llm = NarradorLLM(config["llm"]["model"], config["llm"]["timeout_s"],
                                   plantillas["llm_instruccion"], plantillas["resumen_plantilla"],
                                   config["llm"].get("temperature", 0.0))
            # Caliento el modelo en segundo plano, así el primer resumen no se pierde por la carga en frío,
            # algo que fue un hallazgo de E9.
            threading.Thread(target=lambda: self.llm.disponible() and self.llm.calentar(), name="calentar-llm", daemon=True).start()
        if config["capture"]["source"] == "replay":
            self.replay = LectorRepeticion(ruta_en_raiz(config["capture"]["replay"]), self.bus)

        self.bus.suscribir(T.STATE, self._al_estado)
        self.bus.suscribir(T.VOICE_END, self.calibracion.al_audio_de_frase)
        self.bus.suscribir(T.CONFIRM_REQUEST, lambda e: setattr(self, "confirmaciones", self.confirmaciones + 1))
        self.bus.suscribir(T.COMMAND, self._al_comando_para_contadores)
        self.registro.suscribir(self.bus)

    # A partir de aquí van los métodos que construyen componentes opcionales.
    def _crear_vosk(self) -> ReconocedorVosk | None:
        if self.config["asr"]["engine"] != "vosk":
            return None
        with open(RAIZ / "config" / "grammar_es.json", encoding="utf-8") as f:
            gramatica = json.load(f)
        return ReconocedorVosk(ruta_en_raiz(self.config["asr"]["vosk_model"]), gramatica, self.config["audio"]["rate"])

    def _crear_whisper(self) -> TranscriptorWhisper:
        tam = "tiny" if self.perfil == "cpu" else self.config["asr"]["whisper_size"]
        return TranscriptorWhisper(tam, self.dispositivo)

    def _similitud_voz(self, audio: Any) -> dict[int, float] | None:
        return self.embedding.similitudes(audio) if self.embedding is not None and self.embedding.disponible else None

    def _atribuir_hablante(self, t0: float, t1: float, audio: Any) -> int | None:
        """Para el módulo de audio, devuelvo el asiento que habló, o None si no hay una ventaja clara."""
        ev = ModalityEvent(kind=T.VOICE_END, t_start=t0, t_end=t1, value={"audio": audio})
        asiento, margen = self.fusion._atribuir(ev)
        return asiento if margen >= MARGEN_MINIMO else None

    # A partir de aquí va el ciclo de vida.
    def arrancar(self) -> None:
        """Preparo todos los componentes, cargándolos y precalentándolos, y los arranco."""
        self.ciclo.preparar_todos()
        self.ciclo.iniciar_todos()
        self.fission.tts_activo = self.tts.activo
        # paso de INICIO a ENTRADA porque los modelos ya están listos
        self.fsm.recibir(Command("listo", t=clock.ahora()))
        self.bus.procesar_pendientes()

    def parar(self) -> None:
        self.ciclo.parar_todos()
        self.finalizar_sesion()

    # A partir de aquí va el bucle periódico, que llama el servidor a 20 Hz.
    def tick(self, t: float | None = None) -> None:
        t = clock.ahora() if t is None else t
        self.fsm.tick(t)
        self.fission.procesar(t)
        self.politicas.evaluar(t)
        self.calibracion.tick(t)
        if self.replay is not None:
            self.replay.avanzar(t)

    # A partir de aquí van las reacciones a eventos del juego.
    def _al_estado(self, ev: ModalityEvent) -> None:
        v = ev.value if isinstance(ev.value, dict) else {}
        evento = v.get("evento")
        if evento == "calibracion":
            self._abrir_sesion_si_hace_falta()
            self.calibracion.iniciar(ev.t_start or clock.ahora(), self.conocidos)
        elif evento == "reparto" and self.replay is not None and not self.replay.activo and not self.replay.terminado:
            self.replay.arrancar(ev.t_start or clock.ahora())    # el reloj de la repetición empieza con la primera mano
        elif evento in ("ganador", "empate"):
            self._resumen_con_llm(v.get("estado", {}))
        elif evento == "borrar":
            self.borrar_todo()
        elif evento == "resumen":
            self.finalizar_sesion()

    def _al_comando_para_contadores(self, ev: ModalityEvent) -> None:
        if isinstance(ev.value, dict) and ev.value.get("kind") == "deshacer":
            self.deshacer += 1

    def _abrir_sesion_si_hace_falta(self) -> None:
        if self._sesion_abierta:
            return
        alias = {s: (self.estado.nombres[s] if self.fsm.recordar[s] else f"J{s}") for s in (1, 2)}
        self.registro.sin_biometria = {s for s in (1, 2) if self.fsm.sin_biometria[s]}
        origen = "repetición" if self.replay is not None else "directo"
        self.registro.abrir_sesion(self.perfil, self.config_hash, alias, self.estado.niveles, origen)
        self._sesion_abierta = True

    def _resumen_con_llm(self, snapshot: dict[str, Any]) -> None:
        """Al terminar la mano, un LLM local, si está disponible, resume lo ocurrido, y el resumen se verifica
        contra los datos.
        """
        if self.llm is None or not self.llm.disponible():
            return
        jug = snapshot.get("jugadores", {})
        hechos = {"mano": snapshot.get("mano"), "ganador": (snapshot.get("ganadores") or [None])[0],
                  "suma_ganador": snapshot.get("sumas_finales", {}).get(str((snapshot.get("ganadores") or [0])[0])),
                  "suma_1": snapshot.get("sumas_finales", {}).get("1"), "suma_2": snapshot.get("sumas_finales", {}).get("2"),
                  "jugadores": {k: {"nombre": v["nombre"]} for k, v in jug.items()},
                  "acciones": [{"seat": a["seat"], "kind": a["kind"], "amount": a["amount"]} for a in self.estado.historial]}
        # Aquí cojo las cartas de cada jugador, tal como se dicen en voz alta, para que el resumen pueda
        # nombrarlas y la verificación compruebe que cada carta citada es del jugador al que se atribuye. Esto
        # fue un hallazgo de E9, ya que sin ello el LLM no podía narrar cartas.
        for s in (1, 2):
            cartas = list(self.estado.visibles[s]) + ([self.estado.reveladas[s]] if self.estado.reveladas[s] else [])
            hechos[f"cartas_jugador_{s}"] = [c.a_texto_hablado() for c in cartas]
        hechos["cartas_habladas"] = hechos["cartas_jugador_1"] + hechos["cartas_jugador_2"]

        def trabajo() -> None:
            texto, origen = self.llm.resumir(hechos)                      # type: ignore[union-attr]
            if origen == "llm":
                self.bus.publicar(ModalityEvent(kind=T.NARRATOR, t_start=clock.ahora(),
                                                value={"texto": texto, "prioridad": 2, "evento": "resumen_llm"}))

        hilo = threading.Thread(target=trabajo, name="hilo-llm", daemon=True)
        hilo.start()
        self._hilos_llm.append(hilo)

    # A partir de aquí van las acciones del navegador.
    def al_seat_setup(self, seat: int, nombre: str, nivel: str, recordar: bool, sin_biometria: bool) -> bool:
        """Un jugador acepta en la pantalla de entrada (P0), y devuelvo True si el sistema ya lo conocía."""
        nombre = nombre.strip() or f"Jugador {seat}"
        conocido = self.engine.sentar(seat, nombre, nivel, recordar, sin_biometria)
        self.conocidos[seat] = conocido
        self.fsm.recibir(Command("asiento_listo", seat=seat, t=clock.ahora()),
                         {"nombre": nombre, "nivel": nivel, "recordar": recordar, "sin_biometria": sin_biometria})
        return conocido

    def al_click(self, accion: str, seat: int | None = None) -> None:
        """Botones de la interfaz, y casi todos equivalen a una orden de juego."""
        t = clock.ahora()
        if accion in ("listo", "siguiente"):
            self.fusion.al_recibir_comando_teclado(Command("listo", t=t))
        elif accion in ("terminar", "reintentar", "calibrado", "sin_biometria", "salir", "borrar_sesion",
                        "pasar", "igualar", "retirarse", "pedir", "plantarse", "no_ensenar", "deshacer", "ayuda", "repetir"):
            tipo = {"borrar_sesion": "borrar"}.get(accion, accion)
            self.fusion.al_recibir_comando_teclado(Command(tipo, seat=seat, t=t))
        elif accion == "borrar_todo":
            self.borrar_todo()
        elif accion == "xray":
            self.xray = not self.xray
        elif accion == "borrar_perfil" and seat in (1, 2):
            self.store.borrar(self.estado.nombres[seat])
            self.engine.recordar[seat] = False
        elif accion == "reconectar":
            self.video.marcar("ok", "reconexión pedida")

    def borrar_todo(self) -> int:
        """Botón "Borrar mis datos" de P5, que elimina el registro de esta sesión y los perfiles guardados en
        ella.

        Antes borraba todos los archivos de data/sessions, pero al preparar las sesiones del estudio vi que un
        participante que pulsara el botón (tarea T6) se habría llevado por delante las partidas de otras
        personas, que son las de E6. Mis datos son los de esta sesión, así que ahora solo borro su jsonl y sus
        fotogramas de rasgos, y privacy.borrar_todo sigue existiendo para un borrado general explícito.
        """
        ruta = self.registro.ruta
        if ruta is not None:
            # cerrar escribe el archivo de fotogramas npz, así que lo cierro antes de borrar para que no
            # reaparezca
            self.registro.cerrar()
            self._sesion_abierta = False
        n = privacy.borrar_sesion(ruta) if ruta is not None else 0
        for s in (1, 2):
            if self.fsm.recordar[s]:
                self.store.borrar(self.estado.nombres[s])
                self.engine.recordar[s] = False
        return n

    # A partir de aquí van el perfil, el resumen y el cierre.
    def perfil_publico(self, seat: int) -> dict[str, Any]:
        """Devuelvo los datos de la pantalla P6 para un asiento, que son el radar de estilo, el nivel
        declarado y observado, y los aciertos.
        """
        stats = self.engine.stats[seat]
        otros = [Estadisticas.desde_perfil(s) for s in self.store.todos_stats()
                 if s["alias"] != self.estado.nombres[seat]]
        aciertos, n = self.engine.auditoria.acierto_jugador(seat)
        ic = intervalo_beta(aciertos, n) if n else None
        return {"seat": seat, "nombre": self.estado.nombres[seat], "nivel_declarado": self.estado.niveles[seat],
                "nivel_observado": self.engine.niveles_observados[seat], "manos": stats.manos,
                "radar": radar(stats, otros), "aciertos": aciertos, "n": n, "ic": ic,
                "recordado": self.fsm.recordar[seat]}

    def resumen_sesion(self) -> dict[str, Any]:
        aud = self.engine.auditoria.resumen()
        return {
            "manos": self.estado.mano, "perfil": self.perfil, "origen": "repetición" if self.replay else "directo",
            "jugadores": [f"{self.estado.nombres[s]} ({self.estado.niveles[s]})" for s in (1, 2)],
            "auditoria": aud, "marcador": self.engine.marcador.resumen(), "latencias": self.telemetria.resumen(),
            "confirmaciones": self.confirmaciones, "deshacer": self.deshacer,
            "problemas_privacidad": self.problemas_privacidad,
            "jugadores_perfil": [self.perfil_publico(s) for s in (1, 2)],
        }

    def finalizar_sesion(self) -> dict[str, Any] | None:
        """Guardo los perfiles, cierro el registro y escribo el resumen en results/sessions, y es idempotente.
        """
        if self.ruta_resumen is not None or self.estado.mano == 0:
            return None
        guardados = self.engine.guardar_perfiles()
        self.registro.cerrar()
        resumen = self.resumen_sesion()
        resumen["perfiles_guardados"] = guardados
        self.ruta_resumen = escribir_resumen(ruta_en_raiz(self.config["paths"]["results"]) / "sessions", resumen)
        self.telemetria.volcar(self.ruta_resumen[0].with_name(self.ruta_resumen[0].stem + "_latencias.json"))
        return resumen

    def config_publica(self) -> dict[str, Any]:
        """Devuelvo lo que el navegador necesita saber de la configuración, sin rutas ni datos sensibles."""
        return {"perfil": self.perfil, "fuente": self.config["capture"]["source"],
                "replay": self.replay is not None, "llm": self.llm is not None,
                "componentes": {c.nombre: {"estado": c.estado().state, "mensaje": c.estado().message}
                                for c in self.ciclo.componentes}}

    def fase(self) -> Fase:
        return self.estado.fase
