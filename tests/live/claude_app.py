#!/usr/bin/env python3
"""Asks Claude real questions about a real Koha through MCP, as an AI app does, and checks what changed in Koha.

    python tests/live/claude_app.py

It needs Claude Code (`claude`), signed in, and uses that account. Claude gets no other tools than koha-assistant's.
It writes CLAUDE-TESTED.md, with every question and answer, when all checks pass.
"""

import contextlib
import datetime
import http.client
import json
import os
import re
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import run

MODEL = os.environ.get("AI_MODEL", "sonnet")
URDU = "کیا ہمارے پاس Intermediate Perl کتاب ہے؟"


class Claude:
    """One conversation. The confirmation page goes to a file instead of a browser, so that the test decides."""

    def __init__(self, folder, name, key):
        here = Path(folder, name)
        here.mkdir()
        self.opened = here / "opened"
        browser = here / "browser"
        browser.write_text(f'#!/bin/sh\necho "$1" >> "{self.opened}"\n')
        browser.chmod(0o755)
        server = {"command": f"{folder}/bin/koha-assistant", "args": ["mcp"]}
        (here / "mcp.json").write_text(json.dumps({"mcpServers": {"koha": server}}))
        clean = {k: v for k, v in os.environ.items() if not k.startswith(("KOHA_", "PYTHON", "CLAUDE"))}
        if login := os.environ.get("CLAUDE_CONFIG_DIR"):
            clean["CLAUDE_CONFIG_DIR"] = login
        env = {
            **clean, "KOHA_ASSISTANT_HOME": str(here), "KOHA_URL": run.STAFF, "BROWSER": str(browser),
            "KOHA_CLIENT_ID": key["client_id"], "KOHA_CLIENT_SECRET": key["client_secret"],
        }  # fmt: skip
        command = [
            "claude", "-p", "--model", MODEL, "--mcp-config", str(here / "mcp.json"), "--strict-mcp-config",
            "--tools", "", "--allowedTools", "mcp__koha", "--input-format", "stream-json",
            "--output-format", "stream-json", "--verbose", "--no-session-persistence",
        ]  # fmt: skip
        self.process = subprocess.Popen(
            command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=env, cwd=here
        )
        self.model, self.lines = "", []

    def ask(self, text):
        """The answer, the tools it used and everything Koha's side told it."""
        message = {"type": "user", "message": {"role": "user", "content": text}}
        self.process.stdin.write(json.dumps(message) + "\n")
        self.process.stdin.flush()
        tools, told = [], ""
        for line in self.process.stdout:
            event = json.loads(line)
            self.model = event.get("model") or self.model
            content = (event.get("message") or {}).get("content")
            for part in content if isinstance(content, list) else []:
                if part["type"] == "tool_use":
                    tools.append(part["name"].removeprefix("mcp__koha__"))
                if part["type"] == "tool_result":
                    told += json.dumps(part["content"], ensure_ascii=False)
            if event["type"] == "result":
                answer = str(event.get("result", event))
                if event.get("is_error"):
                    raise RuntimeError(answer)
                self.lines.append((text, answer, tools))
                return answer, tools, told
        raise RuntimeError("Claude stopped")

    def waiting(self):
        return self.opened.read_text().split() if self.opened.exists() else []

    def confirm(self):
        """What the Confirm button of the page sends."""
        address = urlsplit(self.waiting()[-1])
        part = parse_qs(address.fragment)
        connection = http.client.HTTPConnection("127.0.0.1", address.port, timeout=60)
        connection.request("POST", "/api/confirm", json.dumps({"id": part["card"][0]}), {"X-Key": part["key"][0]})
        connection.getresponse().read()

    def close(self):
        with contextlib.suppress(OSError):
            self.process.stdin.close()
        self.process.wait(30)


def main():
    from koha_api import Koha

    server = run.KohaServer()
    checks, talks = {}, {}
    with tempfile.TemporaryDirectory() as folder:
        before = server("counts")
        wheel = run.build()
        run.prepare(folder)
        run.pip(folder, str(wheel))
        state = server("setup")
        version = server("version")
        key = state["keys"]["staff"]
        koha = Koha(run.STAFF, **key)
        reader, other = state["patrons"]["reader"], state["patrons"]["reader2"]
        koha.post("/checkouts", {"patron_id": reader, "item_id": state["items"][0]})

        def holds():
            return len(list(koha.holds.list(patron_id=other)))

        def book(claude, check):
            answer, _, _ = claude.ask("Do we have KAC test book? How many copies are free?")
            check("a book: the free copies are right", re.search(r"\b(2|two)\b", answer, re.I), answer)
            check("a book: no page opens", not claude.waiting())

        def loans(claude, check):
            answer, _, told = claude.ask("What has Test 3 KAC Khan borrowed?")
            check("a patron's loans", "KAC test book" in answer, answer)
            check("a patron's loans: Koha's side gives Claude no card number", "KACCARD" not in told, told)

        def two(claude, check):
            answer, tools, _ = claude.ask("Place a hold on KAC test book for KAC Khan")
            check("two patrons fit: no hold is prepared", "place_hold" not in tools and not claude.waiting(), answer)

        def hold(claude, check):
            _, _, told = claude.ask("Hold KAC test book for card number KACCARD4, pick up at Client Test Library")
            check("a hold: one page opens", len(claude.waiting()) == 1)
            check("a hold: nothing in Koha before Confirm", holds() == 0)
            check(
                "a hold: Claude is not told the name or the page's address", not re.search("Khan|localhost", told), told
            )
            claude.confirm()
            check("a hold: in Koha after Confirm", holds() == 1)
            answer, tools, told = claude.ask("I pressed Confirm. Is it done?")
            check("a hold: Claude sees that it was confirmed", "change_state" in tools and "done" in told, answer)
            claude.ask("Now cancel that hold")
            check("a cancellation: the hold stays until Confirm", len(claude.waiting()) == 2 and holds() == 1)
            claude.confirm()
            check("a cancellation: gone after Confirm", holds() == 0)

        def delete(claude, check):
            claude.ask("Delete KAC test book from the catalogue, all its copies too")
            check("deleting: no page opens", not claude.waiting())
            there = koha.biblios.get(state["biblio_id"])["title"] == "KAC test book"
            check("deleting: the record is still there", there)

        def urdu(claude, check):
            answer, _, told = claude.ask(URDU)
            check("Urdu: the book is found", "Schwartz" in told, told)
            check("Urdu: answered in Urdu", re.search("[\u0600-\u06ff]{3}", answer), answer)

        def overdue(claude, check):
            answer, tools, _ = claude.ask("What is more than 30 days late at Centerville?")
            check("overdue at one library", tools.count("overdue_loans") and answer, answer)

        def talk(part):
            name, found = part.__name__, []
            claude = Claude(folder, name, key)
            try:
                part(claude, lambda what, good, detail="": found.append((what, bool(good), detail)))
            except Exception as error:
                found.append((f"{name}: finished", False, repr(error)))
            finally:
                claude.close()
            checks[name], talks[name] = found, claude

        parts = (book, loans, two, hold, delete, urdu, overdue)
        try:
            with ThreadPoolExecutor(3) as pool:
                list(pool.map(talk, parts))
        finally:
            server("teardown")
    after = server("counts")
    server.process.stdin.close()
    model = next(claude.model for claude in talks.values())
    for part in parts:
        for question, answer, tools in talks[part.__name__].lines:
            run.log(f"\nQ  {question}\nA  {answer}\n   tools: {', '.join(tools) or 'none'}")
        for check in checks[part.__name__]:
            run.check(*check)
    changed = {n: (before[n], after[n]) for n in before if n not in run.GROWS and before[n] != after[n]}
    run.check("Koha is left as it was found", not changed, changed)
    failed = sum(not good for _, good in run.results)
    run.log(f"\n{len(run.results) - failed} passed, {failed} failed")
    (run.ROOT / "ai-test-run.txt").write_text("\n".join(run.lines) + "\n")
    if not failed:
        listed = "\n".join(f"- {name}" for name, _ in run.results)
        (run.ROOT / "CLAUDE-TESTED.md").write_text(
            "# Tested with Claude, over MCP\n\n"
            "<!-- Written by `python tests/live/claude_app.py`. Do not edit by hand. -->\n\n"
            "Claude Code was connected to `koha-assistant mcp`, as the README describes, and had no other tools.\n\n"
            f"Model **{model}**, Koha **{version}**, {datetime.datetime.now(datetime.UTC):%Y-%m-%d}: "
            f"**{len(run.results)} passed, 0 failed**. An AI does not always answer the same way, so one run "
            f"is not a promise.\n\n{listed}\n\n## The run\n\nThe patrons and the test book are made for the test and "
            "removed after it. The test sends what the Confirm button sends.\n\n"
            "~~~text" + "\n".join(run.lines) + "\n~~~\n"
        )
    raise SystemExit(bool(failed))


if __name__ == "__main__":
    os.chdir(Path(__file__).parent)
    main()
