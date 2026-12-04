"""Aquí está el punto de entrada, de modo que python -m bluffjack arranca el servidor y abre el navegador. Leo
los argumentos de la línea de comandos, cargo la configuración aplicando el perfil y las sobrescrituras,
construyo la aplicación, levanto el servidor web y abro el navegador a pantalla completa en la mesa de juego.

Lo hago así porque la línea de comandos solo sobrescribe unas pocas claves de settings.yaml, que son el
perfil, la fuente de vídeo, el archivo, la repetición y el puerto, mientras que el resto de la configuración
vive en el YAML, fuera del código. Además capturo Ctrl+C para cerrar en orden, de forma que paro la cámara, el
micrófono y guardo el registro de la sesión, y nada se queda a medias.
"""

from __future__ import annotations

import argparse
import logging
import threading
import time
import webbrowser

from bluffjack.config import cargar_config


def _argumentos() -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="bluffjack", description="BluffJack-AI: crupier virtual multimodal.")
    p.add_argument("--profile", choices=["full", "light", "cpu"], help="perfil de ejecución (por defecto el de settings.yaml)")
    p.add_argument("--source", choices=["phone_usb", "webcam", "file", "replay"], help="fuente de vídeo")
    p.add_argument("--file", help="vídeo a reproducir si --source file")
    p.add_argument("--replay", help="registro .jsonl a reproducir si --source replay")
    p.add_argument("--port", type=int, help="puerto del servidor local")
    p.add_argument("--voz-hablante", action="store_true",
                   help="activa el embedding de voz (ECAPA) para atribuir quién habla, también con --profile cpu (lo necesita E3c)")
    p.add_argument("--no-browser", action="store_true", help="no abrir el navegador automáticamente")
    p.add_argument("--verbose", "-v", action="store_true", help="más mensajes en el log")
    return p.parse_args()


def main() -> None:
    args = _argumentos()
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s", datefmt="%H:%M:%S")
    # Solo sobrescribo lo que el usuario pidió explícitamente.
    cambios: dict = {}
    if args.source:
        cambios.setdefault("capture", {})["source"] = args.source
    if args.file:
        cambios.setdefault("capture", {})["file"] = args.file
    if args.replay:
        cambios.setdefault("capture", {})["replay"] = args.replay
    if args.port:
        cambios.setdefault("server", {})["port"] = args.port
    if args.voz_hablante:
        cambios.setdefault("audio", {})["speaker_voice"] = True
    config, hash_config = cargar_config(args.profile, sobrescribir=cambios)

    # Importo aquí, y no arriba, para que --help funcione al instante sin cargar FastAPI ni OpenCV.
    import uvicorn

    from bluffjack.app import Aplicacion
    from bluffjack.web.server import crear_servidor

    app = Aplicacion(config, hash_config)
    servidor = crear_servidor(app)
    host, puerto = config["server"]["host"], config["server"]["port"]
    url = f"http://{host}:{puerto}/"
    if not args.no_browser:
        # Abro el navegador unos segundos después, cuando el servidor ya está escuchando.
        threading.Thread(target=lambda: (time.sleep(2.5), webbrowser.open(url)), daemon=True).start()
    logging.getLogger(__name__).info("BluffJack-AI en %s (perfil %s, fuente %s)", url, config["profile"],
                                     config["capture"]["source"])
    try:
        uvicorn.run(servidor, host=host, port=puerto, log_level="warning")
    except KeyboardInterrupt:
        logging.getLogger(__name__).info("Cerrando en orden…")


if __name__ == "__main__":
    main()
