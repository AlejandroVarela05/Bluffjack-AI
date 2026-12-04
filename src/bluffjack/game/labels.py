"""Aquí defino objetivamente qué es un farol, mediante las etiquetas del showdown (sección 7.5). Convierto lo
que hizo el jugador y lo que tenía de verdad en una etiqueta numérica, que vale 1 si la acción fue engañosa, 0
si fue honesta y None si es ambigua, y en este último caso no se usa para entrenar.

Lo hago así porque sin una definición objetiva de farol no se puede evaluar nada. Al final de cada mano las
cartas ocultas se descubren, así que tengo una verdad contra la que comparar. Es lo más interesante del
sistema y por eso lo dejé aislado y muy claro.

Si la mano es fuerte, con una suma real T entre 18 y 21, una acción agresiva (apostar o subir) es honesta y
una pasiva (pasar, igualar o plantarse) es engañosa, lo que llamo farol inverso. Si la mano es media, con T
entre 16 y 17, cualquier acción es ambigua. Si la mano es débil, con T de 15 o menos o de 22 o más, una acción
agresiva es engañosa, es decir, un farol, y una pasiva es honesta.
"""

from __future__ import annotations

AGRESIVAS = {"apostar", "subir"}
PASIVAS = {"pasar", "igualar", "plantarse"}

# Umbrales de la presentación engañosa, que se miden sobre la probabilidad pública de pasarse.
UMBRAL_BAJO = 0.3
UMBRAL_ALTO = 0.7


def fuerza(suma_real: int) -> str:
    """Clasifico la suma real T como fuerte, si está entre 18 y 21, media, si es 16 o 17, o debil, si es de 15
    o menos o de 22 o más.
    """
    if 18 <= suma_real <= 21:
        return "fuerte"
    if suma_real in (16, 17):
        return "media"
    return "debil"


def etiqueta_accion(tipo_accion: str, fuerza_real: str) -> int | None:
    """Devuelvo la etiqueta de una acción según lo explicado arriba, que puede ser 1, 0 o None si es ambigua.

    Las acciones que no son ni agresivas ni pasivas, por ejemplo retirarse o pedir, no se etiquetan, ya que no
    dicen nada claro sobre la fuerza de la mano.
    """
    if fuerza_real == "media":
        return None
    agresiva = tipo_accion in AGRESIVAS
    pasiva = tipo_accion in PASIVAS
    if not (agresiva or pasiva):
        return None
    if fuerza_real == "fuerte":
        return 0 if agresiva else 1   # con mano fuerte, ser pasivo es un farol inverso
    # Si la mano es débil.
    return 1 if agresiva else 0       # con mano débil, ser agresivo es un farol


def etiqueta_presentacion(p_pasarse_publica: float, se_paso_de_verdad: bool) -> int | None:
    """Aquí etiqueto la presentación engañosa al enseñar una carta.

    La mesa creía una cosa y la verdad era otra, así que si la probabilidad pública de pasarse era baja (menos
    de 0,3) y el jugador acabó pasado, o era alta (más de 0,7) y no se pasó, la presentación engañó. En el
    resto de casos no hay una discrepancia clara y devuelvo 0, aunque con valores intermedios, entre 0,3 y
    0,7, la mesa no creía nada concreto y por eso es ambigua (None).
    """
    if p_pasarse_publica < UMBRAL_BAJO:
        return 1 if se_paso_de_verdad else 0
    if p_pasarse_publica > UMBRAL_ALTO:
        return 1 if not se_paso_de_verdad else 0
    return None
