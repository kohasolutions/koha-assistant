#!/usr/bin/env python3
"""Runs the built package against a real Koha, with a real browser, and writes TESTED.md and test-run.txt.

    KOHA_API_CLIENT=../koha-api-client PLAYWRIGHT=/folder/with/node_modules python tests/live/run.py

It creates its own patrons, key, record and items in Koha, and removes them.
"""

import datetime
import hashlib
import http.client
import json
import os
import platform
import re
import subprocess
import sys
import tempfile
import time
import tomllib
import venv
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CLIENT = Path(os.environ.get("KOHA_API_CLIENT", ROOT.parent / "koha-api-client")).resolve()
CONTAINER = os.environ.get("KOHA_CONTAINER", "koha-koha-1")
INSTANCE = os.environ.get("KOHA_INSTANCE", "kohadev")
STAFF = os.environ.get("KOHA_STAFF", "http://localhost:8081")
# Koha's own diary and queue: they grow with every request, whoever sends it.
GROWS = {
    "action_logs",
    "background_jobs",
    "sessions",
    "oauth_access_tokens",
    "statistics",
    "zebraqueue",
    "message_queue",
}
lines, results = [], []
STARTED = time.monotonic()


def log(text=""):
    print(text, flush=True)
    lines.append(text)


def phase(name):
    print(f"  [{time.monotonic() - STARTED:.0f} s] {name}", file=sys.stderr, flush=True)


def check(name, good, detail=""):
    results.append((name, bool(good)))
    log(f"{'PASS' if good else 'FAIL'}  {name}" + ("" if good else f"\n      {detail!r}"))


class KohaServer:
    """One Koha process that stays open. If this test is stopped, it puts Koha back by itself."""

    def __init__(self):
        script = (ROOT / "tests/live/server.pl").read_text()
        write = ["docker", "exec", "-i", CONTAINER, "sh", "-c", "rm -f /tmp/kas-server.pl; cat > /tmp/kas-server.pl"]
        subprocess.run(write, input=script, text=True, check=True)
        command = "cd /kohadevbox/koha && exec perl -I. -Ilib /tmp/kas-server.pl"
        self.process = subprocess.Popen(
            ["docker", "exec", "-i", CONTAINER, "koha-shell", INSTANCE, "-c", command],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, start_new_session=True,
        )  # fmt: skip

    def __call__(self, *command):
        self.process.stdin.write(json.dumps(command) + "\n")
        self.process.stdin.flush()
        for line in self.process.stdout:
            if line.startswith("{"):
                answer = json.loads(line)
                if "error" in answer:
                    raise RuntimeError(f"{command[0]}: {answer['error']}")
                return answer["ok"]
        raise RuntimeError(f"{command[0]}: the Koha process ended")


class Page:
    """koha-assistant itself, as a user starts it."""

    def __init__(self, folder, key, settings):
        home = Path(folder, "home")
        home.mkdir(exist_ok=True)
        (home / "settings.json").write_text(json.dumps(settings))
        self.home = home
        clean = {k: v for k, v in os.environ.items() if not k.startswith(("KOHA_", "PYTHON", "ANTHROPIC_"))}
        env = {
            **clean, "KOHA_ASSISTANT_HOME": str(home), "KOHA_URL": STAFF,
            "KOHA_CLIENT_ID": key["client_id"], "KOHA_CLIENT_SECRET": key["client_secret"],
        }  # fmt: skip
        self.process = subprocess.Popen(
            [f"{folder}/bin/koha-assistant", "--no-browser", "--port", "0"], stdout=subprocess.PIPE, text=True, env=env
        )
        for line in self.process.stdout:
            if found := re.match(r"Open: (http://localhost:(\d+)/#key=(\S+))", line):
                self.address, self.port, self.key = found[1], int(found[2]), found[3]
                return
        raise RuntimeError("koha-assistant did not start")

    def __call__(self, path, timeout=60, **body):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=timeout)
        connection.request("POST", path, json.dumps(body), {"X-Key": self.key})
        return json.loads(connection.getresponse().read())

    def run(self, tool, **arguments):
        return self("/api/run", tool=tool, arguments=arguments)

    def close(self):
        self.process.terminate()
        self.process.wait()


def rows(answer):
    return answer.get("table", {}).get("rows", answer)


def scenarios(page, state):
    reader, other, biblio = state["patrons"]["reader"], state["patrons"]["reader2"], state["biblio_id"]
    answer = page.run("find_books", text="KAC book")
    check(
        "find a book: 3 copies, 3 free",
        [(r["copies"], r["free"], r["at"]) for r in rows(answer)] == [(3, 3, "KAC1")],
        answer,
    )
    answer = page.run("find_books", text="intermediate schwartz")
    check(
        "find a book: words from the title and the author",
        [r["title"] for r in rows(answer)] == ["Intermediate Perl"],
        answer,
    )
    isbn = page.run("find_books", text="978-0-596-10195-4")
    check("find a book: by ISBN with dashes", {r["title"] for r in rows(isbn)} == {"X Power Tools"}, isbn)
    answer = page.run("find_patron", text="khan kac")
    check("find a patron: words in any order", {r["patron_id"] for r in rows(answer)} == {reader, other}, answer)
    answer = page.run("find_patron", text="KACCARD3")
    check("find a patron: by card number", [r["patron_id"] for r in rows(answer)] == [reader], answer)

    from koha_api import Koha

    koha = Koha(STAFF, **state["keys"]["staff"])
    loan = koha.post("/checkouts", {"patron_id": reader, "item_id": state["items"][0]})
    answer = page.run("find_books", text="KAC book")
    check("find a book: a lent copy is not free", rows(answer)[0]["free"] == 2, answer)
    answer = page.run("patron_loans", patron_id=reader)
    check("a patron's loans", [r["title"] for r in rows(answer)] == ["KAC test book"], answer)
    card = page.run("renew_loan", checkout_id=loan["checkout_id"])
    if "card" in card:
        done = page("/api/confirm", id=card["card"]["id"])
        count = koha.checkouts.get(loan["checkout_id"])["renewals_count"]
        check("renew a loan: after Confirm", "done" in done and count == 1, (done, count))
    else:
        check(
            "renew a loan: Koha's rules refuse it, and the reason is given", "cannot be renewed" in card["error"], card
        )

    before = koha.request("GET", "/holds", {"patron_id": other}).total
    card = page.run("place_hold", patron_id=other, biblio_id=biblio)["card"]
    details = dict(card["details"])
    check(
        "place a hold: the card names patron, book and library",
        details["Title"] == "KAC test book" and details["Pick up at"] == "Client Test Library",
        card,
    )
    check(
        "place a hold: nothing in Koha before Confirm",
        koha.request("GET", "/holds", {"patron_id": other}).total == before,
    )
    done = page("/api/confirm", id=card["id"])
    held = list(koha.holds.list(patron_id=other))
    check("place a hold: it is in Koha after Confirm", "done" in done and len(held) == 1, (done, held))
    again = page("/api/confirm", id=card["id"])
    check(
        "place a hold: a second Confirm does nothing",
        "error" in again and len(list(koha.holds.list(patron_id=other))) == 1,
        again,
    )
    answer = page.run("patron_holds", patron_id=other)
    check(
        "a patron's holds",
        [(r["title"], r["status"]) for r in rows(answer)] == [("KAC test book", "Waiting in line")],
        answer,
    )
    card = page.run("cancel_hold", hold_id=held[0]["hold_id"])["card"]
    page("/api/refuse", id=card["id"])
    check("cancel a hold: refused, so it stays", len(list(koha.holds.list(patron_id=other))) == 1)
    card = page.run("cancel_hold", hold_id=held[0]["hold_id"])["card"]
    page("/api/confirm", id=card["id"])
    check("cancel a hold: gone after Confirm", list(koha.holds.list(patron_id=other)) == [])

    answer = page.run("patron_fines", patron_id=reader)
    check("a patron's fines", answer.get("table", {}).get("note") == "Nothing to pay.", answer)
    answer = page.run("overdue_loans")
    check(
        "overdue loans: oldest first, all late",
        rows(answer) and all(r["late"] >= 1 for r in rows(answer)),
        str(answer)[:300],
    )
    answer = page.run("overdue_loans", library="centerville")
    check(
        "overdue loans: one library, by its name",
        {r["library_id"] for r in rows(answer)} <= {"CPL"} and "error" not in answer,
        str(answer)[:300],
    )
    answer = page.run("new_items", days=1)
    check("new items", {"KACITEM1", "KACITEM2", "KACITEM3"} <= {r["barcode"] for r in rows(answer)}, str(answer)[:300])
    answer = page.run("overdue_loans", library="no such place")
    check("a library that does not exist", "No library is called" in answer["error"], answer)
    entries = page("/api/diary")["entries"]
    check(
        "the diary has every change and its result",
        sum(e["result"] == "done" for e in entries) >= 2 and any(e["result"] == "refused" for e in entries),
        entries,
    )


def browser(page, state):
    if not (place := os.environ.get("PLAYWRIGHT")):
        log("SKIP  the browser part (PLAYWRIGHT is not set)")
        return
    environment = {
        **os.environ,
        "NODE_PATH": str(Path(place, "node_modules")),
        "PAGE": page.address,
        "SHOTS": os.environ.get("SHOTS", ""),
    }
    done = subprocess.run(
        ["node", str(ROOT / "tests/live/page.cjs")], capture_output=True, text=True, env=environment, timeout=150
    )
    for line in done.stdout.splitlines():
        kind, _, name = line.partition("  ")
        if kind in ("PASS", "FAIL"):
            check(name.split(" :: ")[0], kind == "PASS", name)
    check("in the browser: the whole script ran", done.returncode == 0, done.stderr[-600:])


def build():
    dist = ROOT / "dist"
    for old in dist.glob("koha_assistant-*"):
        old.unlink()
    subprocess.run([sys.executable, "-m", "build", str(ROOT)], check=True, capture_output=True)
    return next(dist.glob("*.whl"))


def prepare(folder):
    """An empty Python with what the package needs, read from pyproject.toml, while the package itself is built."""
    venv.create(folder, with_pip=True)
    needs = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["dependencies"]
    others = [need for need in needs if not need.startswith("koha-api-client")]
    pip(folder, str(CLIENT), *others)


def pip(folder, *what):
    subprocess.run(
        [f"{folder}/bin/pip", "-q", "install", "--disable-pip-version-check", "--no-compile", *what], check=True
    )


def write_tested(version, koha):
    passed = sum(good for _, good in results)
    listed = "\n".join(f"- {name}" for name, _ in results)
    (ROOT / "TESTED.md").write_text(f"""# Tested

<!-- Written by `python tests/live/run.py`. Do not edit by hand. -->

The package was built, installed in an empty Python environment, and used with a real Koha and a real browser. The test
made its own patrons, record and items, and removed them. The microphone is simulated: a browser's speech recognition
needs a person. No AI is set up in these checks: the unit tests use a scripted one, and
[AI-TESTED.md](AI-TESTED.md) has the checks with a real one.

| | |
|---|---|
| koha-assistant | {version} |
| Koha | **{koha}** (koha-testing-docker) |
| Python | {platform.python_version()} on {platform.system()} |
| Run at | {datetime.datetime.now(datetime.UTC):%Y-%m-%dT%H:%M:%SZ} |
| Result | **{passed} passed, 0 failed** |

{listed}
""")


def main():
    server = KohaServer()
    with ThreadPoolExecutor() as side, tempfile.TemporaryDirectory() as folder:
        building, preparing = side.submit(build), side.submit(prepare, folder)
        before = server("counts")
        phase("counted")
        wheel = building.result()
        preparing.result()
        pip(folder, str(wheel))
        version = wheel.name.split("-")[1]
        phase("built and installed")
        sha = hashlib.sha256(
            b"".join(p.read_bytes() for p in sorted((ROOT / "src").rglob("*.*")) if p.suffix != ".pyc")
        )
        state = server("setup")
        koha = server("version")
        log(f"koha-assistant {version}, Koha {koha}, source sha256 {sha.hexdigest()}\n")
        page = Page(folder, state["keys"]["staff"], {"ai": "off"})
        try:
            phase("set up")
            scenarios(page, state)
            phase("scenarios done")
            browser(page, state)
            phase("browser done")
        finally:
            page.close()
        server("teardown")
    phase("removed the test data")
    after = server("counts")
    phase("counted")
    server.process.stdin.close()
    changed = {n: (before[n], after[n]) for n in before if n not in GROWS and before[n] != after[n]}
    check("Koha is left as it was found: every table has the same number of rows", not changed, changed)
    failed = sum(not good for _, good in results)
    log(f"\n{len(results) - failed} passed, {failed} failed")
    (ROOT / "test-run.txt").write_text("\n".join(lines) + "\n")
    if failed:
        sys.exit("TESTED.md is unchanged.")
    write_tested(version, koha)


if __name__ == "__main__":
    main()
