"""Aquí compruebo que las 12 manos de guion_partidas.py se pueden jugar en la aplicación con el orden y las
frases del guion. Juego las 12 manos por teclado contra la aplicación arrancada, que es la misma ruta que el
navegador, y comparo las etiquetas de farol que calcula el propio juego con las que predice el guion. Es solo
una validación del guion, así que lo que genera, que son sesiones por teclado sin gestos reales, no son datos
de E6 y hay que apartarlo de data/sessions.

Se usa en dos pasos. Primero se arranca python -m bluffjack --profile cpu --no-browser y después se ejecuta
python scripts/validar_guion_partidas.py.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "scripts"))

from guion_partidas import MANOS, PATRONES, analizar  # noqa: E402
from prueba_en_directo import Cliente  # noqa: E402

TECLAS_VALOR = {"A": "a", "10": "0", "J": "j", "Q": "q", "K": "k", **{str(i): str(i) for i in range(2, 10)}}
TECLAS_PALO = {"S": "1", "H": "2", "D": "3", "C": "4"}


def teclas_frase(frase: str) -> list[str]:
    return {"apuesto veinte": ["a", "2", "0", "Enter"], "subo a cincuenta": ["r", "5", "0", "Enter"], "igual": ["c"], "paso": ["k"],
            "me planto": ["s"], "pido carta": ["h"]}[frase]


def teclas_carta(c: str) -> list[str]:
    return ["v", TECLAS_VALOR[c[:-1]], TECLAS_PALO[c[-1]]]


async def main(url: str) -> int:
    import websockets

    filas_previstas = {f["n"]: f for f in analizar()}
    previstas = filas_previstas
    fallos = 0
    async with websockets.connect(url, max_size=None) as ws:
        c = Cliente(ws)
        veredictos: list[dict] = []

        async def escuchar() -> None:
            async for bruto in ws:
                m = json.loads(bruto)
                c.mensajes.append(m)
                if m.get("type") in ("hello", "state"):
                    c.estado = m["state"]
                    if m.get("veredicto"):
                        veredictos.append(m["veredicto"])
                elif m.get("type") == "rejected":
                    m["teclas_previas"] = list(getattr(c, "bitacora", []))[-4:]
                    c.rechazos.append(m)

        tarea = asyncio.create_task(escuchar())
        try:
            await asyncio.sleep(1.0)
            await c.esperar_fase({"ENTRADA"}, 60, "arranque")
            await c.enviar(type="seat_setup", seat=1, nombre="G1", nivel="novato", recordar=False, sin_biometria=False)
            await c.enviar(type="seat_setup", seat=2, nombre="G2", nivel="novato", recordar=False, sin_biometria=False)
            await c.esperar_fase({"CALIBRACION"}, 15, "altas")
            await asyncio.sleep(1.0)
            await c.enviar(type="click", action="calibrado")
            await c.esperar_fase({"GESTOS", "REPARTO"}, 20, "calibración")
            # la comprobación de gestos es opcional, así que la salto
            if c.fase == "GESTOS":
                await c.enviar(type="click", action="listo")
                await c.esperar_fase({"REPARTO"}, 10, "comprobación de gestos")
            for n, abre, patron, c1, c2 in MANOS[: int(os.environ.get("VALIDAR_MANOS", "12"))]:
                fase_previa = len(c.rechazos)
                await c.esperar_fase({"REPARTO"}, 20, f"mano {n}: reparto")
                await c.tecla(" ")
                await c.esperar_fase({"APUESTAS"}, 20, f"mano {n}: ventana")
                otro = 2 if abre == 1 else 1
                d_abre, d_resp, d_final = PATRONES[patron]
                for frase in [d_abre, d_resp] + ([d_final] if d_final else []):
                    await c.teclas(teclas_frase(frase))
                    await asyncio.sleep(0.5)
                await c.esperar_fase({"PEDIR"}, 10, f"mano {n}: fin de apuestas")
                for s in (abre, otro):                                         # en pedir carta va primero el que abrió
                    await c.teclas(teclas_frase("pido carta"))
                    await c.esperar_fase({"ENSEÑAR"}, 15, f"mano {n}: asiento {s} pide")
                    await c.teclas(teclas_carta((c1 if s == 1 else c2)[1]))
                    await c.esperar_fase({"PEDIR"}, 8, f"mano {n}: asiento {s} enseña la robada")
                for _ in range(4):
                    if c.fase == "SHOWDOWN":
                        break
                    await c.teclas(teclas_frase("me planto"))
                    await asyncio.sleep(0.5)
                    if c.fase == "APUESTAS_2":
                        break
                await c.esperar_fase({"APUESTAS_2"}, 10, f"mano {n}: plantarse")
                for frase in [fr for _, fr in filas_previstas[n]["ronda2"]]:                # segunda ronda de apuestas
                    await c.teclas(teclas_frase(frase))
                    await asyncio.sleep(0.5)
                await c.esperar_fase({"SHOWDOWN"}, 10, f"mano {n}: segunda ronda")
                await c.teclas(teclas_carta(c1[0]))
                await asyncio.sleep(0.6)
                await c.teclas(teclas_carta(c2[0]))
                await c.esperar_fase({"AUDITORIA", "REVISION"}, 15, f"mano {n}: showdown")
                await asyncio.sleep(1.0)
                ev = (veredictos[-1] or {}).get("eventos", []) if veredictos else []
                obtenidas = [(e["seat"], e["accion"], e["etiqueta"]) for e in ev if e.get("accion") in ("apostar", "subir", "igualar", "pasar", "plantarse")]
                esperadas = [e for _, _, e in previstas[n]["etiquetas"]]
                if esperadas != [e for _, _, e in obtenidas]:
                    fallos += 1
                    print(f"      ¡las etiquetas del juego {[e for _, _, e in obtenidas]} no coinciden con las del guion {esperadas}!")
                n_rech = len(c.rechazos) - fase_previa
                print(f"  mano {n:>2}: fase {c.fase:<9} ganadores {c.estado.get('ganadores')} sumas {c.estado.get('sumas_finales')} "
                      f"etiquetas del juego {[e for _, _, e in obtenidas]} · rechazos {n_rech}")
                if n_rech:
                    fallos += 1
                    print("      rechazos:", [(r.get("orden"), r["motivo"][:40]) for r in c.rechazos[fase_previa:]])
                    print("      teclas justo antes (instante, tecla, fase que veía el script):", c.rechazos[fase_previa]["teclas_previas"])
                if c.fase == "AUDITORIA":
                    await c.tecla(" ")
                    await asyncio.sleep(0.6)
                await c.esperar_fase({"REVISION", "REPARTO"}, 15, f"mano {n}: revisión")
                if c.fase == "REVISION":
                    await c.tecla(" ")
                    await asyncio.sleep(1.0)
            print("\n12 manos jugadas." if not fallos else f"\n{fallos} manos con rechazos.")
            await c.enviar(type="click", action="terminar")
            await asyncio.sleep(2.0)
        except Exception as exc:  # noqa: BLE001
            fallos += 1
            print(f"\nFALLO: {type(exc).__name__}: {exc}  (fase {c.fase}; últimos rechazos: {[r['motivo'] for r in c.rechazos[-3:]]})")
        finally:
            tarea.cancel()
    return 1 if fallos else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main("ws://127.0.0.1:8765/ws")))
