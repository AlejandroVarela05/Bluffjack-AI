"""Aquí planteo E9, que responde a si dice la verdad el narrador con LLM, comparando resúmenes verificados
frente a plantillas. La pregunta es con qué frecuencia el LLM local, que es Qwen2.5 3B por Ollama, inventa un
dato, es decir, un número o una carta que no están en los hechos, antes de la verificación, cuántos resúmenes
se rechazan y cuánto tarda. El criterio es un 0 % de datos falsos mostrados, ya que la verificación debe
rechazarlos todos. Es opcional y de las primeras piezas que se recortan, y la plantilla de respaldo queda
siempre.

Lo que hago es generar 30 manos con hechos aleatorios pero coherentes, con cartas, sumas y ganador, pedir el
resumen al LLM, contar cuántos fallan la verificación y registrar la latencia. Si Ollama no está disponible el
experimento se salta, porque no hay nada que medir.
"""

from __future__ import annotations

import numpy as np
import yaml

from bluffjack.config import RAIZ as RAIZ_APP
from bluffjack.game.cards import baraja_completa
from bluffjack.game.rules import mejor_suma
from bluffjack.modalities.output.narrator_llm import NarradorLLM, cartas_en_texto, verificar
from experiments.runner import Contexto, SinDatos, experiment


def hechos_aleatorios(rng: np.random.Generator, mano: int) -> dict:
    baraja = baraja_completa()
    rng.shuffle(baraja)
    c1, c2, c3, c4 = baraja[:4]
    s1, s2 = mejor_suma([c1, c3]), mejor_suma([c2, c4])
    ganador = 1 if (s1 <= 21 and (s2 > 21 or s1 >= s2)) else 2
    return {"mano": mano, "ganador": ganador, "suma_ganador": s1 if ganador == 1 else s2, "suma_1": s1, "suma_2": s2,
            "cartas_habladas": [c.a_texto_hablado() for c in (c1, c2, c3, c4)],
            "cartas_jugador_1": [c.a_texto_hablado() for c in (c1, c3)], "cartas_jugador_2": [c.a_texto_hablado() for c in (c2, c4)],
            "acciones": [{"seat": 1, "kind": "apostar", "amount": int(rng.choice([10, 20, 50]))}, {"seat": 2, "kind": "igualar", "amount": None}]}


INSTRUCCION_CON_EJEMPLO = (
    "Eres un crupier de póker. Resume la mano en DOS frases cortas en español. Reglas estrictas: "
    "1) Usa SOLO los números y las cartas que aparecen en los datos; no calcules ni sumes nada, copia suma_1, suma_2 y suma_ganador. "
    "2) Escribe las cartas exactamente como están en cartas_habladas (por ejemplo «reina de picas»). "
    "3) Di quién gana usando el campo ganador. 4) No digas que nadie miente. "
    "Ejemplo. Datos: {\"mano\": 3, \"ganador\": 2, \"suma_ganador\": 19, \"suma_1\": 15, \"suma_2\": 19, "
    "\"cartas_habladas\": [\"siete de tréboles\", \"nueve de diamantes\", \"ocho de picas\", \"diez de corazones\"], \"acciones\": []} "
    "Respuesta: En la mano 3 gana el jugador 2 con 19. El jugador 1 sumó 15 y el jugador 2 sumó 19.")


INSTRUCCION_NARRATIVA = (
    "Eres un crupier de póker que narra con gracia. Escribe DOS frases cortas en español sobre la mano usando SOLO datos del JSON: "
    "nombra al ganador (campo ganador), da su suma tal cual (suma_ganador) y menciona UNA carta DEL GANADOR (de su lista "
    "cartas_jugador_N) escrita exactamente como aparece. No calcules, no inventes cartas, números ni apuestas y no digas que nadie miente. "
    "Ejemplo. Datos: {\"mano\": 3, \"ganador\": 2, \"suma_ganador\": 19, \"suma_1\": 15, \"suma_2\": 19, "
    "\"cartas_jugador_1\": [\"siete de tréboles\", \"ocho de picas\"], \"cartas_jugador_2\": [\"nueve de diamantes\", \"diez de corazones\"], "
    "\"cartas_habladas\": [\"siete de tréboles\", \"nueve de diamantes\", \"ocho de picas\", \"diez de corazones\"], \"acciones\": []} "
    "Respuesta: Gana el jugador 2 con 19 y se la jugó con el nueve de diamantes. Al jugador 1 se le quedó en 15.")
# config es la de narrator_es.yaml y original es la primera
INSTRUCCIONES = {"ejemplo": INSTRUCCION_CON_EJEMPLO, "narrativa": INSTRUCCION_NARRATIVA}


@experiment("E9", parametros={"n_manos": 60, "modelo": None, "instruccion": "config", "temperatura": None}, semilla=11)
def ejecutar(ctx: Contexto) -> None:
    with open(RAIZ_APP / "config" / "narrator_es.yaml", encoding="utf-8") as f:
        plantillas = yaml.safe_load(f)
    from bluffjack.config import cargar_config

    # por defecto uso lo que usa la aplicación, que está en settings.yaml
    cfg = cargar_config("cpu")[0]["llm"]
    modelo = ctx.parametros["modelo"] or cfg["model"]
    temperatura = cfg.get("temperature", 0.0) if ctx.parametros["temperatura"] is None else ctx.parametros["temperatura"]
    nombre = ctx.parametros["instruccion"]
    instruccion = plantillas["llm_instruccion_original"] if nombre in ("original", "base") else INSTRUCCIONES.get(nombre, plantillas["llm_instruccion"])
    llm = NarradorLLM(modelo, 3.0, instruccion, plantillas["resumen_plantilla"], temperatura)
    if not llm.disponible():
        raise SinDatos(f"Ollama no responde en localhost:11434 (instálalo y ejecuta `ollama pull {modelo}`).")
    print(f"Modelo {modelo} · instrucción «{nombre}» · temperatura {temperatura}")
    print("Calentando el modelo (la 1.ª ejecución sin calentar dejó 11 de 30 resúmenes en timeout por la carga en frío)...")
    ctx.nota("calentamiento", "Modelo calentado antes de medir; la ejecución previa sin calentar se conserva en results/E9/.")
    llm.calentar()
    rng = ctx.rng()
    n = ctx.parametros["n_manos"]
    mostrados_falsos = mostrados_llm = con_carta = 0
    for i in range(n):
        hechos = hechos_aleatorios(rng, i + 1)
        texto, origen = llm.resumir(hechos)
        valido, motivo = verificar(texto, hechos)
        # lo que se mostraría ya pasó por la verificación, así que debe ser siempre válido
        mostrados_falsos += int(not valido)
        # compruebo si aporta algo sobre la plantilla, porque si solo la copia, el LLM sobra
        if origen == "llm":
            mostrados_llm += 1
            con_carta += int(bool(cartas_en_texto(texto)))
        print(f"mano {i + 1}: {origen} · {texto}")
    e = llm.estadisticas
    ctx.metrica("porcentaje_mostrado_es_del_llm", 100 * mostrados_llm / n, n=n)
    ctx.metrica("porcentaje_del_llm_que_menciona_una_carta", 100 * con_carta / max(mostrados_llm, 1), n=mostrados_llm)
    ctx.metrica("resumenes_totales", n)
    ctx.metrica("porcentaje_con_dato_inventado_antes_de_verificar", 100 * e["inventados"] / n, n=n)
    ctx.metrica("porcentaje_rechazados", 100 * e["rechazados"] / n, n=n)
    ctx.metrica("timeouts_o_sin_respuesta", e["timeouts"], n=n)
    if e["latencias"]:
        ctx.metrica("latencia_p50_s", float(np.percentile(e["latencias"], 50)), n=len(e["latencias"]))
        ctx.metrica("latencia_p95_s", float(np.percentile(e["latencias"], 95)), n=len(e["latencias"]))
    ctx.metrica("datos_falsos_mostrados", mostrados_falsos, n=n)
    ctx.metrica("criterio_cero_datos_falsos_mostrados", float(mostrados_falsos == 0))
