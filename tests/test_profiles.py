"""Pruebo los perfiles, es decir, crear, cargar, actualizar y borrar, y que sin "recuérdame" no se guarda
nada.
"""

import sqlite3

from bluffjack.profiles.store import PerfilStore, normalizar_alias


def test_alias_no_distingue_mayusculas_ni_tildes():
    assert normalizar_alias(" ÁLEX ") == normalizar_alias("alex")


def test_sin_recuerdame_no_se_guarda_nada(tmp_path):
    store = PerfilStore(tmp_path / "p.db")
    assert store.obtener_o_crear("Ana", "novato", recordar=False) is None
    assert not store.existe("Ana")
    store.guardar_modelo("Ana", [0.0], 3, None)       # un jugador temporal no debe poder escribir
    assert store.todos_stats() == []


def test_crear_cargar_actualizar_y_borrar(tmp_path):
    store = PerfilStore(tmp_path / "p.db")
    perfil = store.obtener_o_crear("Álex", "intermedio", recordar=True)
    assert perfil["jugador"]["nivel_declarado"] == "intermedio"
    store.guardar_modelo("alex", [0.1, 0.2, 0.3], 12, "experto")
    store.guardar_linea_base("ALEX", {"parpadeo": {"mediana": 0.3, "mad": 0.05}})
    store.guardar_stats("Alex", {"manos": 7, "pct_faroles": 0.25, "agresividad": 0.5, "latencia_media": 3.1,
                                 "habitos_habla": {"positivas": 2}, "aciertos_sistema": 4, "n_evaluados": 6})
    p = store.perfil("álex")
    assert p["modelo"]["beta"] == [0.1, 0.2, 0.3] and p["modelo"]["nivel_observado"] == "experto"
    assert p["linea_base"]["parpadeo"]["mad"] == 0.05
    assert p["stats"]["manos"] == 7 and p["stats"]["habitos_habla"] == {"positivas": 2}
    # Actualizar de nuevo reemplaza el perfil y no lo duplica.
    store.guardar_modelo("alex", [0.9], 20, "experto")
    assert store.perfil("alex")["modelo"]["n_eventos"] == 20
    assert store.borrar("alex")
    assert store.perfil("alex") is None
    assert not store.borrar("alex")


def test_borrar_elimina_todas_las_filas(tmp_path):
    ruta = tmp_path / "p.db"
    store = PerfilStore(ruta)
    store.obtener_o_crear("Luis", "novato", True)
    store.guardar_modelo("Luis", [1.0], 5, None)
    store.guardar_linea_base("Luis", {"x": {"mediana": 1.0, "mad": 0.1}})
    store.borrar("Luis")
    con = sqlite3.connect(ruta)
    for tabla in ("players", "stats", "model", "baseline"):
        assert con.execute(f"SELECT COUNT(*) FROM {tabla}").fetchone()[0] == 0, tabla
    con.close()


def test_jugador_conocido_se_recupera_sin_duplicarse(tmp_path):
    store = PerfilStore(tmp_path / "p.db")
    store.obtener_o_crear("Marta", "novato", True)
    store.obtener_o_crear("marta", "experto", True)     # es el mismo alias normalizado, así que no crea otro
    assert len(store.todos_stats()) == 1
