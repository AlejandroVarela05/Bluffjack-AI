"""Aquí tengo el marcador de quién lee mejor, si la IA o el rival (sección 7.13). Cada vez que un jugador
responde a una apuesta, también está apostando por una lectura, ya que igualar o subir equivale a decir "no te
creo", es decir, que cree que el otro va de farol, y retirarse equivale a decir "te creo". Cuando el showdown
revela la verdad, comparo la lectura del rival con la del sistema, que consiste en que la probabilidad sea
mayor que 0,5, sobre los mismos eventos, y calculo una prueba de McNemar exacta.

Lo hago así porque la prueba de McNemar es la adecuada para comparar dos clasificadores sobre los mismos
casos, ya que solo importan los casos en que uno acierta y el otro falla. Si hay b casos donde acierta solo el
humano y c donde acierta solo el sistema, bajo la hipótesis de que son igual de buenos cada caso discordante
es una moneda al aire, así que el p-valor sale de una binomial de b más c intentos con probabilidad 0,5. Con
esto sale un marcador en pantalla y una figura para la memoria, sin ningún dato adicional que recoger.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from scipy.stats import binomtest

# Qué lectura equivale a cada respuesta del rival, donde 1 significa que es engañoso, o sea, no te creo.
LECTURA_DE_RESPUESTA = {"igualar": 1, "subir": 1, "retirarse": 0}


@dataclass
class MarcadorHumanoIA:
    """Aquí acumulo, por cada evento etiquetado, la lectura del rival y la del sistema."""

    lecturas_humano: dict[str, int] = field(default_factory=dict)   # id de la acción y su lectura, que es 0 o 1
    casos: list[dict] = field(default_factory=list)                 # un diccionario por cada evento comparado

    def anotar_respuesta(self, id_accion_del_rival: str, tipo_respuesta: str) -> None:
        """Anoto que el jugador que respondió a la acción del rival con ese id lo hizo con el tipo de
        respuesta indicado.
        """
        if tipo_respuesta in LECTURA_DE_RESPUESTA:
            self.lecturas_humano[id_accion_del_rival] = LECTURA_DE_RESPUESTA[tipo_respuesta]

    def comparar(self, id_accion: str, etiqueta: int, p_sistema: float) -> None:
        """Esto ocurre en la auditoría y compara ambas lecturas con la etiqueta real, pero solo si hubo
        lectura humana.
        """
        if id_accion not in self.lecturas_humano:
            return
        humano = self.lecturas_humano[id_accion]
        sistema = int(p_sistema > 0.5)
        self.casos.append({"id": id_accion, "etiqueta": etiqueta, "humano": humano, "sistema": sistema,
                           "humano_acierta": humano == etiqueta, "sistema_acierta": sistema == etiqueta})

    def resumen(self) -> dict[str, float | int | None]:
        """Devuelvo los aciertos de cada uno, los casos discordantes y el p-valor de McNemar exacto, que es
        None si no hay discordantes.
        """
        n = len(self.casos)
        solo_humano = sum(1 for c in self.casos if c["humano_acierta"] and not c["sistema_acierta"])
        solo_sistema = sum(1 for c in self.casos if c["sistema_acierta"] and not c["humano_acierta"])
        discordantes = solo_humano + solo_sistema
        p_valor = binomtest(solo_humano, discordantes, 0.5).pvalue if discordantes > 0 else None
        return {
            "n": n,
            "humano_aciertos": sum(c["humano_acierta"] for c in self.casos),
            "sistema_aciertos": sum(c["sistema_acierta"] for c in self.casos),
            "solo_humano": solo_humano, "solo_sistema": solo_sistema,
            "mcnemar_p": p_valor,
        }
