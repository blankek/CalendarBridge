from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any


@dataclass(frozen=True)
class Calendar:
    provider: str
    id: str
    name: str
    color: str | None = None
    writable: bool = True


@dataclass(frozen=True)
class Event:
    provider: str
    calendar_id: str
    calendar_name: str
    id: str
    title: str
    start: str
    end: str
    location: str = ""
    url: str = ""
    raw: dict[str, Any] | None = None

    def sort_key(self) -> tuple[str, str, str]:
        return (self.start, self.provider, self.title.lower())


def iso_or_empty(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, datetime):
        return value.isoformat()
    return ""
