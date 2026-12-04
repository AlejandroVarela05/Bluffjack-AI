"""Aquí tengo el motor de inferencia, que une la percepción, los modelos y la auditoría, y que en la
arquitectura MMI hace de componente de datos. Escucha el bus y, para cada jugador, hace varias cosas. Mantiene
su línea base, con la calibración y una actualización lenta, calcula el índice de activación con su
incertidumbre y el aviso de incongruencia, y en cada decisión (apostar, pasar, pedir, enseñar carta y
similares) construye el vector de rasgos y guarda la predicción del modelo de farol junto con sus tres
contribuciones principales. Así mismo publica los índices a 10 Hz, en el mensaje signals del navegador, y al
terminar la sesión guarda en el perfil lo aprendido, pero solo si el jugador marcó "recuérdame".

Lo hago así porque aquí vive la profundidad algorítmica del proyecto, pero separada de la máquina de estados.
La máquina decide el juego y este motor solo observa y estima, de modo que si el motor fallara el juego
seguiría funcionando igual, ya que los índices son informativos y nunca cambian el estado de la partida.
"""

from __future__ import annotations

import logging
from typing import Any

import numpy as np

from bluffjack.game.state import GameState
from bluffjack.inference import indices
from bluffjack.inference.anomaly import Rareza
from bluffjack.inference.audit import Auditoria
from bluffjack.inference.baseline import LineaBase
from bluffjack.inference.bluff_model import ModeloFarol
from bluffjack.inference.feature_blocks import AcumuladorSenales, construir
from bluffjack.inference.human_vs_ai import MarcadorHumanoIA
from bluffjack.inference.levels import nivel_observado, prior_beta
from bluffjack.interaction.policies import Politicas
from bluffjack.profiles.stats import Estadisticas
from bluffjack.profiles.store import PerfilStore
from bluffjack.runtime import clock
from bluffjack.runtime.bus import Bus
from bluffjack.runtime.events import ModalityEvent, T
from bluffjack.storage.session_report import intervalo_beta

log = logging.getLogger(__name__)

ACCIONES_CON_PREDICCION = {"apostar", "subir", "pasar", "igualar", "plantarse", "carta"}
VENTANA_ACCION_S = 5.0        # cuánto miro hacia atrás desde que el jugador anuncia su acción


# Frases del crupier que no son la explicación del turno, y por eso no cuentan como el momento en que el
# jugador empieza a pensar.
EVENTOS_QUE_NO_REINICIAN_LATENCIA = {"recordatorio_orden", "recordatorio_carta", "ayuda", "rechazo", "no_entendido", "repetir",
                                     "confirmacion", "modo_degradado"}

class MotorInferencia:
    """Aquí orquesto la inferencia de todos los jugadores de la mesa."""

    def __init__(self, bus: Bus, estado: GameState, politicas: Politicas, store: PerfilStore | None = None,
                 tau: float = 1.0, tiempo=clock.ahora) -> None:
        self.bus = bus
        self.estado = estado
        self.politicas = politicas
        self.store = store
        self.tau = tau
        self.tiempo = tiempo
        self.base = LineaBase()
        self.acum = AcumuladorSenales(bus)
        self.rareza = Rareza()
        self.modelos: dict[int, ModeloFarol] = {}
        self.stats: dict[int, Estadisticas] = {1: Estadisticas(), 2: Estadisticas()}
        self.aliases: dict[int, str] = {}
        self.recordar: dict[int, bool] = {1: False, 2: False}
        self.sin_biometria: dict[int, bool] = {1: False, 2: False}
        self.niveles_observados: dict[int, str | None] = {1: None, 2: None}
        self.marcador = MarcadorHumanoIA()
        self.auditoria = Auditoria(bus, self.modelos, self.marcador, self._al_actualizar_stats)
        self.embeddings_ventana: dict[int, np.ndarray | None] = {1: None, 2: None}
        self._ventanas: dict[int, tuple[float, float]] = {}       # asiento y la pareja de inicio y fin de su última ventana
        self._t_turno_inicio: float = 0.0
        self._ultimo_envio = 0.0
        self._ultimo_evento_narrador = ""
        bus.suscribir(T.COMMAND, self._al_comando)
        bus.suscribir(T.STATE, self._al_estado)
        bus.suscribir(T.NARRATOR, self._al_narrador)
        bus.suscribir(T.NARRATOR_BUSY, self._al_narrador_ocupado)

    # A partir de aquí van los métodos de los jugadores.
    def sentar(self, asiento: int, alias: str, nivel: str, recordar: bool, sin_biometria: bool = False) -> bool:
        """Preparo el modelo de un jugador y devuelvo True si ya lo conocía, en cuyo caso la calibración es
        corta, de 15 s.
        """
        self.aliases[asiento] = alias
        self.recordar[asiento] = recordar
        self.sin_biometria[asiento] = sin_biometria
        conocido = False
        perfil = self.store.perfil(alias) if (self.store and recordar) else None
        if perfil and perfil["modelo"]:
            self.modelos[asiento] = ModeloFarol.desde_perfil(perfil["modelo"], self.tau)
            self.base.cargar(asiento, perfil["linea_base"])
            self.stats[asiento] = Estadisticas.desde_perfil(perfil["stats"])
            conocido = True
        else:
            self.modelos[asiento] = ModeloFarol(prior_beta(nivel), self.tau)
        return conocido

    # A partir de aquí van los métodos que reaccionan a los eventos del bus.
    def _al_estado(self, ev: ModalityEvent) -> None:
        v = ev.value if isinstance(ev.value, dict) else {}
        evento = v.get("evento")
        if evento in ("reparto", "ventana_robo"):
            # Empieza una ventana de observación, que dura 5 s para el jugador que mira, y en el reparto la
            # tienen todos.
            asientos = [v["seat"]] if v.get("seat") in (1, 2) else [1, 2]
            for s in asientos:
                self._ventanas[s] = (ev.t_start, ev.t_start + 5.0)
        elif evento in ("turno_apuesta", "turno_pedir"):
            self._t_turno_inicio = ev.t_start

    def _al_narrador(self, ev: ModalityEvent) -> None:
        self._ultimo_evento_narrador = str(ev.value.get("evento", "")) if isinstance(ev.value, dict) else ""

    def _al_narrador_ocupado(self, ev: ModalityEvent) -> None:
        """Mido la latencia de decisión desde que el crupier acaba de explicar el turno y no desde que
        empieza.

        Con el crupier guiado, las instrucciones de un turno duran unos 10 s, y contarlas como tiempo de duda
        hacía que la latencia saliera larga en todas las decisiones. Por eso los recordatorios, la ayuda y los
        avisos de error no reinician el reloj.
        """
        if ev.value or self._ultimo_evento_narrador in EVENTOS_QUE_NO_REINICIAN_LATENCIA:
            return
        t = ev.t_start or self.tiempo()
        if 0.0 <= t - self._t_turno_inicio < 40.0:
            self._t_turno_inicio = t

    def _al_comando(self, ev: ModalityEvent) -> None:
        """Cuando se acepta una acción de juego, construyo el vector de rasgos y guardo la predicción."""
        v = ev.value
        if not isinstance(v, dict) or v.get("kind") not in ACCIONES_CON_PREDICCION or ev.seat is None:
            return
        id_accion = v.get("id_accion")
        if id_accion is None or ev.seat not in self.modelos:
            return
        t = ev.t_start or self.tiempo()
        x, presentes = self.vector_de_decision(ev.seat, v["kind"], t)
        p, contrib = self.modelos[ev.seat].predecir(x)
        self.auditoria.registrar_prediccion(id_accion, ev.seat, p, contrib, x, presentes)

    # A partir de aquí van los rasgos de una decisión.
    def vector_de_decision(self, asiento: int, tipo_accion: str, t: float) -> tuple[np.ndarray, dict[str, bool]]:
        """Devuelvo el vector de rasgos por bloques de una decisión, y un asiento sin biometría solo aporta el
        bloque de juego.
        """
        e = self.estado
        t0 = max(self._ventanas.get(asiento, (t - VENTANA_ACCION_S, 0))[0], t - 30.0)
        huella = self.acum.huella(asiento, t0, t)
        huella["latencia_decision_z"] = self._latencia_z(asiento, max(0.0, t - self._t_turno_inicio))
        bote = max(1, e.bote)
        contexto = {
            "apuesta_sobre_bote": (e.aportado[asiento] / bote),
            "suma_visible_norm": e.suma_visible(asiento) / 21.0,
            "p_pasarse": e.p_pasarse(asiento),
            "es_agresiva": 1.0 if tipo_accion in ("apostar", "subir") else 0.0,
        }
        pesos = self.politicas.pesos_por_bloque(asiento)
        if self.sin_biometria.get(asiento):
            pesos = {b: (1.0 if b == "juego" else 0.0) for b in pesos}
        emb = self.embeddings_ventana.get(asiento)
        rareza = self.rareza.rareza(asiento, emb) if emb is not None else 50.0
        return construir(huella, contexto, pesos, emb, rareza)

    def _latencia_z(self, asiento: int, latencia_s: float) -> float:
        """Normalizo con su línea base la latencia de decisión, que es el tiempo entre dar el turno y hablar.

        La latencia no se puede medir en la calibración, ya que todavía no hay turnos, así que la línea base
        de este rasgo se construye con las primeras decisiones reales. Hasta tener 5 muestras uso valores por
        defecto razonables, una mediana de 2,5 s y una escala de 1,5 s, para no dejar el rasgo sin normalizar.
        """
        if not self.base.tiene(asiento, "latencia_decision"):
            self.base.acumular(asiento, "latencia_decision", latencia_s)
            self.base.cerrar(asiento)          # solo calcula si ya hay 5 muestras o más
            return float(np.clip((latencia_s - 2.5) / 1.5, -3.5, 3.5))
        return self.base.z(asiento, "latencia_decision", latencia_s)

    # A partir de aquí van las señales a 10 Hz.
    def senales(self, t: float | None = None) -> dict[str, Any]:
        """Preparo el mensaje signals para el navegador, con los índices, el acierto real y la calidad de cada
        jugador.
        """
        t = self.tiempo() if t is None else t
        jugadores: dict[str, Any] = {}
        for s in (1, 2):
            if self.sin_biometria.get(s):
                jugadores[str(s)] = {"sin_biometria": True}
                continue
            z = dict(self.acum.rasgos_actuales[s])
            # Si un rasgo es muy viejo, de más de 12 s, pierde calidad, y así la banda de incertidumbre crece
            # sola.
            valor, incert = indices.activacion(z)
            aciertos, n = self.auditoria.acierto_jugador(s)
            ic = intervalo_beta(aciertos, n) if n else None       # intervalo creíble, que con pocas manos sale ancho
            modelo = self.modelos.get(s)
            pulso = self.acum.pulso.get(s, {})
            incongr = indices.incongruencia(
                z.get("expresion_z", (0.0, 0.0))[0], z.get("pulso_rel_z", (0.0, 0.0))[0],
                z.get("activacion_vocal_z", (0.0, 0.0))[0], self.politicas.calidad("pulso", s),
                z.get("duracion_expr", (0.0, 0.0))[0], z.get("asimetria_z", (0.0, 0.0))[0])
            jugadores[str(s)] = {
                "activacion": round(valor, 1), "incertidumbre": round(incert, 2),
                "farol": {"calibrando": bool(modelo.calibrando) if modelo else True,
                          "n_eventos": modelo.n_eventos if modelo else 0,
                          "aciertos": aciertos, "n": n, "ic": ic,
                          "p_ultima": self._ultima_p(s)},
                "nivel_observado": self.niveles_observados.get(s),
                "chips": self._chips(s, t),
                "incongruencia": bool(incongr),
                "pulso": {"hr": round(pulso.get("hr", 0.0), 1), "snr": round(pulso.get("snr", 0.0), 1),
                          "viejo": bool(pulso.get("viejo", 0.0)) or (t - pulso.get("t", -99) > 12.0)},
                "calidad": {m: round(self.politicas.calidad(m, s), 2) for m in ("cara", "pulso", "cuello", "manos")},
                "disponible": {m: self.politicas.disponible(m, s) for m in ("cara", "pulso", "cuello", "manos")},
            }
        return {"jugadores": jugadores, "marcador": self.marcador.resumen(), "t": t}

    def _chips(self, asiento: int, t: float) -> list[dict[str, str]]:
        """Preparo los chips de señales del jugador, con un máximo de cuatro, cada uno con su forma y su
        estado, a partir de lo ocurrido hace poco.

        Un gesto reciente, de menos de 8 s, se pinta relleno como confirmado, y si no ha pasado nada se
        muestran los chips tranquilos, como manos quietas o mirada estable, en tenue. La forma, que puede ser
        un círculo, un rombo o un triángulo, acompaña siempre al color, para que la información no dependa
        solo de él.
        """
        recientes = {e.kind for e in self.acum._eventos[asiento] if t - e.t_start < 8.0}
        chips: list[dict[str, str]] = []
        if T.ADAPTOR in recientes:
            chips.append({"nombre": "Mano a la cara", "forma": "alerta", "estado": "confirmado"})
        if T.BRIEF in recientes:
            chips.append({"nombre": "Gesto facial breve", "forma": "aviso", "estado": "confirmado"})
        if T.PUSH in recientes:
            chips.append({"nombre": "Empuje visto", "forma": "ok", "estado": "confirmado"})
        if T.SWALLOW in recientes:
            chips.append({"nombre": "Tragó saliva", "forma": "alerta", "estado": "confirmado"})
        if T.GAZE in recientes:
            chips.append({"nombre": "Mirada esquiva", "forma": "aviso", "estado": "confirmado"})
        if T.ADAPTOR not in recientes and T.FIDGET not in recientes:
            chips.append({"nombre": "Manos quietas", "forma": "ok", "estado": "candidato"})
        if T.GAZE not in recientes:
            chips.append({"nombre": "Mirada estable", "forma": "ok", "estado": "candidato"})
        return chips[:4]

    def _ultima_p(self, asiento: int) -> float | None:
        """Devuelvo la última probabilidad del modelo para ese jugador, que es la más reciente según el id de
        acción.
        """
        mias = [(k, v) for k, v in self.auditoria.predicciones.items() if v["seat"] == asiento]
        return mias[-1][1]["p"] if mias else None

    # A partir de aquí van los métodos del fin de mano y de sesión.
    def _al_actualizar_stats(self, asiento: int, estado: GameState, eventos: list[dict[str, Any]]) -> None:
        self.stats[asiento].actualizar(estado, asiento, eventos)
        modelo = self.modelos.get(asiento)
        if modelo is not None:
            X, y = modelo.datos()
            self.niveles_observados[asiento] = nivel_observado(X, y, self.tau) if len(y) else None

    def guardar_perfiles(self) -> list[str]:
        """Guardo en SQLite los perfiles de quienes marcaron "recuérdame" y devuelvo los alias guardados."""
        guardados: list[str] = []
        if self.store is None:
            return guardados
        for s, alias in self.aliases.items():
            if not self.recordar.get(s) or self.sin_biometria.get(s):
                continue
            self.store.obtener_o_crear(alias, self.estado.niveles[s], True)
            modelo = self.modelos.get(s)
            if modelo is not None:
                self.store.guardar_modelo(alias, modelo.beta.tolist(), modelo.n_eventos, self.niveles_observados[s])
            self.store.guardar_linea_base(alias, self.base.exportar(s))
            self.store.guardar_stats(alias, self.stats[s].a_dict())
            guardados.append(alias)
        return guardados
