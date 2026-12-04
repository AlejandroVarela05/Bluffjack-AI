"""Aquí tengo el ejecutor de experimentos, que es el decorador @experiment("E3") (sección 9.6). Cada
experimento se ejecuta dentro de una carpeta nueva results/<id>/<fecha>_<commit>/ en la que guardo varias
cosas. Guardo la configuración y la semilla, las versiones de Python y de las librerías en env.txt, todo lo
que sale por terminal duplicado en log.txt, las métricas con sus intervalos en metrics.json, las tablas en CSV
y Markdown, las figuras en PNG a 300 dpi y en SVG, y el estado final en status.txt, que es ok, failed o
skipped, con el motivo.

Lo hago así por varios motivos. Nunca se sobrescribe nada, tampoco las ejecuciones que fallan, ya que la guía
de entrega pide recoger los entrenamientos fallidos y los modelos descartados, y esa evidencia es materia
prima de la memoria. Si un experimento no tiene datos todavía lanza SinDatos, y queda como skipped con el
motivo claro en lugar de inventarse un número, porque un resultado negativo bien medido puntúa y un número
inventado suspende. Por último, guardar el commit, la semilla y las versiones hace que cualquiera pueda
repetir exactamente la misma ejecución.
"""

from __future__ import annotations

import functools
import json
import platform
import subprocess
import sys
import time
import traceback
from collections.abc import Callable
from dataclasses import dataclass, field
from importlib import metadata
from pathlib import Path
from typing import Any

import numpy as np
import yaml

RAIZ = Path(__file__).resolve().parents[1]
RESULTADOS = RAIZ / "results"
LIBRERIAS = ["numpy", "scipy", "pandas", "scikit-learn", "matplotlib", "torch", "mediapipe", "vosk", "fastapi"]


class SinDatos(Exception):
    """Indico que el experimento no puede ejecutarse porque faltan datos o modelos, y se registra como
    skipped.
    """


def _commit() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=RAIZ, capture_output=True, text=True,
                              check=True, timeout=5).stdout.strip() or "nogit"
    except (subprocess.SubprocessError, FileNotFoundError, OSError):
        return "nogit"


class _Tee:
    """Duplico lo que se imprime, a la terminal y al log.txt."""

    def __init__(self, *destinos: Any) -> None:
        self.destinos = destinos

    def write(self, texto: str) -> int:
        for d in self.destinos:
            d.write(texto)
            d.flush()
        return len(texto)

    def flush(self) -> None:
        for d in self.destinos:
            d.flush()


@dataclass
class Contexto:
    """Aquí guardo lo que recibe cada experimento para guardar sus resultados."""

    id: str
    carpeta: Path
    semilla: int
    parametros: dict[str, Any] = field(default_factory=dict)
    metricas: dict[str, Any] = field(default_factory=dict)

    def rng(self) -> np.random.Generator:
        return np.random.default_rng(self.semilla)

    def metrica(self, nombre: str, valor: float, ic_bajo: float | None = None, ic_alto: float | None = None,
                n: int | None = None) -> None:
        """Guardo una métrica con su intervalo, que son valor, ic_bajo, ic_alto y n."""
        self.metricas[nombre] = {"valor": float(valor), "ic_bajo": ic_bajo, "ic_alto": ic_alto, "n": n}
        print(f"[métrica] {nombre} = {valor:.4g}" + (f" (IC {ic_bajo:.4g}–{ic_alto:.4g})" if ic_bajo is not None else "")
              + (f" n={n}" if n else ""))

    def nota(self, clave: str, texto: str) -> None:
        """Guardo una observación textual, por ejemplo que los datos son sintéticos, que viaja con las
        métricas.
        """
        self.metricas.setdefault("_notas", {})[clave] = texto

    def tabla(self, nombre: str, df: Any) -> None:
        (self.carpeta / "tables").mkdir(exist_ok=True)
        df.to_csv(self.carpeta / "tables" / f"{nombre}.csv", index=False)
        (self.carpeta / "tables" / f"{nombre}.md").write_text(df.to_markdown(index=False) if hasattr(df, "to_markdown")
                                                              and _tiene_tabulate() else df.to_string(index=False), encoding="utf-8")

    def figura(self, nombre: str, fig: Any) -> None:
        (self.carpeta / "figures").mkdir(exist_ok=True)
        fig.savefig(self.carpeta / "figures" / f"{nombre}.png", dpi=300)
        fig.savefig(self.carpeta / "figures" / f"{nombre}.svg")


def _tiene_tabulate() -> bool:
    try:
        import tabulate  # noqa: F401

        return True
    except ImportError:
        return False


def experiment(id_exp: str, semilla: int = 42, parametros: dict[str, Any] | None = None) -> Callable:
    """Es el decorador que convierte una función f(ctx) en un experimento con carpeta, log, config y estado.
    """

    def decorador(funcion: Callable[[Contexto], None]) -> Callable[..., Path]:
        @functools.wraps(funcion)
        def ejecutar(raiz_resultados: Path | None = None, **extra: Any) -> Path:
            base = (raiz_resultados or RESULTADOS) / id_exp
            carpeta = base / f"{time.strftime('%Y-%m-%d_%H%M%S')}_{_commit()}"
            carpeta.mkdir(parents=True, exist_ok=True)
            params = {**(parametros or {}), **extra}
            ctx = Contexto(id_exp, carpeta, semilla, params)
            np.random.seed(semilla)
            (carpeta / "config.yaml").write_text(yaml.safe_dump({"experimento": id_exp, "semilla": semilla, "parametros": params}),
                                                 encoding="utf-8")
            versiones = [f"python {sys.version.split()[0]} ({platform.platform()})"]
            for lib in LIBRERIAS:
                try:
                    versiones.append(f"{lib} {metadata.version(lib)}")
                except metadata.PackageNotFoundError:
                    versiones.append(f"{lib} (no instalada)")
            (carpeta / "env.txt").write_text("\n".join(versiones) + "\n", encoding="utf-8")

            log = open(carpeta / "log.txt", "w", encoding="utf-8")
            viejo = sys.stdout
            sys.stdout = _Tee(viejo, log)
            estado = "ok"
            motivo = ""
            try:
                print(f"=== {id_exp} · {time.strftime('%Y-%m-%d %H:%M:%S')} · semilla {semilla} ===")
                funcion(ctx)
            except SinDatos as exc:
                estado, motivo = "skipped", str(exc)
                print(f"[saltado] {exc}")
            # quiero conservar la traza de cualquier fallo y no ocultarlo
            except Exception:  # noqa: BLE001
                estado, motivo = "failed", traceback.format_exc()
                print(motivo)
            finally:
                sys.stdout = viejo
                log.close()
                (carpeta / "metrics.json").write_text(json.dumps(ctx.metricas, indent=2, ensure_ascii=False), encoding="utf-8")
                (carpeta / "status.txt").write_text(f"{estado}\n{motivo}\n", encoding="utf-8")
            print(f"{id_exp}: {estado}" + (f" — {motivo.splitlines()[0]}" if motivo else ""))
            return carpeta

        ejecutar.id_experimento = id_exp  # type: ignore[attr-defined]
        return ejecutar

    return decorador


def intervalo_bootstrap(valores: np.ndarray, estadistico: Callable[[np.ndarray], float] = np.mean, n: int = 2000,
                        nivel: float = 0.95, semilla: int = 0) -> tuple[float, float]:
    """Calculo el intervalo bootstrap percentil con 2000 remuestreos (sección 18.9)."""
    rng = np.random.default_rng(semilla)
    valores = np.asarray(valores)
    estim = [estadistico(rng.choice(valores, size=len(valores), replace=True)) for _ in range(n)]
    return float(np.percentile(estim, (1 - nivel) / 2 * 100)), float(np.percentile(estim, (1 + nivel) / 2 * 100))
