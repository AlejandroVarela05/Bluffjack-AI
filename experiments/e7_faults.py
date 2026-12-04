"""Aquí planteo E7, que responde a si el sistema se recupera de los fallos (inyección de fallos guionizada, a
nivel de software). La pregunta es, ante cada fallo previsto en la tabla de disponibilidad (4.5), si el
sistema hace lo esperado, lo comunica en menos de 2 s y sigue funcionando sin reiniciar. El criterio de la
sección 3.4 es recuperar el 100 % de los fallos provocados sin reiniciar y avisar en menos de 2 s.

Digo con honestidad qué es y qué no es esta ejecución. Inyecto los fallos con eventos simulados sobre los
componentes reales del sistema, que son las políticas con histéresis, la máquina de estados, la fusión, el
motor de inferencia y la fuente de audio, con un reloj simulado. Es la verificación de la lógica de
degradación. Falta repetirla en directo con el hardware real y las teclas F5 a F9, con la cámara cortada de
verdad, ruido real y la cara tapada de verdad, y esas ejecuciones quedan registradas como eventos fault en las
sesiones y se pueden añadir a esta tabla.

Cada escenario guarda el fallo, el comportamiento esperado, el comportamiento observado, el tiempo hasta
avisar y si hizo falta reiniciar.
"""

from __future__ import annotations

import pandas as pd

from bluffjack.game.cards import desde_codigo
from bluffjack.inference.engine import MotorInferencia
from bluffjack.interaction.command_fusion import FusionOrdenes
from bluffjack.interaction.fission import Fision
from bluffjack.interaction.game_fsm import GameFSM
from bluffjack.interaction.policies import Politicas
from bluffjack.runtime.bus import Bus
from bluffjack.runtime.events import Command, ModalityEvent, T
from experiments.runner import Contexto, experiment

LIMITE_AVISO_S = 2.0


class _Reloj:
    def __init__(self) -> None:
        self.t = 0.0

    def __call__(self) -> float:
        return self.t


def _mesa():
    reloj, bus = _Reloj(), Bus()
    fsm = GameFSM(bus, tiempo=reloj)
    fusion = FusionOrdenes(bus, fsm, tiempo=reloj)
    pol = Politicas(bus, tiempo=reloj)
    for orden, seat, datos in [("listo", None, None), ("asiento_listo", 1, {"nombre": "A"}), ("asiento_listo", 2, {"nombre": "B"}),
                               ("calibrado", None, None), ("listo", None, None)]:
        fsm.recibir(Command(orden, seat=seat), datos)
    reloj.t += 5.1
    fsm.tick()
    bus.procesar_pendientes()
    return reloj, bus, fsm, fusion, pol


def _tiempo_hasta_banner(pol: Politicas, reloj: _Reloj, modalidad: str, seat: int, calidad_mala: float = 0.05) -> float | None:
    """Simulo calidad mala desde t igual a reloj y devuelvo cuántos segundos tarda en salir el banner, o None
    si nunca sale.
    """
    t_ini = reloj.t
    for _ in range(100):
        pol.registrar(modalidad, seat, calidad_mala, reloj.t)
        if pol.evaluar(reloj.t, forzar=True):
            return reloj.t - t_ini
        reloj.t += 0.1
    return None


def _escenarios() -> list[dict]:
    filas: list[dict] = []

    # Caso 1, en el que la cara de un jugador no es visible, porque la cámara está tapada o se gira.
    reloj, bus, fsm, fusion, pol = _mesa()
    t_aviso = _tiempo_hasta_banner(pol, reloj, "cara", 1)
    sigue = fsm.recibir(Command("pasar", seat=1)) and fsm.estado.fase.value in ("APUESTAS", "PEDIR")
    pesos = pol.pesos_por_bloque(1)
    filas.append({"fallo": "cara no visible (F7)", "esperado": "banner < 2 s; índices sin cara (solo voz y juego); el juego sigue",
                  "observado": f"banner en {t_aviso:.1f} s; pesos cara/embedding = {pesos['cara']}/{pesos['embedding']}; juego sigue = {sigue}",
                  "t_aviso_s": t_aviso, "ok": t_aviso is not None and t_aviso < LIMITE_AVISO_S and pesos["cara"] == 0 and sigue,
                  "reinicio": False})

    # Caso 2, de recuperación, en el que la cara vuelve y el banner desaparece, con la histéresis de 2 s.
    t0 = reloj.t
    banners = []
    for _ in range(60):
        pol.registrar("cara", 1, 0.95, reloj.t)
        banners += pol.evaluar(reloj.t, forzar=True)
        if banners:
            break
        reloj.t += 0.1
    t_rec = reloj.t - t0
    filas.append({"fallo": "cara vuelve a verse", "esperado": "banner se retira tras ~2 s de calidad buena (histéresis)",
                  "observado": f"modalidad disponible de nuevo en {t_rec:.1f} s", "t_aviso_s": t_rec,
                  "ok": pol.disponible("cara", 1) and 2.0 <= t_rec <= 3.0, "reinicio": False})

    # Caso 3, en el que un fallo de solo 0,5 s no debe sacar banner, para evitar el parpadeo.
    reloj, bus, fsm, fusion, pol = _mesa()
    pol.registrar("cara", 2, 0.05, reloj.t)
    pol.evaluar(reloj.t, forzar=True)
    reloj.t += 0.5
    pol.registrar("cara", 2, 0.9, reloj.t)
    pol.evaluar(reloj.t, forzar=True)
    filas.append({"fallo": "fallo breve de 0,5 s", "esperado": "NO sale banner (histéresis)",
                  "observado": f"disponible = {pol.disponible('cara', 2)}", "t_aviso_s": 0.0,
                  "ok": pol.disponible("cara", 2), "reinicio": False})

    # Caso 4, en el que el pulso es ruidoso, y se excluye el pulso del índice sin tocar el resto.
    reloj, bus, fsm, fusion, pol = _mesa()
    t_aviso = _tiempo_hasta_banner(pol, reloj, "pulso", 1)
    filas.append({"fallo": "pulso con SNR bajo", "esperado": "se excluye el pulso; resto de señales intactas",
                  "observado": f"pulso no disponible en {t_aviso:.1f} s; cara disponible = {pol.disponible('cara', 1)}",
                  "t_aviso_s": t_aviso, "ok": t_aviso is not None and not pol.disponible("pulso", 1) and pol.disponible("cara", 1),
                  "reinicio": False})

    # Caso 5, en el que el micrófono está silenciado o con mucho ruido, y el teclado debe seguir funcionando
    # para dar órdenes.
    reloj, bus, fsm, fusion, pol = _mesa()
    t_aviso = _tiempo_hasta_banner(pol, reloj, "audio", 0)
    acepta = fusion.al_recibir_comando_teclado(Command("pasar", seat=1))
    filas.append({"fallo": "micrófono silenciado / ruido (F6, F8)", "esperado": "banner «usa el teclado»; el teclado da órdenes",
                  "observado": f"banner en {t_aviso:.1f} s; teclado acepta orden = {acepta}", "t_aviso_s": t_aviso,
                  "ok": t_aviso is not None and t_aviso < LIMITE_AVISO_S and acepta, "reinicio": False})

    # Caso 6, en el que el ASR no entiende dos veces seguidas, y a la segunda se ofrece el teclado.
    reloj, bus, fsm, fusion, pol = _mesa()
    vistos: list[dict] = []
    bus.suscribir(T.STATE, lambda e: vistos.append(e.value) if e.value.get("evento") == "no_entendido" else None)
    for _ in range(2):
        fusion.al_recibir_asr(ModalityEvent(kind=T.ASR, seat=1, confidence=0.9, value={"texto": "blablabla"}))
        bus.procesar_pendientes()
    filas.append({"fallo": "ASR no entiende (2 veces)", "esperado": "1.ª vez pedir repetir; 2.ª ofrecer el teclado",
                  "observado": f"ofrecer_teclado = {[v.get('ofrecer_teclado') for v in vistos]}", "t_aviso_s": 0.0,
                  "ok": [v.get("ofrecer_teclado") for v in vistos] == [False, True], "reinicio": False})

    # Caso 7, con una carta duplicada, en el que se pide confirmación o se rechaza, pero nunca se acepta en
    # silencio.
    reloj, bus, fsm, fusion, pol = _mesa()
    fsm.recibir(Command("pasar", seat=1))
    fsm.recibir(Command("pasar", seat=2))
    fsm.recibir(Command("pedir", seat=1))
    reloj.t += 5.1
    fsm.tick()
    fsm.recibir(Command("carta", seat=1, card=desde_codigo("QS")))
    fsm.recibir(Command("pedir", seat=2))
    reloj.t += 5.1
    fsm.tick()
    fusion.al_recibir_asr(ModalityEvent(kind=T.ASR, seat=2, confidence=0.95, value={"texto": "enseño reina de picas"},
                                        nbest=(("enseño reina de picas", 0.9), ("enseño rey de picas", 0.05))))
    bus.procesar_pendientes()
    filas.append({"fallo": "carta duplicada (ya en la mesa)", "esperado": "pide confirmación con otras candidatas; no corrompe el estado",
                  "observado": f"fase = {fsm.estado.fase.value}; QS visibles en mesa = {fsm.estado.cartas_vistas().count(desde_codigo('QS'))}",
                  "t_aviso_s": 0.0, "ok": fsm.estado.fase.value == "CONFIRMAR" and fsm.estado.cartas_vistas().count(desde_codigo("QS")) == 1,
                  "reinicio": False})

    # Caso 8, en el que el narrador habla encima del micrófono, y el audio se marca como eco, para evitar
    # órdenes fantasma.
    from bluffjack.config import cargar_config
    from bluffjack.modalities.capture.audio_source import AudioSource

    config, _ = cargar_config("cpu")
    bus8 = Bus()
    fuente = AudioSource(bus8, config)
    bus8.publicar(ModalityEvent(kind=T.NARRATOR_BUSY, value=True, t_start=0.0))
    bus8.procesar_pendientes()
    eco_mientras = fuente.es_eco
    filas.append({"fallo": "narrador suena en el micrófono", "esperado": "audio marcado como eco, no se analiza",
                  "observado": f"es_eco mientras habla = {eco_mientras}", "t_aviso_s": 0.0, "ok": eco_mientras, "reinicio": False})

    # Caso 9, con un fallo del TTS, en el que solo hay subtítulos, y el narrador publica la frase igualmente.
    bus9 = Bus()
    salidas: list = []
    bus9.suscribir(T.NARRATOR, salidas.append)
    fision = Fision(bus9)
    fision.tts_activo = False          # sin voz el subtítulo sale igual
    fision.al_cambiar_estado(ModalityEvent(kind=T.STATE, value={"evento": "showdown", "estado": {"turno": 1, "jugadores": {}}}))
    fision.procesar(0.0)
    bus9.procesar_pendientes()
    filas.append({"fallo": "fallo del narrador (TTS)", "esperado": "solo subtítulos; el juego sigue", "observado": f"frases emitidas = {len(salidas)}",
                  "t_aviso_s": 0.0, "ok": len(salidas) == 1, "reinicio": False})

    # Caso 10, con un asiento sin biometría, en el que el motor no usa rasgos de ese asiento.
    reloj, bus, fsm, fusion, pol = _mesa()
    motor = MotorInferencia(bus, fsm.estado, pol)
    motor.sentar(1, "A", "novato", False, sin_biometria=True)
    x, presentes = motor.vector_de_decision(1, "apostar", reloj.t)
    filas.append({"fallo": "asiento «sin análisis biométrico»", "esperado": "solo el bloque de juego aporta rasgos",
                  "observado": f"bloques presentes = {[b for b, v in presentes.items() if v]}", "t_aviso_s": 0.0,
                  "ok": [b for b, v in presentes.items() if v] == ["juego"], "reinicio": False})
    return filas


@experiment("E7")
def ejecutar(ctx: Contexto) -> None:
    filas = _escenarios()
    df = pd.DataFrame(filas)
    ctx.tabla("escenarios", df)
    ok = int(df["ok"].sum())
    ctx.metrica("escenarios_total", len(df))
    ctx.metrica("escenarios_recuperados", ok, n=len(df))
    ctx.metrica("porcentaje_recuperados", 100.0 * ok / len(df), n=len(df))
    avisos = [f["t_aviso_s"] for f in filas if f["t_aviso_s"] and f["t_aviso_s"] > 0 and "vuelve" not in f["fallo"]]
    if avisos:
        ctx.metrica("tiempo_maximo_hasta_aviso_s", max(avisos), n=len(avisos))
    ctx.metrica("reinicios_necesarios", float(df["reinicio"].sum()))
    for f in filas:
        print(("OK   " if f["ok"] else "FALLO"), f["fallo"], "->", f["observado"])
    ctx.nota("alcance", "Inyección con eventos simulados sobre los componentes reales (nivel software, reloj simulado). "
                        "Falta repetirla en directo con el hardware real (F5-F9).")
    assert ok == len(df), f"{len(df) - ok} escenario(s) de E7 no se comportaron como se esperaba"
