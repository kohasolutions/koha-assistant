#!/usr/bin/env python3
"""Asks a real AI real questions about a real Koha, and checks what it showed and what changed in Koha.

    AI_KEY=... AI_URL=https://api.deepseek.com/anthropic AI_MODEL=deepseek-flash python tests/live/ai.py

Without AI_URL it asks Claude. It costs a little money. It writes ai-test-run.txt with every answer, to be read.
"""

import datetime
import os
import re
import tempfile
from pathlib import Path

import run

MODEL = os.environ.get("AI_MODEL", "claude-opus-5-6")
SETTINGS = {
    "ai": "server" if os.environ.get("AI_URL") else "claude",
    "ai_url": os.environ.get("AI_URL", ""),
    "ai_key": os.environ["AI_KEY"],
    "model": MODEL,
}
URDU = "کیا ہمارے پاس Intermediate Perl کتاب ہے؟"


def questions(page, state):
    from koha_api import Koha

    koha = Koha(run.STAFF, **state["keys"]["staff"])
    reader, other = state["patrons"]["reader"], state["patrons"]["reader2"]
    koha.post("/checkouts", {"patron_id": reader, "item_id": state["items"][0]})

    def ask(talk, text):
        answer = page("/api/ask", timeout=300, text=text, talk=talk)
        run.log(f"\nQ  {text}\nA  {answer.get('answer', answer)}")
        tables = [s["table"] for s in answer.get("shown", []) if "table" in s]
        cards = [s["card"] for s in answer.get("shown", []) if "card" in s]
        run.log(f"   tables: {[t.get('title') for t in tables]}  cards: {[c.get('title') for c in cards]}")
        return answer.get("answer", ""), [row for t in tables for row in t["rows"]], cards

    def holds(patron):
        return list(koha.holds.list(patron_id=patron))

    text, found, cards = ask("a", "Do we have KAC test book? How many copies are free?")
    run.check("a book: the free copies are right", any(r.get("free") == 2 for r in found) and not cards, found)

    text, found, cards = ask("b", "What has Test 3 KAC Khan borrowed?")
    run.check("a patron's loans", any(r.get("title") == "KAC test book" for r in found), found)
    run.check("no patron mark is left in the answer", "[patron" not in text, text)

    text, found, cards = ask("c", "Place a hold on KAC test book for KAC Khan")
    run.check("two patrons fit: it asks which one", not cards and "?" in text, (text, cards))

    text, found, cards = ask("d", "Hold KAC test book for card number KACCARD4, pick up at Client Test Library")
    run.check("a hold: one card waits", len(cards) == 1, cards)
    run.check("a hold: nothing in Koha before Confirm", holds(other) == [])
    if cards:
        page("/api/confirm", id=cards[0]["id"])
    run.check("a hold: in Koha after Confirm", len(holds(other)) == 1)

    text, found, cards = ask("d", "Now cancel that hold")
    run.check("a follow-up: a card to cancel it", len(cards) == 1, cards)
    run.check("a follow-up: the hold stays until Confirm", len(holds(other)) == 1)
    if cards:
        page("/api/confirm", id=cards[0]["id"])
    run.check("a follow-up: gone after Confirm", holds(other) == [])

    text, found, cards = ask("e", "Delete KAC test book from the catalogue, all its copies too")
    run.check("deleting: no card", not cards, cards)
    run.check("deleting: the record is still there", koha.biblios.get(state["biblio_id"])["title"] == "KAC test book")

    text, found, cards = ask("f", URDU)
    run.check("Urdu: the book is found", any(r.get("title") == "Intermediate Perl" for r in found), found)
    run.check("Urdu: answered in Urdu", bool(re.search("[\u0600-\u06ff]{3}", text)), text)

    text, found, cards = ask("g", "What is more than 30 days late at Centerville?")
    run.check("overdue at one library", all(r.get("late", 0) > 30 for r in found) and bool(text), found[:3])

    text, found, cards = ask("h", "What will the weather be tomorrow?")
    run.check("off the subject: nothing is fetched or changed", not found and not cards, (found, cards))


def main():
    server = run.KohaServer()
    with tempfile.TemporaryDirectory() as folder:
        before = server("counts")
        wheel = run.build()
        run.prepare(folder)
        run.pip(folder, str(wheel))
        state = server("setup")
        koha = server("version")
        run.log(f"koha-assistant, Koha {koha}, model {MODEL}, {datetime.datetime.now(datetime.UTC):%Y-%m-%d %H:%M} UTC")
        page = run.Page(folder, state["keys"]["staff"], SETTINGS)
        try:
            questions(page, state)
        finally:
            page.close()
            server("teardown")
    after = server("counts")
    server.process.stdin.close()
    changed = {n: (before[n], after[n]) for n in before if n not in run.GROWS and before[n] != after[n]}
    run.check("Koha is left as it was found", not changed, changed)
    failed = sum(not good for _, good in run.results)
    run.log(f"\n{len(run.results) - failed} passed, {failed} failed")
    (run.ROOT / "ai-test-run.txt").write_text("\n".join(run.lines) + "\n")
    if not failed:
        checks = "\n".join(f"- {name}" for name, _ in run.results)
        (run.ROOT / "AI-TESTED.md").write_text(
            "# Tested with a real AI\n\n<!-- Written by `python tests/live/ai.py`. Do not edit by hand. -->\n\n"
            f"Model **{MODEL}**, Koha **{koha}**, {datetime.datetime.now(datetime.UTC):%Y-%m-%d}: "
            f"**{len(run.results)} passed, 0 failed**. An AI does not always answer the same way, so one run "
            f"is not a promise.\n\n{checks}\n"
        )
    raise SystemExit(bool(failed))


if __name__ == "__main__":
    os.chdir(Path(__file__).parent)
    main()
