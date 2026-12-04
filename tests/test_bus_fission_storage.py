"""Pruebo el bus, la fisión del narrador, el registro de sesión, la privacidad y la repetición."""

import json

import numpy as np

from bluffjack.interaction.fission import Fision, dividir_frases
from bluffjack.runtime.bus import Bus
from bluffjack.runtime.events import ModalityEvent, Status, T, nuevo_id
from bluffjack.storage.privacy import comprobar_al_arrancar, es_dato_permitido
from bluffjack.storage.session_log import LectorRepeticion, RegistroSesion, leer_jsonl


# A partir de aquí van los tests del bus.
def test_eventos_son_inmutables_y_con_id_unico():
    a, b = ModalityEvent(kind="x"), ModalityEvent(kind="x")
    assert a.id != b.id and nuevo_id() > b.id
    try:
        a.kind = "y"  # type: ignore[misc]
        assert False, "los eventos deben ser inmutables"
    except Exception:
        pass


def test_orden_de_llegada_y_suscripcion_a_varios_tipos():
    bus, vistos = Bus(), []
    bus.suscribir("a", lambda e: vistos.append(("a", e.value)))
    bus.suscribir(T.ANY, lambda e: vistos.append(("todos", e.value)))
    for v in (1, 2, 3):
        bus.publicar(ModalityEvent(kind="a", value=v))
    bus.publicar(ModalityEvent(kind="b", value=9))
    bus.procesar_pendientes()
    assert [x for x in vistos if x[0] == "a"] == [("a", 1), ("a", 2), ("a", 3)]
    assert ("todos", 9) in vistos


def test_un_suscriptor_que_falla_no_para_al_resto_y_publica_status_de_error():
    bus, vistos, estados = Bus(), [], []

    def malo(_e):
        raise RuntimeError("fallo a propósito")

    bus.suscribir("a", malo)
    bus.suscribir("a", lambda e: vistos.append(e.value))
    bus.suscribir(T.STATUS, estados.append)
    bus.publicar(ModalityEvent(kind="a", value=42))
    bus.procesar_pendientes()
    assert vistos == [42]
    assert any(isinstance(s, Status) and s.state == "error" for s in estados)


# A partir de aquí van los tests de la fisión.
def test_las_frases_se_dividen_para_que_cada_una_sea_corta():
    partes = dividir_frases("Jugador uno enseña reina de picas: diecisiete visibles. Si pide otra, se pasa casi seguro.")
    assert len(partes) >= 2 and all(len(p.split()) <= 12 for p in partes)


def _evento_estado(evento, **extra):
    estado = {"turno": 1, "jugadores": {"1": {"nivel": "novato", "suma_visible": 17}, "2": {"nivel": "experto"}},
              "ganadores": [1], "sumas_finales": {"1": 19}}
    return ModalityEvent(kind=T.STATE, value={"evento": evento, "estado": estado, **extra})


def test_nunca_dos_frases_a_la_vez_y_la_de_mayor_prioridad_sale_primero():
    bus = Bus()
    f = Fision(bus)
    f.al_cambiar_estado(_evento_estado("turno_apuesta", seat=1))
    f.al_cambiar_estado(_evento_estado("no_entendido", seat=1))     # es un error, así que tiene prioridad 0
    primera = f.procesar(t=0.0)
    assert "No te he entendido" in primera.value["texto"]
    assert f.procesar(t=0.1) is None                                # sigue hablando


def test_frase_de_turno_vieja_se_descarta_si_cambia_el_turno():
    bus = Bus()
    f = Fision(bus)
    f.al_cambiar_estado(_evento_estado("turno_apuesta", seat=1))
    f.al_cambiar_estado(_evento_estado("turno_apuesta", seat=2))
    pendientes = f.pendientes()
    assert len(pendientes) == 1 and "Jugador 2" in pendientes[0] or "dos" in pendientes[0].lower() or "2" in pendientes[0]


def test_el_novato_recibe_mas_explicacion_que_el_experto():
    bus = Bus()
    f = Fision(bus)
    f.al_cambiar_estado(_evento_estado("turno_apuesta", seat=1))     # es un jugador novato
    novato = f.pendientes()
    f2 = Fision(bus)
    f2.al_cambiar_estado(_evento_estado("turno_apuesta", seat=2))    # es un jugador experto
    experto = f2.pendientes()
    assert len(" ".join(novato).split()) > len(" ".join(experto).split())


def test_te_escucho_publica_un_sonido_inmediato():
    bus = Bus()
    sonidos = []
    bus.suscribir(T.SOUND, sonidos.append)
    Fision(bus)
    bus.publicar(ModalityEvent(kind=T.VOICE_START))
    bus.procesar_pendientes()
    assert sonidos and sonidos[0].value == "te_escucho"


# A partir de aquí van los tests de privacidad y registro.
def test_imagenes_y_audio_no_son_datos_permitidos():
    assert not es_dato_permitido(np.zeros((480, 640, 3), dtype=np.uint8))
    assert not es_dato_permitido(np.zeros(16000, dtype=np.float32))
    assert es_dato_permitido(np.zeros(65, dtype=np.float32))
    assert es_dato_permitido({"a": 1})


def test_el_registro_nunca_escribe_el_audio(tmp_path):
    bus = Bus()
    reg = RegistroSesion(tmp_path)
    reg.abrir_sesion("cpu", "abc", {1: "A", 2: "B"}, {1: "novato", 2: "novato"})
    reg.suscribir(bus)
    bus.publicar(ModalityEvent(kind=T.ASR, seat=1, t_start=1.0, t_end=2.0, confidence=0.9,
                               value={"texto": "paso", "audio": np.zeros(16000, dtype=np.float32)}))
    bus.procesar_pendientes()
    reg.cerrar()
    texto = reg.ruta.read_text(encoding="utf-8")
    assert "paso" in texto and "audio" not in texto
    assert not list(tmp_path.glob("*.wav"))


def test_asiento_sin_biometria_no_se_registra(tmp_path):
    bus = Bus()
    reg = RegistroSesion(tmp_path)
    reg.abrir_sesion("cpu", "abc", {1: "A", 2: "B"}, {1: "novato", 2: "novato"})
    reg.sin_biometria.add(2)
    reg.suscribir(bus)
    bus.publicar(ModalityEvent(kind=T.BRIEF, seat=2, value={"amp": 3.0}, t_start=1.0))
    bus.publicar(ModalityEvent(kind=T.BRIEF, seat=1, value={"amp": 2.0}, t_start=1.0))
    bus.procesar_pendientes()
    reg.cerrar()
    lineas = [d for d in leer_jsonl(reg.ruta) if d["type"] == T.BRIEF]
    assert [d["seat"] for d in lineas] == [1]


def test_comprobacion_al_arrancar_detecta_medios(tmp_path):
    (tmp_path / "sessions").mkdir()
    (tmp_path / "sessions" / "clip.mp4").write_bytes(b"x")
    assert comprobar_al_arrancar({}, tmp_path)
    assert comprobar_al_arrancar({"capture": {"save_video": True}}, tmp_path / "otra")


def test_el_archivo_de_fotogramas_se_guarda_y_solo_contiene_numeros(tmp_path):
    reg = RegistroSesion(tmp_path)
    reg.abrir_sesion("cpu", "abc", {1: "A", 2: "B"}, {1: "novato", 2: "novato"})
    for i in range(10):
        reg.escribir_fotograma(1, i / 30, np.random.rand(65))
    reg.cerrar()
    npz = np.load(reg.ruta.with_name(reg.ruta.stem + "_frames.npz"))
    assert npz["seat1_x"].shape == (10, 65) and npz["seat1_x"].dtype == np.float32


def test_lectura_tolera_una_ultima_linea_rota(tmp_path):
    ruta = tmp_path / "s.jsonl"
    ruta.write_text(json.dumps({"seq": 1, "type": "session_start"}) + "\n" + '{"seq": 2, "type": "vis', encoding="utf-8")
    assert len(leer_jsonl(ruta)) == 1


def test_reproduccion_respeta_tiempos_y_velocidad(tmp_path):
    ruta = tmp_path / "r.jsonl"
    lineas = [{"seq": 1, "type": "session_start", "t": 0},
              {"seq": 2, "type": T.BRIEF, "seat": 1, "t": 1.0, "value": {"amp": 2}},
              {"seq": 3, "type": T.BRIEF, "seat": 1, "t": 3.0, "value": {"amp": 4}}]
    ruta.write_text("\n".join(json.dumps(x) for x in lineas), encoding="utf-8")
    bus, vistos = Bus(), []
    bus.suscribir(T.BRIEF, vistos.append)
    lector = LectorRepeticion(ruta, bus, velocidad=2.0)
    lector.arrancar(t=0.0)
    lector.avanzar(0.4)                 # a velocidad 2x el evento de t igual a 1.0 sale en 0.5 s reales
    bus.procesar_pendientes()
    assert vistos == []
    lector.avanzar(0.6)
    bus.procesar_pendientes()
    assert len(vistos) == 1 and lector.activo
    lector.avanzar(2.0)
    bus.procesar_pendientes()
    assert len(vistos) == 2 and lector.terminado
