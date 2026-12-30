import json

import pytest
from conftest import text, use
from koha_api import KohaError

from koha_assistant.assistant import Assistant
from koha_assistant.settings import Settings


@pytest.fixture
def assistant(koha, ai_settings, proposals):
    return Assistant(koha, ai_settings, proposals)


def test_a_question_with_two_steps(assistant, ai):
    ai.script(
        use("find_patron", {"text": "Edna"}), use("patron_loans", {"patron_id": 5}, 2), text("[patron 5] has one book.")
    )
    answer = assistant.ask("What has Edna got?")
    assert answer["answer"] == "Edna Acosta has one book."
    assert [shown["table"]["title"] for shown in answer["shown"]] == ["Patrons matching “Edna”", "On loan"]
    everything = json.dumps([request["body"] for request in ai.requests])
    assert "Acosta" not in everything  # the user said Edna; the surname came from Koha
    result = ai.requests[-1]["body"]["messages"][-1]["content"][0]
    assert (result["type"], result["tool_use_id"]) == ("tool_result", "call2")


def test_several_tools_at_once_are_answered_together(assistant, ai):
    ai.script([use("find_books", {"text": "a"}, 1), use("find_books", {"text": "b"}, 2)], text("Both."))
    assistant.ask("a and b")
    results = ai.requests[-1]["body"]["messages"][-1]["content"]
    assert [result["tool_use_id"] for result in results] == ["call1", "call2"]


def test_a_change_is_a_card_and_not_a_change(assistant, ai, koha_server, proposals):
    ai.script(use("place_hold", {"patron_id": 5, "biblio_id": 7}), text("It waits for you."))
    card = assistant.ask("Hold it for her")["shown"][0]["card"]
    assert koha_server.sent("/api/v1/holds", "POST") == []
    told = ai.requests[-1]["body"]["messages"][-1]["content"][0]["content"]
    assert "waiting for the user" in told and card["id"] not in told and "Edna" not in told
    proposals.confirm(card["id"])
    assert len(koha_server.sent("/api/v1/holds", "POST")) == 1


def test_a_tools_error_goes_back_to_the_ai(assistant, ai):
    ai.script(use("patron_loans", {"patron_id": 99}), text("I cannot find that patron."))
    assert assistant.ask("99")["answer"] == "I cannot find that patron."
    assert ai.requests[-1]["body"]["messages"][-1]["content"][0]["is_error"] is True


def test_the_conversation_goes_on_and_an_error_leaves_no_half_turn(assistant, ai):
    ai.script(text("Hello."))
    assistant.ask("Hi")
    ai.script(use("find_books", {"text": "x"}), (400, {"type": "error", "error": {"type": "x", "message": "bad"}}))
    with pytest.raises(KohaError, match="refused the request"):
        assistant.ask("x")
    ai.script(text("Yes."))
    assistant.ask("Again")
    assert [message["role"] for message in ai.requests[-1]["body"]["messages"]] == ["user", "assistant", "user"]


def test_an_ai_that_never_stops_is_stopped(assistant, ai):
    ai.script(*[use("list_libraries", {})] * 50)
    with pytest.raises(KohaError, match="did not come to an answer"):
        assistant.ask("loop")
    assert len(ai.requests) == 10


@pytest.mark.parametrize(
    ("status", "words"), [(401, "did not accept the key"), (404, "no model test-model"), (429, "busy")]
)
def test_errors_of_the_service_in_plain_words(assistant, ai, status, words):
    assistant._client = assistant._client.with_options(max_retries=0)
    ai.script((status, {"type": "error", "error": {"type": "x", "message": "x"}}))
    with pytest.raises(KohaError, match=words):
        assistant.ask("x")


def test_no_key_at_all(koha, proposals):
    with pytest.raises(KohaError, match="no key"):
        Assistant(koha, Settings("claude"), proposals).ask("x")


def test_the_request_for_claude(koha, proposals, ai):
    import anthropic

    ai.script(text("Yes."))
    client = anthropic.Anthropic(base_url=ai.url, api_key="k")
    Assistant(koha, Settings("claude"), proposals, client).ask("x")
    sent = ai.requests[0]
    assert (sent["body"]["model"], sent["body"]["fallbacks"]) == ("claude-opus-5-6", "default")
    assert "server-side-fallback" in {k.lower(): v for k, v in sent["headers"].items()}["anthropic-beta"]
