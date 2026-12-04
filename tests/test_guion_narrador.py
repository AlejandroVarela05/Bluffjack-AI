"""Pruebo el crupier guiado, que lleva la mano paso a paso, explica lo que toca y solo cita órdenes que el
sistema entiende.

Juego una mano completa con dos jugadores novatos y recojo todo lo que diría el narrador en cada momento.
"""

import re

from bluffjack.interaction.fission import Fision
from bluffjack.modalities.audio.command_parser import analizar

_CITA = re.compile(r"«([^»]+)»")


class Crupier:
    """Aquí tengo una mesa con la máquina de estados, el narrador y un registro de fase y frase de lo que se
    dice.
    """

    def __init__(self, mesa, niveles=("novato", "novato")):
        self.mesa = mesa
        self.fision = Fision(mesa.bus)
        self.dicho: list[tuple[str, str]] = []
        self.niveles = niveles

    def recoger(self) -> list[str]:
        """Devuelvo lo que el narrador diría ahora, en el orden en que lo diría, y vacío la cola para el
        siguiente paso.
        """
        self.mesa.bus.procesar_pendientes()
        frases = self.fision.pendientes()
        self.fision._cola.clear()
        self.dicho += [(self.mesa.fase, f) for f in frases]
        return frases

    def arrancar(self):
        m = self.mesa
        m.cmd("listo")
        m.cmd("asiento_listo", seat=1, datos={"nombre": "Ana", "nivel": self.niveles[0]})
        m.cmd("asiento_listo", seat=2, datos={"nombre": "Luis", "nivel": self.niveles[1]})
        self.recoger()
        m.cmd("calibrado")

    def citas_con_su_fase(self):
        for fase, frase in self.dicho:
            for cita in _CITA.findall(frase):
                yield fase, cita


def _mano_completa(c: Crupier) -> dict[str, list[str]]:
    """Juego el reparto, la apuesta, con apertura, subida e igualación, el pedir carta, el enseñarla, el
    plantarse y el showdown, y devuelvo lo dicho en cada paso.
    """
    m = c.mesa
    paso: dict[str, list[str]] = {}
    paso["reparto_pendiente"] = c.recoger()
    m.cmd("listo")
    paso["reparto"] = c.recoger()
    m.esperar(5.1)
    paso["abrir"] = c.recoger()
    m.cmd("apostar", seat=1, amount=20)
    paso["responder"] = c.recoger()
    m.cmd("igualar", seat=2)
    paso["pedir"] = c.recoger()
    m.cmd("pedir", seat=1)
    paso["ventana_robo"] = c.recoger()
    m.esperar(5.1)
    paso["esperando_carta"] = c.recoger()
    m.cmd("carta", seat=1, carta="7C")
    c.recoger()
    m.cmd("plantarse", seat=2)
    c.recoger()
    m.cmd("plantarse", seat=1)
    paso["segunda_ronda"] = c.recoger()
    m.cmd("apostar", seat=2, amount=20)                # en la mano 1 abre el jugador 2 en la segunda ronda
    paso["segunda_responder"] = c.recoger()
    m.cmd("igualar", seat=1)
    paso["showdown"] = c.recoger()
    m.cmd("carta", seat=1, carta="5C")
    paso["carta_revelada"] = c.recoger()
    m.cmd("carta", seat=2, carta="10S")
    paso["revision"] = c.recoger()
    return paso


def test_el_crupier_guia_cada_paso_de_la_mano(mesa):
    c = Crupier(mesa)
    c.arrancar()
    paso = _mano_completa(c)
    texto = {k: " ".join(v) for k, v in paso.items()}
    assert "Bienvenidos" in texto["reparto_pendiente"] and "veintiuno" in texto["reparto_pendiente"]
    assert "decid «listo»" in texto["reparto_pendiente"]
    assert "10 fichas de ante en el bote" in texto["reparto_pendiente"]
    assert "mira su carta" in texto["reparto"] or "mira su carta".replace("mira", "mira") in texto["reparto"]
    assert "Jugador 1, te toca apostar" in texto["abrir"] and "de diez en diez" in texto["abrir"]
    assert "la apuesta está en 20 fichas" in texto["responder"] and "«igual»" in texto["responder"]
    assert "«subo a 30»" in texto["responder"] and "«me retiro»" in texto["responder"]
    assert "«pido carta»" in texto["pedir"] and "«me planto»" in texto["pedir"]
    assert "coge una carta" in texto["ventana_robo"] and "dos cartas ocultas" in texto["ventana_robo"]
    assert "enseña a todos una de tus dos cartas" in texto["esperando_carta"]
    assert "segunda ronda de apuestas" in texto["segunda_ronda"] and "Jugador 2, abre tú" in texto["segunda_ronda"]
    assert "«apuesto veinte»" in texto["segunda_ronda"] and "última ronda" in texto["segunda_ronda"]
    assert "Jugador 1, la apuesta está en 20 fichas" in texto["segunda_responder"] and "«subo a 30»" in texto["segunda_responder"]
    assert "enseñar la carta oculta" in texto["showdown"] and "«jugador uno enseña cinco de tréboles»" in texto["showdown"]
    assert "Falta la carta oculta del jugador 2" in texto["carta_revelada"]
    assert "«siguiente»" in texto["revision"]


def test_todo_lo_que_el_crupier_dice_que_digas_lo_entiende_el_sistema_en_esa_fase(mesa):
    c = Crupier(mesa)
    c.arrancar()
    _mano_completa(c)
    citas = list(c.citas_con_su_fase())
    assert len(citas) >= 10
    for fase, cita in citas:
        if cita.startswith(("subo a ", "apuesto ")) or fase in ("REPARTO", "APUESTAS", "APUESTAS_2", "PEDIR", "ENSEÑAR", "SHOWDOWN", "REVISION"):
            assert analizar(cita, fase).tipo == "orden", (fase, cita)


def test_cada_frase_del_crupier_cabe_en_el_narrador(mesa):
    c = Crupier(mesa)
    c.arrancar()
    _mano_completa(c)
    for _, frase in c.dicho:
        assert len(frase.split()) <= 16, frase       # fission._poner recorta lo que pase de unas 16 palabras
        assert "{" not in frase and "}" not in frase, frase


def test_lo_de_diez_en_diez_solo_se_explica_la_primera_vez(mesa):
    c = Crupier(mesa)
    c.arrancar()
    _mano_completa(c)
    primera = sum("de diez en diez" in f for _, f in c.dicho)
    m = mesa
    m.cmd("listo")                                    # siguiente mano
    c.recoger()
    m.cmd("listo")
    m.esperar(5.1)
    c.recoger()
    assert primera == 1
    assert sum("de diez en diez" in f for _, f in c.dicho) == 1


def test_ayuda_repite_lo_que_toca_ahora(mesa):
    c = Crupier(mesa)
    c.arrancar()
    m = mesa
    m.cmd("listo")
    m.esperar(5.1)
    c.recoger()                                       # en las apuestas ya dijo el guion largo
    m.cmd("ayuda", seat=1)
    ayuda = " ".join(c.recoger())
    assert "te toca apostar" in ayuda and "«apuesto veinte»" in ayuda
    assert "de diez en diez" not in ayuda             # la explicación de primera vez no se repite en la ayuda


def test_un_jugador_experto_recibe_los_avisos_cortos(mesa):
    c = Crupier(mesa, niveles=("experto", "experto"))
    c.arrancar()
    m = mesa
    m.cmd("listo")
    m.esperar(5.1)
    frases = " ".join(c.recoger())
    assert "te toca apostar" not in frases and "Bienvenidos" not in frases


def test_la_retirada_se_explica(mesa):
    c = Crupier(mesa)
    c.arrancar()
    m = mesa
    m.cmd("listo")
    m.esperar(5.1)
    c.recoger()
    m.cmd("retirarse", seat=1)
    frases = " ".join(c.recoger())
    assert "El jugador 1 se retira y el jugador 2 gana el bote" in frases and "«no enseño»" in frases


def test_tras_enseñar_una_carta_primero_se_cuenta_cual_y_despues_se_pregunta(mesa):
    c = Crupier(mesa)
    c.arrancar()
    m = mesa
    m.cmd("listo")
    m.esperar(5.1)
    m.cmd("apostar", seat=1, amount=20)
    m.cmd("igualar", seat=2)
    m.cmd("pedir", seat=1)
    m.esperar(5.1)
    c.recoger()
    m.cmd("carta", seat=1, carta="7C")
    frases = c.recoger()
    posicion_carta = next(i for i, f in enumerate(frases) if "enseña" in f and "siete de tréboles" in f)
    posicion_pregunta = next(i for i, f in enumerate(frases) if "otra carta" in f)
    assert posicion_carta < posicion_pregunta


def test_un_recordatorio_no_interrumpe_las_instrucciones_que_aun_se_estan_diciendo(mesa):
    c = Crupier(mesa)
    c.arrancar()
    m = mesa
    m.cmd("listo")
    m.esperar(5.1)                                    # empiezan las apuestas, así que el crupier tiene frases en cola
    assert c.fision.pendientes()
    m.esperar(11.0)                                   # vence el recordatorio de 10 s mientras sigue explicando
    assert not any("es tu turno" in f for f in c.fision.pendientes())
    c.fision._cola.clear()                            # ya terminó de hablar
    c.fision.hablando = False
    m.esperar(11.0)
    assert any("es tu turno" in f for f in c.fision.pendientes())
