"""Aquí guardo el estado completo de la partida y lo trato como un dato, siguiendo la idea del tema 2.3 de que
el estado es un dato. Recojo todo lo que hay que saber de la mano en curso (bote, fichas, cartas visibles,
turnos e historial) y sé aplicar las acciones del juego comprobando que son legales.

Lo hago así por tres razones. Primero, separo el estado, que está aquí, del flujo de fases, que está en
interaction/game_fsm.py, de modo que este módulo no sabe qué hacer después de una acción y solo valida y
aplica. Así la máquina de estados decide y el estado obedece, igual que pide la arquitectura MMI. Segundo, y
es un punto importante de honestidad, el sistema no conoce las cartas ocultas hasta el showdown, únicamente
sabe cuántas hay, ya que las cartas reales las tienen los humanos en la mesa y el sistema solo las conoce
cuando alguien las dice en voz alta. Tercero, como el estado se puede copiar entero con deepcopy, deshacer
consiste simplemente en guardar una pila de copias anteriores.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from bluffjack.game import probability, rules
from bluffjack.game.cards import Card
from bluffjack.game.guia_fases import guia


class Fase(str, Enum):
    """Fases de la máquina de estados (sección 18.3). Heredo de str para poder serializar a JSON fácilmente.
    """

    INICIO = "INICIO"
    ENTRADA = "ENTRADA"
    CALIBRACION = "CALIBRACION"
    GESTOS = "GESTOS"                # comprobación opcional de gestos, justo después de la calibración
    REPARTO = "REPARTO"
    VENTANA = "VENTANA"
    APUESTAS = "APUESTAS"
    # segunda ronda, que ocurre cuando los dos ya se han plantado y antes de enseñar la carta oculta
    APUESTAS_2 = "APUESTAS_2"
    PEDIR = "PEDIR"
    VENTANA_ROBO = "VENTANA_ROBO"
    ENSENAR = "ENSEÑAR"
    CONFIRMAR = "CONFIRMAR"
    SHOWDOWN = "SHOWDOWN"
    FIN_SIN_SHOWDOWN = "FIN_SIN_SHOWDOWN"
    AUDITORIA = "AUDITORIA"
    REVISION = "REVISION"
    RESUMEN = "RESUMEN"


class AccionIlegal(Exception):
    """Se lanza cuando una acción no se puede hacer ahora, y el mensaje explica qué es lo que sí se puede
    hacer.
    """


MAX_CARTAS_VISIBLES = 6          # tope razonable para que una mano no se alargue sin fin
ANTE_POR_DEFECTO = 10
FICHAS_INICIALES = 200


@dataclass
class GameState:
    """Aquí guardo todo lo que cambia durante una partida."""

    fase: Fase = Fase.INICIO
    mano: int = 0
    bote: int = 0
    ante: int = ANTE_POR_DEFECTO
    fichas: dict[int, int] = field(default_factory=lambda: {1: FICHAS_INICIALES, 2: FICHAS_INICIALES})
    nombres: dict[int, str] = field(default_factory=lambda: {1: "Jugador 1", 2: "Jugador 2"})
    niveles: dict[int, str] = field(default_factory=lambda: {1: "novato", 2: "novato"})
    visibles: dict[int, list[Card]] = field(default_factory=lambda: {1: [], 2: []})
    n_ocultas: dict[int, int] = field(default_factory=lambda: {1: 1, 2: 1})
    reveladas: dict[int, Card | None] = field(default_factory=lambda: {1: None, 2: None})
    apuesta_max: int = 0
    aportado: dict[int, int] = field(default_factory=lambda: {1: 0, 2: 0})
    turno: int | None = None
    pendientes: list[int] = field(default_factory=list)       # jugadores que faltan por actuar en la ronda de apuestas
    plantado: dict[int, bool] = field(default_factory=lambda: {1: False, 2: False})
    retirado: dict[int, bool] = field(default_factory=lambda: {1: False, 2: False})
    robando: int | None = None                                # jugador que ha pedido carta y aún no ha enseñado ninguna
    historial: list[dict[str, Any]] = field(default_factory=list)
    ganadores: list[int] = field(default_factory=list)
    sumas_finales: dict[int, int] = field(default_factory=dict)
    _n_acciones: int = 0

    # A partir de aquí van las utilidades de consulta.
    @staticmethod
    def otro(asiento: int) -> int:
        return 2 if asiento == 1 else 1

    def cartas_vistas(self) -> list[Card]:
        """Devuelvo todas las cartas boca arriba de la mano, incluidas las ocultas que ya se han revelado."""
        vistas = [c for lista in self.visibles.values() for c in lista]
        vistas += [c for c in self.reveladas.values() if c is not None]
        return vistas

    def suma_visible(self, asiento: int) -> int:
        return rules.mejor_suma(self.visibles[asiento])

    def _comprobar_carta_nueva(self, carta: Card) -> None:
        if carta in self.cartas_vistas():
            raise AccionIlegal(f"La {carta.a_texto_hablado()} ya está en la mesa: no puede salir otra vez.")

    # A partir de aquí van los métodos para preparar una mano.
    def nueva_mano(self) -> None:
        """Reinicio lo necesario para una mano nueva y cobro el ante a cada jugador."""
        self.mano += 1
        self.bote = 0
        self.visibles = {1: [], 2: []}
        self.n_ocultas = {1: 1, 2: 1}
        self.reveladas = {1: None, 2: None}
        self.apuesta_max = 0
        self.aportado = {1: 0, 2: 0}
        self.plantado = {1: False, 2: False}
        self.retirado = {1: False, 2: False}
        self.robando = None
        self.historial = []
        self.ganadores = []
        self.sumas_finales = {}
        self._n_acciones = 0
        for s in (1, 2):
            cobro = min(self.ante, self.fichas[s])
            self.fichas[s] -= cobro
            self.bote += cobro
        # Alterno quién empieza, de modo que en las manos impares abre el jugador 1 y en las pares el 2.
        self.turno = 1 if self.mano % 2 == 1 else 2

    def empezar_apuestas(self) -> None:
        """Preparo la ronda de apuestas, en la que nadie ha apostado y ambos deben actuar, empezando por el
        jugador al que le toca el turno.
        """
        self.apuesta_max = 0
        self.aportado = {1: 0, 2: 0}
        primero = self.turno or 1
        self.pendientes = [primero, self.otro(primero)]
        self.turno = primero

    def empezar_segunda_ronda(self) -> None:
        """Preparo la segunda ronda de apuestas, ya con todas las cartas pedidas, de modo que cada jugador
        conoce casi su suma final.

        Reutilizo exactamente la misma mecánica que en la primera ronda (apostar, subir, igualar, pasar y
        retirarse), con las apuestas a cero pero con el bote acumulado. Abre el jugador que no abrió la
        primera ronda, para que los dos alternen.
        """
        self.apuesta_max = 0
        self.aportado = {1: 0, 2: 0}
        primero = 2 if self.mano % 2 == 1 else 1
        self.pendientes = [primero, self.otro(primero)]
        self.turno = primero

    def empezar_pedir(self) -> None:
        """Preparo la fase 3, en la que se puede pedir carta o plantarse, y empieza quien abrió la ronda de
        apuestas.
        """
        self.plantado = {1: False, 2: False}
        self.turno = 1 if self.mano % 2 == 1 else 2

    # A partir de aquí van los métodos que registran el historial.
    def _anotar(self, asiento: int, kind: str, amount: int | None = None, card: Card | None = None) -> dict[str, Any]:
        self._n_acciones += 1
        entrada = {
            "id": f"{self.mano}-{self._n_acciones}",
            "mano": self.mano,
            "seat": asiento,
            "kind": kind,
            "amount": amount,
            "card": card.codigo() if card else None,
            "fase": self.fase.value,
            "bote": self.bote,
            "suma_visible": self.suma_visible(asiento),
            "p_pasarse": self.p_pasarse(asiento),
        }
        self.historial.append(entrada)
        return entrada

    # A partir de aquí van los métodos de las apuestas.
    def _poner(self, asiento: int, delta: int) -> None:
        self.fichas[asiento] -= delta
        self.bote += delta

    def aplicar_apuesta(self, asiento: int, kind: str, amount: int | None = None) -> str:
        """Aplico pasar, apostar, igualar, subir o retirarse, y devuelvo "continua", "igualadas" o "retirada"
        según lo que haya ocurrido.
        """
        if self.turno != asiento:
            raise AccionIlegal(f"Ahora no es tu turno: le toca al jugador {self.turno}.")
        a_pagar = self.apuesta_max - self.aportado[asiento]
        if kind == "pasar":
            if a_pagar > 0:
                raise AccionIlegal("No puedes pasar: hay una apuesta que igualar. Puedes igualar, subir o retirarte.")
        elif kind == "apostar":
            if self.apuesta_max > 0:
                raise AccionIlegal("Ya hay una apuesta: puedes igualar, subir o retirarte.")
            self._validar_cantidad(asiento, amount, minimo=1)
        elif kind == "igualar":
            if a_pagar <= 0:
                raise AccionIlegal("No hay nada que igualar: puedes pasar o apostar.")
        elif kind == "subir":
            if self.apuesta_max <= 0:
                raise AccionIlegal("Todavía no hay apuesta que subir: puedes apostar o pasar.")
            self._validar_cantidad(asiento, amount, minimo=self.apuesta_max + 1)
        elif kind != "retirarse":
            raise AccionIlegal(f"La acción {kind!r} no es una apuesta.")

        # Si he llegado hasta aquí es que la acción es legal, así que ahora sí modifico el estado.
        self._anotar(asiento, kind, amount)
        if kind == "retirarse":
            self.retirado[asiento] = True
            return "retirada"
        if kind == "apostar":
            assert amount is not None
            self._poner(asiento, amount - self.aportado[asiento])
            self.aportado[asiento] = amount
            self.apuesta_max = amount
            self.pendientes = [self.otro(asiento)]
        elif kind == "subir":
            assert amount is not None
            self._poner(asiento, amount - self.aportado[asiento])
            self.aportado[asiento] = amount
            self.apuesta_max = amount
            self.pendientes = [self.otro(asiento)]
        elif kind == "igualar":
            pago = min(a_pagar, self.fichas[asiento])
            self._poner(asiento, pago)
            self.aportado[asiento] += pago
            self.pendientes = [p for p in self.pendientes if p != asiento]
        else:  # es el caso de pasar
            self.pendientes = [p for p in self.pendientes if p != asiento]

        if not self.pendientes:
            return "igualadas"
        self.turno = self.pendientes[0]
        return "continua"

    def _validar_cantidad(self, asiento: int, amount: int | None, minimo: int) -> None:
        if amount is None or amount < minimo:
            raise AccionIlegal(f"Tienes que decir una cantidad de al menos {minimo} fichas.")
        necesita = amount - self.aportado[asiento]
        if necesita > self.fichas[asiento]:
            raise AccionIlegal(f"No puedes apostar tanto: solo te quedan {self.fichas[asiento]} fichas.")

    # A partir de aquí van los métodos de pedir carta y plantarse.
    def aplicar_pedir(self, asiento: int, kind: str) -> str:
        """Aplico pedir o plantarse, y devuelvo "robo", "sigue" o "todos_plantados" según lo que haya
        ocurrido.
        """
        if self.turno != asiento:
            raise AccionIlegal(f"Ahora no es tu turno: le toca al jugador {self.turno}.")
        if kind == "pedir":
            if len(self.visibles[asiento]) >= MAX_CARTAS_VISIBLES:
                raise AccionIlegal("Ya tienes demasiadas cartas: tienes que plantarte.")
            self._anotar(asiento, "pedir")
            self.n_ocultas[asiento] = 2   # tiene temporalmente dos ocultas hasta que enseñe una
            self.robando = asiento
            return "robo"
        if kind == "plantarse":
            self._anotar(asiento, "plantarse")
            self.plantado[asiento] = True
            if all(self.plantado.values()):
                return "todos_plantados"
            self.turno = self.otro(asiento)
            return "sigue"
        raise AccionIlegal(f"La acción {kind!r} no corresponde a esta fase.")

    def aplicar_carta_ensenada(self, asiento: int, carta: Card) -> None:
        """El jugador que pidió enseña una de sus dos cartas ocultas, que pasa a ser visible."""
        if self.robando != asiento:
            raise AccionIlegal("Solo enseña carta quien acaba de pedir una.")
        self._comprobar_carta_nueva(carta)
        self.visibles[asiento].append(carta)
        self.n_ocultas[asiento] = 1
        self.robando = None
        self._anotar(asiento, "carta", card=carta)
        # Después de enseñar, el turno pasa al rival si este todavía no se ha plantado.
        rival = self.otro(asiento)
        self.turno = rival if not self.plantado[rival] else asiento

    # A partir de aquí van los métodos del showdown.
    def aplicar_revelar(self, asiento: int, carta: Card) -> None:
        """Se descubre la carta oculta del asiento indicado."""
        if self.reveladas[asiento] is not None:
            raise AccionIlegal(f"El jugador {asiento} ya enseñó su carta oculta.")
        self._comprobar_carta_nueva(carta)
        self.reveladas[asiento] = carta
        self.n_ocultas[asiento] = 0
        self._anotar(asiento, "revelar", card=carta)

    def todas_reveladas(self) -> bool:
        return all(c is not None for c in self.reveladas.values())

    def mano_final(self, asiento: int) -> list[Card]:
        carta = self.reveladas[asiento]
        return [*self.visibles[asiento], *([carta] if carta else [])]

    def resolver_showdown(self) -> list[int]:
        """Calculo las sumas finales y los ganadores, y reparto el bote a partes iguales si hay empate."""
        manos = {s: self.mano_final(s) for s in (1, 2)}
        self.sumas_finales = {s: rules.mejor_suma(m) for s, m in manos.items()}
        self.ganadores = rules.ganadores(manos)
        self._repartir_bote()
        return self.ganadores

    def resolver_retirada(self, retirado: int) -> int:
        """El rival del jugador que se retira gana el bote sin enseñar nada."""
        ganador = self.otro(retirado)
        self.ganadores = [ganador]
        self._repartir_bote()
        return ganador

    def _repartir_bote(self) -> None:
        parte, resto = divmod(self.bote, len(self.ganadores))
        for g in self.ganadores:
            self.fichas[g] += parte
        if resto:
            self.fichas[self.ganadores[0]] += resto
        self.bote = 0

    # A partir de aquí van las consultas para la web y para el parser.
    def p_pasarse(self, asiento: int) -> float:
        return probability.p_pasarse(self.visibles[asiento], self.cartas_vistas())

    def acciones_legales(self, asiento: int) -> list[dict[str, str]]:
        """Devuelvo la lista de acciones que el asiento puede hacer ahora, cada una con su frase y su tecla.

        La usan el parser, para rechazar órdenes ilegales, la máquina de estados y la barra de atajos de la
        interfaz, siguiendo la idea de reconocer antes que recordar (Nielsen 6).
        """
        f = self.fase
        legal: list[dict[str, str]] = []
        if f in (Fase.APUESTAS, Fase.APUESTAS_2) and self.turno == asiento:
            debe = self.apuesta_max - self.aportado[asiento]
            if debe > 0:
                legal += [
                    {"kind": "igualar", "frase": "igual", "tecla": "C"},
                    {"kind": "subir", "frase": "subo a …", "tecla": "R + cantidad + Intro"},
                ]
            else:
                legal += [
                    {"kind": "pasar", "frase": "paso", "tecla": "K"},
                    {"kind": "apostar", "frase": "apuesto …", "tecla": "A + cantidad + Intro"},
                ]
            legal.append({"kind": "retirarse", "frase": "me retiro", "tecla": "F"})
        elif f == Fase.PEDIR and self.turno == asiento:
            legal += [
                {"kind": "pedir", "frase": "pido carta", "tecla": "H"},
                {"kind": "plantarse", "frase": "me planto", "tecla": "S"},
            ]
        elif f == Fase.ENSENAR and self.robando == asiento:
            legal.append({"kind": "carta", "frase": "enseño … de …", "tecla": "V + valor + palo"})
        elif f in (Fase.SHOWDOWN, Fase.FIN_SIN_SHOWDOWN):
            if self.reveladas.get(asiento) is None:
                legal.append({"kind": "carta", "frase": "enseño … de …", "tecla": "V + valor + palo"})
            if f == Fase.FIN_SIN_SHOWDOWN:
                legal.append({"kind": "no_ensenar", "frase": "no enseño", "tecla": "N"})
        elif f in (Fase.REPARTO, Fase.REVISION):
            legal.append({"kind": "listo", "frase": "listo", "tecla": "Espacio"})
        elif f == Fase.CONFIRMAR:
            legal += [{"kind": "confirmar", "frase": "uno / dos / tres", "tecla": "1 / 2 / 3"}]
        return legal

    def instantanea(self) -> dict[str, Any]:
        """Devuelvo un diccionario completo para enviar al navegador, ya que el servidor manda siempre el
        estado entero.
        """
        jugadores: dict[str, Any] = {}
        for s in (1, 2):
            malas, total = probability.cuenta_pasarse(self.visibles[s], self.cartas_vistas())
            jugadores[str(s)] = {
                "nombre": self.nombres[s],
                "nivel": self.niveles[s],
                "fichas": self.fichas[s],
                "aportado": self.aportado[s],
                "visibles": [c.codigo() for c in self.visibles[s]],
                "n_ocultas": self.n_ocultas[s],
                "oculta_revelada": self.reveladas[s].codigo() if self.reveladas[s] else None,
                "suma_visible": self.suma_visible(s),
                "p_pasarse": round(self.p_pasarse(s), 3),
                "pasarse_cuenta": [malas, total],
                "plantado": self.plantado[s],
                "retirado": self.retirado[s],
            }
        return {
            "fase": self.fase.value,
            "mano": self.mano,
            "bote": self.bote,
            "ante": self.ante,
            "turno": self.turno,
            "apuesta_max": self.apuesta_max,
            "jugadores": jugadores,
            "ganadores": list(self.ganadores),
            "sumas_finales": {str(k): v for k, v in self.sumas_finales.items()},
            "acciones_legales": {str(s): self.acciones_legales(s) for s in (1, 2)},
            # Indico en qué fase estamos y qué se puede decir ahora, que es lo que pinta la barra inferior y
            # lo que usan los avisos.
            "guia": guia(self.fase.value, self.turno, self.robando),
        }

    def copia(self) -> GameState:
        """Hago una copia profunda, que se usa para la pila de deshacer."""
        return copy.deepcopy(self)

