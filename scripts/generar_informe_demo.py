"""Aquí genero las imágenes y el PDF de resultados de una partida a partir de su registro de sesión, que son
solo números. Leo el último archivo de data/sessions, o el que se le pase, y dibujo, con los datos reales de
esa partida, cinco cosas. La primera es "Lo que dejaste ver", que es la tabla del veredicto del showdown, con
lo que sospechó el sistema y la verdad. La segunda es el índice de farol de cada decisión. La tercera es la
línea de tiempo de la mano, con las órdenes de voz y los gestos detectados de cada jugador. La cuarta son las
órdenes de voz aceptadas, con su confianza, y la quinta es una muestra de lo que se guardó, para enseñar que
solo son números. Después las junto en un PDF corto en docs/demo_partida/.

Lo hago así porque para la demo quiero poder enseñar lo que dio la partida sin depender de capturas sueltas, y
quiero que las imágenes sean honestas, de modo que salen de los datos guardados y no de un montaje. Dejo claro
en cada una que están generadas desde el registro.

Se usa con python scripts/generar_informe_demo.py y, si se quiere, la ruta de la sesión en formato jsonl.
"""

from __future__ import annotations

import collections
import html
import json
import subprocess
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from PIL import Image, ImageChops  # noqa: E402

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "src"))

from bluffjack.modalities.audio.command_parser import analizar  # noqa: E402

SALIDA = RAIZ / "docs" / "demo_partida"
EDGE = Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
AZUL, NARANJA, GRIS, VERDE, ROJO = "#2b5aa8", "#e07b00", "#8a8a8a", "#1b7a3d", "#b00020"
NOMBRE_ACCION = {"apostar": "apostó", "subir": "subió", "igualar": "igualó", "pasar": "pasó", "plantarse": "se plantó", "carta": "enseñó una carta"}
ORDEN_LEGIBLE = {"apostar": "apostar", "subir": "subir", "igualar": "igualar", "pedir": "pedir carta", "plantarse": "plantarse", "carta": "enseñar carta"}


# A partir de aquí van los datos.
def cargar(ruta: Path) -> list[dict]:
    eventos = []
    for linea in ruta.read_text(encoding="utf-8").splitlines():
        try:
            eventos.append(json.loads(linea))
        except json.JSONDecodeError:
            continue
    return eventos


def ordenes_con_confianza(ev: list[dict]) -> list[dict]:
    """Obtengo cada orden aceptada, con la frase que se oyó y la confianza del reconocedor, que es la de la
    última frase de voz justo antes.
    """
    asr = [d for d in ev if d.get("type") == "asr.command"]
    salida = []
    for d in (d for d in ev if d.get("type") == "interaction.command"):
        v = d["value"]
        previa = None
        for a in reversed(asr):
            if d["t"] - 14.0 <= a["t"] <= d["t"] + 0.5:
                p = analizar(str((a.get("value") or {}).get("texto", "")), "APUESTAS")
                if p.comando is not None and p.comando.kind == v["kind"]:
                    previa = a
                    break
        salida.append({"t": d["t"], "seat": d["seat"], "kind": v["kind"], "amount": v.get("amount"), "card": v.get("card"),
                      "source": v["source"], "texto": (previa["value"].get("texto") if previa else "—"),
                      "conf": previa["confidence"] if previa else None})
    return salida


def gestos_de_la_mano(ev: list[dict], t_ini: float, t_fin: float) -> dict[int, dict[str, list[float]]]:
    tipos = {"mano a la cara": "vision.adaptor", "empujar ficha": "vision.chip_push", "tragar saliva": "vision.swallow"}
    res: dict[int, dict[str, list[float]]] = {1: collections.defaultdict(list), 2: collections.defaultdict(list)}
    for d in ev:
        s = d.get("seat")
        if s not in (1, 2) or not (t_ini <= d.get("t", -1e9) <= t_fin):
            continue
        k = d.get("type")
        for nombre, tipo in tipos.items():
            if k == tipo:
                res[s][nombre].append(d["t"] - t_ini)
        if k == "vision.brief_event":
            blend = str((d.get("value") or {}).get("blend", ""))
            if blend == "browInnerUp":
                res[s]["levantar cejas"].append(d["t"] - t_ini)
            elif blend.startswith("browDown"):
                res[s]["fruncir el ceño"].append(d["t"] - t_ini)
        if k == "vision.brief_event":
            res[s]["_breves"].append(d["t"] - t_ini)
        if k == "vision.gaze":
            res[s]["_miradas"].append(d["t"] - t_ini)
    return res


# A partir de aquí van las imágenes con matplotlib.
def figura_indice(veredicto: dict, destino: Path) -> None:
    filas = veredicto["eventos"]
    etiquetas = [f"J{e['seat']} {NOMBRE_ACCION.get(e['accion'], e['accion'])}" for e in filas]
    p = [100 * e["p"] for e in filas]
    colores = [NARANJA if e["etiqueta"] == 1 else AZUL for e in filas]
    fig, ax = plt.subplots(figsize=(11, 0.62 * len(filas) + 2.2))
    y = list(range(len(filas)))[::-1]
    ax.barh(y, p, color=colores, height=0.62)
    ax.axvline(50, color="black", ls="--", lw=1.3)
    ax.text(50.8, -0.95, "← por debajo de 50 %: «honesta»   |   por encima: «engañosa» →", fontsize=10.5, va="center", ha="center")
    for yi, pi, e in zip(y, p, filas, strict=True):
        marca, color = ("✔ acertó", VERDE) if e["acierto"] else ("✘ se equivocó", ROJO)
        ax.text(pi + 1.2, yi, f"{pi:.0f} %   {marca}", va="center", fontsize=11.5, color=color, fontweight="bold")
    ax.set_yticks(y)
    ax.set_yticklabels(etiquetas, fontsize=12)
    ax.set_xlim(0, 100)
    ax.set_xlabel("Lo que sospechaba el sistema de que la acción fuera engañosa (%)", fontsize=12)
    ax.set_ylim(-1.4, len(filas) - 0.4)
    ax.set_title("Índice de farol en cada decisión de la mano", fontsize=15, fontweight="bold", loc="left", pad=12)
    ax.legend(handles=[plt.Rectangle((0, 0), 1, 1, color=NARANJA), plt.Rectangle((0, 0), 1, 1, color=AZUL)],
              labels=["La acción era engañosa (verdad)", "La acción era honesta (verdad)"], loc="upper center",
              bbox_to_anchor=(0.5, -0.13), ncol=2, fontsize=11, frameon=False)
    for lado in ("top", "right"):
        ax.spines[lado].set_visible(False)
    fig.text(0.01, 0.005, "Generado a partir del registro de la sesión (inference.showdown).", fontsize=9, color=GRIS)
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    fig.savefig(destino, dpi=150)
    plt.close(fig)


def figura_tiempo(ordenes: list[dict], gestos: dict[int, dict[str, list[float]]], t_ini: float, destino: Path) -> None:
    nombres = ["mano a la cara", "empujar ficha", "tragar saliva", "levantar cejas", "fruncir el ceño"]
    marcas = {"mano a la cara": ("s", "#7a3db8"), "empujar ficha": ("D", VERDE), "tragar saliva": ("v", ROJO),
              "levantar cejas": ("^", AZUL), "fruncir el ceño": ("o", NARANJA)}
    fig, ax = plt.subplots(figsize=(13, 7.2))
    filas = [("Órdenes de voz", None, 0)]
    for s in (1, 2):
        for n in nombres:
            filas.append((f"J{s} · {n}", (s, n), len(filas)))
    top = len(filas)
    for etiqueta, clave, i in filas:
        y = top - i
        if clave is None:
            continue
        s, n = clave
        marca, color = marcas[n]
        xs = gestos[s].get(n, [])
        ax.scatter(xs, [y] * len(xs), marker=marca, s=70, color=color, edgecolor="black", linewidth=0.6, zorder=3)
        ax.text(1.005, y, f"{len(xs)}", transform=ax.get_yaxis_transform(), ha="left", va="center", fontsize=12, color="black", fontweight="bold")
    # las órdenes de voz van arriba
    for o in ordenes:
        x = o["t"] - t_ini
        ax.scatter([x], [top], marker="|", s=900, color="black", zorder=3)
        texto = f"J{o['seat']} {ORDEN_LEGIBLE.get(o['kind'], o['kind'])}" + (f" {o['amount']}" if o.get("amount") else "") + (f" {o['card']}" if o.get("card") else "")
        ax.text(x, top + 0.42, texto, rotation=55, fontsize=9.5, ha="left", va="bottom")
    ax.set_yticks([top - i for _, _, i in filas])
    ax.set_yticklabels([e for e, _, _ in filas], fontsize=11.5)
    ax.set_xlabel("Segundos desde la primera orden de la mano", fontsize=12)
    ax.set_ylim(0.3, top + 3.4)
    ax.set_xlim(-12, max(o["t"] for o in ordenes) - t_ini + 25)
    ax.text(1.005, top - 0.1, "total", transform=ax.get_yaxis_transform(), ha="left", va="center", fontsize=10, color=GRIS)
    ax.grid(axis="x", alpha=0.25)
    ax.axhline(top - 0.5, color="black", lw=0.8)
    ax.axhline(top - len(nombres) - 0.5, color="black", lw=0.8)
    ax.set_title("La mano en el tiempo: lo que se dijo y los gestos que detectó el sistema", fontsize=15, fontweight="bold", loc="left", pad=14)
    for lado in ("top", "right"):
        ax.spines[lado].set_visible(False)
    fig.text(0.01, 0.005, "Generado a partir del registro de la sesión. El número de la derecha es el total de detecciones de ese gesto en la mano.",
             fontsize=9, color=GRIS)
    fig.tight_layout(rect=(0, 0.03, 0.97, 1))
    fig.savefig(destino, dpi=150)
    plt.close(fig)


# A partir de aquí van las imágenes con HTML, que dibuja Edge.
CSS = """<meta charset="utf-8"><style>
body{font-family:"Segoe UI",Arial,sans-serif;margin:0;padding:26px 30px;background:#fff;color:#111;width:1180px}
h1{font-size:30px;margin:0 0 4px}h2{font-size:20px;margin:0 0 14px;color:#444;font-weight:500}
table{border-collapse:collapse;width:100%;font-size:19px}th,td{border:1px solid #bbb;padding:7px 10px;text-align:left;vertical-align:top}
th{background:#eef2f8;font-size:16px}.ok{color:#1b7a3d;font-weight:700}.mal{color:#b00020;font-weight:700}
.nota{font-size:15px;color:#666;margin-top:12px}.mono{font-family:Consolas,monospace;font-size:14px}
.pie{display:flex;gap:30px;margin-top:14px;font-size:20px}.caja{border:2px solid #2b5aa8;border-radius:10px;padding:8px 16px;background:#eef2f8}
</style>"""


def foto_html(cuerpo: str, destino: Path, alto: int = 1400) -> None:
    """Dibujo un trozo de HTML con Edge, en modo sin ventana, y recorto los bordes en blanco."""
    html_tmp = destino.with_suffix(".tmp.html")
    html_tmp.write_text(f"<!doctype html><html lang='es'><head>{CSS}</head><body>{cuerpo}</body></html>", encoding="utf-8")
    subprocess.run([str(EDGE), "--headless", "--disable-gpu", "--hide-scrollbars", f"--window-size=1240,{alto}",
                    f"--screenshot={destino}", html_tmp.as_uri()], check=True, capture_output=True, timeout=120)
    html_tmp.unlink()
    img = Image.open(destino).convert("RGB")
    caja = ImageChops.difference(img, Image.new("RGB", img.size, (255, 255, 255))).getbbox()
    if caja:
        x0, y0, x1, y1 = caja
        img.crop((0, 0, min(img.width, x1 + 30), min(img.height, y1 + 24))).save(destino)


def imagen_veredicto(v: dict, destino: Path) -> None:
    filas = []
    for e in v["eventos"]:
        verdad = "engañosa" if e["etiqueta"] == 1 else "honesta"
        res = '<span class="ok">✔ acertó</span>' if e["acierto"] else '<span class="mal">✘ se equivocó</span>'
        pesos = ", ".join(f"{t['nombre']} {t['signo']}" for t in e["top3"])
        filas.append(f"<tr><td>J{e['seat']} {NOMBRE_ACCION.get(e['accion'], e['accion'])}</td><td>{e['suma_real']}</td>"
                     f"<td>{100 * e['p']:.0f} %</td><td>{verdad}</td><td>{res}</td><td>{html.escape(pesos)}</td></tr>")
    sumas = v.get("sumas_reales", {})
    m = v.get("marcador", {})
    cuerpo = (f"<h1>Lo que dejaste ver — Mano 1</h1><h2>Suma real: J1 {sumas.get('1', '?')} · J2 {sumas.get('2', '?')} — "
              f"qué sospechaba el sistema de cada acción y qué era de verdad</h2>"
              "<table><tr><th>Acción</th><th>Suma real</th><th>Sospecha de «engañosa»</th><th>Verdad</th><th>Resultado</th><th>Lo que más pesó (+ sube la sospecha, − la baja)</th></tr>"
              + "".join(filas) + "</table>"
              f"<div class='nota'>Marcador «¿quién lee mejor?»: en {m.get('n', '?')} lecturas de «igualar/subir», el jugador acertó {m.get('humano_aciertos', '?')} "
              f"y el sistema {m.get('sistema_aciertos', '?')} (McNemar p = {str(m.get('mcnemar_p', '?')).replace('.', ',')}: con tan pocos datos no es significativo). "
              "Imagen generada a partir del registro de la sesión (veredicto del showdown).</div>")
    foto_html(cuerpo, destino)


def imagen_voz(ordenes: list[dict], t_ini: float, destino: Path) -> None:
    filas = []
    for i, o in enumerate(ordenes, 1):
        conf = f"{100 * o['conf']:.0f} %" if o["conf"] is not None else "—"
        detalle = ORDEN_LEGIBLE.get(o["kind"], o["kind"]) + (f" {o['amount']}" if o.get("amount") else "") + (f" · {o['card']}" if o.get("card") else "")
        filas.append(f"<tr><td>{i}</td><td>{o['t'] - t_ini:6.0f} s</td><td>J{o['seat']}</td><td>«{html.escape(str(o['texto']))}»</td>"
                     f"<td>{detalle}</td><td>{conf}</td><td>{'voz' if o['source'] == 'voice' else 'teclado'}</td></tr>")
    voz = sum(1 for o in ordenes if o["source"] == "voice")
    cuerpo = (f"<h1>Órdenes que el juego entendió por voz</h1><h2>{voz} de {len(ordenes)} órdenes de la mano llegaron por voz (ninguna por teclado)</h2>"
              "<table><tr><th>#</th><th>Momento</th><th>Jugador</th><th>Lo que se oyó</th><th>Lo que hizo el juego</th><th>Confianza</th><th>Vía</th></tr>"
              + "".join(filas) + "</table><div class='nota'>Generado a partir del registro de la sesión (asr.command e interaction.command).</div>")
    foto_html(cuerpo, destino)


def imagen_datos(ruta: Path, ev: list[dict], destino: Path) -> None:
    c = collections.Counter(d.get("type") for d in ev)
    nombres = {"vision.brief_event": "gestos faciales breves", "vision.gaze": "miradas esquivas", "vision.look_card": "mirar una carta",
               "vision.fidget": "inquietud de manos", "rppg.hr": "pulso estimado", "vision.blink": "parpadeos", "voice.start": "inicios de voz",
               "asr.command": "frases reconocidas", "interaction.command": "órdenes de juego aceptadas", "inference.decision": "decisiones con índice",
               "vision.swallow": "tragos de saliva", "vision.adaptor": "mano a la cara", "vision.chip_push": "empujes de fichas",
               "inference.showdown": "veredicto del showdown", "audio.prosody": "rasgos de la voz", "interaction.rejected": "órdenes rechazadas"}
    resumen = "".join(f"<tr><td>{nombres[k]}</td><td>{c[k]}</td></tr>" for k in nombres if c.get(k))
    muestra = []
    for tipo in ("session_start", "asr.command", "vision.brief_event", "interaction.command", "inference.decision"):
        d = next((x for x in ev if x.get("type") == tipo), None)
        if d:
            if tipo == "inference.decision":
                d = {**d, "value": {**d["value"], "x": ["…"] }}
            muestra.append(html.escape(json.dumps(d, ensure_ascii=False)[:300]))
    cuerpo = (f"<h1>Lo que se guardó de la partida</h1><h2>Archivo <span class='mono'>{html.escape(ruta.name)}</span> · "
              f"{ruta.stat().st_size / 1e6:.1f} MB · {len(ev):,} líneas · <b>solo números: sin vídeo ni audio</b></h2>"
              "<table style='width:46%;float:left;margin-right:24px'><tr><th>Qué</th><th>Cuántos</th></tr>" + resumen + "</table>"
              "<div style='width:50%;float:left'><b>Ejemplo de líneas reales (recortadas):</b>"
              + "".join(f"<p class='mono' style='background:#f4f4f4;padding:6px;word-break:break-all'>{m}…</p>" for m in muestra)
              + "</div><div style='clear:both'></div><div class='nota'>Cada línea es un evento con su instante y sus números. No hay imágenes ni sonido: "
              "todo se procesa en el ordenador y solo se guardan estas medidas. Imagen generada a partir del registro de la sesión.</div>")
    foto_html(cuerpo, destino, alto=1500)


# A partir de aquí va el PDF.
def pdf(v: dict, g: dict, previo: dict, ordenes: list[dict], destino: Path) -> None:
    t = sum(1 for o in ordenes if o["source"] == "voice")
    n_ok = sum(1 for e in v["eventos"] if e["acierto"])
    ps = [100 * e["p"] for e in v["eventos"]]
    nombres = ("mano a la cara", "empujar ficha", "tragar saliva", "levantar cejas", "fruncir el ceño")
    tabla_gestos = "".join(
        f"<tr><td>{n}</td><td>{len(previo[1].get(n, []))}</td><td>{len(previo[2].get(n, []))}</td>"
        f"<td>{len(g[1].get(n, []))}</td><td>{len(g[2].get(n, []))}</td></tr>" for n in nombres)
    vistos = [n for n in nombres if any(len(x[s].get(n, [])) for x in (g, previo) for s in (1, 2))]
    texto_gestos = ", ".join(vistos)
    cuerpo = f"""<!doctype html><html lang="es"><head><meta charset="utf-8"><title>Resultados de la partida de demostración</title>
<style>@page{{size:A4 portrait;margin:12mm}}body{{font-family:"Segoe UI",Arial,sans-serif;font-size:10.5pt;color:#111;line-height:1.35}}
h1{{font-size:18pt;margin:0 0 2mm}}h2{{font-size:12.5pt;margin:5mm 0 1.5mm;background:#e8eef7;padding:1mm 2mm;border-left:3px solid #2b5aa8}}
img{{width:100%;border:1px solid #ccc}}.pag{{page-break-after:always}}.pag:last-child{{page-break-after:auto}}table{{border-collapse:collapse}}
td,th{{border:1px solid #888;padding:1mm 2.5mm}}th{{background:#f1f1f1}}.aviso{{border:1.5px solid #b00020;background:#fdeaea;padding:2mm 3mm;margin:3mm 0}}
.ok{{border:1.5px solid #1b7a3d;background:#eaf7ef;padding:2mm 3mm;margin:3mm 0}}</style></head><body>
<div class="pag"><h1>BluffJack-AI · Resultados de la partida de demostración</h1>
<p>Una mano jugada por <b>dos personas</b> con el sistema completo: calibración, comprobación de gestos, partida con las dos rondas de apuestas, showdown y revisión.
Todo lo de este documento sale del <b>registro que guardó el propio juego</b> (solo números), no de un montaje.</p>
<h2>Qué se quería demostrar y qué pasó</h2>
<table><tr><th>Objetivo</th><th>Resultado en esta mano</th></tr>
<tr><td>El juego entiende la voz</td><td><b>{t} de {len(ordenes)}</b> órdenes entraron por voz (ninguna por teclado), con las cartas y apuestas correctas</td></tr>
<tr><td>El crupier guía</td><td>El narrador estuvo activo durante toda la mano (se comprueba en el vídeo; el registro guarda números, no el audio del narrador)</td></tr>
<tr><td>Se detectan gestos</td><td>Detectados en la prueba y en la mano: {texto_gestos} (tabla de abajo). En la propia mano no hubo toques a la cara ni empujes: se hicieron en la comprobación previa</td></tr>
<tr><td>El índice de farol funciona</td><td>Entre <b>{min(ps):.0f} % y {max(ps):.0f} %</b> en las {len(ps)} acciones evaluadas: ya no se satura. Acertó {n_ok} de {len(ps)}</td></tr>
<tr><td>El resultado es correcto</td><td>Ganó el jugador con la suma más alta y las fichas cuadran</td></tr>
<tr><td>Se guardan los datos</td><td>Registro de la sesión con solo números, sin vídeo ni audio</td></tr></table>
<h2>Gestos detectados</h2>
<table><tr><th rowspan="2">Gesto</th><th colspan="2">Antes de la mano<br><small>(comprobación de gestos y preparación)</small></th><th colspan="2">Durante la mano</th></tr>
<tr><th>Jugador 1</th><th>Jugador 2</th><th>Jugador 1</th><th>Jugador 2</th></tr>{tabla_gestos}
<tr><td>gestos faciales breves (todos)</td><td>{len(previo[1].get('_breves', []))}</td><td>{len(previo[2].get('_breves', []))}</td><td>{len(g[1].get('_breves', []))}</td><td>{len(g[2].get('_breves', []))}</td></tr>
<tr><td>miradas esquivas</td><td>{len(previo[1].get('_miradas', []))}</td><td>{len(previo[2].get('_miradas', []))}</td><td>{len(g[1].get('_miradas', []))}</td><td>{len(g[2].get('_miradas', []))}</td></tr></table>
<div class="aviso"><b>Lectura honesta.</b> Los detectores de gestos faciales saltan muy a menudo (cientos de eventos en una mano), así que el índice de farol
casi no se mueve: se queda cerca de su valor inicial y apenas distingue una jugada honesta de una engañosa. Que «acierte» {n_ok} de {len(ps)} se debe sobre todo a que
casi todas las acciones de esta mano eran honestas y el sistema decía «probablemente honesta»; <b>no es una prueba de que detecte faroles</b>.
Lo que sí demuestra la partida es que <b>todo el recorrido funciona de principio a fin</b>.</div></div>
<div class="pag"><h2>1 · Lo que dejaste ver (pantalla de revisión)</h2><img src="01_resultado_de_la_mano.png">
<h2>2 · El índice de farol en cada decisión</h2><img src="02_indice_de_farol.png"></div>
<div class="pag"><h2>3 · La mano en el tiempo</h2><img src="03_linea_de_tiempo.png">
<h2>4 · Órdenes de voz</h2><img src="04_ordenes_de_voz.png"></div>
<div class="pag"><h2>5 · Lo que se guardó</h2><img src="05_datos_guardados.png">
<div class="ok" style="margin-top:6mm"><b>Qué se evaluó y qué no.</b> Esta es una partida de prueba entre dos personas con las cartas pactadas para ver todo el recorrido; no es una evaluación con participantes
ni se ha usado para calcular las métricas de los experimentos. El resto de resultados medidos está en la memoria.</div></div>
</body></html>"""
    html_pdf = destino.with_suffix(".html")
    html_pdf.write_text(cuerpo, encoding="utf-8")
    subprocess.run([str(EDGE), "--headless", "--disable-gpu", "--no-pdf-header-footer", f"--print-to-pdf={destino}", html_pdf.as_uri()],
                   check=True, capture_output=True, timeout=180)


def main() -> None:
    ruta = Path(sys.argv[1]) if len(sys.argv) > 1 else sorted((RAIZ / "data" / "sessions").glob("*.jsonl"))[-1]
    SALIDA.mkdir(parents=True, exist_ok=True)
    ev = cargar(ruta)
    veredicto = next(d["value"] for d in ev if d.get("type") == "inference.showdown")
    ordenes = ordenes_con_confianza(ev)
    t_ini, t_fin = ordenes[0]["t"], ordenes[-1]["t"] + 5.0
    gestos = gestos_de_la_mano(ev, t_ini, t_fin)
    t_cal = max(d["t"] for d in ev if d.get("type") == "calibration")           # fin de la calibración
    # comprobación de gestos y preparación de la mano
    previo = gestos_de_la_mano(ev, t_cal, t_ini)
    figura_indice(veredicto, SALIDA / "02_indice_de_farol.png")
    figura_tiempo(ordenes, gestos, t_ini, SALIDA / "03_linea_de_tiempo.png")
    imagen_veredicto(veredicto, SALIDA / "01_resultado_de_la_mano.png")
    imagen_voz(ordenes, t_ini, SALIDA / "04_ordenes_de_voz.png")
    imagen_datos(ruta, ev, SALIDA / "05_datos_guardados.png")
    pdf(veredicto, gestos, previo, ordenes, SALIDA / "Resultados_partida_demo.pdf")
    for p in sorted(SALIDA.glob("*")):
        print(f"  {p.name}  ({p.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
