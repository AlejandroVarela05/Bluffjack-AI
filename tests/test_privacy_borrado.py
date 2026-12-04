"""Compruebo que borrar mis datos borra solo la sesión propia, ya que antes borraba las de todo el mundo."""

from bluffjack.storage import privacy


def _crear(carpeta, nombre):
    (carpeta / f"{nombre}.jsonl").write_text("{}", encoding="utf-8")
    (carpeta / f"{nombre}_frames.npz").write_bytes(b"x")


def test_borrar_sesion_solo_quita_la_sesion_indicada_y_sus_fotogramas(tmp_path):
    _crear(tmp_path, "20261201_2000")
    _crear(tmp_path, "20261201_2100")
    n = privacy.borrar_sesion(tmp_path / "20261201_2000.jsonl")
    assert n == 2
    assert sorted(p.name for p in tmp_path.iterdir()) == ["20261201_2100.jsonl", "20261201_2100_frames.npz"]


def test_borrar_sesion_de_un_archivo_que_no_existe_no_falla(tmp_path):
    assert privacy.borrar_sesion(tmp_path / "no_existe.jsonl") == 0
