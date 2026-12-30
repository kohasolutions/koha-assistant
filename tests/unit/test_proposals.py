import json
import stat
import sys
import threading

import pytest
from koha_api import KohaError

from koha_assistant.proposals import Diary, Proposals
from koha_assistant.tools import get_tool


@pytest.fixture
def hold(koha):
    return get_tool("place_hold")(koha, {"patron_id": 5, "biblio_id": 7})


def test_confirm_does_it_once(proposals, hold, koha_server):
    key = proposals.add(hold)
    assert dict(proposals.card(key)["details"])["Patron"] == "Edna Acosta"
    done, failed = [], []

    def click():
        try:
            done.append(proposals.confirm(key))
        except KohaError as error:
            failed.append(error)

    clicks = [threading.Thread(target=click) for _ in range(8)]
    [one.start() for one in clicks]
    [one.join() for one in clicks]
    assert (len(done), len(failed)) == (1, 7)
    assert koha_server.sent("/api/v1/holds", "POST")[0]["body"] == {
        "patron_id": 5, "biblio_id": 7, "pickup_library_id": "CPL",
    }  # fmt: skip
    assert len(koha_server.sent("/api/v1/holds", "POST")) == 1
    assert proposals.state(key) == "done"


def test_refuse_does_nothing(proposals, hold, koha_server):
    key = proposals.add(hold)
    proposals.refuse(key)
    with pytest.raises(KohaError):
        proposals.confirm(key)
    assert koha_server.sent("/api/v1/holds", "POST") == []
    assert proposals.state(key) == "refused by the user"


def test_an_old_card_cannot_be_confirmed(hold, koha_server):
    now = [0.0]
    proposals = Proposals(Diary(), clock=lambda: now[0])
    key = proposals.add(hold)
    now[0] = 601
    with pytest.raises(KohaError, match="waited too long"):
        proposals.confirm(key)
    assert koha_server.sent("/api/v1/holds", "POST") == []


def test_kohas_refusal_is_shown_and_written_down(proposals, hold, koha_server):
    koha_server.set("POST", "/api/v1/holds", {"error": "Hold cannot be placed. Reason: tooManyReserves"}, 403)
    key = proposals.add(hold)
    with pytest.raises(KohaError, match="tooManyReserves"):
        proposals.confirm(key)
    assert Diary().read()[-1]["result"] == "refused by Koha"


def test_a_lost_answer_is_not_called_a_failure(proposals, hold, koha_server):
    key = proposals.add(hold)
    koha_server.close()
    with pytest.raises(KohaError, match="may or may not have been made"):
        proposals.confirm(key)
    assert proposals.state(key) == "unclear"


def test_the_diary_is_private_and_survives_a_broken_line(home):
    diary = Diary()
    diary.write("question", text="کتاب")
    with diary.path.open("a") as file:
        file.write('{"time": "2020-01-01T00:00:00", "kind": "question", "text": "old"}\n{"half')
    assert [entry["text"] for entry in Diary().read()] == ["کتاب"]  # older than 90 days: gone
    if sys.platform != "win32":
        assert stat.S_IMODE(diary.path.stat().st_mode) == 0o600
    assert "old" not in diary.path.read_text(encoding="utf-8")
    assert json.loads(diary.path.read_text(encoding="utf-8").splitlines()[0])["text"] == "کتاب"
