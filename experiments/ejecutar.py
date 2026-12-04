"""Aquí lanzo uno o varios experimentos por su identificador y regenero el informe.

Se usa con python -m experiments.ejecutar E8 para lanzar solo el estudio con usuarios, o con python -m
experiments.ejecutar E3c E6 E5 para lanzar varios en ese orden. También se pueden pasar parámetros con la
forma --clave=valor, por ejemplo python -m experiments.ejecutar E5 --carpeta=data/D2_fichas
"--solo=[empuje_fichas]".

Busco el módulo cuyo nombre empieza por el identificador en minúsculas, de modo que E8 lleva a e8_usability,
lo ejecuto, y cada ejecución crea su carpeta nueva en results/ sin sobrescribir nada, y al final regenero
results/INDEX.md y results/report.html. Lo hago así porque los módulos de experimentos no tienen punto de
entrada propio, y run_all repite todos, y E1 tarda un buen rato, así que esto evita repetirlos cuando solo ha
cambiado un dato.
"""

from __future__ import annotations

import importlib
import pkgutil
import sys

import experiments


def _parametros(args: list[str]) -> dict:
    """Los argumentos --clave=valor se pasan como parámetros a cada experimento, y el valor se lee como YAML,
    por ejemplo --solo=[empuje_fichas].
    """
    import yaml

    return {a[2:].split("=", 1)[0]: yaml.safe_load(a.split("=", 1)[1]) for a in args if a.startswith("--") and "=" in a}


def main(ids: list[str]) -> int:
    extra = _parametros(ids)
    ids = [i for i in ids if not i.startswith("--")]
    modulos = {m.name: m.name for m in pkgutil.iter_modules(experiments.__path__)}
    for ident in ids:
        candidatos = [n for n in modulos if n.startswith(ident.lower() + "_")]
        if not candidatos:
            print(f"No existe el experimento {ident}. Disponibles: " + ", ".join(sorted(n.split("_")[0].upper() for n in modulos
                                                                                if n[0] == "e" and n[1].isdigit())))
            return 1
        carpeta = importlib.import_module(f"experiments.{candidatos[0]}").ejecutar(**extra)
        print(f"→ {carpeta}\n")
    from experiments.report import generar

    generar()
    return 0


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit("Indica qué experimento(s) lanzar, por ejemplo: python -m experiments.ejecutar E8")
    sys.exit(main(sys.argv[1:]))

