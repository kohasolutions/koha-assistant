import json
from datetime import date, datetime, time, timedelta

import pytest
from conftest import PATRON
from koha_api import KohaError

from koha_assistant.tools import TOOLS, days_late, due_before, get_tool


def run(koha, name, **arguments):
    return get_tool(name)(koha, arguments)


def sent_query(server, path):
    return json.loads(server.sent(f"/api/v1/{path}")[0]["query"]["q"])


def test_find_books_counts_only_copies_a_reader_can_take(koha, koha_server):
    # Four copies: on loan, free, on the hold shelf for someone, lost.
    row = run(koha, "find_books", text="perl schwartz").rows[0]
    assert (row["title"], row["author"]) == ("Intermediate Perl", "Schwartz, Randal L.")
    assert (row["copies"], row["free"], row["at"]) == (4, 1, "CPL")
    query = sent_query(koha_server, "biblios")
    assert [part["-or"][0]["title"]["-like"] for part in query["-and"]] == ["%perl%", "%schwartz%"]


@pytest.mark.parametrize("isbn", ["9780596102067", "978-0-596-10206-7", "0 596 10206 2", "080442957X"])
def test_find_books_knows_an_isbn(koha, koha_server, isbn):
    run(koha, "find_books", text=isbn)
    assert list(sent_query(koha_server, "biblios")) == ["isbn"]


def test_find_books_without_a_result_asks_nothing_more(koha, koha_server):
    koha_server.set("GET", "/api/v1/biblios", [])
    assert run(koha, "find_books", text="nothing").rows == []
    assert koha_server.sent("/api/v1/items") == []


def test_overdue_at_a_library_by_name(koha, koha_server):
    table = run(koha, "overdue_loans", library="Centerville", days=1)
    assert table.rows[0]["late"] == 3
    assert {"me.library_id": "CPL"} in sent_query(koha_server, "checkouts")["-and"]
    assert table.title == "Overdue at Centerville"


def test_days_late_counts_calendar_days():
    midnight = datetime.combine(date.today(), time()).astimezone()
    assert days_late((midnight - timedelta(minutes=1)).isoformat()) == 1
    assert days_late((midnight - timedelta(days=1, minutes=1)).isoformat()) == 2
    assert days_late((datetime.now().astimezone() + timedelta(minutes=5)).isoformat()) == 0
    # The filter draws the line at the same place.
    assert due_before(2) == midnight - timedelta(days=1)


def test_an_unclear_library_is_not_guessed(koha, koha_server):
    koha_server.set(
        "GET", "/api/v1/libraries", [{"library_id": "A", "name": "Main A"}, {"library_id": "B", "name": "Main B"}]
    )
    with pytest.raises(KohaError, match="More than one library"):
        run(koha, "overdue_loans", library="Main")
    koha_server.set("GET", "/api/v1/libraries", [])
    with pytest.raises(KohaError, match="No library"):
        run(koha, "overdue_loans", library="Main")


@pytest.mark.parametrize(("balance", "words"), [(2.5, "2.50 to pay"), (0, "Nothing to pay"), (-3, "In credit: 3.00")])
def test_fines(koha, koha_server, balance, words):
    koha_server.set("GET", "/api/v1/patrons/5/account", {"balance": balance})
    assert words in run(koha, "patron_fines", patron_id=5).note


def test_the_ai_sees_no_name_card_or_email_unless_allowed(koha):
    for name, arguments in (
        ("find_patron", {"text": "Edna"}),
        ("patron_loans", {"patron_id": 5}),
        ("overdue_loans", {}),
    ):
        table = run(koha, name, **arguments)
        hidden = json.dumps(table.for_ai(names=False)["rows"])
        assert "[patron 5]" in hidden
        assert not [word for word in ("Edna", "Acosta", "C5", "example.org") if word in hidden]
        assert "Edna Acosta" in json.dumps(table.for_ai(names=True))
        assert "Edna Acosta" in json.dumps(table.for_page())


def test_the_ai_gets_a_part_of_a_long_list_and_is_told(koha, koha_server):
    many = [{**PATRON, "patron_id": n} for n in range(1, 41)]
    koha_server.answers["GET", "/api/v1/patrons"] = lambda sent: (
        200,
        [] if "cardnumber" in sent["query"]["q"] else many,
    )
    table = run(koha, "find_patron", text="a")
    answer = table.for_ai(names=False)
    assert (len(table.rows), answer["rows_found"], len(answer["rows"])) == (40, 40, 25)
    assert "all 40 rows" in answer["more"]
    in_an_app = table.for_ai(names=False, on_screen=False)["more"]
    assert "25 of 40" in in_an_app and "screen" not in in_an_app


def test_changing_tools_change_nothing(koha, koha_server):
    run(koha, "place_hold", patron_id=5, biblio_id=7)
    run(koha, "cancel_hold", hold_id=3)
    run(koha, "renew_loan", checkout_id=9)
    assert {request["method"] for request in koha_server.requests} == {"GET"}


def test_a_loan_that_cannot_be_renewed_says_why(koha, koha_server):
    koha_server.set("GET", "/api/v1/checkouts/9/allows_renewal", {"allows_renewal": False, "error": "on_reserve"})
    with pytest.raises(KohaError, match="another patron is waiting"):
        run(koha, "renew_loan", checkout_id=9)


@pytest.mark.parametrize(
    ("name", "arguments"),
    [
        ("find_books", {}),
        ("find_books", {"text": "  "}),
        ("find_books", {"text": 5}),
        ("find_books", {"text": "x" * 201}),
        ("find_books", {"text": "x", "limit": 5}),
        ("find_books", ["x"]),
        ("patron_loans", {"patron_id": "5"}),
        ("patron_loans", {"patron_id": True}),
        ("patron_loans", {"patron_id": 0}),
        ("new_items", {"days": 99999}),
        ("delete_everything", {}),
    ],
)
def test_wrong_arguments_never_reach_koha(koha, koha_server, name, arguments):
    with pytest.raises(KohaError):
        get_tool(name)(koha, arguments)
    assert koha_server.requests == []


def test_every_changing_tool_is_marked():
    assert {tool.name for tool in TOOLS.values() if tool.changes} == {"place_hold", "cancel_hold", "renew_loan"}
