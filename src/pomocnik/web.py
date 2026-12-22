"""A small local HTTP server. Other websites open in the browser must not reach it."""

from __future__ import annotations

import json
import logging
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .app import App, Problem
from .store import StoreError

log = logging.getLogger(__name__)
CSP = ("default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; "
       "base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
HOSTS = {"127.0.0.1", "localhost"}
BODY_LIMIT = 1_000_000


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False  # on Windows True would let two copies share the port

    def __init__(self, port: int, app: App):
        super().__init__(("127.0.0.1", port), Handler)
        self.app = app


class Handler(BaseHTTPRequestHandler):
    server: Server
    protocol_version = "HTTP/1.1"
    timeout = 30

    def do_GET(self):
        self._answer(self._get)

    def do_POST(self):
        self._answer(self._post)

    def _answer(self, work) -> None:
        try:
            host = self.headers.get("Host", "").rsplit(":", 1)[0]
            site = self.headers.get("Sec-Fetch-Site", "none")
            if host not in HOSTS or (site not in ("same-origin", "none") and self.path != "/"):
                self.close_connection = True
                return self._json({"error": "niedozwolone żądanie"}, 403)
            work()
        except (Problem, StoreError) as e:
            self._json({"error": str(e)}, 400)
        except LookupError:
            self._json({"error": "nie ma takiej strony"}, 404)
        except ConnectionError:
            self.close_connection = True
        except Exception:
            log.exception("%s %s", self.command, self.path)
            self._json({"error": "coś poszło nie tak. Szczegóły są w pliku dane/log.txt"}, 500)

    def _get(self) -> None:
        app = self.server.app
        if self.path == "/":
            page = (Path(__file__).parent / "static" / "index.html").read_bytes()
            self._send(page, "text/html; charset=utf-8")
        elif self.path == "/api/state":
            self._json(app.state())
        elif m := re.fullmatch(r"/api/jobs/(\d{1,9})", self.path):
            self._json(app.show(int(m[1])))
        elif m := re.fullmatch(r"/api/jobs/(\d{1,9})/przypomnienie\.ics", self.path):
            self._send(app.calendar(int(m[1])).encode(), "text/calendar; charset=utf-8",
                       {"Content-Disposition": 'attachment; filename="przypomnienie.ics"'})
        else:
            raise LookupError

    def _post(self) -> None:
        length = self.headers.get("Content-Length", "")
        if self.headers.get("Content-Type") != "application/json" or not length.isdigit() or int(length) > BODY_LIMIT:
            self.close_connection = True
            return self._json({"error": "niedozwolone żądanie"}, 403)
        try:
            body = json.loads(self.rfile.read(int(length)))
        except ValueError:
            body = None
        if not isinstance(body, dict) or not self.path.startswith("/api/"):
            raise LookupError
        self._json(self.server.app.post(self.path.removeprefix("/api/"), body))

    def _json(self, data: dict, status: int = 200) -> None:
        self._send(json.dumps(data, ensure_ascii=False).encode(), "application/json; charset=utf-8", status=status)

    def _send(self, data: bytes, kind: str, headers: dict | None = None, status: int = 200) -> None:
        self.send_response(status)
        for name, value in {"Content-Type": kind, "Content-Length": str(len(data)), "Cache-Control": "no-store",
                            "Content-Security-Policy": CSP, "X-Content-Type-Options": "nosniff",
                            "Referrer-Policy": "no-referrer", **(headers or {})}.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args) -> None:  # no list of visited addresses
        pass
