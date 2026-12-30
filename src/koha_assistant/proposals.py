"""Changes that wait for a person, and the diary of what was asked and changed."""

from __future__ import annotations

import json
import secrets
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from koha_api import KohaError

from . import settings
from .tools import Proposal

LASTS = 600  # seconds: an old card must not be confirmed by accident
KEEP_DAYS = 90


class Proposals:
    def __init__(self, diary: Diary, clock: Callable[[], float] = time.monotonic) -> None:
        self._diary, self._clock = diary, clock
        self._waiting: dict[str, tuple[float, Proposal]] = {}
        self._states: dict[str, str] = {}
        self._lock = threading.Lock()

    def add(self, proposal: Proposal) -> str:
        key = secrets.token_urlsafe(12)
        with self._lock:
            now = self._clock()
            for old in [k for k, (until, _) in self._waiting.items() if until < now]:
                del self._waiting[old]
                self._states[old] = "expired"
            self._waiting[key] = (now + LASTS, proposal)
            self._states[key] = "waiting"
        return key

    def card(self, key: str) -> dict[str, Any]:
        """For the page only."""
        with self._lock:
            if key not in self._waiting:
                raise KohaError("This change is not waiting any more.", "Ask for it again.")
            proposal = self._waiting[key][1]
        return {"id": key, "title": proposal.title, "details": proposal.details}

    def state(self, key: str) -> str:
        with self._lock:
            return self._states.get(key, "unknown")

    def _take(self, key: str, state: str) -> Proposal:
        """Out of the waiting list before anything happens, so that a double click cannot do it twice."""
        with self._lock:
            until, proposal = self._waiting.pop(key, (0.0, None))
            if proposal is None:
                raise KohaError("This change is not waiting any more.", "Ask for it again.")
            if until < self._clock():
                self._states[key] = "expired"
                raise KohaError("This change waited too long, so nothing was done.", "Ask for it again.")
            self._states[key] = state
        return proposal

    def confirm(self, key: str) -> str:
        proposal = self._take(key, "started")
        about = {"title": proposal.title, "details": dict(proposal.details)}
        try:
            proposal.action()
        except KohaError as error:
            # Without an answer from Koha, nobody knows whether it was done.
            unclear = error.status is None
            self._states[key] = "unclear" if unclear else "refused by Koha"
            self._diary.write("change", **about, result=self._states[key], reason=error.message)
            if unclear:
                raise KohaError(
                    f"{error.message} The change may or may not have been made.", "Check it in Koha."
                ) from None
            raise
        self._states[key] = "done"
        self._diary.write("change", **about, result="done")
        return proposal.done

    def refuse(self, key: str) -> None:
        proposal = self._take(key, "refused by the user")
        self._diary.write("change", title=proposal.title, details=dict(proposal.details), result="refused")


class Diary:
    """One JSON line for each question and change, on this computer only, for 90 days."""

    def __init__(self) -> None:
        self.path = settings.folder() / "diary.jsonl"
        self._lock = threading.Lock()
        limit = (datetime.now(UTC) - timedelta(days=KEEP_DAYS)).isoformat()
        entries = self.read(None)
        kept = [entry for entry in entries if str(entry.get("time", "")) >= limit]
        if len(kept) < len(entries):
            settings.write_private(self.path, "".join(json.dumps(entry, ensure_ascii=False) + "\n" for entry in kept))

    def write(self, kind: str, **more: Any) -> None:
        entry = {"time": datetime.now(UTC).isoformat(timespec="seconds"), "kind": kind, **more}
        with self._lock:
            if not self.path.exists():
                settings.write_private(self.path, "")
            with self.path.open("a", encoding="utf-8") as file:
                file.write(json.dumps(entry, ensure_ascii=False) + "\n")

    def read(self, last: int | None = 50) -> list[dict[str, Any]]:
        try:
            lines = self.path.read_text(encoding="utf-8").splitlines()
        except FileNotFoundError:
            return []
        entries = []
        for line in lines[-last:] if last else lines:
            try:
                entry = json.loads(line)
            except ValueError:
                continue  # half a line, from a computer that was switched off
            if isinstance(entry, dict):
                entries.append(entry)
        return entries

    def clear(self) -> None:
        self.path.unlink(missing_ok=True)
