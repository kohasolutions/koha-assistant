"""A small Koha and a small AI service, each on a real HTTP port."""

import json
import threading
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

import pytest
from koha_api import Koha

from koha_assistant.proposals import Diary, Proposals
from koha_assistant.settings import Settings


class Fake:
    """Answers by (method, path); an answer may be a list of answers, given one after the other."""

    def __init__(self):
        self.answers, self.requests = {}, []
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def reply(self):
                parts = urlsplit(self.path)
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                query = {k: v[0] for k, v in parse_qs(parts.query).items()}
                sent = {"method": self.command, "path": parts.path, "query": query, "headers": dict(self.headers)}
                sent["body"] = json.loads(body) if body else None
                fake.requests.append(sent)
                status, answer = fake.find(self.command, parts.path, sent)
                data = b"" if answer is None else json.dumps(answer).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                if isinstance(answer, list):
                    self.send_header("X-Total-Count", str(len(answer)))
                self.end_headers()
                self.wfile.write(data)

            do_GET = do_POST = do_DELETE = reply

            def log_message(self, *args):
                pass

        self.http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.http.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.http.server_port}"

    def find(self, method, path, sent):
        answer = self.answers.get((method, path), (404, {"error": "Not found"}))
        if callable(answer):
            return answer(sent)
        return answer

    def set(self, method, path, body, status=200):
        self.answers[method, path] = (status, body)

    def sent(self, path, method=None):
        return [r for r in self.requests if r["path"] == path and method in (None, r["method"])]

    def close(self):
        self.http.shutdown()
        self.http.server_close()


def day(offset):
    return (datetime.now(UTC) + timedelta(days=offset)).strftime("%Y-%m-%dT%H:%M:%S+00:00")


PATRON = {
    "patron_id": 5, "firstname": "Edna", "surname": "Acosta", "cardnumber": "C5", "library_id": "CPL",
    "category_id": "PT", "expiry_date": "2030-01-01", "email": "edna@example.org",
}  # fmt: skip
BOOK = {
    "biblio_id": 7,
    "title": "Intermediate Perl /",
    "subtitle": None,
    "author": "Schwartz, Randal L.",
    "copyright_date": 2006,
}


def copy(item_id, **more):
    return {
        "item_id": item_id, "biblio_id": 7, "external_id": f"B{item_id}", "holding_library_id": "CPL",
        "home_library_id": "CPL", "checked_out_date": None, "lost_status": 0, "withdrawn": 0, "damaged_status": 0,
        "effective_not_for_loan_status": 0, **more,
    }  # fmt: skip


@pytest.fixture
def koha_server():
    fake = Fake()
    loan = {"checkout_id": 9, "patron_id": 5, "due_date": day(-3), "library_id": "CPL", "patron": PATRON}
    loan["item"] = {**copy(1), "biblio": BOOK}
    fake.set("GET", "/api/v1/patrons", [PATRON])
    fake.set("GET", "/api/v1/patrons/5", PATRON)
    fake.set("GET", "/api/v1/biblios", [BOOK])
    fake.set("GET", "/api/v1/biblios/7", BOOK)
    fake.set("GET", "/api/v1/items", [copy(1, checked_out_date="2026-01-01"), copy(2), copy(3), copy(4, lost_status=1)])
    fake.set("GET", "/api/v1/holds", [{"hold_id": 3, "item_id": 3, "status": "W", "patron": PATRON, "biblio": BOOK}])
    fake.set("GET", "/api/v1/checkouts", [loan])
    fake.set("GET", "/api/v1/libraries", [{"library_id": "CPL", "name": "Centerville"}])
    fake.set(
        "GET", "/api/v1/checkouts/9/allows_renewal", {"allows_renewal": True, "current_renewals": 1, "max_renewals": 3}
    )
    fake.set("POST", "/api/v1/checkouts/9/renewal", {"checkout_id": 9}, 201)
    fake.set("POST", "/api/v1/holds", {"hold_id": 11}, 201)
    fake.set("DELETE", "/api/v1/holds/3", None, 204)
    fake.set("GET", "/api/v1/patrons/5/account", {"balance": 2.5, "outstanding_debits": {"lines": [
        {"date": "2026-10-01", "description": "Late", "amount_outstanding": 2.5}]}})  # fmt: skip
    yield fake
    fake.close()


@pytest.fixture
def koha(koha_server):
    return Koha(koha_server.url)


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("KOHA_ASSISTANT_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("KOHA_API_CONFIG", str(tmp_path / "koha.toml"))
    for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "KOHA_URL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    return tmp_path / "home"


@pytest.fixture
def proposals():
    return Proposals(Diary())


def text(words):
    return {"type": "text", "text": words}


def use(name, arguments, number=1):
    return {"type": "tool_use", "id": f"call{number}", "name": name, "input": arguments}


@pytest.fixture
def ai():
    """`ai.script(...)` sets what the AI says, request by request."""
    fake = Fake()

    def script(*replies):
        waiting = list(replies)

        def answer(_sent):
            reply = waiting.pop(0)
            if isinstance(reply, tuple):
                return reply
            blocks = reply if isinstance(reply, list) else [reply]
            stop = "tool_use" if any(block["type"] == "tool_use" for block in blocks) else "end_turn"
            return 200, {
                "id": "msg", "type": "message", "role": "assistant", "model": "m", "content": blocks,
                "stop_reason": stop, "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1},
            }  # fmt: skip

        fake.answers["POST", "/v1/messages"] = answer

    fake.script = script
    yield fake
    fake.close()


@pytest.fixture
def ai_settings(ai):
    return Settings("server", "test-model", ai.url, "none")
