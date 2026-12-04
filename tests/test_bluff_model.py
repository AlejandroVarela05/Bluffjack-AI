"""Pruebo el modelo de farol, de modo que sin datos se queda en el prior y con datos claros se mueve en la
dirección correcta.
"""

import numpy as np

from bluffjack.inference.bluff_model import ModeloFarol
from bluffjack.inference.levels import nivel_observado, prior_beta
from bluffjack.inference.schema import INDICE_DE_RASGO, N_RASGOS, NOMBRES_RASGOS


def _modelo(nivel="novato", tau=1.0):
    return ModeloFarol(prior_beta(nivel), tau=tau)


def test_sin_eventos_beta_es_el_prior():
    m = _modelo()
    m.actualizar([], [])
    assert np.allclose(m.beta, m.beta_prior)
    assert m.calibrando


def test_con_eventos_claros_el_peso_se_mueve_en_la_direccion_correcta():
    rng = np.random.default_rng(0)
    m = _modelo("experto", tau=3.0)
    i = INDICE_DE_RASGO["push_submov_z"]
    antes = m.beta[i + 1]
    X, y = [], []
    for _ in range(40):
        engano = int(rng.integers(0, 2))
        x = np.zeros(N_RASGOS)
        x[i] = 1.5 if engano else -1.5        # los engañosos siempre tienen un empuje titubeante
        X.append(x)
        y.append(engano)
    m.actualizar(X, y)
    assert m.beta[i + 1] > antes + 0.5
    assert not m.calibrando


def test_pocos_datos_se_quedan_cerca_del_prior_y_muchos_se_alejan():
    i = INDICE_DE_RASGO["f0_z"]
    rng = np.random.default_rng(1)

    def entrenar(n):
        m = _modelo(tau=0.5)
        X, y = [], []
        for _ in range(n):
            e = int(rng.integers(0, 2))
            x = np.zeros(N_RASGOS)
            x[i] = 2.0 * (1 if e else -1)
            X.append(x)
            y.append(e)
        m.actualizar(X, y)
        return abs(m.beta[i + 1] - m.beta_prior[i + 1])

    assert entrenar(3) < entrenar(60)


def test_prediccion_devuelve_contribuciones_que_suman_el_logit():
    m = _modelo()
    x = np.zeros(N_RASGOS)
    x[INDICE_DE_RASGO["latencia_decision_z"]] = 2.0
    x[INDICE_DE_RASGO["intensidad_z"]] = 1.0
    p, contrib = m.predecir(x)
    assert 0.0 < p < 1.0
    assert set(contrib) <= set(NOMBRES_RASGOS)
    logit = m.beta[0] + sum(contrib.values())
    assert abs(1 / (1 + np.exp(-logit)) - p) < 1e-9


def test_perfil_exportado_y_cargado_conserva_los_pesos():
    m = _modelo()
    x = np.zeros(N_RASGOS)
    x[0] = 1.0
    m.actualizar([x] * 6, [1] * 6)
    m2 = ModeloFarol.desde_perfil(m.exportar())
    assert np.allclose(m2.beta, m.beta)
    assert m2.n_eventos == m.n_eventos


def test_nivel_observado_aun_no_con_menos_de_10_eventos():
    assert nivel_observado(np.zeros((5, N_RASGOS)), np.zeros(5)) is None


def test_nivel_observado_con_datos_sinteticos_de_cada_nivel():
    """Genero datos con los pesos de cada nivel y compruebo que el nivel observado coincide, al menos en la
    mayoría de los casos.
    """
    rng = np.random.default_rng(3)
    aciertos = 0
    for nivel in ("novato", "intermedio", "experto"):
        beta = prior_beta(nivel) * 4.0           # exagero los pesos para que la señal sea clara
        X = rng.normal(size=(120, N_RASGOS))
        p = 1 / (1 + np.exp(-(beta[0] + X @ beta[1:])))
        y = (rng.random(120) < p).astype(float)
        aciertos += nivel_observado(X, y) == nivel
    assert aciertos >= 2     # con datos sintéticos ruidosos pido al menos 2 de 3 y no una exactitud irreal
