"""Aquí hago el resumen de sesión, que se muestra en la pantalla P5, y el informe HTML de cada partida
(sección 8.2). Al terminar la sesión junto lo medido, que son las manos jugadas, los aciertos del sistema con
su intervalo, el Brier, el marcador de IA contra rival, las latencias por etapa y las órdenes corregidas, en
un JSON dentro de results/sessions y en un informe HTML autocontenido que el jugador puede abrir con un botón.

Lo hago así porque la guía de entrega pide recoger todo lo medible, y cada partida con amigos es parte del
dataset de E6. El informe HTML no necesita internet ni librerías, ya que todo el CSS va dentro, así que se
puede enseñar o adjuntar tal cual. Los intervalos son bayesianos, de tipo Beta con 1 más aciertos y 1 más
fallos, y con pocas manos el intervalo sale ancho, que es exactamente lo honesto, por ejemplo cuando se dice
que acierta 7 de 11 con un intervalo del 40 al 80 %.
"""

from __future__ import annotations

import html
import json
import time
from pathlib import Path
from typing import Any

from scipy.stats import beta


def intervalo_beta(aciertos: int, n: int, nivel: float = 0.95) -> tuple[float, float]:
    """Calculo el intervalo creíble Beta de la tasa de acierto, con 1 más aciertos y 1 más fallos."""
    lo, hi = beta.interval(nivel, 1 + aciertos, 1 + (n - aciertos))
    return float(lo), float(hi)


def escribir_resumen(carpeta: Path, resumen: dict[str, Any]) -> tuple[Path, Path]:
    """Escribo los archivos de fecha en JSON y en HTML dentro de la carpeta indicada y devuelvo las dos rutas.
    """
    carpeta.mkdir(parents=True, exist_ok=True)
    base = time.strftime("%Y%m%d_%H%M%S")
    ruta_json, ruta_html = carpeta / f"{base}.json", carpeta / f"{base}.html"
    ruta_json.write_text(json.dumps(resumen, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    ruta_html.write_text(informe_html(resumen), encoding="utf-8")
    return ruta_json, ruta_html


def _tabla(filas: list[tuple[str, str]]) -> str:
    cuerpo = "".join(f"<tr><th>{html.escape(a)}</th><td>{html.escape(b)}</td></tr>" for a, b in filas)
    return f"<table>{cuerpo}</table>"


def informe_html(r: dict[str, Any]) -> str:
    """Genero el informe autocontenido de una sesión."""
    aud = r.get("auditoria", {})
    filas_sistema = [
        ("Manos jugadas", str(r.get("manos", 0))),
        ("Eventos auditados", str(aud.get("n", 0))),
        ("Aciertos del sistema", f"{aud.get('aciertos', 0)} de {aud.get('n', 0)}"),
        ("Precisión", f"{aud['precision']:.0%}" if aud.get("precision") is not None else "sin datos"),
        ("Brier", f"{aud['brier']:.3f}" if aud.get("brier") is not None else "sin datos"),
    ]
    if aud.get("n"):
        lo, hi = intervalo_beta(aud["aciertos"], aud["n"])
        filas_sistema.append(("Intervalo creíble 95 %", f"{lo:.0%} – {hi:.0%}"))
    m = r.get("marcador", {})
    filas_marcador = [("Casos comparados", str(m.get("n", 0))), ("Aciertos del rival", str(m.get("humano_aciertos", 0))),
                      ("Aciertos del sistema", str(m.get("sistema_aciertos", 0))),
                      ("McNemar exacto (p)", f"{m['mcnemar_p']:.3f}" if m.get("mcnemar_p") is not None else "sin casos discordantes")]
    lat = r.get("latencias", {})
    filas_lat = "".join(f"<tr><th>{html.escape(e)}</th><td>{v['p50']:.1f}</td><td>{v['p95']:.1f}</td><td>{v['max']:.1f}</td></tr>"
                        for e, v in sorted(lat.items()))
    jugadores = "".join(f"<li>{html.escape(str(j))}</li>" for j in r.get("jugadores", []))
    return f"""<!doctype html><html lang="es"><meta charset="utf-8"><title>Informe de sesión BluffJack-AI</title>
<style>body{{font:16px/1.5 system-ui,sans-serif;max-width:46rem;margin:2rem auto;padding:0 1rem;color:#1b2a22}}
h1{{font-size:1.5rem}}h2{{font-size:1.1rem;margin-top:1.6rem}}table{{border-collapse:collapse;width:100%}}
th,td{{border-bottom:1px solid #ccd;padding:.35rem .5rem;text-align:left}}th{{font-weight:600}}
.nota{{background:#eef4ee;padding:.7rem 1rem;border-radius:.4rem}}</style>
<h1>Informe de sesión · BluffJack-AI</h1>
<p class="nota">El sistema <b>no detecta mentiras</b>: estima cuánto se parece cada decisión a las jugadas engañosas anteriores de
esa persona. Con pocas manos los intervalos son anchos; es lo normal y lo honesto.</p>
<h2>Jugadores</h2><ul>{jugadores}</ul>
<h2>Acierto del sistema</h2>{_tabla(filas_sistema)}
<h2>¿Quién lee mejor, la IA o el rival?</h2>{_tabla(filas_marcador)}
<h2>Latencias por etapa (ms)</h2><table><tr><th>Etapa</th><th>p50</th><th>p95</th><th>máx</th></tr>{filas_lat}</table>
<h2>Órdenes corregidas</h2>{_tabla([("Confirmaciones n-best", str(r.get("confirmaciones", 0))), ("Deshacer", str(r.get("deshacer", 0)))])}
</html>"""
