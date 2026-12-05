import argparse
from pathlib import Path
from threading import Thread
import webbrowser

from aiohttp import web

from .servidor import create_app


def main() -> None:
    parser = argparse.ArgumentParser(description="Afinador de instrumentos y registro experimental local.")
    parser.add_argument("--puerto", type=int, default=8765, help="puerto local, por defecto 8765")
    parser.add_argument("--base", type=Path, default=Path("datos/experimento.sqlite3"), help="archivo SQLite del experimento")
    parser.add_argument("--abrir", action="store_true", help="abre el afinador en el navegador predeterminado")
    args = parser.parse_args()
    if not 1024 <= args.puerto <= 65535:
        parser.error("El puerto debe estar entre 1024 y 65535.")
    url = f"http://localhost:{args.puerto}"

    def announce(_):
        print(f"Afinador disponible en {url}\nCtrl+C para detener el servidor.", flush=True)
        if args.abrir:
            Thread(target=webbrowser.open, args=(url,), daemon=True).start()

    web.run_app(create_app(args.base), host="127.0.0.1", port=args.puerto, print=announce)


if __name__ == "__main__":
    main()
