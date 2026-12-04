"""Pruebo el guion en pantalla de D2-mini y las marcas de equivocación de E5, sin cámara ni ventana."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from experiments.e5_gestures import (  # noqa: E402
    auc_exploratorio_por_rasgo,
    excluir_pautas_marcadas,
    quitar_disparos_en_bloques_neutros,
    quitar_disparos_en_pautas,
)

from guion_d2 import DURACION_PAUTA_S, T_PREP_S, construir_guion, duracion_total, segmento_en, texto_plano  # noqa: E402
from make_cues import planificar_completo  # noqa: E402


def _guion():
    pautas, bloques, avisos = planificar_completo(np.random.default_rng(2026))
    return pautas, bloques, avisos, construir_guion(pautas, bloques, avisos)


def test_el_guion_cubre_todo_el_tiempo_sin_huecos_ni_solapes():
    _, _, _, guion = _guion()
    assert guion[0].t0 == 0.0
    for a, b in zip(guion, guion[1:], strict=False):
        assert abs(a.t1 - b.t0) < 1e-6, f"hueco o solape entre {a.texto!r} y {b.texto!r}"


def test_cada_pauta_se_anuncia_3_s_antes_y_se_pone_en_verde_en_el_pitido():
    pautas, _, _, guion = _guion()
    for t, _, pauta in pautas:
        verde = segmento_en(guion, t + 0.01)
        assert verde is not None and verde.modo == "pauta" and verde.texto == "¡YA! " + pauta.upper(), (t, pauta, verde)
        assert abs(verde.t0 - t) < 1e-6
        prep = segmento_en(guion, t - T_PREP_S + 0.01)
        assert prep is not None and prep.modo == "prepara" and prep.texto == "PREPÁRATE: " + pauta.upper()
        assert abs(verde.t1 - verde.t0 - DURACION_PAUTA_S) < 1e-6


def test_entre_pautas_hay_al_menos_6_s_de_descanso_tras_la_ventana():
    pautas, _, _, guion = _guion()
    por_bloque: dict[str, list[float]] = {}
    for t, b, _ in pautas:
        por_bloque.setdefault(b, []).append(t)
    for ts in por_bloque.values():
        for a, b in zip(ts, ts[1:], strict=False):
            # es la preparación más el descanso mínimo del plan, así que nunca hay menos de unos 9,5 s por
            # pauta
            assert b - a >= T_PREP_S + 6.5 - 1e-6

def test_las_luces_se_avisan_en_b6_y_b7_y_b6_es_oscuro():
    _, bloques, avisos, guion = _guion()
    textos = {s.titulo: s.texto for s in guion if s.modo == "aviso"}
    assert any("BAJA AHORA LA LUZ" in t for t in textos.values())
    assert any("SUBE OTRA VEZ LA LUZ" in t for t in textos.values())
    ini_b6 = next(ini for b, ini, _ in bloques if b == "B6_luz_baja")
    assert segmento_en(guion, ini_b6 + 30).oscuro


def test_el_guion_dura_lo_mismo_que_el_audio_y_el_texto_plano_lista_todo():
    _, _, avisos, guion = _guion()
    assert abs(duracion_total(guion) - (avisos[-1][0] + 8.0)) < 1e-6
    texto = texto_plano(guion)
    assert "¡YA! TOCA LA NARIZ" in texto and "Hoy me he levantado" in texto and "Gracias, ya has terminado" in texto


def test_marcas_excluyen_la_pauta_cercana_y_sus_disparos():
    cues = pd.DataFrame({"t_s": [100.0, 120.0, 140.0], "bloque": ["B3"] * 3, "pauta": ["x"] * 3})
    validas, excluidas = excluir_pautas_marcadas(cues, [123.0])
    assert list(validas["t_s"]) == [100.0, 140.0] and list(excluidas["t_s"]) == [120.0]
    assert quitar_disparos_en_pautas([100.5, 121.0, 139.0], excluidas) == [100.5, 139.0]


def test_sin_marcas_no_se_excluye_nada():
    cues = pd.DataFrame({"t_s": [10.0], "bloque": ["B3"], "pauta": ["x"]})
    validas, excluidas = excluir_pautas_marcadas(cues, [])
    assert len(validas) == 1 and excluidas.empty



def test_los_disparos_en_bloques_neutros_de_recoger_no_cuentan():
    bloques = pd.DataFrame({"bloque": ["B8a_empujar_fichas", "B9a_recoger"], "t_inicio_s": [85.0, 151.0], "t_fin_s": [147.0, 181.0]})
    assert quitar_disparos_en_bloques_neutros([100.0, 152.0, 181.5, 183.0], bloques) == [100.0, 183.0]
    # sin bloques neutros no quita nada
    assert quitar_disparos_en_bloques_neutros([5.0, 6.0], bloques.iloc[:1]) == [5.0, 6.0]


def test_el_plan_de_fichas_tiene_24_empujes_en_4_tandas_y_tramos_neutros():
    from make_cues import BLOQUES_FICHAS

    tandas = [b for b in BLOQUES_FICHAS if b[0].startswith("B8")]
    assert len(tandas) == 4 and sum(n for _, _, p in tandas for _, n in p) == 24
    assert sum(1 for b in BLOQUES_FICHAS if b[0].startswith("B9")) == 4
    pautas, bloques, avisos = planificar_completo(np.random.default_rng(2027), BLOQUES_FICHAS)
    guion = construir_guion(pautas, bloques, avisos)
    for a, b in zip(guion, guion[1:], strict=False):
        assert abs(a.t1 - b.t0) < 1e-6


def test_auc_exploratorio_por_rasgo_detecta_que_el_que_duda_tarda_mas():
    cues = pd.DataFrame({"t_s": [100.0 + 12 * i for i in range(8)],
                         "pauta": ["empuja las fichas seguro y directo", "empuja las fichas dudando"] * 4})
    bloques = pd.DataFrame({"bloque": ["B8a_empujar_fichas"], "t_inicio_s": [90.0], "t_fin_s": [200.0]})
    empujes = []
    for t, pauta in zip(cues["t_s"], cues["pauta"], strict=True):
        dur = 4.5 if "dudando" in pauta else 2.5
        empujes.append((t + 1.0 + dur + 0.5, {"duracion": dur, "vel_max": 40.0, "submov": 10.0, "sparc": -4.0, "pausa": 1.0, "retrocede": 0.0}))
    tabla = auc_exploratorio_por_rasgo(cues, empujes, bloques, n_bootstrap=50)
    assert tabla is not None
    fila = tabla.set_index("rasgo").loc["duracion"]
    assert fila["auc_dudando"] == 1.0 and fila["n_dudando"] == 4 and fila["n_seguro"] == 4
    assert tabla.set_index("rasgo").loc["vel_max"]["auc_dudando"] == 0.5
