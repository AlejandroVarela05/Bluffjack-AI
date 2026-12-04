"""Aquí genero results/INDEX.md y results/report.html con las cifras clave de la última ejecución de cada
experimento. Recorro results/ y tomo, para cada experimento, la última ejecución correcta, que es la que tiene
status.txt igual a ok, y escribo dos cosas. La primera es un índice en Markdown con sus métricas, y la segunda
es un informe HTML autocontenido con las tablas y las figuras, embebidas en base64. También listo todas las
ejecuciones fallidas o saltadas y su motivo.

Lo hago así porque la memoria cita estas cifras y figuras directamente, de modo que cada afirmación tiene su
número y cada descarte su motivo. Listar los fallos y los saltos es parte de la honestidad, ya que es el
trabajo no visible que la guía de entrega pide recoger.

Se usa con python -m experiments.report.
"""

from __future__ import annotations

import base64
import html
import json
from pathlib import Path

from experiments.runner import RESULTADOS


def _ejecuciones(raiz: Path) -> dict[str, list[tuple[Path, str, str]]]:
    """Devuelvo, para cada experimento, una lista con la carpeta, el estado y el motivo, ordenadas de la más
    antigua a la más reciente.
    """
    salida: dict[str, list[tuple[Path, str, str]]] = {}
    if not raiz.exists():
        return salida
    for exp in sorted(p for p in raiz.iterdir() if p.is_dir() and p.name != "sessions"):
        runs = []
        for carpeta in sorted(p for p in exp.iterdir() if p.is_dir()):
            estado_f = carpeta / "status.txt"
            if estado_f.exists():
                lineas = estado_f.read_text(encoding="utf-8").splitlines()
                runs.append((carpeta, lineas[0] if lineas else "?", " ".join(lineas[1:]).strip()))
        if runs:
            salida[exp.name] = runs
    return salida


def _metricas(carpeta: Path) -> dict:
    f = carpeta / "metrics.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}


def generar(raiz: Path | None = None) -> tuple[Path, Path]:
    raiz = raiz or RESULTADOS
    ejec = _ejecuciones(raiz)
    md = ["# Índice de resultados", "", "Generado por `python -m experiments.report`. Cifras de la última ejecución correcta de cada experimento.", ""]
    cuerpo_html = []
    sin_ok = []
    for exp, runs in ejec.items():
        buenas = [r for r in runs if r[1] == "ok"]
        md.append(f"## {exp}")
        if not buenas:
            ultima = runs[-1]
            md.append(f"- Sin ejecución correcta. Última: **{ultima[1]}** — {ultima[2][:160]}")
            sin_ok.append((exp, ultima))
            cuerpo_html.append(f"<h2>{html.escape(exp)}</h2><p class='aviso'>Sin ejecución correcta: {html.escape(ultima[1])} — {html.escape(ultima[2][:200])}</p>")
            continue
        carpeta = buenas[-1][0]
        m = _metricas(carpeta)
        md.append(f"- Carpeta: `{carpeta.relative_to(raiz.parent) if raiz.parent in carpeta.parents else carpeta}`")
        filas = ""
        for nombre, v in m.items():
            if nombre == "_notas":
                for k, t in v.items():
                    md.append(f"- ⚠ *{k}*: {t}")
                continue
            ic = f" (IC {v['ic_bajo']:.4g}–{v['ic_alto']:.4g})" if v.get("ic_bajo") is not None else ""
            md.append(f"- **{nombre}** = {v['valor']:.4g}{ic}" + (f", n = {v['n']}" if v.get("n") else ""))
            filas += f"<tr><th>{html.escape(nombre)}</th><td>{v['valor']:.4g}{html.escape(ic)}</td><td>{v.get('n') or ''}</td></tr>"
        notas = "".join(f"<p class='aviso'>⚠ {html.escape(k)}: {html.escape(t)}</p>" for k, t in m.get("_notas", {}).items())
        figs = ""
        for png in sorted((carpeta / "figures").glob("*.png")) if (carpeta / "figures").exists() else []:
            b64 = base64.b64encode(png.read_bytes()).decode()
            figs += f"<figure><img src='data:image/png;base64,{b64}' alt='{html.escape(png.stem)}'><figcaption>{html.escape(png.stem)}</figcaption></figure>"
        tablas = ""
        for t in sorted((carpeta / "tables").glob("*.csv")) if (carpeta / "tables").exists() else []:
            tablas += f"<p><i>Tabla {html.escape(t.stem)}</i>: <code>{html.escape(str(t.relative_to(raiz.parent) if raiz.parent in t.parents else t))}</code></p>"
        cuerpo_html.append(f"<h2>{html.escape(exp)}</h2>{notas}<table>{filas}</table>{tablas}{figs}")
        md.append("")
    # Aquí van las ejecuciones fallidas o saltadas de todos los experimentos.
    md += ["## Ejecuciones fallidas o saltadas (trabajo no visible)", ""]
    fallos_html = ""
    for exp, runs in ejec.items():
        for carpeta, estado, motivo in runs:
            if estado != "ok":
                md.append(f"- `{exp}/{carpeta.name}` → **{estado}**: {motivo[:200]}")
                fallos_html += f"<li><code>{html.escape(exp)}/{html.escape(carpeta.name)}</code> → <b>{html.escape(estado)}</b>: {html.escape(motivo[:200])}</li>"
    ruta_md, ruta_html = raiz / "INDEX.md", raiz / "report.html"
    raiz.mkdir(parents=True, exist_ok=True)
    ruta_md.write_text("\n".join(md) + "\n", encoding="utf-8")
    ruta_html.write_text(f"""<!doctype html><html lang="es"><meta charset="utf-8"><title>Resultados BluffJack-AI</title>
<style>body{{font:16px/1.5 system-ui;max-width:52rem;margin:2rem auto;padding:0 1rem}}table{{border-collapse:collapse}}
th,td{{border-bottom:1px solid #ccc;padding:.25rem .6rem;text-align:left}}img{{max-width:100%}}.aviso{{background:#fff4d6;padding:.4rem .8rem;border-radius:.3rem}}</style>
<h1>Resultados de los experimentos</h1>{''.join(cuerpo_html)}<h2>Ejecuciones fallidas o saltadas</h2><ul>{fallos_html}</ul></html>""", encoding="utf-8")
    return ruta_md, ruta_html


if __name__ == "__main__":
    md, hm = generar()
    print(f"Escribí {md} y {hm}")
