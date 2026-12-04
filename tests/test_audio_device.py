"""Compruebo la resolución del micrófono configurado, sin hardware, ya que uso una lista de dispositivos de
mentira.
"""

from bluffjack.modalities.capture.audio_source import resolver_dispositivo

DISPOSITIVOS = [
    {"name": "Asignador de sonido Microsoft - Input", "max_input_channels": 2},
    {"name": "Micrófono (e2eSoft iVCam)", "max_input_channels": 2},
    {"name": "Micrófono (Realtek(R) Audio)", "max_input_channels": 2},
    {"name": "Altavoces (Realtek(R) Audio)", "max_input_channels": 0},
    {"name": "Micrófono (Realtek HD Audio Mic input)", "max_input_channels": 2},
]


def test_none_y_los_indices_se_dejan_igual():
    assert resolver_dispositivo(None, DISPOSITIVOS) is None
    assert resolver_dispositivo(2, DISPOSITIVOS) == 2
    assert resolver_dispositivo("3", DISPOSITIVOS) == 3


def test_un_trozo_del_nombre_elige_el_primer_microfono_que_coincide():
    # no es el de salida, que son los altavoces, ni el segundo de Realtek
    assert resolver_dispositivo("Realtek", DISPOSITIVOS) == 2
    assert resolver_dispositivo("ivcam", DISPOSITIVOS) == 1


def test_un_nombre_que_no_existe_cae_al_micro_por_defecto():
    assert resolver_dispositivo("Webcam inexistente", DISPOSITIVOS) is None


def test_el_perfil_cpu_desactiva_la_voz_de_hablante_salvo_que_se_pida():
    """Con --profile cpu las órdenes salían sin puntuación de voz y E3c no podía comparar el caso de solo voz,
    así que ahora añadí un interruptor para poder pedirla.
    """
    from bluffjack.config import cargar_config

    cpu, _ = cargar_config("cpu")
    assert cpu["audio"]["speaker_voice"] is False
    activada, _ = cargar_config("cpu", sobrescribir={"audio": {"speaker_voice": True}})
    assert activada["audio"]["speaker_voice"] is True
