"""Aquí calculo el índice de activación, de 0 a 100, con su incertidumbre, y el aviso de incongruencia
(secciones 7.3 y 7.4). La función activacion combina los rasgos que suben con la activación fisiológica, que
son el pulso relativo, la tasa de parpadeo, la inquietud de manos, la F0, la intensidad de la voz y la
probabilidad de activación vocal, cada uno con un peso inicial w y su calidad q. El índice A es 100 por la
sigmoide del cociente entre la suma de q por w por z y la suma de q por w, y la incertidumbre U es uno menos
la suma de q por w dividida entre la suma de los pesos. Esta U es la incertidumbre, de modo que con poca
calidad la banda alrededor de la barra crece y el usuario lo ve. Por otro lado, la función incongruencia
enciende un aviso, no un porcentaje, cuando la expresión facial es intensa o asimétrica pero el cuerpo no
acompaña, y solo si el pulso es fiable.

Lo hago así porque el profesor enseña que la expresión facial no da emociones, da caras, y que un modelo del
60 % no permite decirle a alguien cómo se siente. Por eso no hay un porcentaje de miente ni de nerviosismo,
sino que muestro lo observable con su incertidumbre y un aviso que no se emite sin datos fiables. Además
combino los índices a nivel de decisión, lo que se llama fusión tardía, y así se puede quitar una modalidad
sin reentrenar y se explica qué aportó cada una.
"""

from __future__ import annotations

from bluffjack.inference.quality import sigmoide

# Pesos iniciales de cada rasgo en el índice de activación. Los fijé a mano como punto de partida y los
# experimentos (E6) dirán cuáles aportan algo de verdad.
PESOS_ACTIVACION: dict[str, float] = {
    "pulso_rel_z": 1.5, "parpadeo_z": 0.8, "inquietud_z": 1.0,
    "f0_z": 1.0, "intensidad_z": 0.7, "activacion_vocal_z": 1.0,
}

# Umbrales del aviso de incongruencia, que son parámetros iniciales que quiero validar de forma cualitativa en
# las partidas.
THETA_I = 1.5       # cuánto debe superar la expresión a la activación fisiológica
THETA_A = 2.0       # asimetría mínima
Q_MIN_PULSO = 0.5   # calidad mínima del pulso para atreverme a avisar
DURACION_MIN_S = 1.5


def activacion(z: dict[str, tuple[float, float]]) -> tuple[float, float]:
    """Devuelvo el valor, de 0 a 100, y la incertidumbre, de 0 a 1.

    z relaciona el nombre de cada rasgo con su puntuación z y su calidad. Los rasgos que faltan cuentan con
    calidad 0, es decir, no aportan nada y suben la incertidumbre.
    """
    suma_qw = suma_qwz = suma_w = 0.0
    for nombre, w in PESOS_ACTIVACION.items():
        valor, q = z.get(nombre, (0.0, 0.0))
        suma_w += w
        suma_qw += q * w
        suma_qwz += q * w * valor
    if suma_qw <= 1e-9:
        return 50.0, 1.0           # sin ninguna señal devuelvo un valor neutro y con incertidumbre máxima
    a = 100.0 * sigmoide(suma_qwz / suma_qw)
    u = 1.0 - suma_qw / suma_w
    return float(a), float(min(1.0, max(0.0, u)))


def incongruencia(z_expr: float, z_fc: float, z_voz: float, q_fc: float, d_expr_s: float, z_asim: float) -> bool:
    """Devuelvo el aviso, verdadero o falso, de incongruencia, que se da cuando hay un gesto intenso sin
    activación fisiológica y con el pulso fiable.

    El aviso se activa si la expresión supera a la mayor de las señales de frecuencia cardiaca y de voz en más
    que el umbral theta I, si la calidad del pulso supera el mínimo, y si la expresión dura más de 1,5 s o la
    asimetría supera el umbral theta A.
    """
    return (z_expr - max(z_fc, z_voz) > THETA_I) and (q_fc > Q_MIN_PULSO) and (d_expr_s > DURACION_MIN_S or z_asim > THETA_A)
