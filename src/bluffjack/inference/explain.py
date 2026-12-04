"""Aquí explico cada predicción en palabras (sección 7.12). Como el modelo es una regresión logística, cada
rasgo aporta una cantidad, que es su peso por su valor, y el logit de la probabilidad es el término
independiente más la suma de esas cantidades. Lo que hago es ordenar las contribuciones por valor absoluto y
quedarme con las tres mayores, con un nombre legible y su signo.

Lo hago así porque es explicabilidad real y no decorativa. Responde de antemano a la pregunta de por qué dice
eso y permite al usuario juzgar si la sospecha tiene sentido, por ejemplo con empuje titubeante suma, latencia
larga suma y voz tranquila resta. Además ayuda a ser honesto, ya que el texto nunca dice que miente, dice que
se parece a sus faroles anteriores.
"""

from __future__ import annotations

from bluffjack.inference.schema import NOMBRE_LEGIBLE


def top_contribuciones(contribuciones: dict[str, float], n: int = 3) -> list[dict[str, object]]:
    """Devuelvo las n contribuciones de mayor valor absoluto, con nombre legible y signo."""
    ordenadas = sorted(contribuciones.items(), key=lambda kv: abs(kv[1]), reverse=True)[:n]
    return [
        {"rasgo": rasgo, "nombre": NOMBRE_LEGIBLE.get(rasgo, rasgo), "valor": round(valor, 3),
         "signo": "+" if valor >= 0 else "−"}
        for rasgo, valor in ordenadas
        if abs(valor) > 1e-9
    ]


def a_texto(contribuciones: dict[str, float], n: int = 3) -> str:
    """Devuelvo una línea de texto que enumera las contribuciones con su signo, por ejemplo empuje titubeante,
    latencia larga y voz más fuerte, cada una con un más o un menos detrás.
    """
    partes = [f"{c['nombre']} {c['signo']}" for c in top_contribuciones(contribuciones, n)]
    return ", ".join(partes) if partes else "sin señales fiables"
