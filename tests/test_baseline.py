"""Pruebo la línea base, es decir, que la mediana y el MAD son robustos ante atípicos, que con MAD igual a 0
no se divide por cero y que el recorte queda en más o menos 3,5.
"""

import numpy as np

from bluffjack.inference.baseline import RECORTE, LineaBase


def test_mediana_no_se_mueve_con_un_atipico():
    base = LineaBase()
    for v in [1.0] * 20 + [100.0]:          # un valor absurdo entre veinte normales
        base.acumular(1, "parpadeo", v)
    base.cerrar()
    assert base.mediana(1, "parpadeo") == 1.0


def test_mad_cero_no_divide_por_cero():
    base = LineaBase(epsilon=0.05)
    for _ in range(10):
        base.acumular(1, "quieto", 0.3)      # un jugador perfectamente quieto, así que el MAD es 0
    base.cerrar()
    z = base.z(1, "quieto", 0.35)
    assert np.isfinite(z)
    assert abs(z - 1.0) < 1e-9               # sale de 0,35 menos 0,3 entre un epsilon de 0,05


def test_z_se_recorta_a_3_5():
    base = LineaBase()
    for v in np.linspace(0.9, 1.1, 20):
        base.acumular(1, "x", float(v))
    base.cerrar()
    assert base.z(1, "x", 1000.0) == RECORTE
    assert base.z(1, "x", -1000.0) == -RECORTE


def test_sin_linea_base_devuelve_cero():
    assert LineaBase().z(1, "desconocido", 5.0) == 0.0


def test_muestras_insuficientes_no_crean_linea_base():
    base = LineaBase()
    for v in (1.0, 2.0):
        base.acumular(1, "x", v)
    base.cerrar()
    assert not base.tiene(1, "x")


def test_valores_no_finitos_se_ignoran():
    base = LineaBase()
    for v in [1.0] * 10 + [float("nan"), float("inf")]:
        base.acumular(1, "x", v)
    base.cerrar()
    assert base.mediana(1, "x") == 1.0


def test_actualizacion_lenta_solo_si_esta_permitida():
    base = LineaBase()
    for v in [1.0] * 10:
        base.acumular(1, "x", v)
    base.cerrar()
    base.actualizar_lento(1, "x", 5.0, permitido=False)     # por ejemplo durante una ventana de observación
    assert base.mediana(1, "x") == 1.0
    base.actualizar_lento(1, "x", 5.0, alfa=0.1, permitido=True)
    assert 1.0 < base.mediana(1, "x") < 5.0


def test_exportar_y_cargar_perfil():
    a, b = LineaBase(), LineaBase()
    for v in [1.0, 2.0, 3.0, 2.0, 2.5, 1.5]:
        a.acumular(1, "x", v)
    a.cerrar()
    b.cargar(2, a.exportar(1))
    assert b.mediana(2, "x") == a.mediana(1, "x")
    assert abs(b.z(2, "x", 3.0) - a.z(1, "x", 3.0)) < 1e-12
