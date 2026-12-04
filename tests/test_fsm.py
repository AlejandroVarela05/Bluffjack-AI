"""Pruebo la máquina de estados, con sus transiciones legales e ilegales, una mano completa y los
temporizadores.

Lo que compruebo es que el flujo de la sección 18.3 se cumple y que lo que no encaja se rechaza con una
explicación en lugar de ignorarse. Todo va con eventos simulados, así que no hace falta cámara ni micro.
"""

from bluffjack.game.state import Fase
from bluffjack.interaction.game_fsm import GameFSM


def test_arranque_hasta_apuestas(mesa):
    mesa.hasta_apuestas()
    assert mesa.fase == "APUESTAS"
    assert mesa.fsm.estado.turno == 1
    # Cada jugador pagó el ante de 10 fichas.
    assert mesa.fsm.estado.bote == 20


def test_orden_ilegal_se_rechaza_con_explicacion(mesa):
    mesa.hasta_apuestas()
    assert not mesa.cmd("pedir", seat=1)               # no toca pedir carta en la ronda de apuestas
    rechazo = mesa.rechazos()[-1]
    # Explica en qué fase estamos y qué se puede decir, por pantalla y por el narrador.
    assert "Eso ahora no toca" in rechazo.value["motivo"] and "Apuestas" in rechazo.value["motivo"]
    assert "apuesto" in rechazo.value["motivo"] and "me planto" not in rechazo.value["motivo"]
    assert rechazo.value["narrar"] and "apostar" in rechazo.value["narrar"]
    assert rechazo.value["legales"], "debe explicar qué se puede decir ahora"


def test_turno_equivocado_se_rechaza(mesa):
    mesa.hasta_apuestas()
    assert not mesa.cmd("apostar", seat=2, amount=20)
    assert "le toca al jugador 1" in mesa.rechazos()[-1].value["motivo"]


def test_mano_completa_con_showdown(mesa):
    mesa.hasta_apuestas()
    assert mesa.cmd("apostar", seat=1, amount=20)
    assert mesa.cmd("igualar", seat=2)
    assert mesa.fase == "PEDIR"
    # El jugador 1 pide carta, espera la ventana y enseña la reina de picas.
    assert mesa.cmd("pedir", seat=1)
    assert mesa.fase == "VENTANA_ROBO"
    mesa.esperar(5.1)
    assert mesa.fase == "ENSEÑAR"
    assert mesa.cmd("carta", seat=1, carta="QS")
    assert mesa.fase == "PEDIR"
    assert mesa.fsm.estado.turno == 2
    assert mesa.cmd("plantarse", seat=2)
    assert mesa.cmd("plantarse", seat=1)
    assert mesa.fase == "APUESTAS_2"                 # con los dos plantados hay una segunda ronda de apuestas
    # abre el que no abrió la primera, ya que en la mano 1 abrió el jugador 1
    assert mesa.fsm.estado.turno == 2
    assert mesa.cmd("pasar", seat=2)
    assert mesa.cmd("pasar", seat=1)
    assert mesa.fase == "SHOWDOWN"
    # Cada uno descubre su carta oculta.
    assert mesa.cmd("carta", seat=1, carta="9H")     # 10 más 9 son 19
    assert mesa.cmd("carta", seat=2, carta="8D")     # solo 8
    assert mesa.fase == "REVISION"
    estado = mesa.fsm.estado
    assert estado.ganadores == [1]
    # El bote era 60, que son dos antes de 10 más dos apuestas de 20, porque la segunda ronda se pasó, y se lo
    # lleva el jugador 1.
    assert estado.fichas[1] == 200 - 10 - 20 + 60
    assert estado.fichas[2] == 200 - 10 - 20


def _hasta_segunda_ronda(mesa):
    mesa.hasta_apuestas()
    mesa.cmd("apostar", seat=1, amount=20)
    mesa.cmd("igualar", seat=2)
    mesa.cmd("plantarse", seat=1)
    mesa.cmd("plantarse", seat=2)
    assert mesa.fase == "APUESTAS_2"


def test_segunda_ronda_apostar_y_igualar_lleva_al_showdown_con_el_bote_acumulado(mesa):
    _hasta_segunda_ronda(mesa)
    assert mesa.cmd("apostar", seat=2, amount=30)    # la segunda ronda empieza con apuestas a cero
    assert mesa.fsm.estado.apuesta_max == 30
    assert mesa.fsm.estado.turno == 1
    assert mesa.cmd("igualar", seat=1)
    assert mesa.fase == "SHOWDOWN"
    # el bote suma el ante, 2 por 10, la primera ronda, 2 por 20, y la segunda ronda, 2 por 30
    assert mesa.fsm.estado.bote == 20 + 40 + 60


def test_segunda_ronda_se_puede_subir_y_retirarse_acaba_la_mano_sin_showdown(mesa):
    _hasta_segunda_ronda(mesa)
    mesa.cmd("apostar", seat=2, amount=20)
    assert mesa.cmd("subir", seat=1, amount=40)
    assert mesa.fase == "APUESTAS_2" and mesa.fsm.estado.turno == 2
    assert mesa.cmd("retirarse", seat=2)
    assert mesa.fase == "FIN_SIN_SHOWDOWN"
    assert mesa.fsm.estado.ganadores == [1]


def test_en_la_segunda_ronda_no_se_puede_pedir_carta_ni_plantarse(mesa):
    _hasta_segunda_ronda(mesa)
    assert not mesa.cmd("pedir", seat=2)
    assert not mesa.cmd("plantarse", seat=2)
    assert mesa.fase == "APUESTAS_2"
    assert "Segunda ronda de apuestas" in mesa.rechazos()[-1].value["motivo"]


def test_las_acciones_legales_de_la_segunda_ronda_son_las_de_apostar(mesa):
    _hasta_segunda_ronda(mesa)
    kinds = {a["kind"] for a in mesa.fsm.estado.acciones_legales(2)}
    assert {"pasar", "apostar", "retirarse"} <= kinds


def test_retirada_termina_la_mano_sin_showdown(mesa):
    mesa.hasta_apuestas()
    mesa.cmd("apostar", seat=1, amount=30)
    assert mesa.cmd("retirarse", seat=2)
    assert mesa.fase == "FIN_SIN_SHOWDOWN"
    assert mesa.fsm.estado.ganadores == [1]
    assert mesa.cmd("no_ensenar")
    assert mesa.fase == "REVISION"


def test_carta_repetida_se_rechaza(mesa):
    mesa.hasta_apuestas()
    mesa.cmd("pasar", seat=1)
    mesa.cmd("pasar", seat=2)
    mesa.cmd("pedir", seat=1)
    mesa.esperar(5.1)
    mesa.cmd("carta", seat=1, carta="QS")
    mesa.cmd("pedir", seat=2)
    mesa.esperar(5.1)
    assert not mesa.cmd("carta", seat=2, carta="QS")   # la reina de picas ya está en la mesa
    assert "ya está en la mesa" in mesa.rechazos()[-1].value["motivo"]
    assert mesa.fase == "ENSEÑAR"                       # sigue esperando una carta válida


def test_confirmacion_n_best_acepta_la_opcion_elegida(mesa):
    mesa.hasta_apuestas()
    mesa.cmd("pasar", seat=1)
    mesa.cmd("pasar", seat=2)
    mesa.cmd("pedir", seat=1)
    mesa.esperar(5.1)
    from bluffjack.game.cards import desde_codigo
    from bluffjack.runtime.events import Command

    mesa.fsm.pedir_confirmacion(Command("carta", seat=1, confidence=0.4),
                                [desde_codigo("QS"), desde_codigo("KS")])
    mesa.bus.procesar_pendientes()
    assert mesa.fase == "CONFIRMAR"
    assert mesa.cmd("confirmar", choice=2)
    assert mesa.fsm.estado.visibles[1][0].codigo() == "KS"
    assert mesa.fase == "PEDIR"


def test_cancelar_confirmacion_vuelve_a_ensenar(mesa):
    mesa.hasta_apuestas()
    mesa.cmd("pasar", seat=1)
    mesa.cmd("pasar", seat=2)
    mesa.cmd("pedir", seat=1)
    mesa.esperar(5.1)
    from bluffjack.game.cards import desde_codigo
    from bluffjack.runtime.events import Command

    mesa.fsm.pedir_confirmacion(Command("carta", seat=1), [desde_codigo("QS"), desde_codigo("KS")])
    assert mesa.cmd("cancelar")
    assert mesa.fase == "ENSEÑAR"


def test_temporizador_de_orden_solo_recuerda_nunca_avanza(mesa):
    mesa.hasta_apuestas()
    mesa.esperar(10.1)
    eventos = [e.value.get("evento") for e in mesa.eventos if e.kind == "interaction.state"]
    assert "recordatorio_orden" in eventos
    assert mesa.fase == "APUESTAS", "el recordatorio no debe cambiar de fase"


def test_recordatorio_de_carta_a_los_8_segundos(mesa):
    mesa.hasta_apuestas()
    mesa.cmd("pasar", seat=1)
    mesa.cmd("pasar", seat=2)
    mesa.cmd("pedir", seat=1)
    mesa.esperar(5.1)
    mesa.esperar(8.1)
    eventos = [e.value.get("evento") for e in mesa.eventos if e.kind == "interaction.state"]
    assert "recordatorio_carta" in eventos


def test_deshacer_restaura_el_estado_dentro_de_5_segundos(mesa):
    mesa.hasta_apuestas()
    mesa.cmd("apostar", seat=1, amount=20)
    assert mesa.fsm.estado.apuesta_max == 20
    mesa.esperar(2)
    assert mesa.cmd("deshacer")
    assert mesa.fsm.estado.apuesta_max == 0
    assert mesa.fsm.estado.turno == 1


def test_deshacer_caduca_pasados_5_segundos(mesa):
    mesa.hasta_apuestas()
    mesa.cmd("apostar", seat=1, amount=20)
    mesa.esperar(6)
    assert not mesa.cmd("deshacer")
    assert "5 segundos" in mesa.rechazos()[-1].value["motivo"]


def test_deshacer_sin_nada_que_deshacer(mesa):
    mesa.hasta_apuestas()
    assert not mesa.cmd("deshacer")


def test_todas_las_transiciones_ilegales_se_rechazan(mesa):
    """Compruebo que, desde cada fase, cualquier orden que no esté en la tabla se rechaza."""
    ordenes = ["apostar", "subir", "pasar", "igualar", "retirarse", "pedir", "plantarse", "carta",
               "terminar", "borrar", "no_ensenar"]
    for fase in (Fase.INICIO, Fase.ENTRADA, Fase.REPARTO, Fase.VENTANA):
        mesa.fsm.estado.fase = fase
        for orden in ordenes:
            if (fase, orden) in GameFSM.TABLA:
                continue
            assert not mesa.cmd(orden, seat=1, amount=10, carta="QS"), (fase, orden)


def test_mano_siguiente_alterna_quien_abre(mesa):
    mesa.hasta_apuestas()
    mesa.cmd("retirarse", seat=1)
    mesa.cmd("no_ensenar")
    assert mesa.fase == "REVISION"
    mesa.cmd("listo")
    mesa.cmd("listo")
    mesa.esperar(5.1)
    assert mesa.fsm.estado.mano == 2
    assert mesa.fsm.estado.turno == 2


def test_diagrama_mermaid_contiene_las_fases_clave():
    texto = GameFSM.diagrama_mermaid()
    for fase in ("APUESTAS", "PEDIR", "VENTANA_ROBO", "CONFIRMAR", "SHOWDOWN", "AUDITORIA", "REVISION"):
        assert fase in texto


def test_una_orden_interna_que_llega_tarde_se_ignora_sin_avisar_al_jugador(mesa):
    """El fin automático de la calibración puede llegar cuando ya se ha saltado con un clic, y eso no es una
    orden del jugador.
    """
    mesa.hasta_apuestas()
    avisos = len(mesa.rechazos())
    assert not mesa.cmd("calibrado")
    assert len(mesa.rechazos()) == avisos
    assert mesa.fase == "APUESTAS"
