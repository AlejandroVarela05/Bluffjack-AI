"""Pruebo la atribución de hablante, para que la fusión deje constancia de cada fuente y E3c las compare bien.

Ojo, estas pruebas usan datos fabricados solo para comprobar el método y no son un resultado del proyecto.
"""

import pandas as pd
from experiments.e3c_speaker import cargar_ordenes, comparar

from bluffjack.interaction.command_fusion import FusionOrdenes
from bluffjack.interaction.game_fsm import GameFSM
from bluffjack.runtime.bus import Bus
from bluffjack.runtime.events import ModalityEvent, T


class _Labios:
    def __init__(self, a1: float, a2: float) -> None:
        self.a = {1: a1, 2: a2}

    def actividad(self, asiento, t0, t1):
        return self.a[asiento]


def _fusion(labios, similitud=None):
    bus = Bus()
    fsm = GameFSM(bus)
    return bus, FusionOrdenes(bus, fsm, 0.92, labios, similitud_voz=similitud)


def test_la_fusion_publica_las_puntuaciones_de_cada_fuente():
    bus, fusion = _fusion(_Labios(0.8, 0.2), lambda audio: {1: 0.9, 2: 0.1})
    vistos = []
    bus.suscribir(T.SPEAKER, vistos.append)
    ev = ModalityEvent(kind=T.ASR, t_start=1.0, t_end=2.0, value={"texto": "paso", "audio": [0.0]})
    asiento, margen = fusion._atribuir(ev)
    bus.procesar_pendientes()
    assert asiento == 1 and margen > 0.5
    assert len(vistos) == 1
    v = vistos[0].value
    assert v["labios"][1] > v["labios"][2] and v["voz"][1] > v["voz"][2] and v["asiento"] == 1


def test_con_la_cara_tapada_los_labios_quedan_en_none_y_manda_la_voz():
    class _SinCara:
        def actividad(self, asiento, t0, t1):
            return None

    bus, fusion = _fusion(_SinCara(), lambda audio: {1: 0.1, 2: 0.7})
    vistos = []
    bus.suscribir(T.SPEAKER, vistos.append)
    asiento, _ = fusion._atribuir(ModalityEvent(kind=T.ASR, t_start=0.0, t_end=1.0, value={"texto": "paso", "audio": [0.0]}))
    bus.procesar_pendientes()
    assert asiento == 2 and vistos[0].value["labios"] is None


def test_comparar_usa_solo_las_ordenes_con_ambas_fuentes_y_separa_cara_tapada():
    df = pd.DataFrame({
        "sesion": ["s"] * 6, "turno": [1, 2, 1, 2, 1, 2],
        "labios": [1, 2, 2, 2, None, None], "voz": [1, 1, 1, 2, 1, 2], "fusion": [1, 2, 1, 2, 1, 2]})
    r = comparar(df)
    assert r["labios_solo (órdenes con ambas fuentes)"][3] == 4      # son 4 órdenes con labios y con voz
    assert r["labios_solo (órdenes con ambas fuentes)"][0] == 0.75
    assert r["voz_solo (órdenes con ambas fuentes)"][0] == 0.75
    assert r["fusion (órdenes con ambas fuentes)"][0] == 1.0
    assert r["cara_tapada: voz/fusión"][3] == 2 and r["cara_tapada: voz/fusión"][0] == 1.0


def test_cargar_ordenes_lee_el_jsonl_y_descarta_las_sin_turno(tmp_path):
    import json

    lineas = [{"type": T.SPEAKER, "value": {"labios": {"1": 0.9, "2": 0.1}, "voz": None, "turno": 1, "asiento": 1, "margen": 0.8}},
              {"type": T.SPEAKER, "value": {"labios": None, "voz": {"1": 0.2, "2": 0.6}, "turno": None, "asiento": 2, "margen": 0.4}}]
    (tmp_path / "x.jsonl").write_text("\n".join(json.dumps(d) for d in lineas), encoding="utf-8")
    df = cargar_ordenes(tmp_path)
    assert len(df) == 1 and df.iloc[0]["labios"] == 1 and pd.isna(df.iloc[0]["voz"])
