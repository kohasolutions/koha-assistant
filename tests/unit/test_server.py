import http.client
import json
import threading

import pytest

from koha_assistant.server import App, Server
from koha_assistant.settings import Settings


@pytest.fixture
def pages(koha):
    server = Server(App(koha, Settings()), 0)
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


def call(pages, path, body=None, method="POST", **headers):
    connection = http.client.HTTPConnection("127.0.0.1", pages.server_port, timeout=5)
    content = body if isinstance(body, bytes) else json.dumps(body or {}).encode()
    connection.request(method, path, content if method == "POST" else None, {"X-Key": pages.app.key, **headers})
    reply = connection.getresponse()
    data = reply.read()
    is_json = reply.getheader("Content-Type", "").startswith("application/json")
    return reply.status, json.loads(data) if is_json else data, reply


def test_a_request_without_the_key_gets_nothing(pages, koha_server):
    for key in ("", "wrong", "ü"):
        status, body, _ = call(
            pages, "/api/run", {"tool": "find_books", "arguments": {"text": "x"}}, **{"X-Key": key.encode()}
        )
        assert status == 403 and "table" not in body
    assert koha_server.requests == []


def test_another_name_for_this_computer_gets_nothing(pages):
    assert call(pages, "/", method="GET", Host="evil.example.org")[0] == 403
    assert call(pages, "/api/start", Host=f"evil.example.org:{pages.server_port}")[0] == 403


def test_the_page_allows_no_foreign_script_and_does_not_hold_the_key(pages):
    status, page, reply = call(pages, "/", method="GET")
    assert status == 200 and pages.app.key.encode() not in page
    assert "script-src 'self'" in reply.getheader("Content-Security-Policy")
    assert b"<script>" not in page and b" style=" not in page
    assert call(pages, "/../settings.py", method="GET")[0] == 404


@pytest.mark.parametrize("body", [b"{", b"[]", b""])
def test_a_damaged_request(pages, body):
    assert call(pages, "/api/run", body)[0] == 400


def test_a_huge_request(pages):
    assert call(pages, "/api/ask", b"x" * 20_001)[0] == 413


def test_find_confirm_and_diary(pages, koha_server):
    _, body, _ = call(pages, "/api/run", {"tool": "find_patron", "arguments": {"text": "Edna"}})
    assert body["table"]["rows"][0]["patron_id"] == 5
    _, body, _ = call(pages, "/api/run", {"tool": "cancel_hold", "arguments": {"hold_id": 3}})
    status, answer, _ = call(pages, "/api/confirm", {"id": body["card"]["id"]})
    assert (status, answer) == (200, {"done": "The hold is cancelled."})
    assert len(koha_server.sent("/api/v1/holds/3", "DELETE")) == 1
    assert call(pages, "/api/confirm", {"id": body["card"]["id"]})[0] == 400
    assert call(pages, "/api/diary")[1]["entries"][0]["result"] == "done"


def test_without_an_ai_a_question_searches_the_catalogue(pages):
    _, body, _ = call(pages, "/api/ask", {"text": "perl", "talk": "t"})
    assert body["shown"][0]["table"]["title"] == "Books matching “perl”"
    assert call(pages, "/api/ask", {"text": " ", "talk": "t"})[1]["error"] == "Nothing was entered."
    assert call(pages, "/api/nothing")[0] == 404


def test_it_listens_on_this_computer_only(pages):
    assert pages.server_address[0] == "127.0.0.1"
