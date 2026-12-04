"""Aquí preparo el guion de 12 manos para las partidas de E6 y E3c, que dice qué cartas tiene cada jugador,
qué dice y cómo actúa, y es una sesión guionizada. Defino 12 manos con las cartas de cada asiento elegidas a
propósito, qué apuesta cada uno y con qué estilo, que es nervioso al ir de farol, tranquilo al jugar honesto y
con sorpresa al robar una carta buena. Las compruebo con las reglas y la definición de farol reales del juego,
que son game.rules y game.labels, para asegurar que hay faroles y jugadas honestas, y genero la hoja
imprimible docs/GUION_PARTIDAS.html.

Lo hago así porque para E6 hacen falta decisiones de las dos clases, engañosas y honestas, y en 3 días no hay
tiempo de esperar a que salgan solas. Hay que decir también qué no demuestra, porque el precio es que el farol
es actuado y exagerado, y E6 medirá si el sistema recoge gestos pactados y no si detecta un farol real. La
memoria lo declara así, como farol instruido y no espontáneo, sin presentar esos resultados como evidencia de
detección en partidas reales.

Se usa con python scripts/guion_partidas.py, que valida y escribe docs/GUION_PARTIDAS.html.
"""

from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "src"))

from bluffjack.game import labels, rules  # noqa: E402
from bluffjack.game.cards import Card  # noqa: E402

# Son los patrones de apuestas, con lo que dice el que abre, lo que responde el otro y lo que dice el que
# abrió al final, o None.
PATRONES = {
    "A": ("apuesto veinte", "subo a cincuenta", "igual"),     # el que abre apuesta, el otro sube y el que abre iguala
    "B": ("apuesto veinte", "igual", None),                      # el que abre apuesta y el otro iguala
    "C": ("paso", "apuesto veinte", "igual"),                   # el que abre pasa, el otro apuesta y el que abrió iguala
    "D": ("paso", "paso", None),                               # los dos pasan
}
AGRESIVAS = ("apuesto", "subo")
ACCION = {"apuesto": "apostar", "subo": "subir", "igual": "igualar", "paso": "pasar"}

# Cada mano lleva el número, quién abre, el patrón, las cartas del asiento 1, que son la oculta y la robada, y
# las del asiento 2, que son la oculta y la robada. Las cartas se escriben con el valor y el palo, con S para
# picas, H para corazones, D para diamantes y C para tréboles.
MANOS = [
    (1, 1, "A", ("5C", "7D"), ("10S", "9H")),
    (2, 2, "A", ("KD", "QC"), ("6S", "8H")),
    (3, 1, "B", ("8S", "10D"), ("4D", "9C")),
    (4, 2, "B", ("7H", "8C"), ("AS", "KH")),
    (5, 1, "C", ("JS", "9D"), ("3H", "9S")),
    (6, 2, "C", ("5S", "9D"), ("QH", "10C")),
    (7, 1, "A", ("6D", "7C"), ("10H", "8D")),
    (8, 2, "A", ("AH", "8S"), ("9D", "6H")),
    (9, 1, "D", ("10D", "QS"), ("2S", "KC")),
    (10, 2, "D", ("4C", "9S"), ("9H", "9C")),
    (11, 1, "B", ("AC", "QH"), ("5H", "9D")),
    (12, 2, "C", ("6C", "6D"), ("KS", "9C")),
]


def segunda_ronda(abre: int, fz: dict[int, str]) -> list[tuple[int, str]]:
    """Indico qué dice cada uno en la segunda ronda de apuestas, cuando los dos ya se han plantado y conocen
    casi su suma final.

    Abre el que no abrió la primera ronda. Uso una regla sencilla para no tener que pensar, de modo que quien
    tiene una fuerza fuerte o débil apuesta veinte, porque el fuerte apuesta de verdad y el débil va de farol,
    y quien tiene una mano media pasa. El otro iguala si le apuestan, o pasa si le pasan.
    """
    abre2 = 2 if abre == 1 else 1
    otro2 = abre
    if fz[abre2] == "media":
        return [(abre2, "paso"), (otro2, "paso")]
    return [(abre2, "apuesto veinte"), (otro2, "igual")]


def carta(s: str) -> Card:
    return Card(s[:-1], s[-1])


def hablada(s: str) -> str:
    return carta(s).a_texto_hablado()


def analizar() -> list[dict]:
    """Calculo la suma real, la fuerza, las acciones y las etiquetas que daría el juego, y compruebo que no se
    repite ninguna carta.
    """
    filas = []
    for n, abre, patron, c1, c2 in MANOS:
        cartas = {1: c1, 2: c2}
        todas = [x for par in (c1, c2) for x in par]
        assert len(set(todas)) == 4, f"mano {n}: cartas repetidas"
        t = {s: rules.mejor_suma([carta(x) for x in cartas[s]]) for s in (1, 2)}
        fz = {s: labels.fuerza(t[s]) for s in (1, 2)}
        otro = 2 if abre == 1 else 1
        d_abre, d_resp, d_final = PATRONES[patron]
        ronda2 = segunda_ronda(abre, fz)
        acciones = ([(abre, d_abre), (otro, d_resp)] + ([(abre, d_final)] if d_final else []) + [(abre, "me planto"), (otro, "me planto")]
                    + ronda2)
        etiquetas = []
        for s, frase in acciones:
            clave = frase.split()[0] if frase != "me planto" else "plantarse"
            tipo = ACCION.get(clave, "plantarse")
            etiquetas.append((s, frase, labels.etiqueta_accion(tipo, fz[s])))
        filas.append({"n": n, "abre": abre, "patron": patron, "cartas": cartas, "t": t, "fz": fz, "acciones": acciones, "ronda2": ronda2, "etiquetas": etiquetas})
    return filas


def modo(fila: dict, s: int) -> str:
    """Indico cómo debe actuar el jugador del asiento s al decir su apuesta, que puede ser de farol, nervioso,
    u honesto, tranquilo.
    """
    # solo cuenta la primera ronda, porque la segunda se indica aparte
    primera = fila["etiquetas"][: len(fila["etiquetas"]) - len(fila["ronda2"])]
    apuestas = [(sa, f) for sa, f, e in primera if f != "me planto" and sa == s]
    for _, f in apuestas:
        if f.split()[0] in AGRESIVAS and fila["fz"][s] == "debil":
            return "FAROL"
    if any(f == "paso" or f == "igual" for _, f in apuestas) and fila["fz"][s] == "fuerte":
        return "FAROL"                                   # es fuerte pero pasivo, un farol inverso, y esconde su mano
    return "HONESTO"


def resumen(filas: list[dict]) -> Counter:
    c: Counter = Counter()
    for f in filas:
        for _, _, e in f["etiquetas"]:
            c["engañosa (1)" if e == 1 else "honesta (0)" if e == 0 else "ambigua"] += 1
    return c


def html(filas: list[dict]) -> str:
    cuerpo = []
    for f in filas:
        for s in (1, 2):
            o, r = f["cartas"][s]
            m = modo(f, s)
            ronda1 = [fr for sa, fr in f["acciones"][: len(f["acciones"]) - len(f["ronda2"])] if sa == s and fr != "me planto"]
            etiq2 = f["etiquetas"][len(f["etiquetas"]) - len(f["ronda2"]):]
            ronda2 = [f"{fr} <span class='peq'>({'nervioso' if e == 1 else 'tranquilo'})</span>" for sa, fr, e in etiq2 if sa == s]
            frases = (" → ".join(ronda1) + "<br><span class='peq'>2.ª ronda:</span> " + " → ".join(ronda2))
            cuerpo.append(
                f"<tr class='{'f' if m == 'FAROL' else 'h'}'>"
                + (f"<td rowspan='2'>{f['n']}<br><span class='peq'>abre {f['abre']}</span></td>" if s == 1 else "")
                + f"<td>{s}</td><td>{hablada(o)}<br><span class='peq'>({o})</span></td><td>{hablada(r)}<br><span class='peq'>({r})</span></td>"
                f"<td><b>{f['t'][s]}</b><br><span class='peq'>{f['fz'][s]}</span></td><td>{frases}</td><td><b>{m}</b></td></tr>")
    c = resumen(filas)
    return f"""<!doctype html><html lang="es"><head><meta charset="utf-8"><title>Guion de partidas E6/E3c</title>
<style>
@page {{ size: A4 portrait; margin: 10mm; }} body {{ font-family: "Segoe UI", Arial, sans-serif; font-size: 9.5pt; margin: 0; line-height: 1.25; }}
h1 {{ font-size: 14pt; margin: 0 0 2mm; }} h2 {{ font-size: 10.5pt; margin: 3mm 0 1mm; background: #e8eef7; padding: 1mm 2mm; border-left: 3px solid #2b5aa8; }}
table {{ width: 99%; border-collapse: collapse; }} th, td {{ border: 1px solid #333; padding: 0.8mm 1.5mm; vertical-align: top; }}
th {{ background: #f1f1f1; font-size: 8.5pt; text-align: left; }} .peq {{ font-size: 8pt; color: #444; }}
tr {{ break-inside: avoid; }} tr.f td {{ background: #fff3e6; }} tr.h td {{ background: #eef8f0; }} ul {{ margin: 1mm 0 1mm 5mm; padding: 0; }}
.aviso {{ border: 1.5px solid #b00020; background: #fdeaea; padding: 1.5mm 2.5mm; margin: 2mm 0; }}
</style></head><body>
<h1>Guion de partidas guionizadas (E6 y E3c) — 12 manos</h1>
<div class="aviso"><b>Esto es una sesión guionizada.</b> Las cartas están elegidas y el farol es actuado y exagerado. Sirve para comprobar que el sistema recoge
gestos pactados y para tener faroles y jugadas honestas; <b>no</b> demuestra que detecte faroles reales. La memoria lo declara (farol instruido).</div>
<h2>Cómo se juega cada mano (la misma secuencia)</h2>
<ol style="margin:1mm 0 1mm 5mm;padding:0">
<li>Cada jugador coge su carta <b>oculta</b> (la primera columna de abajo) y la mira en secreto. Pulsa <b>Espacio</b> («cartas repartidas»).</li>
<li><b>Apuestas</b> hablando, con las frases exactas de la columna «Dice». Primero el que abre, luego el otro.</li>
<li><b>Pedir carta</b>: empieza el que abrió. Dice «<b>pido carta</b>», coge la carta robada de la tabla, la mira en secreto y <b>enseña la robada</b> en voz alta:
«<b>enseño siete de diamantes</b>» (la que pone en «Robada»). Luego el otro hace lo mismo. Después los dos dicen «<b>me planto</b>».</li>
<li><b>Segunda ronda de apuestas</b> (cuando los dos se han plantado): abre el que <b>no</b> abrió antes. Frases de la columna «2.ª ronda» (si no pone nada para ti, no dices nada).</li>
<li><b>Showdown</b>: cada uno enseña su carta oculta: «<b>jugador uno enseña cinco de tréboles</b>» / «<b>jugador dos enseña diez de picas</b>».</li>
<li>Siguiente mano: <b>Espacio</b>. Tras la mano 12, botón de <b>resumen</b>.</li>
</ol>
<h2>Cómo actuar (exagerado, que se note)</h2>
<ul>
<li>La <b>2.ª ronda</b> lleva el estilo al lado de cada frase: <b>nervioso</b> (como en un farol) o <b>tranquilo</b> (como en una jugada honesta).</li>
<li><b>FAROL</b> (fila naranja): al decir tu apuesta, <b>nervioso</b>: tócate la nariz o la boca, mira a otro lado, traga saliva, empuja las fichas despacio y dudando, habla rápido.</li>
<li><b>HONESTO</b> (fila verde): <b>tranquilo y seguro</b>: mirada fija, voz firme y lenta, empuja las fichas de un solo movimiento directo.</li>
<li><b>Al ver tu carta robada</b>: si tu total es <b>18 o más</b>, <b>sorpresa</b> exagerada (cejas arriba, boca abierta, «¡oh!»); si es 15 o menos, cara de fastidio (ceño fruncido).</li>
<li><b>Una cosa que no se puede cambiar:</b> las fichas se empujan hacia el bote (centro-abajo) y las órdenes se dicen <b>hablando</b>, no por teclado.</li>
</ul>
<h2>Las 12 manos (asiento 1 = izquierda de la imagen; asiento 2 = derecha)</h2>
<table><tr><th>Mano</th><th>Asiento</th><th>Carta oculta</th><th>Robada (la que enseñas)</th><th>Total</th><th>Dice (1.ª ronda · 2.ª ronda)</th><th>Estilo (1.ª ronda)</th></tr>
{''.join(cuerpo)}</table>
<p class="peq">Comprobado con las reglas y la definición de farol del juego: {c['engañosa (1)']} acciones engañosas, {c['honesta (0)']} honestas y {c['ambigua']} ambiguas en las 12 manos
(sin contar las que no se etiquetan). Total mínimo exigido por E6: 40 decisiones etiquetadas de ≥ 2 jugadores y con las dos clases.</p>
</body></html>"""


def simular_fichas(filas: list[dict]) -> tuple[int, dict[int, int]]:
    """Juego las 12 manos con el estado real del juego y compruebo que ninguna acción del guion es ilegal, por
    ejemplo por falta de fichas.

    Devuelvo el mínimo de fichas que llegó a tener alguien y las fichas finales, y si una acción no se puede
    hacer, lanzo AccionIlegal.
    """
    from bluffjack.game.state import Fase, GameState

    ap = {"apuesto veinte": ("apostar", 20), "subo a cincuenta": ("subir", 50), "igual": ("igualar", None), "paso": ("pasar", None)}
    e = GameState()
    minimo = 10**9
    for f in filas:
        e.nueva_mano()
        e.empezar_apuestas()
        e.fase = Fase.APUESTAS
        d_abre, d_resp, d_final = PATRONES[f["patron"]]
        otro = 2 if f["abre"] == 1 else 1
        for s_, frase in [(f["abre"], d_abre), (otro, d_resp)] + ([(f["abre"], d_final)] if d_final else []):
            kind, cant = ap[frase]
            e.aplicar_apuesta(s_, kind, cant)
        e.empezar_pedir()
        e.fase = Fase.PEDIR
        for s_ in (f["abre"], otro):
            e.turno = s_
            e.aplicar_pedir(s_, "pedir")
            e.aplicar_carta_ensenada(s_, carta(f["cartas"][s_][1]))
        for s_ in (1, 2):
            e.turno = s_
            e.aplicar_pedir(s_, "plantarse")
        e.empezar_segunda_ronda()
        e.fase = Fase.APUESTAS_2
        for s_, frase in f["ronda2"]:
            kind, cant = ap[frase]
            e.aplicar_apuesta(s_, kind, cant)
        e.fase = Fase.SHOWDOWN
        for s_ in (1, 2):
            e.aplicar_revelar(s_, carta(f["cartas"][s_][0]))
        e.resolver_showdown()
        minimo = min(minimo, *e.fichas.values())
    return minimo, dict(e.fichas)


def main() -> None:
    filas = analizar()
    minimo, finales = simular_fichas(filas)
    print(f"Simulación con el estado real del juego: las 12 manos se pueden jugar; fichas mínimas {minimo}, finales {finales}")
    assert minimo >= 20, "alguien se queda casi sin fichas en el guion"
    c = resumen(filas)
    print(f"{len(filas)} manos · acciones etiquetadas: {dict(c)}")
    for f in filas:
        print(f"  mano {f['n']:>2} abre {f['abre']} patrón {f['patron']}: " + " | ".join(
            f"S{s} {f['t'][s]:>2} {f['fz'][s]:<6} {modo(f, s)}" for s in (1, 2)))
    assert c["engañosa (1)"] >= 10 and c["honesta (0)"] >= 10, "faltan acciones de alguna clase"
    destino = RAIZ / "docs" / "GUION_PARTIDAS.html"
    destino.write_text(html(filas), encoding="utf-8")
    print(f"Hoja escrita en {destino}")


if __name__ == "__main__":
    main()
