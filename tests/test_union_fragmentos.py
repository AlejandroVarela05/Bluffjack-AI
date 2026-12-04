"""Pruebo la unión de fragmentos de voz, de modo que "apuesto" más "veinte" tiene que acabar siendo una sola
orden, y lo que ya es una frase completa no debe esperar nada. Uso un reconocedor falso que devuelve
respuestas fijas.
"""

import numpy as np

from bluffjack.modalities.audio import pipeline as pl
from bluffjack.modalities.audio.pipeline import AudioComponent
from bluffjack.runtime.bus import Bus
from bluffjack.runtime.events import ModalityEvent, T

RATE = 16000


class VoskFalso:
    """Devuelvo el texto según la duración del audio, y así distingo un trozo suelto de unos trozos unidos."""

    def __init__(self, respuestas):
        self.respuestas = respuestas
        self.llamadas = []

    def cambiar_fase(self, fase):
        pass

    def reconocer_flexible(self, audio, usar_global=True):
        return self.reconocer(audio)

    def reconocer(self, audio):
        self.llamadas.append(len(audio))
        texto = self.respuestas(len(audio))
        return None if texto is None else {"texto": texto, "confianza": 0.9, "nbest": ((texto, 1.0),)}

    def es_frase_completa(self, texto):
        return texto in {"apuesto veinte", "listo", "me planto", "pido carta"}


def _fin(t0, t1, seg):
    return ModalityEvent(kind=T.VOICE_END, t_start=t0, t_end=t1, value={"audio": np.ones(int(seg * RATE), np.float32)})


class Montaje:
    """Aquí tengo el componente de audio con un bus de prueba y la lista de textos que llegan al bus."""

    def __init__(self, respuestas, fase="APUESTAS"):
        self.bus = Bus()
        self._eventos = []
        self.bus.suscribir(T.ASR, self._eventos.append)
        self.comp = AudioComponent(self.bus, {"audio": {"rate": RATE}}, fuente=None, fase_actual=lambda: fase,
                                   vosk=VoskFalso(respuestas))

    @property
    def textos(self):
        self.bus.procesar_pendientes()
        return [e.value["texto"] for e in self._eventos]


def test_dos_fragmentos_seguidos_se_unen_en_una_orden():
    # Un trozo suelto de 0,5 s es "apuesto", que es un fragmento, y unido con otros 0,6 s, que ya pasa de 1 s,
    # es "apuesto veinte".
    m = Montaje(lambda n: "apuesto" if n < RATE else "apuesto veinte")
    m.comp._analizar(_fin(0.0, 0.5, 0.5))
    assert m.textos == [] and m.comp._pendiente is not None       # retenido y aún no publicado
    m.comp._analizar(_fin(0.9, 1.5, 0.6))
    assert m.textos == ["apuesto veinte"]
    assert m.comp._pendiente is None


def test_una_frase_completa_no_espera():
    m = Montaje(lambda n: "listo")
    m.comp._analizar(_fin(0.0, 0.5, 0.5))
    assert m.textos == ["listo"] and m.comp._pendiente is None


def test_un_fragmento_sin_continuacion_se_publica_tras_la_espera(monkeypatch):
    m = Montaje(lambda n: "apuesto")
    m.comp._analizar(_fin(0.0, 0.5, 0.5))
    m.comp._soltar_fragmento_caducado()                            # aún no ha pasado el tiempo
    assert m.textos == []
    monkeypatch.setattr(pl, "ESPERA_FRAGMENTO_S", 0.0)
    m.comp._soltar_fragmento_caducado()
    assert m.textos == ["apuesto"]


def test_si_el_siguiente_trozo_llega_tarde_no_se_une():
    m = Montaje(lambda n: "apuesto" if n < RATE else "otra cosa")
    m.comp._analizar(_fin(0.0, 0.5, 0.5))
    m.comp._analizar(_fin(5.0, 5.4, 0.4))                          # pasan 4,5 s, así que es otra frase
    assert m.textos[0] == "apuesto"                                # el primero se publicó como lo que era


def test_no_se_da_por_definitivo_un_fragmento_mientras_alguien_sigue_hablando(monkeypatch):
    """El trozo siguiente solo se conoce al terminar de hablar, así que mientras la voz esté abierta sigo
    esperando.
    """
    m = Montaje(lambda n: "apuesto")
    m.comp._analizar(_fin(0.0, 0.5, 0.5))
    monkeypatch.setattr(pl, "ESPERA_FRAGMENTO_S", 0.0)

    class Abierto:
        abierto = True

    m.comp.segmentador = Abierto()
    m.comp._soltar_fragmento_caducado()
    assert m.textos == [] and m.comp._pendiente is not None        # sigue retenido
    m.comp.segmentador.abierto = False
    m.comp._soltar_fragmento_caducado()
    assert m.textos == ["apuesto"]


def test_el_eco_del_narrador_no_se_convierte_en_orden(monkeypatch):
    """Si el micrófono oye al narrador decir "pido carta o me planto", eso no es una orden de nadie."""
    m = Montaje(lambda n: "pido carta")
    m.comp._al_narrador(ModalityEvent(kind=T.NARRATOR, value={"texto": "Toca decidir: «pido carta» o «me planto»."}))
    ahora = pl.clock.ahora()
    m.comp._analizar(_fin(ahora, ahora + 1.0, 1.0))                # lo oído coincide con el narrador y se solapa con él
    assert m.textos == []


def test_lo_que_dice_el_jugador_despues_de_que_calle_el_narrador_si_vale(monkeypatch):
    m = Montaje(lambda n: "pido carta")
    m.comp._al_narrador(ModalityEvent(kind=T.NARRATOR, value={"texto": "Toca decidir: «pido carta» o «me planto»."}))
    m.comp._narrador[-1]["fin"] = pl.clock.ahora() - 5.0           # el narrador acabó hace 5 s
    ahora = pl.clock.ahora()
    m.comp._analizar(_fin(ahora, ahora + 1.0, 1.0))
    assert m.textos == ["pido carta"]


def test_un_trozo_corto_de_otra_frase_en_el_reparto_se_toma_por_listo():
    """Un "listo" dicho flojo sale como "está", de "ya está", y en un segmento corto, al empezar la mano, es
    un "listo".
    """
    m = Montaje(lambda n: "está", fase="REPARTO")
    m.comp._analizar(_fin(0.0, 1.2, 1.2))
    assert m.textos == ["listo"]


def test_un_trozo_algo_mas_largo_de_1_6_s_tampoco_se_convierte():
    m = Montaje(lambda n: "está", fase="REPARTO")
    m.comp._analizar(_fin(0.0, 1.9, 1.9))
    assert m.textos == []


def test_el_mismo_trozo_en_una_conversacion_larga_no_se_toma_por_listo():
    """Los "está" de las conversaciones duraban de 3 a 7 s y no deben dar una orden."""
    m = Montaje(lambda n: "está", fase="REPARTO")
    m.comp._analizar(_fin(0.0, 5.9, 5.9))
    assert m.textos == []                                   # queda retenido como fragmento y no se convierte


def test_fuera_de_empezar_o_cerrar_mano_un_trozo_corto_no_se_convierte():
    m = Montaje(lambda n: "está", fase="APUESTAS")
    m.comp._analizar(_fin(0.0, 1.2, 1.2))
    assert "listo" not in m.textos


def test_con_poca_confianza_no_se_convierte():
    m = Montaje(lambda n: "está", fase="REVISION")
    m.comp.vosk.reconocer_flexible = lambda audio, usar_global=True: {"texto": "está", "confianza": 0.3, "nbest": (("está", 1.0),)}
    m.comp._analizar(_fin(0.0, 1.2, 1.2))
    assert "listo" not in m.textos
