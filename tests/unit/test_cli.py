import io
import stat
import sys

import pytest
from koha_api import KohaError

from koha_assistant import cli, settings
from koha_assistant.settings import Settings


def answer(monkeypatch, *lines):
    monkeypatch.setattr("sys.stdin", io.StringIO("\n".join(lines) + "\n"))
    return cli.main(["setup"])


def test_setup_claude_keeps_names_back_by_default(monkeypatch, capsys, home):
    assert answer(monkeypatch, "2", "sk-test", "", "") == 0
    assert settings.load() == Settings("claude", "claude-opus-5-6", "", "sk-test", False)
    assert "sk-test" not in capsys.readouterr().out + repr(settings.load())
    if sys.platform != "win32":
        assert stat.S_IMODE((home / "settings.json").stat().st_mode) == 0o600


def test_setup_deepseek_keeps_names_back_by_default(monkeypatch, capsys):
    assert answer(monkeypatch, "1", "sk-deep", "", "") == 0
    url = "https://api.deepseek.com/anthropic"
    assert settings.load() == Settings("server", "deepseek-flash", url, "sk-deep", False)
    assert "sk-deep" not in capsys.readouterr().out


def test_setup_deepseek_without_a_key_saves_nothing(monkeypatch, home):
    assert answer(monkeypatch, "1", "") == 1
    assert not (home / "settings.json").exists()


def test_setup_an_ai_on_this_computer_may_see_names(monkeypatch):
    assert answer(monkeypatch, "3", "", "qwen3", "") == 0
    saved = settings.load()
    assert (saved.ai_url, saved.model, saved.share_names, saved.ai_is_local) == (
        "http://localhost:11434",
        "qwen3",
        True,
        True,
    )


def test_setup_an_ai_elsewhere_asks(monkeypatch):
    assert answer(monkeypatch, "3", "https://ai.example.org", "m", "k", "no") == 0
    assert (settings.load().share_names, settings.load().ai_is_local) == (False, False)


def test_a_wrong_choice_saves_nothing(monkeypatch, home):
    assert answer(monkeypatch, "7") == 1
    assert not (home / "settings.json").exists()


@pytest.mark.parametrize("text", ["{", "[]", '{"ai": "x"}', '{"share_names": "no"}'])
def test_a_damaged_file_never_shares_names(home, text):
    home.mkdir()
    (home / "settings.json").write_text(text)
    with pytest.raises(KohaError):
        settings.load()


def test_no_koha_yet(capsys):
    assert cli.main([]) == 1
    assert "koha-api login" in capsys.readouterr().err
