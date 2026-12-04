"""Aquí repito todos los experimentos en orden y regenero el informe, con python -m experiments.run_all.
Ejecuto de E1 a E9 uno tras otro. Los que todavía no tienen datos o modelos se saltan y lo dicen, y quedan
como skipped con su motivo, y los que fallan quedan como failed con su traza. Al final regenero
results/INDEX.md y results/report.html.

Lo hago así porque un único comando reproduce todo lo medible. Que un experimento no pueda correr no debe
impedir que los demás se ejecuten ni esconder el hecho, y por eso el informe lo lista.
"""

from __future__ import annotations

import importlib
import sys
import time

ORDEN = ["e1_rppg_ubfc", "e2_latency", "e3_asr", "e3c_speaker", "e4_arousal", "e5_gestures", "e6_bluff", "e7_faults",
         "e8_usability", "e9_narrator"]


def main() -> None:
    t0 = time.time()
    resumen: list[tuple[str, str]] = []
    for nombre in ORDEN:
        try:
            modulo = importlib.import_module(f"experiments.{nombre}")
            carpeta = modulo.ejecutar()
            estado = (carpeta / "status.txt").read_text(encoding="utf-8").splitlines()[0]
        # un experimento roto no debe parar el resto
        except Exception as exc:  # noqa: BLE001
            estado = f"error al importar/lanzar: {exc}"
        resumen.append((nombre, estado))
    from experiments.report import generar

    generar()
    print("\n=== Resumen ===")
    for nombre, estado in resumen:
        print(f"{nombre:16s} {estado}")
    print(f"Tiempo total: {time.time() - t0:.1f} s")
    sys.exit(0)


if __name__ == "__main__":
    main()
