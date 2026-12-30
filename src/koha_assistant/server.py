"""The page's own small web server, on this computer only.

Any website open in the same browser can send requests to it, so it answers only when the request carries the key that
was put in the address of the page at the start, and only under its own name (that stops DNS rebinding).
"""

from __future__ import annotations

import hmac
import json
import secrets
import threading
import webbrowser
from collections import OrderedDict
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources
from typing import Any

from koha_api import Koha, KohaError

from . import __version__
from .assistant import Assistant
from .proposals import Diary, Proposals
from .settings import Settings, as_dict
from .tools import Table, get_tool

PAGES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
}
HEADERS = {
    "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
    "img-src data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
}
MOST_TEXT = 1000
MOST_TALKS = 20


class App:
    def __init__(self, koha: Koha, settings: Settings, make: Callable[..., Assistant] = Assistant) -> None:
        self.koha, self.settings, self._make = koha, settings, make
        self.diary = Diary()
        self.proposals = Proposals(self.diary)
        self.key = secrets.token_urlsafe(24)
        self._talks: OrderedDict[str, Assistant] = OrderedDict()
        self._lock = threading.Lock()

    def answer(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        match path:
            case "/api/start":
                return {"koha": self.koha.url, "version": __version__, **as_dict(self.settings)}
            case "/api/ask":
                return self.ask(text_of(body, "text", MOST_TEXT), text_of(body, "talk", 100))
            case "/api/run":
                return self.run(body.get("tool"), body.get("arguments"))
            case "/api/card":
                return self.proposals.card(text_of(body, "id", 100))
            case "/api/confirm":
                return {"done": self.proposals.confirm(text_of(body, "id", 100))}
            case "/api/refuse":
                self.proposals.refuse(text_of(body, "id", 100))
                return {}
            case "/api/diary":
                return {"entries": self.diary.read()[::-1]}
        raise KohaError("There is no such page.", status=404)

    def ask(self, text: str, talk: str) -> dict[str, Any]:
        self.diary.write("question", text=text)
        if self.settings.ai == "off":
            return {"answer": "", "shown": [self.run("find_books", {"text": text[:200]})]}
        with self._lock:
            assistant = self._talks.pop(talk, None) or self._make(self.koha, self.settings, self.proposals)
            self._talks[talk] = assistant
            while len(self._talks) > MOST_TALKS:
                self._talks.popitem(last=False)
        return assistant.ask(text)

    def run(self, name: object, arguments: object) -> dict[str, Any]:
        result = get_tool(name)(self.koha, arguments)
        if isinstance(result, Table):
            return {"table": result.for_page()}
        return {"card": self.proposals.card(self.proposals.add(result))}


def text_of(body: dict[str, Any], name: str, most: int) -> str:
    value = body.get(name)
    if not isinstance(value, str) or not value.strip():
        raise KohaError("Nothing was entered.")
    if len(value) > most:
        raise KohaError(f"This is too long: at most {most} characters.")
    return value.strip()


class Handler(BaseHTTPRequestHandler):
    server: Server
    protocol_version = "HTTP/1.1"
    timeout = 60

    def do_GET(self) -> None:
        if not self.own_name():
            return
        name, kind = PAGES.get(self.path.split("?")[0], ("", ""))
        if not name:
            self.reply(404, b"Not found", "text/plain")
            return
        self.reply(200, resources.files(__package__).joinpath("web", name).read_bytes(), kind)

    def do_POST(self) -> None:
        if not self.own_name():
            return
        size = self.headers.get("Content-Length", "")
        if not size.isdigit() or int(size) > 20_000:
            self.close_connection = True
            self.reply_json(413, {"error": "The request is too large."})
            return
        content = self.rfile.read(int(size))
        if not hmac.compare_digest(self.headers.get("X-Key", "").encode(), self.server.app.key.encode()):
            self.reply_json(
                403, {"error": "This page is from an earlier start.", "fix": "Open the address koha-assistant printed."}
            )
            return
        try:
            body = json.loads(content)
            if not isinstance(body, dict):
                raise ValueError
        except ValueError:
            self.reply_json(400, {"error": "The request is not valid."})
            return
        try:
            self.reply_json(200, self.server.app.answer(self.path, body))
        except KohaError as error:
            self.reply_json(404 if error.status == 404 else 400, {"error": error.message, "fix": error.fix})

    def own_name(self) -> bool:
        port = self.server.server_port
        if self.headers.get("Host") in (f"localhost:{port}", f"127.0.0.1:{port}"):
            return True
        self.close_connection = True
        self.reply(403, b"Open this page as localhost.", "text/plain")
        return False

    def reply_json(self, status: int, body: dict[str, Any]) -> None:
        self.reply(status, json.dumps(body, ensure_ascii=False).encode(), "application/json; charset=utf-8")

    def reply(self, status: int, content: bytes, kind: str) -> None:
        self.send_response(status)
        for name, value in {**HEADERS, "Content-Type": kind, "Content-Length": str(len(content))}.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(content)

    def log_message(self, format: str, *args: Any) -> None:
        pass  # questions hold names; the diary is the only record


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, app: App, port: int) -> None:
        super().__init__(("127.0.0.1", port), Handler)
        self.app = app

    def address(self, card: str = "") -> str:
        """After the #, so that the browser sends the key to nobody."""
        return f"http://localhost:{self.server_port}/#key={self.app.key}" + (f"&card={card}" if card else "")

    def open(self, card: str = "") -> bool:
        return webbrowser.open(self.address(card))
