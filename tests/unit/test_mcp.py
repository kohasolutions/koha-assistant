import json

import anyio
import mcp.types as types
import pytest
from koha_api import KohaError

from koha_assistant import mcp_server
from koha_assistant.server import App, Server
from koha_assistant.settings import Settings


@pytest.fixture
def pages(koha):
    server = Server(App(koha, Settings()), 0)
    server.opened = []
    server.open = lambda card="": server.opened.append(card) or True
    yield server
    server.server_close()


def test_a_change_opens_a_page_and_the_ai_does_not_get_its_address(pages, koha_server):
    answer = mcp_server.call(pages.app, pages, "place_hold", {"patron_id": 5, "biblio_id": 7})
    assert pages.opened == [answer["change_id"]]
    told = json.dumps(answer)
    assert pages.app.key not in told and "localhost" not in told and "Edna" not in told
    state = mcp_server.call(pages.app, pages, "change_state", {"change_id": answer["change_id"]})
    assert state == {"state": "waiting"}
    assert koha_server.sent("/api/v1/holds", "POST") == []


def test_no_page_no_change(pages):
    pages.open = lambda card="": False
    with pytest.raises(KohaError, match="could not be opened"):
        mcp_server.call(pages.app, pages, "place_hold", {"patron_id": 5, "biblio_id": 7})


def test_over_the_real_protocol(koha_server, home, tmp_path):
    import os
    import sys

    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    env = {**os.environ, "KOHA_URL": koha_server.url}
    parameters = StdioServerParameters(command=sys.executable, args=["-m", "koha_assistant", "mcp"], env=env)

    async def talk():
        async with stdio_client(parameters) as (read, write), ClientSession(read, write) as session:
            told = (await session.initialize()).instructions
            tools = (await session.list_tools()).tools
            good = await session.call_tool("find_patron", {"text": "Edna"})
            bad = await session.call_tool("find_patron", {})
            return told, tools, good, bad

    told, tools, good, bad = anyio.run(talk)
    assert "ask the user which one" in told
    assert len(tools) == 12
    assert {tool.name for tool in tools if not tool.annotations.read_only_hint} == {
        "place_hold",
        "cancel_hold",
        "renew_loan",
    }
    assert isinstance(good.content[0], types.TextContent)
    assert "[patron 5]" in good.content[0].text and "Acosta" not in good.content[0].text
    assert bad.is_error and "missing" in bad.content[0].text
