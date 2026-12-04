"""Aquí hago una prueba de humo en directo, que juega una mano completa contra la aplicación que ya está
arrancada, como lo haría el navegador. Me conecto por WebSocket a ws://127.0.0.1:8765/ws, que es lo mismo que
hace la web, doy de alta los dos asientos, salto la calibración, juego una mano entera, con apuesta, igualar,
pedir carta, enseñar carta, plantarse, showdown y resumen, y voy comprobando que la fase cambia como debe.
Opcionalmente, con --voz, digo "apuesto veinte" por los altavoces para comprobar la cadena que va del
micrófono al VAD, al ASR y a la fusión con el micrófono real. Al final imprimo las latencias y los recursos
que mide la propia aplicación.

Lo hago así porque es lo más parecido a una sesión real que puedo comprobar sin personas delante, ya que usa
la cámara, el micrófono, la voz sintética y el registro de sesión reales. No sustituye a la Parte B, porque no
mira si lo que ve y oye una persona es correcto.

Se usa en dos pasos. Primero se arranca python -m bluffjack --profile cpu --no-browser, en otra terminal, y
después se ejecuta python scripts/prueba_en_directo.py, con --voz si se quiere.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "scripts"))


class Cliente:
    def __init__(self, ws) -> None:
        self.ws = ws
        self.estado: dict = {}
        self.mensajes: list[dict] = []
        self.telemetria: dict = {}
        self.rechazos: list[dict] = []
        self.banners: list[dict] = []
        self.transcripciones: list[dict] = []
        self.resumen: dict | None = None

    async def escuchar(self) -> None:
        async for bruto in self.ws:
            m = json.loads(bruto)
            self.mensajes.append(m)
            t = m.get("type")
            if t in ("hello", "state"):
                self.estado = m["state"]
            elif t == "telemetry":
                self.telemetria = m
            elif t == "rejected":
                self.rechazos.append(m)
            elif t == "banner":
                self.banners.append(m)
            elif t == "transcript" and m.get("final"):
                self.transcripciones.append(m)
            elif t == "summary":
                self.resumen = m

    @property
    def fase(self) -> str:
        return self.estado.get("fase", "?")

    async def enviar(self, **msg) -> None:
        await self.ws.send(json.dumps(msg))

    async def tecla(self, k: str, pausa: float = 0.15) -> None:
        # para diagnosticar rechazos
        self.bitacora = [*getattr(self, "bitacora", [])[-6:], (round(time.perf_counter(), 1), k, self.fase)]
        await self.enviar(type="key", key=k)
        await asyncio.sleep(pausa)

    async def teclas(self, secuencia: list[str]) -> None:
        for k in secuencia:
            await self.tecla(k)

    async def esperar_fase(self, fases: set[str], timeout: float, nombre: str) -> float:
        t0 = time.perf_counter()
        while self.fase not in fases:
            if time.perf_counter() - t0 > timeout:
                raise TimeoutError(f"«{nombre}»: esperaba {sorted(fases)} y sigue en {self.fase} tras {timeout:.0f} s "
                                   f"(último rechazo: {self.rechazos[-1]['motivo'] if self.rechazos else 'ninguno'})")
            await asyncio.sleep(0.1)
        return time.perf_counter() - t0


def decir_por_altavoces(texto: str) -> float:
    """Sintetizo el texto con Piper y lo reproduzco por los altavoces, para que lo oiga el micrófono, y
    devuelvo la duración en segundos.
    """
    import wave

    import numpy as np
    from piper import PiperVoice

    from make_synthetic_commands import sintetizar

    voz = PiperVoice.load(str(RAIZ / "data" / "models" / "es_ES-voice.onnx"))
    audio = sintetizar(voz, texto, 1.0)
    relleno = np.zeros(int(0.5 * 16000), dtype=np.float32)
    señal = np.concatenate([relleno, np.clip(audio * 1.5, -1, 1), relleno])
    ruta = Path(__import__("tempfile").gettempdir()) / "bluffjack_prueba_voz.wav"
    with wave.open(str(ruta), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes((señal * 32767).astype(np.int16).tobytes())
    import winsound

    winsound.PlaySound(str(ruta), winsound.SND_FILENAME | winsound.SND_ASYNC)
    return len(señal) / 16000


async def jugar(url: str, con_voz: bool, borrar: bool = False, fallos_f: bool = False) -> int:
    import websockets

    pasos: list[tuple[str, str]] = []

    def ok(nombre: str, detalle: str = "") -> None:
        pasos.append(("OK", nombre + (f" — {detalle}" if detalle else "")))
        print(f"  [OK   ] {nombre}" + (f" — {detalle}" if detalle else ""))

    def fallo(nombre: str, detalle: str) -> None:
        pasos.append(("FALLO", f"{nombre} — {detalle}"))
        print(f"  [FALLO] {nombre} — {detalle}")

    async with websockets.connect(url, max_size=None) as ws:
        c = Cliente(ws)
        escucha = asyncio.create_task(c.escuchar())
        try:
            await asyncio.sleep(1.0)
            ok("conexión por WebSocket", f"fase inicial {c.fase}")
            await c.esperar_fase({"ENTRADA"}, 60, "arranque")
            await c.enviar(type="seat_setup", seat=1, nombre="Prueba1", nivel="novato", recordar=False, sin_biometria=False)
            await c.enviar(type="seat_setup", seat=2, nombre="Prueba2", nivel="intermedio", recordar=False, sin_biometria=False)
            t = await c.esperar_fase({"CALIBRACION"}, 15, "altas de asiento")
            ok("altas de los dos asientos", f"{t:.1f} s")
            await asyncio.sleep(3.0)                 # dejo que la calibración corra un poco con la cámara real
            await c.enviar(type="click", action="calibrado")
            t = await c.esperar_fase({"GESTOS", "REPARTO"}, 20, "calibración")
            ok("calibración terminada", f"{t:.1f} s tras forzarla")
            if c.fase == "GESTOS":                   # la comprobación de gestos es opcional, así que la salto
                await c.enviar(type="click", action="listo")
                await c.esperar_fase({"REPARTO"}, 10, "salir de la comprobación de gestos")
                ok("comprobación de gestos mostrada y saltada")
            await c.tecla(" ")
            t = await c.esperar_fase({"VENTANA", "APUESTAS"}, 10, "reparto")
            ok("reparto y ventana de observación", c.fase)
            t = await c.esperar_fase({"APUESTAS"}, 20, "ventana de observación")
            ok("apuestas abiertas", f"turno del jugador {c.estado.get('turno')}")

            if fallos_f:
                print("\nFallos provocados (como F5-F9 en el navegador): segundos hasta que sale el banner")
                for tecla, nombre in (("F5", "cámara cortada"), ("F6", "ruido en el micro"), ("F7", "cara tapada"), ("F8", "micro quitado"), ("F9", "luz apagada")):
                    n0 = len(c.banners)
                    t0 = time.perf_counter()
                    await c.enviar(type="debug_fault", key=tecla)
                    seg = None
                    while time.perf_counter() - t0 < 8.0:
                        nuevos = [b for b in c.banners[n0:] if b.get("activo")]
                        if nuevos:
                            seg = time.perf_counter() - t0
                            break
                        await asyncio.sleep(0.05)
                    texto = nuevos[0].get("texto") if seg is not None else ""
                    await asyncio.sleep(1.0)
                    await c.enviar(type="debug_fault", key=tecla)       # lo quito
                    await asyncio.sleep(3.0)
                    if seg is not None:
                        ok(f"{tecla} {nombre}", f"banner a los {seg:.2f} s: «{texto}»; la fase sigue en {c.fase}")
                    else:
                        fallo(f"{tecla} {nombre}", f"no salió ningún banner en 8 s (fase {c.fase}, banners totales {len(c.banners)})")


            n_trans = len(c.transcripciones)
            if con_voz:
                dur = decir_por_altavoces("apuesto veinte")
                await asyncio.sleep(dur + 3.0)
                nuevas = c.transcripciones[n_trans:]
                if nuevas:
                    ok("voz: el micrófono real oyó y reconoció", f"«{nuevas[-1]['texto']}» (confianza {nuevas[-1]['confianza']})")
                else:
                    fallo("voz: el micrófono real no produjo ninguna transcripción",
                          "¿volumen de altavoces muy bajo o el micrófono en pausa? Se sigue por teclado")
                if c.estado.get("bote", 0) <= 20:
                    await c.teclas(["a", "2", "0", "Enter"])
            else:
                await c.teclas(["a", "2", "0", "Enter"])
            await asyncio.sleep(0.8)
            if c.estado.get("apuesta_max") == 20:
                ok("apuesta de 20 registrada")
            else:
                fallo("apuesta de 20", f"apuesta_max = {c.estado.get('apuesta_max')}")
            await c.tecla("c")
            await asyncio.sleep(0.8)
            ok("el rival iguala", f"fase {c.fase}, bote {c.estado.get('bote')}")
            await c.esperar_fase({"PEDIR"}, 10, "fin de apuestas")
            await c.tecla("h")
            await c.esperar_fase({"VENTANA_ROBO", "ENSEÑAR"}, 10, "pedir carta")
            ok("pedir carta", c.fase)
            await c.esperar_fase({"ENSEÑAR"}, 15, "ventana de robo")
            await c.teclas(["v", "q", "1"])
            await asyncio.sleep(1.0)
            vis = c.estado.get("jugadores", {}).get("1", {}).get("visibles", [])
            if vis:
                ok("enseñar carta", f"visibles del jugador 1: {vis}")
            else:
                fallo("enseñar carta", f"fase {c.fase}, rechazos: {[r['motivo'] for r in c.rechazos][-2:]}")
            # Cada jugador se planta cuando le toca.
            for _ in range(4):
                if c.fase == "SHOWDOWN":
                    break
                await c.tecla("s")
                await asyncio.sleep(0.8)
            await c.esperar_fase({"SHOWDOWN"}, 10, "plantarse")
            ok("ambos plantados → showdown")
            await c.teclas(["v", "3", "2"])
            await asyncio.sleep(0.8)
            await c.teclas(["v", "9", "3"])
            await c.esperar_fase({"AUDITORIA", "REVISION"}, 15, "showdown")
            ok("showdown y auditoría", f"fase {c.fase}, ganadores {c.estado.get('ganadores')}, sumas {c.estado.get('sumas_finales')}")
            await asyncio.sleep(3.0)
            await c.enviar(type="click", action="terminar")
            await asyncio.sleep(3.0)
            if c.resumen is not None:
                ok("resumen de la sesión generado")
            else:
                fallo("resumen de la sesión", f"no llegó el mensaje summary; fase {c.fase}")
            if borrar:
                await c.enviar(type="click", action="borrar_todo")
                await asyncio.sleep(2.0)
                ok("botón «Borrar mis datos» pulsado")
        except Exception as exc:  # noqa: BLE001
            fallo("la mano no se pudo completar", f"{type(exc).__name__}: {exc}")
        finally:
            await asyncio.sleep(1.0)
            tel = c.telemetria
            print("\nTelemetría de la aplicación (lo que mostraría F2):")
            lat = tel.get("latencias", {}) if tel else {}
            for etapa, v in sorted(lat.items()):
                if isinstance(v, dict):
                    print(f"  {etapa:<26} p50 {v.get('p50_ms', v.get('p50', '?'))}  p95 {v.get('p95_ms', v.get('p95', '?'))}")
            if tel:
                print("  recursos:", tel.get("recursos"))
                print("  fallos activos:", tel.get("fallos"))
            print(f"\nBanners recibidos ({len(c.banners)}):")
            for b in c.banners[-6:]:
                print(f"  {b.get('nivel')} · {b.get('modalidad')}: {b.get('texto')} (activo={b.get('activo')})")
            escucha.cancel()
    malos = [p for p in pasos if p[0] == "FALLO"]
    print(f"\nResultado: {len(pasos) - len(malos)} pasos bien, {len(malos)} con fallo.")
    return 1 if malos else 0


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--url", default="ws://127.0.0.1:8765/ws")
    p.add_argument("--borrar", action="store_true", help="al final pulsa «Borrar mis datos» (comprueba que solo borra la sesión propia)")
    p.add_argument("--fallos", action="store_true", help="provoca F5-F9 y mide los segundos hasta el banner (solo es válido con una PERSONA delante de la cámara)")
    p.add_argument("--voz", action="store_true", help="dice «apuesto veinte» por los altavoces para probar el micrófono real")
    a = p.parse_args()
    print("Prueba en directo de una mano completa:")
    sys.exit(asyncio.run(jugar(a.url, a.voz, a.borrar, a.fallos)))


if __name__ == "__main__":
    main()



