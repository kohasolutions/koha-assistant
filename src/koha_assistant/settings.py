"""The assistant's own settings. The Koha address and key are koha-api-client's (`koha-api login`)."""

from __future__ import annotations

import json
import os
import sys
import tempfile
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from koha_api import KohaError

DEFAULT_MODEL = "claude-opus-5-6"
DEEPSEEK_URL = "https://api.deepseek.com/anthropic"
DEEPSEEK_MODEL = "deepseek-flash"


@dataclass(frozen=True)
class Settings:
    ai: str = "off"  # "claude", "server" (another one that speaks the same protocol, such as Ollama) or "off"
    model: str = DEFAULT_MODEL
    ai_url: str = ""  # for "server"
    ai_key: str = ""  # empty: ANTHROPIC_API_KEY or `ant auth login`
    share_names: bool = False  # may the AI see patrons' names?

    def __repr__(self) -> str:
        return f"Settings(ai={self.ai!r}, model={self.model!r})"

    @property
    def ai_is_local(self) -> bool:
        return self.ai == "server" and urlsplit(self.ai_url).hostname in ("localhost", "127.0.0.1", "::1")


def folder() -> Path:
    if chosen := os.environ.get("KOHA_ASSISTANT_HOME"):
        return Path(chosen)
    if sys.platform == "win32" and (appdata := os.environ.get("APPDATA")):
        return Path(appdata) / "koha-assistant"
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "koha-assistant"


def load() -> Settings:
    path = folder() / "settings.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return Settings()
    except (OSError, ValueError) as error:
        raise KohaError(f"Cannot read {path}: {error}", "Run: koha-assistant setup") from None
    kinds = {field.name: type(field.default) for field in fields(Settings)}
    if (
        not isinstance(data, dict)
        or any(not isinstance(value, kinds.get(name, object)) for name, value in data.items())
        or data.get("ai", "off") not in ("claude", "server", "off")
    ):
        raise KohaError(f"{path} is damaged.", "Run: koha-assistant setup")
    return Settings(**{name: value for name, value in data.items() if name in kinds})


def save(settings: Settings) -> Path:
    return write_private(folder() / "settings.json", json.dumps(asdict(settings), indent=2))


def write_private(path: Path, text: str) -> Path:
    """Replaces a file in one step; only its owner can read it."""
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=".new-")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as file:
            file.write(text)
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise
    return path


def as_dict(settings: Settings) -> dict[str, Any]:
    """What the page may know."""
    return {
        "ai": settings.ai,
        "model": settings.model,
        "names": settings.share_names,
        "local": settings.ai_is_local,
    }
