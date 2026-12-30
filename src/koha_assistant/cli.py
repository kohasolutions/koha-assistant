"""The `koha-assistant` command."""

from __future__ import annotations

import argparse
import getpass
import sys
from collections.abc import Sequence

from koha_api import Koha, KohaError
from koha_api import config as koha_config

from . import __version__, mcp_server, settings
from .proposals import Diary
from .server import App, Server


def main(argv: Sequence[str] | None = None) -> int:
    top = argparse.ArgumentParser(prog="koha-assistant", description="Ask your Koha by voice or typing.")
    top.add_argument("--version", action="version", version=f"koha-assistant {__version__}")
    top.add_argument("--profile", metavar="NAME", help="which Koha saved by koha-api login to use")
    top.add_argument("--port", type=int, default=8765, help="the port of the page (default: 8765)")
    top.add_argument("--no-browser", action="store_true", help="only print the address of the page")
    commands = top.add_subparsers(title="commands", dest="command", metavar="COMMAND")
    commands.add_parser("setup", help="choose the AI and what it may see")
    commands.add_parser("mcp", help="serve the tools to an AI app, such as Claude Desktop")
    commands.add_parser("clear-diary", help="delete the record of questions and changes")
    args = top.parse_args(argv)
    try:
        if args.command == "setup":
            return setup()
        if args.command == "clear-diary":
            Diary().clear()
            print("The diary is empty.")
            return 0
        koha = Koha.from_profile(koha_config.load(args.profile))
        koha.sign_in()
        app = App(koha, settings.load())
        if args.command == "mcp":
            mcp_server.serve(app)
            return 0
        return page(app, args.port, not args.no_browser)
    except KohaError as error:
        print(f"koha-assistant: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print()
        return 0


def page(app: App, port: int, browser: bool) -> int:
    try:
        server = Server(app, port)
    except OSError:
        raise KohaError(
            f"Port {port} is in use.", "Is it running already? Another port: koha-assistant --port 8766"
        ) from None
    print(f"Koha: {app.koha.url}\nOpen: {server.address()}\nStop: Ctrl+C", flush=True)
    if app.settings.ai == "off":
        print("No AI is set up, so questions search the catalogue. To add one: koha-assistant setup", flush=True)
    if browser:
        server.open()
    server.serve_forever()
    return 0


def setup() -> int:
    print("Which AI should answer?")
    print("  1  DeepSeek (an API key; paid by use, at a low price; it stores data in China)")
    print("  2  Claude, by Anthropic (an API key; paid by use)")
    print("  3  Another server, such as Ollama on this computer")
    print("  4  None: buttons and catalogue search only")
    choice = ask("1, 2, 3 or 4: ")
    if choice == "4":
        new = settings.Settings()
    elif choice == "1":
        key = ask("DeepSeek API key: ", hidden=True)
        if not key:
            raise KohaError("The key is missing, so nothing was saved.", "Make one at platform.deepseek.com")
        model = ask(f"Model [{settings.DEEPSEEK_MODEL}]: ") or settings.DEEPSEEK_MODEL
        new = settings.Settings("server", model, settings.DEEPSEEK_URL, key, ask_names("DeepSeek"))
    elif choice == "2":
        key = ask("API key (empty: ANTHROPIC_API_KEY or `ant auth login`): ", hidden=True)
        model = ask(f"Model [{settings.DEFAULT_MODEL}]: ") or settings.DEFAULT_MODEL
        new = settings.Settings("claude", model, "", key, ask_names("Anthropic"))
    elif choice == "3":
        url = koha_config.clean_url(ask("Address [http://localhost:11434]: ") or "http://localhost:11434")
        model = ask("Model: ")
        if not model:
            raise KohaError("The model is missing, so nothing was saved.")
        new = settings.Settings("server", model, url, ask("Key, if it needs one: ", hidden=True))
        new = settings.Settings("server", model, url, new.ai_key, new.ai_is_local or ask_names(url))
    else:
        raise KohaError("Choose 1, 2, 3 or 4. Nothing was saved.")
    print(f"Saved in {settings.save(new)}")
    return 0


def ask_names(where: str) -> bool:
    print(f"May patrons' names and card numbers from Koha be sent to {where}? Without it, the AI sees numbers instead,")
    print("and your screen still shows the names. What you type or say yourself is always sent.")
    return ask("yes or [no]: ").lower() in ("y", "yes")


def ask(question: str, hidden: bool = False) -> str:
    try:
        return (getpass.getpass(question) if hidden and sys.stdin.isatty() else input(question)).strip()
    except EOFError:
        return ""
