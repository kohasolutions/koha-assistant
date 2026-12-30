"""The same tools for AI apps that speak MCP, such as Claude Desktop.

MCP can ask the app to ask its user, but an app may answer by itself. So a change opens this program's own page on the
person's screen, and the AI is never told its address.
"""

from __future__ import annotations

import json
import sys
import threading
from typing import Any

import anyio
import mcp.types as types
from koha_api import KohaError
from mcp.server.lowlevel import Server as McpServer
from mcp.server.stdio import stdio_server

from . import __version__
from .assistant import waiting
from .server import App, Server
from .tools import TOOLS, Table, get_tool

STATE = types.Tool(
    name="change_state",
    description="Whether the user has confirmed a proposed change.",
    input_schema={
        "type": "object",
        "properties": {"change_id": {"type": "string"}},
        "required": ["change_id"],
        "additionalProperties": False,
    },
    annotations=types.ToolAnnotations(read_only_hint=True),
)


def call(app: App, pages: Server, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    names = app.settings.share_names
    if name == STATE.name:
        return {"state": app.proposals.state(str(arguments.get("change_id", "")))}
    result = get_tool(name)(app.koha, arguments)
    if isinstance(result, Table):
        return result.for_ai(names)
    key = app.proposals.add(result)
    if not pages.open(key):
        app.proposals.refuse(key)
        raise KohaError("The confirmation page could not be opened on the user's computer, so nothing was changed.")
    return {**waiting(result, names), "where": "a page that opened in the user's browser", "change_id": key}


def serve(app: App) -> None:
    pages = Server(app, 0)
    threading.Thread(target=pages.serve_forever, daemon=True).start()

    async def list_tools(_context: Any, _params: Any) -> types.ListToolsResult:
        tools = [
            types.Tool(
                name=tool.name,
                description=tool.description,
                input_schema=tool.schema,
                annotations=types.ToolAnnotations(read_only_hint=not tool.changes),
            )
            for tool in TOOLS.values()
        ]
        return types.ListToolsResult(tools=[*tools, STATE])

    async def call_tool(_context: Any, params: types.CallToolRequestParams) -> types.CallToolResult:
        try:
            answer = await anyio.to_thread.run_sync(call, app, pages, params.name, params.arguments or {})
            text, failed = json.dumps(answer, ensure_ascii=False), False
        except KohaError as error:
            text, failed = str(error), True
        return types.CallToolResult(content=[types.TextContent(type="text", text=text)], is_error=failed)

    server: Any = McpServer("koha-assistant", version=__version__, on_list_tools=list_tools, on_call_tool=call_tool)

    async def run() -> None:
        async with stdio_server() as (read, write):
            await server.run(read, write, server.create_initialization_options())

    print(f"koha-assistant: connected to {app.koha.url}", file=sys.stderr)
    anyio.run(run)
