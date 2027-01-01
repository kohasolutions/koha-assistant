"""What the assistant can do in Koha. The page's buttons, the AI and MCP all use this one list.

Reading tools answer at once. Changing tools never change anything: they return a `Proposal`, and only
`proposals.Proposals.confirm`, called by a person's click, carries it out.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from itertools import islice
from typing import Any

from koha_api import Koha, KohaError, contains

MOST_ROWS = 500  # on the screen
AI_ROWS = 25  # for the AI: enough to answer, not the whole patron file

Row = dict[str, Any]


@dataclass(frozen=True)
class Patron:
    """A patron in a table. The page shows the name; the AI gets it only if the library allows that."""

    id: int
    name: str

    @property
    def mark(self) -> str:
        return f"[patron {self.id}]"


@dataclass(frozen=True)
class Table:
    title: str
    columns: dict[str, str]  # key -> heading
    rows: list[Row] = field(default_factory=list)
    note: str = ""

    def for_page(self) -> dict[str, Any]:
        rows = []
        for row in self.rows:
            shown = {key: value.name if isinstance(value, Patron) else value for key, value in row.items()}
            for value in row.values():
                if isinstance(value, Patron):
                    shown["patron_id"] = value.id
            rows.append(shown)
        return {"title": self.title, "columns": self.columns, "rows": rows, "note": self.note}

    def for_ai(self, names: bool, on_screen: bool = True) -> dict[str, Any]:
        """Everything the AI may know. Without `names`, a patron is a number and personal columns are left out.
        `on_screen`: the person sees the whole table too, as on our page but not in an AI app."""
        rows = []
        for row in self.rows[:AI_ROWS]:
            shown: Row = {}
            for key, value in row.items():
                if isinstance(value, Patron):
                    shown[key] = value.name if names else value.mark
                    shown["patron_id"] = value.id
                elif names or key not in PERSONAL:
                    shown[key] = value
            rows.append(shown)
        answer: dict[str, Any] = {"title": self.title, "rows_found": len(self.rows), "rows": rows}
        if self.note:
            answer["note"] = self.note
        if len(self.rows) > AI_ROWS:
            answer["more"] = (
                f"The user's screen shows all {len(self.rows)} rows; these are the first {AI_ROWS}."
                if on_screen
                else f"These are the first {AI_ROWS} of {len(self.rows)} rows. The user does not see the others."
            )
        return answer

    @property
    def patrons(self) -> dict[str, str]:
        return {v.mark: v.name for row in self.rows for v in row.values() if isinstance(v, Patron)}


PERSONAL = {"cardnumber"}


@dataclass(frozen=True)
class Proposal:
    """A change waiting for a person. Its words come from Koha's records, never from the AI."""

    title: str
    details: list[tuple[str, str]]
    done: str
    action: Callable[[], Any]
    patron: Patron


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    parameters: dict[str, dict[str, Any]]
    required: tuple[str, ...]
    run: Callable[..., Table | Proposal]
    changes: bool = False

    @property
    def schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": self.parameters,
            "required": list(self.required),
            "additionalProperties": False,
        }

    def __call__(self, koha: Koha, arguments: object) -> Table | Proposal:
        return self.run(koha, **self.check(arguments))

    def check(self, arguments: object) -> dict[str, Any]:
        """The arguments, or a KohaError in plain words: they come from an AI or a web page."""
        if not isinstance(arguments, dict):
            raise KohaError(f"{self.name} needs an object with its arguments.")
        checked = {}
        for name, value in arguments.items():
            rule = self.parameters.get(name)
            if rule is None:
                raise KohaError(f"{self.name} has no argument {name}.", f"It takes: {', '.join(self.parameters)}")
            if value is None or value == "":
                continue
            if rule["type"] == "integer":
                if (
                    isinstance(value, bool)
                    or not isinstance(value, int)
                    or not rule["minimum"] <= value <= rule["maximum"]
                ):
                    raise KohaError(f"{name} must be a whole number from {rule['minimum']} to {rule['maximum']}.")
            elif not isinstance(value, str) or len(value) > 200:
                raise KohaError(f"{name} must be a text of at most 200 characters.")
            checked[name] = value.strip() if isinstance(value, str) else value
        for name in self.required:
            if checked.get(name) in (None, ""):
                raise KohaError(f"{name.replace('_', ' ').capitalize()} is missing.")
        return checked


# Reading --------------------------------------------------------------------------------------------------------


def tidy(text: str | None) -> str:
    """A title without the punctuation that library cataloguing rules put at its end."""
    return re.sub(r"[\s/:;,=]+$", "", text or "")


def any_word(text: str, *names: str) -> dict[str, Any]:
    """Every word must be in one of the fields."""
    return {"-and": [{"-or": [{name: contains(word).query()} for name in names]} for word in text.split()]}


def find_books(koha: Koha, text: str) -> Table:
    isbn = re.sub(r"[\s-]", "", text)
    query = (
        {"isbn": contains(isbn).query()}
        if re.fullmatch(r"\d{9}[\dXx]|\d{13}", isbn)
        else any_word(text, "title", "author")
    )
    books = list(koha.biblios.list(query, limit=MOST_ROWS // 10))
    copies: dict[int, list[Row]] = {}
    held: set[int] = set()
    if books:
        ids = [book["biblio_id"] for book in books]
        for item in koha.items.list(biblio_id=ids):
            copies.setdefault(item["biblio_id"], []).append(item)
        # A copy on the hold shelf or on its way to a patron looks free in its own record.
        held = {hold["item_id"] for hold in koha.holds.list(biblio_id=ids, status=["W", "T", "P"])}
    rows = []
    for book in books:
        mine = copies.get(book["biblio_id"], [])
        free = [item for item in mine if item["item_id"] not in held and is_free(item)]
        places = sorted({item["holding_library_id"] or item["home_library_id"] or "" for item in free} - {""})
        rows.append(
            {
                "biblio_id": book["biblio_id"],
                "title": " ".join(filter(None, [tidy(book["title"]), tidy(book.get("subtitle"))])),
                "author": tidy(book["author"]),
                "year": book.get("copyright_date") or book.get("publication_year"),
                "copies": len(mine),
                "free": len(free),
                "at": ", ".join(places),
            }
        )
    return Table(
        f"Books matching “{text}”",
        {
            "biblio_id": "Record",
            "title": "Title",
            "author": "Author",
            "year": "Year",
            "copies": "Copies",
            "free": "Free now",
            "at": "At",
        },
        rows,
        f"The first {len(rows)}. Add a word to find fewer." if len(rows) == MOST_ROWS // 10 else "",
    )


def is_free(item: Row) -> bool:
    blocked = ("checked_out_date", "lost_status", "withdrawn", "damaged_status", "effective_not_for_loan_status")
    return not any(item.get(name) for name in blocked)


def name_of(patron: Row) -> Patron:
    name = " ".join(filter(None, [patron.get("firstname"), patron.get("surname")]))
    return Patron(patron["patron_id"], name or f"Patron {patron['patron_id']}")


def find_patron(koha: Koha, text: str) -> Table:
    found = list(koha.patrons.list(cardnumber=text, limit=2))
    if not found:
        found = list(koha.patrons.list(any_word(text, "surname", "firstname", "other_name"), limit=51))
    rows = [
        {
            "patron": name_of(patron),
            "cardnumber": patron["cardnumber"],
            "library_id": patron["library_id"],
            "category_id": patron["category_id"],
            "expires": patron["expiry_date"],
        }
        for patron in found[:50]
    ]
    return Table(
        f"Patrons matching “{text}”",
        {
            "patron": "Name",
            "cardnumber": "Card",
            "library_id": "Library",
            "category_id": "Category",
            "expires": "Expires",
        },
        rows,
        "The first 50. Add a word to find fewer." if len(found) > 50 else "",
    )


def get_patron(koha: Koha, patron_id: int) -> Patron:
    return name_of(koha.patrons.get(patron_id))


def loan_row(loan: Row) -> Row:
    item = loan.get("item") or {}
    return {
        "checkout_id": loan["checkout_id"],
        "title": tidy((item.get("biblio") or {}).get("title")),
        "barcode": item.get("external_id"),
        "due": loan["due_date"],
        "late": days_late(loan["due_date"]),
    }


def days_late(due: str) -> int:
    """Calendar days on this computer's clock: due yesterday at 23:59 is one day late this morning."""
    when = datetime.fromisoformat(due)
    if when >= datetime.now(UTC):
        return 0
    return max((date.today() - when.astimezone().date()).days, 1)


def due_before(days: int) -> datetime:
    """The moment before which a loan must have been due to be that many days late."""
    if days == 1:
        return datetime.now(UTC)
    first = date.today() - timedelta(days=days - 1)
    return datetime(first.year, first.month, first.day).astimezone()


def patron_loans(koha: Koha, patron_id: int) -> Table:
    patron = get_patron(koha, patron_id)
    loans = koha.checkouts.list(patron_id=patron_id, embed="item.biblio", order_by="+me.due_date", limit=MOST_ROWS)
    return Table(
        "On loan",
        {
            "patron": "Patron",
            "checkout_id": "Loan",
            "title": "Title",
            "barcode": "Barcode",
            "due": "Due",
            "late": "Days late",
        },
        [{"patron": patron, **loan_row(loan)} for loan in loans],
    )


HOLD_STATUS = {None: "Waiting in line", "W": "Ready to collect", "T": "On its way", "P": "Being prepared"}


def patron_holds(koha: Koha, patron_id: int) -> Table:
    patron = get_patron(koha, patron_id)
    holds = koha.holds.list(patron_id=patron_id, embed="biblio,pickup_library", limit=MOST_ROWS)
    rows = [
        {
            "patron": patron,
            "hold_id": hold["hold_id"],
            "title": tidy((hold.get("biblio") or {}).get("title")),
            "status": HOLD_STATUS.get(hold["status"], hold["status"]),
            "priority": hold["priority"] or None,
            "pickup": (hold.get("pickup_library") or {}).get("name") or hold["pickup_library_id"],
        }
        for hold in holds
    ]
    return Table(
        "Holds",
        {
            "patron": "Patron",
            "hold_id": "Hold",
            "title": "Title",
            "status": "Status",
            "priority": "Place in line",
            "pickup": "Pick up at",
        },
        rows,
    )


def patron_fines(koha: Koha, patron_id: int) -> Table:
    patron = get_patron(koha, patron_id)
    account = koha.get(f"/patrons/{patron_id}/account")
    lines = (account.get("outstanding_debits") or {}).get("lines") or []
    rows = [
        {
            "patron": patron,
            "date": line["date"],
            "description": line.get("description"),
            "amount": line["amount_outstanding"],
        }
        for line in lines
    ]
    balance = account["balance"]
    note = (
        f"In all: {balance:.2f} to pay."
        if balance > 0
        else "Nothing to pay."
        if balance == 0
        else f"In credit: {-balance:.2f}."
    )
    return Table(
        "Fines and charges", {"patron": "Patron", "date": "Date", "description": "For", "amount": "To pay"}, rows, note
    )


def overdue_loans(koha: Koha, library: str = "", days: int = 1) -> Table:
    before = due_before(days).astimezone(UTC)
    query: dict[str, Any] = {"due_date": {"<": before.strftime("%Y-%m-%dT%H:%M:%SZ")}}
    only = {}
    where = ""
    if library:
        found = get_library(koha, library)
        only["library_id"], where = found["library_id"], f" at {found['name']}"
    loans = list(
        koha.checkouts.list(query, embed="patron,item.biblio", order_by="+me.due_date", limit=MOST_ROWS + 1, **only),
    )
    rows = [
        {
            "patron": name_of(loan["patron"]),
            "cardnumber": loan["patron"]["cardnumber"],
            **loan_row(loan),
            "library_id": loan["library_id"],
        }
        for loan in loans[:MOST_ROWS]
    ]
    return Table(
        f"Overdue{where}" + (f", {days} days or more" if days > 1 else ""),
        {
            "patron": "Patron", "cardnumber": "Card", "title": "Title", "barcode": "Barcode",
            "due": "Due", "late": "Days late", "library_id": "Library",
        },
        rows,
        f"The {MOST_ROWS} oldest. Choose a library or more days to see the others." if len(loans) > MOST_ROWS else "",
    )  # fmt: skip


def new_items(koha: Koha, days: int = 30) -> Table:
    since = (date.today() - timedelta(days=days)).isoformat()
    found = koha.items.list(
        {"acquisition_date": {">=": since}}, embed="biblio", order_by="-me.acquisition_date", limit=MOST_ROWS + 1
    )
    items = list(found)
    rows = [
        {
            "added": item["acquisition_date"],
            "title": tidy(item["biblio"]["title"]),
            "author": tidy(item["biblio"]["author"]),
            "barcode": item["external_id"],
            "library_id": item["home_library_id"],
        }
        for item in items[:MOST_ROWS]
    ]
    return Table(
        f"Added in the last {days} days",
        {"added": "Added", "title": "Title", "author": "Author", "barcode": "Barcode", "library_id": "Library"},
        rows,
        f"The {MOST_ROWS} newest." if len(items) > MOST_ROWS else "",
    )


def list_libraries(koha: Koha) -> Table:
    rows = [{"library_id": row["library_id"], "name": row["name"]} for row in islice(koha.libraries.list(), MOST_ROWS)]
    return Table("Libraries", {"library_id": "Code", "name": "Name"}, rows)


def get_library(koha: Koha, text: str) -> Row:
    """A library by its code or its name."""
    found = list(koha.libraries.list({"-or": [{"library_id": text}, {"name": text}]}, limit=2))
    found = found or list(koha.libraries.list(name=contains(text), limit=2))
    if len(found) == 1:
        return found[0]
    raise KohaError(
        f"{'More than one' if found else 'No'} library is called “{text}”.", "Use its code from the list of libraries."
    )


# Changing -------------------------------------------------------------------------------------------------------


def place_hold(koha: Koha, patron_id: int, biblio_id: int, library: str = "") -> Proposal:
    record = koha.patrons.get(patron_id)
    patron, book = name_of(record), koha.biblios.get(biblio_id)
    pickup = get_library(koha, library or record["library_id"])
    body = {"patron_id": patron_id, "biblio_id": biblio_id, "pickup_library_id": pickup["library_id"]}
    return Proposal(
        "Place a hold",
        [
            ("Patron", patron.name),
            ("Card", record["cardnumber"] or ""),
            ("Title", tidy(book["title"])),
            ("Pick up at", pickup["name"]),
        ],
        "The hold is placed.",
        lambda: koha.post("/holds", body),
        patron,
    )


def cancel_hold(koha: Koha, hold_id: int) -> Proposal:
    hold = next(koha.holds.list(hold_id=hold_id, embed="biblio,patron", limit=1), None)
    if hold is None:
        raise KohaError(f"There is no hold {hold_id}.")
    patron = name_of(hold["patron"])
    return Proposal(
        "Cancel a hold",
        [
            ("Patron", patron.name),
            ("Title", tidy(hold["biblio"]["title"])),
            ("Status", HOLD_STATUS.get(hold["status"], "") or ""),
        ],
        "The hold is cancelled.",
        lambda: koha.delete(f"/holds/{hold_id}"),
        patron,
    )


WHY_NOT = {
    "too_many": "it was renewed as often as the rules allow",
    "on_reserve": "another patron is waiting for it",
    "recalled": "it was recalled",
    "booked": "it is booked",
    "too_soon": "it is too early to renew it",
    "restriction": "the patron is restricted",
    "overdue": "the patron has overdue items",
    "too_much_owing": "the patron owes too much",
    "item_denied_renewal": "this item may not be renewed",
    "onsite_checkout": "it is for use in the library only",
    "too_unseen": "the library must see the item first",
}


def renew_loan(koha: Koha, checkout_id: int) -> Proposal:
    loan = next(koha.checkouts.list(checkout_id=checkout_id, embed="patron,item.biblio", limit=1), None)
    if loan is None:
        raise KohaError(f"There is no loan {checkout_id}.")
    row, patron = loan_row(loan), name_of(loan["patron"])
    may = koha.get(f"/checkouts/{checkout_id}/allows_renewal")
    if not may["allows_renewal"]:
        reason = WHY_NOT.get(may.get("error") or "", f"Koha says: {may.get('error')}")
        raise KohaError(f"“{row['title']}” cannot be renewed: {reason}.")
    left = f"{may['current_renewals']} of {may['max_renewals']}"
    return Proposal(
        "Renew a loan",
        [("Patron", patron.name), ("Title", row["title"]), ("Due now", row["due"][:10]), ("Renewals used", left)],
        "The loan is renewed.",
        lambda: koha.post(f"/checkouts/{checkout_id}/renewal"),
        patron,
    )


# The list -------------------------------------------------------------------------------------------------------


def number(description: str, most: int = 2_147_483_647) -> dict[str, Any]:
    return {"type": "integer", "minimum": 1, "maximum": most, "description": description}


def words(description: str) -> dict[str, Any]:
    return {"type": "string", "description": description}


PATRON = number("patron_id from find_patron")
WAITS = " Nothing changes yet: the user sees the details and confirms or refuses."

TOOLS = {
    tool.name: tool
    for tool in (
        Tool(
            "find_books",
            "Search the catalogue. Shows how many copies each book has and how many are free now.",
            {"text": words("words from the title and author, or an ISBN; every word must match")},
            ("text",),
            find_books,
        ),
        Tool(
            "find_patron",
            "Find a library patron by name or card number. The other patron tools need the patron_id from here.",
            {"text": words("name, part of a name, or card number")},
            ("text",),
            find_patron,
        ),
        Tool(
            "patron_loans",
            "What a patron has on loan, with due dates.",
            {"patron_id": PATRON},
            ("patron_id",),
            patron_loans,
        ),
        Tool("patron_holds", "A patron's holds and their status.", {"patron_id": PATRON}, ("patron_id",), patron_holds),
        Tool("patron_fines", "What a patron owes.", {"patron_id": PATRON}, ("patron_id",), patron_fines),
        Tool(
            "overdue_loans",
            "Loans past their due date, oldest first.",
            {
                "library": words("only loans made at this library: its code or name"),
                "days": number("at least this many days late (default 1)", 36500),
            },
            (),
            overdue_loans,
        ),
        Tool(
            "new_items",
            "Items added recently.",
            {"days": number("how many days back (default 30)", 3650)},
            (),
            new_items,
        ),
        Tool("list_libraries", "The libraries (branches) and their codes.", {}, (), list_libraries),
        Tool(
            "place_hold",
            "Propose a hold on a book for a patron." + WAITS,
            {
                "patron_id": PATRON,
                "biblio_id": number("biblio_id from find_books"),
                "library": words("where to pick it up: code or name (default: the patron's library)"),
            },
            ("patron_id", "biblio_id"),
            place_hold,
            True,
        ),
        Tool(
            "cancel_hold",
            "Propose to cancel a hold." + WAITS,
            {"hold_id": number("hold_id from patron_holds")},
            ("hold_id",),
            cancel_hold,
            True,
        ),
        Tool(
            "renew_loan",
            "Propose to renew a loan." + WAITS,
            {"checkout_id": number("checkout_id from patron_loans")},
            ("checkout_id",),
            renew_loan,
            True,
        ),
    )
}


def get_tool(name: object) -> Tool:
    if isinstance(name, str) and name in TOOLS:
        return TOOLS[name]
    raise KohaError(f"There is no tool {name}.")
