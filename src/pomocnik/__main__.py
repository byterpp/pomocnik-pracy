"""Starts the program and opens it in the browser: python -m pomocnik"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import threading
import urllib.request
import webbrowser
from logging.handlers import RotatingFileHandler
from pathlib import Path

from .app import App
from .store import Store
from .web import Server

ROOT = Path(__file__).resolve().parents[2]


def main() -> int:
    p = argparse.ArgumentParser(prog="pomocnik", description="Pomocnik do szukania pracy")
    p.add_argument("--data", type=Path, default=ROOT / "dane", help="folder z zapisanymi ogłoszeniami")
    p.add_argument("--port", type=int, default=8770)
    p.add_argument("--no-browser", action="store_true")
    args = p.parse_args()
    url = f"http://127.0.0.1:{args.port}/"

    args.data.mkdir(parents=True, exist_ok=True)
    handlers: list[logging.Handler] = [
        RotatingFileHandler(args.data / "log.txt", maxBytes=500_000, backupCount=1, encoding="utf-8")]
    if sys.stderr:  # there is none under pythonw
        handlers.append(logging.StreamHandler())
    logging.basicConfig(level=logging.WARNING, handlers=handlers, format="%(asctime)s %(levelname)s %(message)s")

    if not _already_running(url):
        store = Store(args.data / "pomocnik.sqlite")
        app = App(store)
        try:
            server = Server(args.port, app)
        except OSError:
            logging.error("Port %s jest zajęty przez inny program. Wybierz inny: --port 8771", args.port)
            return 1
        app.on_quit = lambda: threading.Thread(target=server.shutdown).start()
        if not args.no_browser:
            webbrowser.open(url)  # the port is already open; the browser waits the moment until the server answers
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            server.server_close()
            store.close()
    elif not args.no_browser:
        webbrowser.open(url)
    return 0


def _already_running(url: str) -> bool:
    try:
        with urllib.request.urlopen(url + "api/state", timeout=5) as r:
            return "lacking" in json.load(r)
    except (OSError, ValueError):
        return False


if __name__ == "__main__":
    sys.exit(main())
